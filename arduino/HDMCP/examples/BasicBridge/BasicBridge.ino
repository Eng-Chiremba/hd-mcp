// HD MCP by Chessmore Chiremba. MIT License.
// Install the matching board core and ArduinoJson 6.21.5 before compiling.
#include <HDMCP.h>

void setup() {
  Serial.begin(115200);
  HDMCP.begin(Serial);  // No waiting for a USB host; starts disarmed.
}

void loop() {
  HDMCP.update();
  // Put short, nonblocking application work here. Avoid delay() and long loops.
}
