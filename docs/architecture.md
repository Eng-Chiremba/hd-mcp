# Architecture and framework decision

HD MCP is developed by Chessmore Chiremba. FastMCP handles tool schemas, MCP protocol negotiation,
stdio transport and lifecycle. PySerial handles USB serial. Firmware uses Arduino core + ArduinoJson
and builds through pinned PlatformIO board platforms.

Research sources:

- [FastMCP documentation](https://gofastmcp.com/docs/getting-started/welcome)
- [Official MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk)
- [Arduino analogWrite reference](https://docs.arduino.cc/language-reference/en/functions/analog-io/analogWrite/)
- [Espressif Arduino LEDC documentation](https://docs.espressif.com/projects/arduino-esp32/en/latest/api/ledc.html)
- [PlatformIO boards](https://docs.platformio.org/en/latest/boards/index.html)

FastMCP provides a small declarative server and a useful test client, while Python offers serial
and Raspberry Pi libraries. This release targets the tested standalone FastMCP 3.4.15 API;
the official SDK is a valid alternative, but the two projects should not be confused.
The PlatformIO ESP32 platform is pinned to Arduino core 2.x. The library includes version-gated
LEDC APIs for core 3.x Arduino IDE installations; core 3.x requires separate compilation validation.

## Layers

1. `server.py`: typed MCP tools, descriptions, resource and local-only CLI.
2. `bridge.py`: port policy, connections, capabilities, validation and serialization lock.
3. `transport.py`: versioned correlated JSON-line exchanges with bounded frames and deadlines.
4. `arduino/HDMCP`: reusable library with board pins, leases, stop latch, ADC, I2C, motor and PID
   scheduling. `firmware/src/main.cpp` is a minimal sketch using that library.
5. `simulator.py` and `raspberry_pi.py`: implementations of the same request/close adapter interface.

An adapter exposes `request(command, **params) -> dict` and `close()`. It must enforce safety at
its own execution boundary; host validation alone is insufficient. The bridge uses an RLock so
tools cannot close a connection during another request. Requests across devices are serialized
in this release. Firmware loops remain independent while a tool waits on a different board.

## Extending hardware support

Add a reviewed platform pin profile for Arduino-core boards, or implement an adapter for a different
runtime (RTOS, vendor HAL, Modbus, CAN or a vendor industrial API). Return actual capabilities in
`hello`; reject unsupported operations. Document voltage levels, addressing, timing and which
independent system enforces the lease. Add fault tests and compile the exact target. Hardware
support is earned per board/profile; it cannot be inferred from the CPU family name.

For industrial equipment, integrate the manufacturer's certified control interface. This project
does not replace PLC safety logic, limit switches, interlocks, motor commutation or certified E-stops.

## PID scope

One analog sensor controls one PWM+DIR output. Setpoint and error are ADC counts; output is signed
normalized duty. Gains therefore have ADC-count-based units. Requested period is 10..1000 ms.
Derivative acts on error, derivative kick is avoided at start by initializing previous error, and
conditional integration limits windup. No encoder conversion, filtering, auto-tuning or trajectory
planner exists yet. Serial parsing and I2C cause jitter; measure your target before selecting a rate.

The simulator checks command behavior with a fixed fake ADC. It does not model motor mechanics or
prove loop stability. Pi direct GPIO has no PID; prefer the MCU path for closed-loop control.
