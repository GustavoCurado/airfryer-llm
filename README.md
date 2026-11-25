# Air fryer com SLM embarcada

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

## Divisão das tarefas

| Raspberry Pi 4 (Linux) | ESP32-WROVER (microcontrolador) |
|---|---|
| entrada por texto ou voz (Whisper) | leitura do sensor de temperatura |
| interpretação do pedido pela SLM | controle liga/desliga da resistência, com histerese |
| validação dos valores (80–200 °C, 1–60 min) | timer do preparo |
| envio dos comandos pela serial | ventoinha (motor com L293D), LCD, botão de parada |

A SLM não participa do controle de temperatura: ela só define o que fazer. O botão de parada
funciona direto no ESP32, sem depender da Raspberry Pi nem da SLM.

## Estrutura

```
rpi/        código da Raspberry Pi (SLM, voz, comunicação com o ESP32) — ver rpi/README.md
esp32/      código do ESP32 (Arduino) e ligações da maquete — ver esp32/README.md
docs/       esquemático
```

## Como rodar

1. **ESP32:** monte o circuito do esquemático abaixo e grave `esp32/airfryer_esp32/airfryer_esp32.ino`
   pelo Arduino IDE. Passo a passo e testes em [esp32/README.md](esp32/README.md).
2. **Raspberry Pi:** instale o Ollama e o modelo e prepare o ambiente Python. Passo a passo em
   [rpi/README.md](rpi/README.md).
3. Ligue o ESP32 na Raspberry Pi pelo cabo USB e rode, na pasta `rpi`:
   ```bash
   python3 airfryer_agent.py --port /dev/ttyUSB0
   ```
   Digite, por exemplo, `quero fazer batata frita`, `qual a temperatura?` ou `cancela o preparo`.

## Esquemático

![Esquemático da maquete](docs/esquematico.jpeg)

A maquete usa componentes do kit Freenove para ESP32-WROVER. O termistor mede a temperatura
ambiente real, e o potenciômetro soma de 0 a 200 °C a essa leitura, fazendo o papel do calor do
forno. O LED representa a resistência de aquecimento.
