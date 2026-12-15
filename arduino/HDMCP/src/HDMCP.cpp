// HD MCP - Copyright (c) 2026 Chessmore Chiremba. MIT License.
// One PWM+DIR driver per board; analog-feedback PID is scheduled locally.
#include "HDMCP.h"
#include <ArduinoJson.h>
#include <Wire.h>
#include <math.h>
#include <string.h>
#ifdef ARDUINO_ARCH_ESP32
#include <esp_arduino_version.h>
#endif

namespace {

#if defined(ARDUINO_ARCH_ESP32) && defined(CONFIG_IDF_TARGET_ESP32)
const char BOARD[] = "esp32-classic";
const uint8_t OUTPUTS[] = {13, 14, 25, 26, 27};
const uint8_t ANALOGS[] = {32, 33, 34, 35, 36, 39};
const int ADC_MAX = 4095;
#elif defined(ARDUINO_ARCH_ESP32) && defined(CONFIG_IDF_TARGET_ESP32S3) && defined(ARDUINO_ESP32S3_DEV)
const char BOARD[] = "esp32-s3-generic";
// Conservative profile: exclude native USB, UART, boot/strapping, flash and PSRAM pins.
const uint8_t OUTPUTS[] = {4, 5, 6, 7, 15, 16};
const uint8_t ANALOGS[] = {1, 2, 8, 9, 10, 11};
const int ADC_MAX = 4095;
#elif defined(ARDUINO_ARCH_STM32) && defined(ARDUINO_NUCLEO_F401RE)
const char BOARD[] = "stm32-nucleo-f401re";
const uint8_t OUTPUTS[] = {D3, D5, D6, D9, D10, D11};
const uint8_t ANALOGS[] = {A0, A1, A2, A3};
const int ADC_MAX = 4095;
#elif (defined(ARDUINO_ARCH_MBED_RP2040) || defined(ARDUINO_ARCH_RP2040)) && defined(ARDUINO_RASPBERRY_PI_PICO)
const char BOARD[] = "raspberry-pi-pico";
const uint8_t OUTPUTS[] = {6, 7, 8, 9, 10, 11};
const uint8_t ANALOGS[] = {26, 27, 28};
const int ADC_MAX = 4095;
#elif defined(ARDUINO_ARCH_AVR)
#if defined(ARDUINO_AVR_NANO)
const char BOARD[] = "arduino-nano";
#elif defined(ARDUINO_AVR_MEGA2560)
const char BOARD[] = "arduino-mega2560";
#elif defined(ARDUINO_AVR_UNO)
const char BOARD[] = "arduino-uno";
#else
#error "Unsupported AVR board: add and review an explicit HD MCP pin profile"
#endif
const uint8_t OUTPUTS[] = {3, 5, 6, 9, 10, 11};
const uint8_t ANALOGS[] = {A0, A1, A2, A3, A4, A5};
const int ADC_MAX = 1023;
#else
#error "Unsupported board: add and review an explicit HD MCP pin profile"
#endif

#ifdef ARDUINO_ARCH_AVR
StaticJsonDocument<384> doc;
#else
StaticJsonDocument<512> doc;
#endif
char frame[384];
size_t used = 0;
bool overflowed = false;
bool gpioUsed[sizeof(OUTPUTS)] = {};
bool armed = false, latched = false, motorConfigured = false, pidConfigured = false;
bool pidActive = false, running = false, i2cStarted = false;
uint8_t pwmPin = 0, dirPin = 0, sensorPin = ANALOGS[0];
uint32_t armDeadline = 0, runDeadline = 0, lastPid = 0;
uint16_t sampleMs = 20;
float maxDuty = 0.5f, duty = 0, setpoint = 0, kp = 0, ki = 0, kd = 0;
float integral = 0, previousError = 0;
long requestId = 0;
Stream *transport = nullptr;
HDMCPBridge *activeOwner = nullptr;

bool elapsed(uint32_t now, uint32_t deadline) { return (int32_t)(now - deadline) >= 0; }
int indexOf(uint8_t pin, const uint8_t *pins, size_t size) {
  for (size_t i = 0; i < size; ++i) if (pins[i] == pin) return (int)i;
  return -1;
}
bool outputPin(int pin) {
  return pin >= 0 && pin <= 255 && indexOf(pin, OUTPUTS, sizeof(OUTPUTS)) >= 0;
}
bool analogPin(int pin) {
  return pin >= 0 && pin <= 255 && indexOf(pin, ANALOGS, sizeof(ANALOGS)) >= 0;
}
bool intRange(const __FlashStringHelper *key, long low, long high) {
  return doc[key].is<long>() && doc[key].as<long>() >= low && doc[key].as<long>() <= high;
}
bool floatRange(const __FlashStringHelper *key, float low, float high) {
  if (!doc[key].is<float>() && !doc[key].is<long>()) return false;
  float v = doc[key].as<float>();
  return isfinite(v) && v >= low && v <= high;
}
#ifdef ARDUINO_ARCH_ESP32
void writePwm(uint8_t value) {
#if ESP_ARDUINO_VERSION_MAJOR >= 3
  ledcWrite(pwmPin, value);
#else
  ledcWrite(0, value);
#endif
}
void detachPwm(uint8_t pin) {
#if ESP_ARDUINO_VERSION_MAJOR >= 3
  ledcDetach(pin);
#else
  ledcDetachPin(pin);
#endif
}
bool attachPwm(uint8_t pin) {
#if ESP_ARDUINO_VERSION_MAJOR >= 3
  return ledcAttachChannel(pin, 1000, 8, 0);
#else
  if (ledcSetup(0, 1000, 8) <= 0) return false;
  ledcAttachPin(pin, 0);
  return true;
#endif
}
#endif

void applyDuty(float value) {
  duty = constrain(value, -maxDuty, maxDuty);
  if (!motorConfigured) return;
  // Remove PWM before reversing the direction signal.
#ifdef ARDUINO_ARCH_ESP32
  writePwm(0);
#else
  analogWrite(pwmPin, 0);
#endif
  digitalWrite(dirPin, duty >= 0 ? HIGH : LOW);
  int magnitude = (int)(fabsf(duty) * 255.0f);
#ifdef ARDUINO_ARCH_ESP32
  writePwm(magnitude);
#else
  analogWrite(pwmPin, magnitude);
#endif
  if (magnitude == 0) digitalWrite(dirPin, LOW);
}
void stopOutputs() {
  pidActive = false;
  running = false;
  applyDuty(0);
  for (size_t i = 0; i < sizeof(OUTPUTS); ++i)
    if (gpioUsed[i]) digitalWrite(OUTPUTS[i], LOW);
}
void service() {
  uint32_t now = millis();
  if (armed && elapsed(now, armDeadline)) { stopOutputs(); armed = false; }
  if (running && elapsed(now, runDeadline)) stopOutputs();
  if (!armed || !pidActive || (uint32_t)(now - lastPid) < sampleMs) return;
  // Actual elapsed time accounts for serial and I2C jitter; this is not hard real time.
  float dt = (uint32_t)(now - lastPid) / 1000.0f;
  lastPid = now;
  float error = setpoint - analogRead(sensorPin);
  float candidate = integral + error * dt;
  float raw = kp * error + ki * candidate + kd * (error - previousError) / dt;
  if (!isfinite(raw)) { stopOutputs(); armed = false; return; }
  // Conditional integration prevents accumulating error further into saturation.
  if (fabsf(raw) <= maxDuty || raw * error < 0) integral = candidate;
  previousError = error;
  applyDuty(raw);
}
JsonObject reply() {
  doc.clear();
  doc[F("id")] = requestId;
  doc[F("ok")] = true;
  return doc.createNestedObject(F("data"));
}
void error(const __FlashStringHelper *message) {
  doc.clear(); doc[F("id")] = requestId; doc[F("ok")] = false; doc[F("error")] = message;
}
void accepted() { reply()[F("accepted")] = true; }
void beginI2c() {
  if (i2cStarted) return;
  Wire.begin();
#ifdef ARDUINO_ARCH_ESP32
  Wire.setTimeOut(10);
#elif defined(ARDUINO_ARCH_AVR)
  Wire.setWireTimeout(2500, true);
#endif
  i2cStarted = true;
}

void handle() {
  service();
  if (!doc[F("id")].is<long>() || !doc[F("cmd")].is<const char *>()) {
    requestId = 0; error(F("Expected integer id and string cmd")); return;
  }
  requestId = doc[F("id")].as<long>();
  const char *cmd = doc[F("cmd")];
  if (!strcmp_P(cmd, PSTR("hello"))) {
    JsonObject data = reply();
    data[F("protocol")] = 1; data[F("firmware")] = F("0.1.0"); data[F("board")] = BOARD;
    data[F("simulated")] = false; data[F("adc_max")] = ADC_MAX;
    JsonArray outputs = data.createNestedArray(F("output_pins"));
    for (uint8_t p : OUTPUTS) outputs.add(p);
    JsonArray analogs = data.createNestedArray(F("analog_pins"));
    for (uint8_t p : ANALOGS) analogs.add(p);
    return;
  }
  if (!strcmp_P(cmd, PSTR("status"))) {
    int adc = analogRead(sensorPin);
    // ADC and application work can cross a deadline; enforce and snapshot after the read.
    service();
    uint32_t statusNow = millis();
    if (armed && elapsed(statusNow, armDeadline)) { stopOutputs(); armed = false; }
    uint32_t remaining = armed ? (uint32_t)(armDeadline - statusNow) : 0;
    JsonObject data = reply();
    data[F("armed")] = armed; data[F("estop")] = latched; data[F("duty")] = duty;
    data[F("pid_active")] = pidActive; data[F("adc")] = adc;
    data[F("remaining_ms")] = remaining;
    return;
  }
  if (!strcmp_P(cmd, PSTR("stop")) || !strcmp_P(cmd, PSTR("disarm")) || !strcmp_P(cmd, PSTR("estop"))) {
    bool isStop = !strcmp_P(cmd, PSTR("stop")), isEstop = !strcmp_P(cmd, PSTR("estop"));
    stopOutputs(); if (!isStop) armed = false; if (isEstop) latched = true;
    reply()[F("stopped")] = true; return;
  }
  if (!strcmp_P(cmd, PSTR("reset_estop"))) {
    stopOutputs(); armed = false; latched = false;
    JsonObject data = reply(); data[F("estop")] = false; data[F("armed")] = false; return;
  }
  if (!strcmp_P(cmd, PSTR("arm"))) {
    if (latched) { error(F("Emergency stop is latched")); return; }
    if (!intRange(F("lease_ms"), 100, 5000)) { error(F("Invalid lease_ms")); return; }
    uint16_t lease = doc[F("lease_ms")];
    armed = true; armDeadline = millis() + lease;
    JsonObject data = reply(); data[F("armed")] = true; data[F("lease_ms")] = lease; return;
  }
  if (!strcmp_P(cmd, PSTR("configure_motor"))) {
    if (armed) { error(F("Disarm before configuring")); return; }
    if (!intRange(F("pwm_pin"), 0, 255) || !intRange(F("direction_pin"), 0, 255) ||
        !floatRange(F("max_duty"), 0.01f, 1)) { error(F("Invalid motor configuration")); return; }
    int pwm = doc[F("pwm_pin")], dir = doc[F("direction_pin")];
    if (!outputPin(pwm) || !outputPin(dir) || pwm == dir) { error(F("Unsupported motor pins")); return; }
    if (gpioUsed[indexOf(pwm, OUTPUTS, sizeof(OUTPUTS))] ||
        gpioUsed[indexOf(dir, OUTPUTS, sizeof(OUTPUTS))]) { error(F("Pin already used by GPIO")); return; }
    stopOutputs();
#ifdef ARDUINO_ARCH_ESP32
    if (motorConfigured) detachPwm(pwmPin);
#endif
    motorConfigured = false; pidConfigured = false;
    pwmPin = pwm; dirPin = dir; maxDuty = doc[F("max_duty")];
    pinMode(pwmPin, OUTPUT); pinMode(dirPin, OUTPUT);
    digitalWrite(pwmPin, LOW); digitalWrite(dirPin, LOW);
#ifdef ARDUINO_ARCH_ESP32
    if (!attachPwm(pwmPin)) {
      detachPwm(pwmPin);
      pinMode(pwmPin, OUTPUT); digitalWrite(pwmPin, LOW); digitalWrite(dirPin, LOW);
      armed = false;
      error(F("PWM attachment failed")); return;
    }
#endif
    motorConfigured = true; applyDuty(0);
    reply()[F("configured")] = true; return;
  }
  if (!strcmp_P(cmd, PSTR("configure_pid"))) {
    if (armed || !motorConfigured) { error(F("Disarm and configure motor first")); return; }
    if (!intRange(F("sensor_pin"), 0, 255) || !analogPin(doc[F("sensor_pin")].as<int>()) ||
        !floatRange(F("setpoint"), 0, ADC_MAX) || !floatRange(F("kp"), 0, 100) ||
        !floatRange(F("ki"), 0, 100) || !floatRange(F("kd"), 0, 100) ||
        !intRange(F("sample_ms"), 10, 1000)) { error(F("Invalid PID configuration")); return; }
#if defined(ARDUINO_ARCH_AVR) || defined(ARDUINO_ARCH_ESP32)
    if (i2cStarted && (doc[F("sensor_pin")].as<int>() == SDA || doc[F("sensor_pin")].as<int>() == SCL)) {
      error(F("Pin reserved for I2C")); return;
    }
#endif
    sensorPin = doc[F("sensor_pin")]; setpoint = doc[F("setpoint")];
    kp = doc[F("kp")]; ki = doc[F("ki")]; kd = doc[F("kd")]; sampleMs = doc[F("sample_ms")];
    pidConfigured = true; reply()[F("configured")] = true; return;
  }
  if (!strcmp_P(cmd, PSTR("analog_read")) || !strcmp_P(cmd, PSTR("digital_read"))) {
    bool analog = !strcmp_P(cmd, PSTR("analog_read"));
    if (!intRange(F("pin"), 0, 255)) { error(F("Invalid pin")); return; }
    int pin = doc[F("pin")];
    if (analog ? !analogPin(pin) : !outputPin(pin)) { error(F("Unsupported pin")); return; }
#if defined(ARDUINO_ARCH_AVR) || defined(ARDUINO_ARCH_ESP32)
    if (analog && i2cStarted && (pin == SDA || pin == SCL)) { error(F("Pin reserved for I2C")); return; }
#endif
    int value = analog ? analogRead(pin) : digitalRead(pin);
    JsonObject data = reply(); data[F("pin")] = pin; data[F("value")] = value;
    if (analog) data[F("adc_max")] = ADC_MAX;
    return;
  }
  bool scan = !strcmp_P(cmd, PSTR("i2c_scan")), read = !strcmp_P(cmd, PSTR("i2c_read"));
  bool write = !strcmp_P(cmd, PSTR("i2c_write"));
  if (scan || read || write) {
#if !defined(ARDUINO_ARCH_ESP32) && !defined(ARDUINO_ARCH_AVR)
    error(F("I2C not enabled in this board profile")); return;
#endif
    if (write && (!armed || latched)) { error(F("Arm before I2C writes")); return; }
#if defined(ARDUINO_ARCH_AVR) || defined(ARDUINO_ARCH_ESP32)
    if (pidConfigured && (sensorPin == SDA || sensorPin == SCL)) { error(F("PID sensor conflicts with I2C pins")); return; }
#endif
    if (!scan && (!intRange(F("address"), 8, 119) || !intRange(F("register"), 0, 255))) {
      error(F("Invalid I2C address/register")); return;
    }
    if (read && !intRange(F("length"), 1, 16)) { error(F("Invalid I2C read length")); return; }
    if (write) {
      JsonArray bytes = doc[F("data")].as<JsonArray>();
      if (bytes.isNull() || bytes.size() < 1 || bytes.size() > 16) { error(F("Invalid I2C data")); return; }
      for (JsonVariant b : bytes) if (!b.is<int>() || b.as<int>() < 0 || b.as<int>() > 255) {
        error(F("Invalid I2C byte")); return;
      }
    }
    beginI2c();
    if (scan) {
      JsonArray addresses = reply().createNestedArray(F("addresses"));
      // Bound response memory. Typical buses have very few devices.
      bool truncated = false;
      for (int address = 8; address <= 119; ++address) {
        service(); Wire.beginTransmission(address);
        if (Wire.endTransmission() == 0) {
          if (addresses.size() >= 16) { truncated = true; break; }
          addresses.add(address);
        }
      }
      doc[F("data")][F("truncated")] = truncated; service(); return;
    }
    uint8_t address = doc[F("address")], reg = doc[F("register")];
    Wire.beginTransmission(address); Wire.write(reg);
    if (write) {
      for (JsonVariant b : doc[F("data")].as<JsonArray>()) Wire.write(b.as<uint8_t>());
      if (Wire.endTransmission() != 0) error(F("I2C write failed")); else accepted();
    } else {
      uint8_t length = doc[F("length")];
      if (Wire.endTransmission(false) != 0) { error(F("I2C register pointer failed")); return; }
      if (Wire.requestFrom(address, length) != length) { error(F("Short I2C read")); return; }
      JsonArray bytes = reply().createNestedArray(F("data"));
      while (Wire.available()) bytes.add(Wire.read());
    }
    service(); return;
  }
  if (!armed || latched) { error(F("Arm board before writing outputs")); return; }
  if (!strcmp_P(cmd, PSTR("digital_write"))) {
    if (!intRange(F("pin"), 0, 255) || !outputPin(doc[F("pin")].as<int>()) ||
        !intRange(F("value"), 0, 1)) { error(F("Invalid digital output")); return; }
    uint8_t pin = doc[F("pin")];
    if (motorConfigured && (pin == pwmPin || pin == dirPin)) { error(F("Pin reserved for motor")); return; }
    gpioUsed[indexOf(pin, OUTPUTS, sizeof(OUTPUTS))] = true;
    pinMode(pin, OUTPUT); digitalWrite(pin, doc[F("value")].as<int>()); accepted(); return;
  }
  if (!strcmp_P(cmd, PSTR("motor")) || !strcmp_P(cmd, PSTR("pid_start"))) {
    bool pid = !strcmp_P(cmd, PSTR("pid_start"));
    if (!motorConfigured || (pid && !pidConfigured)) { error(F("Configure motor/PID first")); return; }
    if (!intRange(F("duration_ms"), 10, 2000) || (!pid && !floatRange(F("duty"), -maxDuty, maxDuty))) {
      error(F("Invalid duration or duty exceeds limit")); return;
    }
    stopOutputs(); running = true; runDeadline = millis() + doc[F("duration_ms")].as<uint16_t>();
    if (pid) {
      integral = 0; previousError = setpoint - analogRead(sensorPin);
      lastPid = millis(); pidActive = true;
    } else applyDuty(doc[F("duty")]);
    accepted(); return;
  }
  error(F("Unknown command"));
}

}  // namespace

