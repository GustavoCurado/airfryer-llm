# Maquete de air fryer com SLM embarcada

Projeto final de SEL0630 (Parte 3, opção 5: IA/LLM embarcada para controle de um sistema físico).

Uma maquete de air fryer controlada por linguagem natural, digitada ou falada. Um modelo de
linguagem pequeno (SLM) roda **localmente** numa Raspberry Pi 4, sem internet, e traduz o pedido
em um comando. Um ESP32 recebe esse comando e faz o controle em tempo real: liga e desliga a
"resistência", conta o tempo, gira a ventoinha e mostra o estado num LCD.

```
"quero fazer batata frita"
   → Raspberry Pi: SLM (Ollama + qwen2.5:1.5b) → {"action": "start", "temperature_c": 200, "minutes": 15}
   → cabo USB: START 200 15
   → ESP32: controle de temperatura, timer, ventoinha, LCD
```

![Maquete montada na protoboard, controlada pela Raspberry Pi 4](docs/images/airfryer.jpeg)

Vídeo com a explicação do circuito funcionando: [docs/videos/airfryer.mp4](docs/videos/airfryer.mp4).

## Divisão das tarefas

| Raspberry Pi 4 (Linux) | ESP32-WROVER (microcontrolador) |
|---|---|
| entrada por texto ou voz (Whisper) | leitura do sensor de temperatura |
| interpretação do pedido pela SLM | controle liga/desliga da resistência, com histerese |
| validação dos valores (80–200 °C, 1–60 min) | timer do preparo |
| envio dos comandos pela serial | ventoinha (motor com L293D), LCD, botão de parada |

A SLM não participa do controle de temperatura: ela só define o que fazer. O botão de parada
funciona direto no ESP32, sem depender da Raspberry Pi nem da SLM.

![Esquemático da maquete](docs/images/esquematico.jpeg)

## Estrutura

```
rpi/           código da Raspberry Pi (SLM, voz, comunicação com o ESP32)
esp32/         código do ESP32 (Arduino)
docs/images/   esquemático e foto da maquete
docs/videos/   vídeo da maquete funcionando
```

## Funcionamento do código

**Raspberry Pi** (`rpi/airfryer_agent.py`)

1. Recebe o pedido digitado ou, no modo de voz, grava 5 s de áudio e transcreve com faster-whisper.
2. Envia o texto ao Ollama com **saída estruturada**: o modelo só consegue responder no JSON
   `{"action": "start" | "stop" | "status" | "none", "temperature_c": int, "minutes": int}`.
3. Confere se os valores estão na faixa (80–200 °C, 1–60 min), manda o comando ao ESP32 pela
   serial e mostra a resposta.

`rpi/test_intents.py` passa 10 frases fixas pela SLM e confere a ação e os valores escolhidos.

**ESP32** (`esp32/airfryer_esp32/airfryer_esp32.ino`)

A cada volta do `loop`, o ESP32 lê um comando da serial (se houver), confere o botão de parada
(só vale se ficar pressionado por 50 ms, para filtrar o ruído do motor) e, a cada 500 ms, lê a
temperatura, faz o controle e atualiza o LCD.

- A temperatura do "forno" é a do termistor (ambiente) somada a 0–200 °C pelo potenciômetro, que
  faz o papel do calor.
- Controle liga/desliga com histerese de 5 °C: o LED desliga ao atingir o setpoint e religa abaixo
  de setpoint − 5 °C.
- Durante o preparo a ventoinha gira a 80 %. No fim do tempo tudo desliga e o LCD mostra `PRONTO`.
- O ESP32 também confere as faixas, sem confiar só na Raspberry Pi.

**Protocolo serial** (USB, 115200 baud, uma linha por comando e uma linha de resposta)

