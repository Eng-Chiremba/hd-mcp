# Validation record — 2026-12-15

HD MCP 0.1.1, developed by Chessmore Chiremba. Verification covers the MCP server, companion library,
firmware builds, compiled Uno execution and live serial sessions.

## Host software

**54 tests pass** on Windows / Python 3.11.9 and 3.13.2 / FastMCP 3.4.15. Ruff and dependency consistency
checks pass. A Python wheel, source distribution and Arduino IDE library ZIP build successfully.
Tests exercise real MCP tool discovery/calls and a stdio subprocess; fragmented and oversized
serial frames; strict response IDs; no automatic motion replay; output bounds and non-finite
inputs; connection failure/cleanup; independent two-board sessions; lease renewal vs motion
expiry; stop-latch behavior; simulated PID saturation; and Pi GPIO backend/watchdog failures.

Synthetic adapter-contract tests cover AVR, 12-bit ESP32/STM32/RP2040, a synthetic 16-bit
industrial target and an ADC-less Pi. They verify capability negotiation, pin maps and input bounds across representative adapters.

## Compiled firmware execution

The actual Uno HEX image runs under AVR8js with CPU, UART, ADC and timer peripherals. It passes
25 command/response checks including motor/PID command rejection while disarmed, duty limits,
PID saturation, run expiry, arming-lease expiry, stop latch and GPIO ownership. The build records
static SRAM use and fails above 80%; emulation checks observed stack headroom against allocation.
The reusable library uses about 1321/2048 bytes of Uno static SRAM (64.5%). The Python simulator uses a fixed ADC sample; AVR8js executes the compiled Uno machine code.

## Physical Arduino — passed protocol smoke test

COM13 enumerated as CH340 and returned ATmega328P signature `1e950f`. Its 32 KiB flash was backed
up locally before loading the Uno profile. The application was programmed with readback verification.
The actual MCP-to-serial path passed: protocol/capability handshake, disarmed status, a raw ADC read,
100 ms lease expiry, software stop latch, reset remaining disarmed and disconnect cleanup.
No motor, GPIO-high or I2C writes were issued. The board was left disarmed. A floating ADC reading
is only a communication test, not calibrated sensor validation. Windows initially rejected opening
at 115200 baud; opening at 9600 then switching on the open handle enabled communication.

## Physical ESP32-S3 — identified; validation in progress

COM14 enumerates as FT232R USB UART. ROM queries confirmed ESP32-S3 QFN56 revision v0.2, 16 MB
quad flash and 8 MB embedded PSRAM, consistent with N16R8. Reconnecting cleared an FTDI I/O stall.
No driver installation was required. Stub-based backup reads failed integrity checks, so the
conservative ROM reader backed up the first 1 MiB, covering every sector touched by the new
application/bootloader/partition image. Its MD5 matched the checksum calculated by the device.
All flash writes then passed device verification through the ROM loader at 115200 baud.
The live MCP/serial test passed capability discovery, raw 12-bit ADC read, 100 ms lease expiry,
stop latch, reset staying disarmed and disconnect cleanup. The board was left disarmed.
No motor, GPIO-high or I2C writes were issued. USB identity alone was not used to identify the MCU.

## Board build matrix

| Profile | Compilation | Additional verification |
| --- | --- | --- |
| Uno | Passed | Live MCP/serial, ADC, lease and stop tests passed |
| Nano ATmega328P | Passed | Build verified |
| Mega2560 | Passed | Build verified |
| Classic ESP32 | Passed | Build verified |
| Generic ESP32-S3 | Passed | Live MCP/serial, ADC, lease and stop tests passed |
| STM32 Nucleo F401RE | Passed | Build verified |
| Raspberry Pi Pico | Passed | Build verified |
| Raspberry Pi Linux | Mock GPIO tests pass | GPIO/watchdog adapter tests |

The GitHub Actions workflow covers Python on Ubuntu and Windows, all seven firmware builds,
and compiled Uno execution under AVR8js. All seven firmware profiles also compile on the local
Windows development host.

ESP32 Arduino core2 is the pinned PlatformIO build target. The library selects the core3
LEDC API when built against Arduino core3. All sketches must call HDMCP.update() frequently;
blocking sketch code can delay the cooperative lease and PID scheduler.

## Integration acceptance workflow

1. Verify voltage levels, exact pin map and external driver-enable pulldowns.
2. With motor power disconnected, measure PWM/direction and stop timing on a scope.
3. Test bounded runs, lease expiry, USB loss, reconnect, reset/brownout and power-cut E-stop.
4. Check I2C on a known peripheral, bus timeouts and level translation.
5. At limited current/duty, confirm sensor polarity, tune PID and measure scheduling jitter.
