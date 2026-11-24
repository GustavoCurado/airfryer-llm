// Air fryer (mockup) - ESP32-WROVER 
//
// Receives one command per line from the Raspberry Pi over the USB cable (115200 baud):
//   START <temp_c> <minutes>   -> "OK"   start cooking
//   STOP                       -> "OK"   stop cooking
//   STATUS                     -> "T=.. SP=.. LEFT=.. HEAT=.. FAN=.."
//
// "Oven" temperature = room temperature read by the thermistor + an offset set by the
// potentiometer. The kit has nothing that really heats, so turning the potentiometer
// plays the role of the heat; the ESP32 reacts to it as if it were real.

#include <Wire.h>
#include <LiquidCrystal_I2C.h>

// Pins chosen to stay off the camera pins of the ESP32-WROVER (see README)
#define PIN_SDA          13  // LCD1602 I2C
#define PIN_SCL          14
#define PIN_THERMISTOR   32  // thermistor + 10k resistor
#define PIN_POT          33  // potentiometer
#define PIN_RELAY        15  // LED + 220 Ohm = the heater
#define PIN_FAN          12  // L293D Enable 1, PWM = fan speed
#define PIN_STOP_BUTTON  2   // push button to GND: stops cooking

const int TEMP_MIN = 80, TEMP_MAX = 200;  // °C, same limits as the code for the Raspberry Pi
const int TIME_MIN = 1, TIME_MAX = 60;    // minutes
const float POT_MAX_OFFSET = 200.0;       // °C added with the potentiometer turned all the way
const float HYSTERESIS = 5.0;             // heater turns back on below setpoint minus HYSTERESIS
const int FAN_PERCENT = 80;               // fan speed while cooking
const unsigned long BUTTON_PRESS_MS = 50; // time the button must be pressed for the signal not to be considered noise

LiquidCrystal_I2C lcd(0x27, 16, 2);

bool cooking = false;
bool heaterOn = false;
int setpoint = 0;                  // °C
unsigned long startMillis = 0;
unsigned long durationMillis = 0;
float temperature = 0;             // °C, "oven" temperature
const char *idleText = "PARADO";   // second LCD line when not cooking

void setup() {
  Serial.begin(115200);
  pinMode(PIN_RELAY, OUTPUT);
  pinMode(PIN_STOP_BUTTON, INPUT_PULLUP);
  ledcAttach(PIN_FAN, 1000, 8);    // 1 kHz PWM, duty from 0 to 255

  Wire.begin(PIN_SDA, PIN_SCL);
  if (!i2cAddressFound(0x27)) {
    lcd = LiquidCrystal_I2C(0x3F, 16, 2);
  }
  lcd.init();
  lcd.backlight();

  stopCooking("PARADO");
}

void loop() {
  if (Serial.available()) {
    String line = Serial.readStringUntil('\n');
    line.trim();
    handleCommand(line);
  }

  // The motor makes electrical noise that can look like a press for an instant,
  // so the button only counts after staying pressed for BUTTON_PRESS_MS
  static bool buttonLow = false;
  static unsigned long buttonLowSince = 0;
  if (digitalRead(PIN_STOP_BUTTON) == HIGH) {
    buttonLow = false;
  } else if (!buttonLow) {
    buttonLow = true;
    buttonLowSince = millis();
  } else if (millis() - buttonLowSince >= BUTTON_PRESS_MS) {
    stopCooking("PARADO");
  }

  static unsigned long lastUpdate = 0;
  if (millis() - lastUpdate >= 500) {   // twice per second
    lastUpdate = millis();
    temperature = readOvenTemperature();
    if (cooking) {
      controlHeater();
    }
    updateLcd();
  }
}

void handleCommand(const String &line) {
  int temp, minutes;

  if (sscanf(line.c_str(), "START %d %d", &temp, &minutes) == 2) {
    if (temp < TEMP_MIN || temp > TEMP_MAX || minutes < TIME_MIN || minutes > TIME_MAX) {
      Serial.println("ERR fora da faixa");
      return;
    }
    startCooking(temp, minutes);
    Serial.println("OK");
  } else if (line == "STOP") {
    stopCooking("PARADO");
    Serial.println("OK");
  } else if (line == "STATUS") {
    Serial.printf("T=%.1f SP=%d LEFT=%lu HEAT=%d FAN=%d\n", temperature, cooking ? setpoint : 0,
                  secondsLeft(), heaterOn ? 1 : 0, cooking ? FAN_PERCENT : 0);
  } else {
    Serial.println("ERR comando desconhecido");
  }
}

void startCooking(int temp, int minutes) {
  setpoint = temp;
  startMillis = millis();
  durationMillis = minutes * 60000UL;
  cooking = true;
  ledcWrite(PIN_FAN, FAN_PERCENT * 255 / 100);
}

void stopCooking(const char *text) {
  cooking = false;
  setHeater(false);
  ledcWrite(PIN_FAN, 0);
  idleText = text;
}

// On/off control with hysteresis, like the thermostat of a real air fryer
void controlHeater() {
  if (millis() - startMillis >= durationMillis) {
    stopCooking("PRONTO");
  } else if (temperature >= setpoint) {
    setHeater(false);
  } else if (temperature < setpoint - HYSTERESIS) {
    setHeater(true);
  }
}

void setHeater(bool on) {
  heaterOn = on;
  digitalWrite(PIN_RELAY, on ? HIGH : LOW);
}

unsigned long secondsLeft() {
  unsigned long elapsed = millis() - startMillis;
  if (!cooking || elapsed >= durationMillis) {
    return 0;
  }
  return (durationMillis - elapsed) / 1000;
}

float readOvenTemperature() {
  float offset = analogRead(PIN_POT) / 4095.0 * POT_MAX_OFFSET;
  return readRoomTemperature() + offset;
}

// Temperature calculation based on thermistor resistence
float readRoomTemperature() {
  int adcValue = analogRead(PIN_THERMISTOR);
  double voltage = adcValue / 4095.0 * 3.3;
  double Rt = 10 * voltage / (3.3 - voltage);
  double tempK = 1 / (1 / (273.15 + 25) + log(Rt / 10) / 3950.0);
  return tempK - 273.15;
}

void updateLcd() {
  char line1[17], line2[17];

  if (cooking) {
    unsigned long left = secondsLeft();
    snprintf(line1, sizeof line1, "T:%4.0fC SP:%3dC", temperature, setpoint);
    snprintf(line2, sizeof line2, "%-9s %02lu:%02lu", heaterOn ? "AQUECENDO" : "MANTENDO",
             left / 60, left % 60);
  } else {
    snprintf(line1, sizeof line1, "T:%4.0fC", temperature);
    snprintf(line2, sizeof line2, "%s", idleText);
  }

  lcd.setCursor(0, 0);
  lcd.printf("%-16s", line1);   // pad with spaces to erase old characters
  lcd.setCursor(0, 1);
  lcd.printf("%-16s", line2);
}

bool i2cAddressFound(uint8_t address) {
  Wire.beginTransmission(address);
  return Wire.endTransmission() == 0;
}
