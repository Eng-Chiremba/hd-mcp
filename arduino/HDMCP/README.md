# HD MCP Arduino library

Companion firmware library for [HD MCP](https://github.com/Eng-Chiremba/hd-mcp), developed by
**Chessmore Chiremba** and released under the MIT license. This is the on-device half of the
system; the Python MCP server runs on the computer attached to the board and connects to the AI agent.

## Install in Arduino IDE

1. Download **HDMCP-0.1.0.zip** from the [release](https://github.com/Eng-Chiremba/hd-mcp/releases),
   then use **Sketch > Include Library > Add .ZIP Library**. Alternatively copy this `HDMCP` folder
   into your Arduino sketchbook's `libraries` directory. Restart Arduino IDE if needed.
2. Install **ArduinoJson 6.21.5** through Library Manager. The library declares this exact dependency.
3. Install the core for your exact supported board and select its board and port.
4. Open **File > Examples > HD MCP > BasicBridge**, compile and upload with motor power disconnected.
5. Install the Python server from the repository and configure it in your MCP-capable agent.

This library is distributed in this repository and release ZIPs. It has **not** been submitted to
or indexed by Arduino Library Manager. Do not assume a similarly named registry package is this project.

```cpp
#include <HDMCP.h>

void setup() {
  Serial.begin(115200);
  HDMCP.begin(Serial);
}

void loop() {
  HDMCP.update();
}
```

The agent can then read capabilities, configure allowed pins and PID gains while disarmed, arm a
short lease, and issue bounded output commands. You do not write a custom command parser or PID loop.
Only reviewed pins are exposed. There is no arbitrary register, memory or shell access.

## Existing sketches and other serial ports

`bool HDMCP.begin(Stream &port)` attaches an already initialized Arduino `Stream` without setting
its baud rate. `HDMCP.update()` services commands, leases and PID. `HDMCP.end()` stops managed outputs
and disarms. Calling `begin()` again also stops/disarms and clears incomplete input, while preserving
an emergency-stop latch. Reset that latch explicitly through the MCP tool after inspection.

For a spare UART, initialize that UART at 115200 and pass it to `begin()`. The Python server must
connect to that UART's USB adapter. Native USB serial and USB-to-UART may appear as different ports.
The Stream object must remain alive, and the protocol Stream must not also carry debug output.
A custom `HDMCPBridge bridge;` instance is supported, but only one bridge can own hardware at a time;
`begin()` returns false if a different instance is already active. Call `end()` before releasing a
local instance or its Stream; the singleton avoids lifetime mistakes in normal Arduino sketches.

Keep `update()` running regularly. Long delays, blocking third-party libraries and disabled
interrupts delay or defeat the cooperative lease and PID scheduling. Calls may perform bounded
serial output and I2C operations, so this is not a hard real-time or fully nonblocking library.
The application must not reuse managed pins, I2C settings, ADC resolution or the ESP32 LEDC channel 0.
On AVR, other libraries can reconfigure PWM timers: for example Servo and tone can conflict with
particular motor PWM pins. Reserve the selected timer as well as the GPIO; consult your board core.
ESP32 core 2.x and 3.x LEDC APIs are selected at compile time. Core 3.x attachment failure is
reported with the device disarmed and outputs low; independently verify your driver interlock.

## Exact board support

The initial profiles cover Arduino Uno/Nano ATmega328P, Mega 2560, classic ESP32-WROOM/DevKit,
a generic ESP32-S3 Dev Module profile, STM32 Nucleo F401RE and Raspberry Pi Pico. They are not whole-family guarantees. Unknown boards
fail at compilation rather than receiving an assumed output pin list. ESP32-C3/S2, board-specific S3 variants, other STM32
boards, Nano Every/Nano ESP32 and Pico variants need their own reviewed profiles.

See the repository's [hardware support matrix](../../docs/hardware.md) and
[validation record](../../docs/validation.md). Compilation, CPU emulation and physical tests are
reported separately. No Arduino library can guarantee arbitrary wiring, driver compatibility or
physical control-loop stability. The generic S3 profile excludes GPIO19/20 (USB), GPIO43/44
(UART), strapping pins and flash/PSRAM pins; compare it with your exact module schematic before use.

Use external current-limited motor power and a PWM+direction driver. Never drive motor windings
from GPIO. Add physical driver-enable pulldowns and a physical power-cut emergency stop. The software
stop resets only managed outputs; I2C peripherals retain their own state. A separate hardware
watchdog and interlock are needed for real machinery.
