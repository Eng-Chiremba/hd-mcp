# Security policy

HD MCP 0.1.x is experimental hardware control software. Report vulnerabilities privately through
GitHub's private vulnerability reporting if enabled on the repository. Do not include credentials,
device locations, private telemetry or exploit instructions for a live installation in public issues.

## Trust model

The MCP client and the host OS are trusted. Board firmware and USB devices are not authenticated
cryptographically. A serial port description is not reliable proof of identity. A malicious serial
device can impersonate protocol v1; a compromised host can bypass this server entirely. Use exact
port allowlists, known firmware and physical access control. Never attach this to hazardous machinery
as its sole control or safety system.

## Defaults

- Stdio only; no HTTP listener, remote shell, firmware upload tool or arbitrary serial command tool.
- Fixed command schemas and bounds on both host and firmware. No automatic retries of motion commands.
- Firmware starts disarmed; host handshake disarms. Configuration requires disarmed state.
- MCU output leases expire in at most five seconds, runs in at most two seconds, serviced by loop().
- Explicit software stop latch. Resetting it never arms the device.
- Frame limits, response ID correlation, protocol version and capability checks.
- Managed outputs go low on stop. Attached I2C peripherals retain state and may be actuators.
- Pi direct GPIO has a host-thread watchdog only. It does not offer an independent MCU cutoff.

Lease timers are cooperative firmware logic, not hardware watchdogs. Long-running bus calls,
hardware faults, a wedged CPU or failing drivers can delay or prevent them. A software stop sent
over a broken serial connection may never reach the board. Enforce electrical safety separately.

## Remote deployment requirements

Internet access is intentionally not implemented. A future remote gateway must provide authenticated
TLS, per-user/per-device authorization, bounded queues, rate limits, audit logging without secrets,
short session expiry, and local operator control. Protect against cross-site/DNS-rebinding requests.
Bind to loopback by default, keep actuator access separate from read-only telemetry, and test stop
behavior on gateway crash and network loss. Do not expose serial TCP bridges directly to the public
internet. Prompt injection in sensor data or agent context must not become authority to move hardware.

## Physical testing

Start with motor power disconnected. Verify voltage levels and pin maps, then logic outputs with
a meter or scope. For motion, use a restrained mechanism and low current/duty limits. Test loss of
USB, lease expiry, emergency stop, reset, reboot and brownout. Never assume simulation demonstrates
physical stability, real-time timing, stall protection or compliance with industrial safety standards.
