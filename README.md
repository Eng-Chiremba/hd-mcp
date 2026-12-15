# HD MCP — AI agents meet real hardware

**An open-source Model Context Protocol server for embedded systems, electronics and robotics.**
Connect MCP-capable AI agents to Arduino, ESP32, STM32 and Raspberry Pi hardware. Read sensors,
exchange I2C data, operate GPIO, move a PWM motor and configure analog-feedback PID that runs on
the microcontroller. Created and maintained by **[Chessmore Chiremba (Eng-Chiremba)](https://github.com/Eng-Chiremba)**.

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![CI](https://github.com/Eng-Chiremba/hd-mcp/actions/workflows/ci.yml/badge.svg)](https://github.com/Eng-Chiremba/hd-mcp/actions)
[![Python](https://img.shields.io/badge/Python-3.11%2B-blue)](pyproject.toml)

**Version 0.1.0 · experimental.** Hardware support is capability-based, not a promise that every
board or industrial controller works unchanged. See the [support matrix](docs/hardware.md) and
[validation report](docs/validation.md). Simulation is labeled in every tool response.

```text
Codex / Claude / Cursor / another MCP client
                  │ MCP over local stdio
             HD MCP (Python + FastMCP)
                  ├── USB serial ── Arduino / ESP32 / STM32 / Pico
                  │                     └── GPIO · motor driver · sensor · onboard PID
                  └── optional Raspberry Pi Linux GPIO adapter
```

An AI agent sets parameters and observes results. A microcontroller schedules the feedback loop
and enforces the lease. AI inference, USB and Python are outside that control loop.

## What works in this first release

- Multiple independent board sessions, serial discovery and a versioned capability handshake.
- Allowed GPIO outputs, digital readback and raw ADC sensor readings.
- One **PWM + direction** motor driver per microcontroller, signed duty and configurable duty limit.
- Onboard analog-feedback PID with bounded output, conditional-integration anti-windup and fixed
  requested sampling interval (actual elapsed time is used; serial/I2C can introduce jitter).
- I2C scan and bounded register reads/writes on Uno/Nano/Mega and classic ESP32.
- Arming leases of 100–5000 ms, motion windows of 10–2000 ms, software stop latch, and disarm on close.
- A no-hardware simulator, MCP integration tests, firmware compilation checks and MIT licensing.

This release has no encoder velocity PID, step/direction steppers, servo pulse API, CAN, Modbus,
SPI or automatic tuning. Industrial controllers need a reviewed protocol adapter and hardware
interlocks. A Linux Raspberry Pi has no built-in ADC: its direct adapter supports GPIO and PWM
motors only; attach a supported MCU for analog feedback and autonomous lease enforcement.

## Quick start without hardware

```powershell
git clone https://github.com/Eng-Chiremba/hd-mcp.git
cd hd-mcp
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe -m hd_mcp.server --simulate
```

The last command starts an MCP **stdio server**, so it waits for an MCP client. Do not type
ordinary chat into its stdin. To see a full simulated MCP session instead:

```powershell
.\.venv\Scripts\python.exe examples\mcp_demo.py
```

Linux/macOS: use `.venv/bin/python` in place of `.\.venv\Scripts\python.exe`.

## Connect an agent

Use absolute paths for both the Python executable and working directory in your client.
Example Codex `config.toml` (replace the paths):

```toml
[mcp_servers.hd_mcp]
command = "C:/path/to/hd-mcp/.venv/Scripts/python.exe"
args = ["-m", "hd_mcp.server", "--simulate"]

[mcp_servers.hd_mcp.env]
HD_MCP_PORTS = "sim://uno"
```

Claude Desktop / other JSON clients:

```json
{
  "mcpServers": {
    "hd-mcp": {
      "command": "C:/path/to/hd-mcp/.venv/Scripts/python.exe",
      "args": ["-m", "hd_mcp.server", "--simulate"],
      "env": {"HD_MCP_PORTS": "sim://uno"}
    }
  }
}
```

For physical boards, flash the matching firmware, remove `--simulate`, and change the allowlist to
your exact ports, e.g. `COM4,COM7` or `/dev/ttyUSB0,/dev/ttyACM0`. No allowlist means all **discovered
serial ports** can be selected. An empty allowlist denies all ports. Connection may reset a board.

Example agent request:

> Discover my boards, connect to the Uno and show its capabilities and A0 reading. Keep it disarmed.

For motion, first verify the wiring and driver. Configure motor and PID while disarmed, arm with
a short lease, then issue a bounded run. Start with a low duty limit and tiny gains.

## Install companion firmware

### Arduino IDE library (minimal sketch)

Download **HDMCP-0.1.0.zip** from the [GitHub release](https://github.com/Eng-Chiremba/hd-mcp/releases).
In Arduino IDE choose **Sketch → Include Library → Add .ZIP Library**, select that ZIP, and install
**ArduinoJson 6.21.5** from Library Manager if prompted. Choose your exact supported board, open
**File → Examples → HD MCP → BasicBridge**, select its port, and upload. The sketch is simply:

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

The agent configures motor pins, limits and PID through MCP; you do not write that protocol code.
If integrating into an existing sketch, call `HDMCP.update()` frequently, reserve the bridge's
GPIO/PWM timers, and keep debug text off its serial stream. Blocking sketch code delays the
cooperative lease and PID scheduler. See the [Arduino library guide](arduino/HDMCP/README.md).
The library is distributed in this repository/releases; it is not yet indexed in Arduino Library Manager.

Generate the MCP client configuration for your installed Python path:

```powershell
.\.venv\Scripts\python.exe -m hd_mcp.server --print-client-config
```

### PlatformIO

```powershell
.\.venv\Scripts\python.exe -m pip install platformio==6.2.0
.\.venv\Scripts\python.exe -m platformio run -d firmware -e uno
# Upload only after selecting the correct board and its exact port:
.\.venv\Scripts\python.exe -m platformio run -d firmware -e uno -t upload --upload-port COM4
.\.venv\Scripts\python.exe -m hd_mcp.server --list-ports
```

Profiles: `uno`, `nanoatmega328`, `megaatmega2560`, `esp32dev`, `esp32s3`, `nucleo_f401re`, `pico`.
Nano clones may need the `nanoatmega328new` board/bootloader setting. ESP32 profile targets classic
ESP32-WROOM/DevKit. `esp32s3` is a separate generic ESP32-S3 Dev Module profile; C3/S2 and
vendor boards with additional connected peripherals require reviewed profiles.

Do not flash an unidentified board or overwrite firmware you need to keep. Disconnect motor
power during initial firmware installation. See [wiring and board details](docs/hardware.md).

## Raspberry Pi Linux

```bash
python -m pip install -e '.[raspberry-pi]'
HD_MCP_PORTS=pi://gpio python -m hd_mcp.server --raspberry-pi
```

Use BCM numbering from the reported allowlist. GPIO backend setup depends on Pi model and OS;
Pi 5 may require the OS `lgpio` backend package. The Pi adapter's watchdog is a Python thread:
process termination, OS freezes or GPIO backend failure can leave electrical state unknown.
Use a separate MCU and physical driver-enable interlock for motion requiring independent cutoff.

## Safety and remote agents

Never power a motor from a GPIO pin. Use an external driver, current-limited supply, common
ground and a physical stop that cuts actuator power. The PWM+DIR protocol assumes an active-high
driver. Low GPIO is only a safe state if your actual circuit is designed that way. Driver-specific
reversal dead time, braking and power-up behavior must be implemented externally as appropriate.

Microcontroller firmware stops **managed GPIO and motor PWM** when the lease expires. It cannot
undo I2C peripheral writes or guarantee a stop during a firmware hang. An MCU hardware watchdog
and a physical safety circuit are separate requirements for a real machine. An agent can renew
leases and reset the software stop: MCP clients are trusted operators, not a safety boundary.

HD MCP opens **no network listener**. A cloud agent needs a secured gateway running beside the
hardware; it cannot directly access a USB port on your PC. Do not publish an unauthenticated
MCP-to-serial service. See [security model](SECURITY.md) before adding remote transport.

## Validation status

54 local tests pass. All seven MCU profiles compile. Real Arduino ATmega328P and ESP32-S3
boards pass MCP/serial, ADC, lease-expiry and stop-latch smoke tests. Physical motor/PID
behavior is unverified. GitHub-hosted CI is currently blocked by an account billing lock;
see the detailed [validation record](docs/validation.md).

## Developer documentation

- [Wire protocol and extension contract](docs/protocol.md)
- [Supported boards and wiring](docs/hardware.md)
- [Framework choice and architecture](docs/architecture.md)
- [Test and hardware validation status](docs/validation.md)
- [Contributing](CONTRIBUTING.md) · [MIT license](LICENSE) · [Changelog](CHANGELOG.md)

```bash
python -m pytest
python -m ruff check .
python -m build
python -m platformio run -d firmware -e uno -e nanoatmega328 -e megaatmega2560 -e esp32dev -e esp32s3 -e nucleo_f401re -e pico
cd firmware-tests
npm ci
npm test
```

Search terms: HD MCP, hardware MCP server, Arduino MCP, ESP32 MCP, STM32 MCP, Raspberry Pi MCP,
embedded systems AI integration, AI robotics, motor control MCP, PID control, electronics automation.

**Author:** Chessmore Chiremba · [GitHub @Eng-Chiremba](https://github.com/Eng-Chiremba).
