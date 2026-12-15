# Contributing to HD MCP

HD MCP is maintained by Chessmore Chiremba. Contributions under the MIT license are welcome.

1. Open an issue describing a concrete board, driver or bug. Include exact board revision and firmware.
2. Add a minimal adapter or pin profile with explicit capabilities. Never claim an entire MCU family
   based on one target. Avoid arbitrary serial passthrough or shell execution tools.
3. Test malformed inputs, output bounds, lease expiry, stop latch and loss of connection. Use mocks
   and simulation first, then record physical tests separately from compilation.
4. Run pytest, Ruff, package build and relevant PlatformIO profiles. Explain physical test wiring,
   power limits and observations. Never include credentials or private hardware telemetry.
5. Submit a pull request with the problem, behavior and validation. For new capabilities update the
   wire protocol, support matrix and security model together.

Keep control loops on the hardware whenever possible. A default-off state must be enforced by the
adapter and the circuit; host validation is insufficient. Security issues should be reported privately.