HDMCPBridge HDMCP;

bool HDMCPBridge::begin(Stream &serial) {
  if (activeOwner != nullptr && activeOwner != this) return false;
  stopOutputs();
  armed = false;
  used = 0;
  overflowed = false;
  doc.clear();
  transport = &serial;
  activeOwner = this;
#if defined(ARDUINO_ARCH_ESP32) || defined(ARDUINO_ARCH_STM32) || defined(ARDUINO_ARCH_MBED_RP2040) || defined(ARDUINO_ARCH_RP2040)
  analogReadResolution(12);
#endif
  return true;
}

void HDMCPBridge::end() {
  if (activeOwner != this) return;
  stopOutputs();
  armed = false;
  used = 0;
  overflowed = false;
  transport = nullptr;
  activeOwner = nullptr;
}

void HDMCPBridge::update() {
  if (activeOwner != this || transport == nullptr) return;

  service();
  uint8_t budget = 64;
  while (transport->available() && budget--) {
    char c = transport->read();
    if (c == '\n') {
      if (overflowed) { requestId = 0; error(F("Frame too large")); }
      else {
        frame[used] = '\0';
        DeserializationError result = deserializeJson(doc, frame, DeserializationOption::NestingLimit(3));
        if (result) { requestId = 0; error(F("Invalid JSON")); } else handle();
      }
      if (doc.overflowed()) { error(F("Response capacity exceeded")); }
      serializeJson(doc, *transport); transport->write('\n');
      used = 0; overflowed = false;
    } else if (!overflowed) {
      if (used < sizeof(frame) - 1) frame[used++] = c;
      else { overflowed = true; used = 0; }
    }
    service();
  }
}
