"""Air fryer agent for the Raspberry Pi.

Natural-language command (typed or spoken) -> local SLM via Ollama (structured output:
the LLM must fill a fixed JSON form) -> validated command sent to the ESP32 over serial.

Usage:
    python airfryer_agent.py                        # type commands
    python airfryer_agent.py --mic                  # speak commands (USB microphone)
    python airfryer_agent.py --audio audio.ogg      # transcribe one audio file (test without microphone)
    python airfryer_agent.py --port /dev/ttyUSB0    # send commands to the ESP32 (without it, commands are only printed)
"""
import argparse
import json
import subprocess
import time

import ollama
import serial

MODEL = "qwen2.5:1.5b"
WHISPER_MODEL = "base"          # faster-whisper size: tiny, base, small...
MIC_DEVICE = "default"          # ALSA device for arecord (see `arecord -l`)
RECORD_SECONDS = 5
TEMP_MIN, TEMP_MAX = 80, 200    # °C, typical air fryer range
TIME_MIN, TIME_MAX = 1, 60      # minutes

SYSTEM_PROMPT = """Você controla uma air fryer. Para cada pedido do usuário, responda só com este JSON:
{"action": ..., "temperature_c": ..., "minutes": ...}
Escolha a action:
- "start": pedido para cozinhar, preparar, assar, fritar ou esquentar algo.
  Use a temperatura e o tempo que o usuário disser. Se ele não disser, escolha você
  valores adequados, entre 80 e 200 °C e entre 1 e 60 minutos.
- "stop": pedido para parar, cancelar ou desligar.
- "status": pergunta sobre temperatura, tempo restante ou se está pronto.
- "none": qualquer outro pedido.
Se a action não for "start", use 0 em temperature_c e minutes."""

# The form the LLM must fill. Ollama turns it into a grammar, so the model can only
# write JSON with exactly these fields, and "action" can only be one of the 4 values.
DECISION_SCHEMA = {
    "type": "object",
    "properties": {
        "action": {"type": "string", "enum": ["start", "stop", "status", "none"]},
        "temperature_c": {"type": "integer"},
        "minutes": {"type": "integer"},
    },
    "required": ["action", "temperature_c", "minutes"],
}

ser = None  # serial.Serial to the ESP32; stays None when --port is not given


def send_to_esp32(command: str) -> str:
    if ser is None:
        return f"(sem ESP32) comando seria: {command}"

    ser.reset_input_buffer()
    ser.write((command + "\n").encode())
    reply = ser.readline().decode(errors="replace").strip()

    return reply or "sem resposta do ESP32"


# --- What each LLM action does (called by handle). ---

def start_cooking(temperature_c: int, minutes: int) -> str:
    """Set the air temperature and the cooking time, then start cooking.

    Args:
        temperature_c: Target air temperature in degrees Celsius, from 80 to 200.
        minutes: Cooking time in minutes, from 1 to 60.
    """
    try:
        temp, mins = int(float(temperature_c)), int(float(minutes))
    except (TypeError, ValueError):
        return f"recusado: argumentos inválidos ({temperature_c!r}, {minutes!r})"

    if not TEMP_MIN <= temp <= TEMP_MAX:
        return f"recusado: {temp} °C fora da faixa {TEMP_MIN}-{TEMP_MAX} °C"
    if not TIME_MIN <= mins <= TIME_MAX:
        return f"recusado: {mins} min fora da faixa {TIME_MIN}-{TIME_MAX} min"

    return send_to_esp32(f"START {temp} {mins}")


def stop_cooking() -> str:
    """Stop cooking now: heater off, timer cancelled."""
    return send_to_esp32("STOP")


def get_status() -> str:
    """Report current temperature, setpoint, remaining time and heater/fan state."""
    return send_to_esp32("STATUS")


def ask_llm(text: str):
    """Return (decision, seconds) for one user command. Does not touch hardware.

    decision is the filled form, e.g. {"action": "start", "temperature_c": 200, "minutes": 15}.
    """
    t0 = time.time()
    response = ollama.chat(
        model=MODEL,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": text},
        ],
        format=DECISION_SCHEMA,
        options={"temperature": 0, "num_predict": 100},
        keep_alive="1h",
    )
    return json.loads(response.message.content), time.time() - t0


def handle(text: str):
    decision, seconds = ask_llm(text)
    print(f"LLM ({seconds:.1f} s): {decision}")

    action = decision["action"]

    if action == "start":
        result = start_cooking(decision["temperature_c"], decision["minutes"])
    elif action == "stop":
        result = stop_cooking()
    elif action == "status":
        result = get_status()
    else:
        result = "nenhuma ação (o pedido não é para a air fryer)"

    print(f"Resultado: {result}\n")


# --- Speech to text (only loaded in --mic / --audio modes) ---

def load_whisper():
    from faster_whisper import WhisperModel
    return WhisperModel(WHISPER_MODEL, device="cpu", compute_type="int8")


def transcribe(whisper, audio_path: str) -> str:
    t0 = time.time()
    segments, _ = whisper.transcribe(audio_path, language="pt", beam_size=1, vad_filter=True)
    text = " ".join(s.text.strip() for s in segments)
    print(f"Transcrição ({time.time() - t0:.1f} s): {text!r}")
    return text


def record(path="/tmp/airfryer_cmd.wav") -> str:
    print(f"Gravando {RECORD_SECONDS} s... fale agora.")
    subprocess.run(["arecord", "-q", "-D", MIC_DEVICE, "-f", "S16_LE", "-r", "16000", "-c", "1",
                    "-d", str(RECORD_SECONDS), path], check=True)
    return path


def main():
    global ser
    parser = argparse.ArgumentParser(description="Air fryer controlada por linguagem natural")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--mic", action="store_true", help="comandos por voz (microfone USB)")
    mode.add_argument("--audio", metavar="ARQUIVO", help="transcreve um arquivo de áudio e executa o comando")
    parser.add_argument("--port", help="porta serial do ESP32, ex.: /dev/ttyUSB0")
    args = parser.parse_args()

    if args.port:
        ser = serial.Serial(args.port, 115200, timeout=2)
        time.sleep(2)  # opening the port resets the ESP32 DevKit; wait for it to boot

    print(f"Carregando {MODEL}...")
    ask_llm("qual a temperatura?")  # warm-up that loads the model and caches the system prompt

    whisper = load_whisper() if (args.mic or args.audio) else None

    if args.audio:
        handle(transcribe(whisper, args.audio))
        return

    print("Pronto. Digite 'sair' para encerrar.\n")

    try:
        while True:

            if args.mic:
                if input("[Enter] para falar: ").strip().lower() == "sair":
                    break
                text = transcribe(whisper, record())
            else:
                text = input("Você: ")
                if text.strip().lower() == "sair":
                    break

            if text.strip():
                handle(text)
    except (KeyboardInterrupt, EOFError):
        print()


if __name__ == "__main__":
    main()
