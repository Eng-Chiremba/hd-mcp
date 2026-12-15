// HD MCP - Copyright (c) 2026 Chessmore Chiremba. MIT License.
#include <Arduino.h>
#include <HDMCP.h>

void setup() {
  Serial.begin(115200);
  HDMCP.begin(Serial);
}

void loop() {
  HDMCP.update();
}