| Comando | Resposta |
|---|---|
| `START <°C> <min>` | `OK` ou `ERR fora da faixa` |
| `STOP` | `OK` |
| `STATUS` | `T=<°C> SP=<°C> LEFT=<s> HEAT=0/1 FAN=0/80` |
| outro | `ERR comando desconhecido` |

## Hardware

**Componentes**

- Raspberry Pi 4 (8 GB)
- ESP32-WROVER com placa de extensão GPIO (kit Freenove)
- LCD1602 com módulo I2C (PCF8574, endereço 0x27 ou 0x3F)
- termistor NTC 10 kΩ + resistor de 10 kΩ
- potenciômetro
- LED + resistor de 220 Ω (representa a resistência de aquecimento)
- driver L293D + motor DC (representa a ventoinha)
- botão (parada)
- bateria de 9 V
- protoboard, jumpers e cabo USB
- microfone USB (só para o modo de voz)

**Pinout do ESP32**

| GPIO | Componente | Ligação |
|---|---|---|
| 13 | LCD (SDA) | VCC do LCD em 5 V |
| 14 | LCD (SCL) | |
| 32 | termistor | 3,3 V → 10 kΩ → GPIO32; termistor entre GPIO32 e GND |
| 33 | potenciômetro | extremidades em 3,3 V e GND; pino central no GPIO33 |
| 15 | LED "resistência" | GPIO15 → 220 Ω → LED → GND |
| 12 | L293D, pino 1 (Enable 1) | PWM de 1 kHz (velocidade do motor) |
| 2 | botão de parada | botão entre GPIO2 e GND (`INPUT_PULLUP`) |

Demais pinos do L293D: 2 (In1) → 3,3 V; 7 (In2) → GND; 3 e 6 → motor; 4 → GND;
8 (alimentação do motor) e 16 (lógica) → 5 V.

**Alimentação:** o cabo USB entre o ESP32 e a Raspberry Pi leva os comandos. Na montagem real
também foi usada uma bateria de 9 V, ligada na entrada DC da placa de extensão do ESP32, que
alimenta os trilhos de 5 V e 3,3 V da placa. A bateria foi usada por causa do motor, que puxa
bem mais corrente que o resto do circuito, principalmente na partida.

## Como rodar

**ESP32**

1. Monte o circuito conforme o pinout acima.
2. No Arduino IDE 2.x, instale o pacote de placas ESP32 (3.x) e a biblioteca
   **LiquidCrystal I2C** (Frank de Brabander) pelo Gerenciador de Bibliotecas.
3. Selecione a placa **ESP32 Wrover Module** e grave `esp32/airfryer_esp32/airfryer_esp32.ino`.

**Raspberry Pi**

```bash
curl -fsSL https://ollama.com/install.sh | sh
ollama pull qwen2.5:1.5b

cd rpi
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
sudo usermod -aG dialout $USER    # acesso à serial; saia e entre de novo na sessão
```

Ligue o ESP32 na Raspberry Pi pelo cabo USB e rode, na pasta `rpi`:

```bash
python3 airfryer_agent.py --port /dev/ttyUSB0
```

Digite, por exemplo, `quero fazer batata frita`, `qual a temperatura?` ou `cancela o preparo`.
Sem `--port`, o programa só mostra o comando que mandaria.

**Comandos por voz**

O programa também aceita comandos falados, mas a Raspberry Pi 4 não tem entrada de microfone:
é preciso um **microfone USB**.

```bash
python3 airfryer_agent.py --mic --port /dev/ttyUSB0                # Enter → grava 5 s → executa
python3 airfryer_agent.py --audio comando.ogg --port /dev/ttyUSB0  # teste com arquivo de áudio
```

Se o microfone não for o dispositivo de gravação padrão, ajuste `MIC_DEVICE` em
`rpi/airfryer_agent.py` (ex.: `plughw:1,0`; veja os dispositivos com `arecord -l`). Na primeira
execução, o faster-whisper baixa o modelo de transcrição, então é preciso internet uma vez.
