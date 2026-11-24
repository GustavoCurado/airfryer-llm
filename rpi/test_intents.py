"""Checks which action (and values) the LLM picks for sample commands.

Needs only Ollama running; the ESP32 is not used.
    python test_intents.py                 # tests the model set in airfryer_agent.MODEL
    python test_intents.py qwen3.5:2b      # tests another model
"""
import sys

import airfryer_agent as agent

CASES = [
    # (command, expected action, expected temperature_c, expected minutes); numbers only matter for "start".
    # None = the user gave no numbers, so any value the air fryer accepts is fine.
    ("Liga a air fryer a 180 graus por 20 minutos", "start", 180, 20),
    ("Coloca 200 graus por meia hora", "start", 200, 30),
    ("Quero fazer batata frita", "start", None, None),
    ("Faz um frango pra mim", "start", None, None),
    ("Esquenta meu almoço de ontem", "start", None, None),
    ("Para tudo!", "stop", None, None),
    ("Cancela o preparo", "stop", None, None),
    ("Desliga a fritadeira", "stop", None, None),
    ("Já está pronto?", "status", None, None),
    ("Qual a temperatura agora?", "status", None, None),
]

if len(sys.argv) > 1:
    agent.MODEL = sys.argv[1]

print(f"Modelo: {agent.MODEL}")
agent.ask_llm("qual a temperatura?")  # warm-up, not timed

passed, total_time = 0, 0.0
for text, exp_action, exp_temp, exp_minutes in CASES:
    decision, seconds = agent.ask_llm(text)
    total_time += seconds

    ok = decision["action"] == exp_action
    temp, minutes = decision["temperature_c"], decision["minutes"]
    if exp_action == "start" and exp_temp is None:
        ok = ok and agent.TEMP_MIN <= temp <= agent.TEMP_MAX and agent.TIME_MIN <= minutes <= agent.TIME_MAX
    elif exp_action == "start":
        ok = ok and (temp, minutes) == (exp_temp, exp_minutes)
    passed += ok

    print(f"[{'OK ' if ok else 'ERR'}] {seconds:5.1f} s  {text!r}")
    if not ok:
        if exp_action != "start":
            expected = exp_action
        elif exp_temp is None:
            expected = f"start com {agent.TEMP_MIN}-{agent.TEMP_MAX} °C e {agent.TIME_MIN}-{agent.TIME_MAX} min"
        else:
            expected = f"start {exp_temp} °C {exp_minutes} min"
        print(f"        esperado: {expected}  obtido: {decision}")

print(f"\n{passed}/{len(CASES)} corretos, latência média {total_time / len(CASES):.1f} s")
