"""Local stdio MCP server. Run it on the machine physically connected to the boards."""

from __future__ import annotations

import argparse
import json
import os
import sys
from contextlib import asynccontextmanager
from typing import Any

from fastmcp import FastMCP
from pydantic import StrictFloat, StrictInt

from .bridge import Bridge, integer, number


def create_server(bridge: Bridge) -> FastMCP:
    @asynccontextmanager
    async def lifespan(server: FastMCP):
        try:
            yield {}
        finally:
            bridge.close()

    mcp = FastMCP(
        "HD MCP",
        instructions=(
            "Arduino/ESP32 hardware tools by Chessmore Chiremba. Discover and connect "
            "before use. Read capabilities and wiring documentation. Configure while "
            "disarmed. Arm only when the mechanism is safe to move. Leases expire within "
            "5 seconds and motion commands within 2 seconds. PID runs on the board, "
            "using raw ADC counts. Simulation is explicitly marked. Never infer wiring "
            "from a serial port. Emergency stop is software, not a physical safety relay."
        ),
        lifespan=lifespan,
    )

    @mcp.tool()
    def discover_devices() -> list[dict[str, Any]]:
        """List serial ports without opening them; USB identity is not proof of board type."""
        return bridge.discover()

    @mcp.tool()
    def connect_device(port: str) -> dict[str, Any]:
        """Open a discovered port, handshake with companion firmware, and disarm. May reset board."""
        return bridge.connect(port)

    @mcp.tool()
    def disconnect_device(device: str) -> dict[str, Any]:
        """Disarm and close a board connection."""
        return bridge.disconnect(device)

    @mcp.tool()
    def device_status(device: str) -> dict[str, Any]:
        """Read armed state, lease remaining, motor duty, PID state, and sensor sample."""
        return bridge.call(device, "status")

    @mcp.tool()
    def arm_device(device: str, lease_ms: StrictInt = 1000) -> dict[str, Any]:
        """Permit outputs for 100..5000 ms. Explicit renewal required; no background heartbeat."""
        return bridge.call(device, "arm", lease_ms=integer(lease_ms, 100, 5000, "lease_ms"))

    @mcp.tool()
    def disarm_device(device: str) -> dict[str, Any]:
        """Immediately stop all managed outputs and revoke the arming lease."""
        return bridge.call(device, "disarm")

    @mcp.tool()
    def emergency_stop(device: str) -> dict[str, Any]:
        """Stop outputs and latch the software interlock. Physical power cutoff is separate."""
        return bridge.call(device, "estop")

    @mcp.tool()
    def reset_emergency_stop(device: str) -> dict[str, Any]:
        """Clear the software stop latch after inspection. Leaves board disarmed."""
        return bridge.call(device, "reset_estop")

    @mcp.tool()
    def stop_motion(device: str) -> dict[str, Any]:
        """Stop motor/PID and managed GPIO outputs without latching the emergency stop."""
        return bridge.call(device, "stop")

    @mcp.tool()
    def read_analog(device: str, pin: StrictInt) -> dict[str, Any]:
        """Read a supported analog input as raw ADC counts; does not convert to volts."""
        return bridge.call(device, "analog_read", pin=bridge.pin(device, pin, "analog_pins"))

    @mcp.tool()
    def read_digital(device: str, pin: StrictInt) -> dict[str, Any]:
        """Read the current logic level of an allowed output pin without changing its mode."""
        return bridge.call(device, "digital_read", pin=bridge.pin(device, pin, "output_pins"))

    @mcp.tool()
    def write_digital(device: str, pin: StrictInt, value: StrictInt) -> dict[str, Any]:
        """Set an allowed GPIO output to 0/1 while armed. Motor pins are reserved."""
        return bridge.call(
            device,
            "digital_write",
            pin=bridge.pin(device, pin, "output_pins"),
            value=integer(value, 0, 1, "value"),
        )

    @mcp.tool()
    def configure_motor(
        device: str, pwm_pin: StrictInt, direction_pin: StrictInt, max_duty: StrictFloat = 0.5
    ) -> dict[str, Any]:
        """Configure one PWM+direction motor driver while disarmed. Requires external driver."""
        return bridge.configure_motor(device, pwm_pin, direction_pin, max_duty)

    @mcp.tool()
    def run_motor(device: str, duty: StrictFloat, duration_ms: StrictInt = 250) -> dict[str, Any]:
        """Run signed duty -1..1 for 10..2000 ms, limited by configured duty and arming lease."""
        return bridge.call(
            device,
            "motor",
            duty=number(duty, -1, 1, "duty"),
            duration_ms=integer(duration_ms, 10, 2000, "duration_ms"),
        )

    @mcp.tool()
    def configure_pid(
        device: str,
        sensor_pin: StrictInt,
        setpoint: StrictFloat,
        kp: StrictFloat,
        ki: StrictFloat = 0.0,
        kd: StrictFloat = 0.0,
        sample_ms: StrictInt = 20,
    ) -> dict[str, Any]:
        """Configure onboard analog-feedback PID while disarmed. Setpoint is raw ADC counts.

        Gains map ADC-count error to normalized signed motor duty; start small (e.g. kp=0.001).
        Sensor polarity and driver direction must give negative feedback before using PID.
        """
        return bridge.configure_pid(device, sensor_pin, setpoint, kp, ki, kd, sample_ms)

    @mcp.tool()
    def start_pid(device: str, duration_ms: StrictInt = 1000) -> dict[str, Any]:
        """Run configured onboard PID for 10..2000 ms, bounded by the arming lease."""
        return bridge.call(
            device, "pid_start", duration_ms=integer(duration_ms, 10, 2000, "duration_ms")
        )

    @mcp.tool()
    def scan_i2c(device: str) -> dict[str, Any]:
        """Probe I2C addresses 8..119 on the board's default SDA/SCL pins. May affect devices."""
        return bridge.call(device, "i2c_scan")

    @mcp.tool()
    def read_i2c(
        device: str, address: StrictInt, register: StrictInt, length: StrictInt = 1
    ) -> dict[str, Any]:
        """Read up to 16 I2C bytes after writing an 8-bit register pointer; read may have effects."""
        return bridge.call(
            device,
            "i2c_read",
            address=integer(address, 8, 119, "address"),
            register=integer(register, 0, 255, "register"),
            length=integer(length, 1, 16, "length"),
        )

    @mcp.tool()
    def write_i2c(
        device: str, address: StrictInt, register: StrictInt, data: list[StrictInt]
    ) -> dict[str, Any]:
        """Write up to 16 register bytes while armed. External I2C device state is NOT reset on stop."""
        if not 1 <= len(data) <= 16:
            raise ValueError("data must contain 1..16 bytes")
        return bridge.call(
            device,
            "i2c_write",
            address=integer(address, 8, 119, "address"),
            register=integer(register, 0, 255, "register"),
            data=[integer(b, 0, 255, "byte") for b in data],
        )

    @mcp.resource("hardware://guide")
    def guide() -> str:
        """Hardware wiring and operational limits."""
        return (
            "HD MCP by Chessmore Chiremba. Firmware protocol v1. "
            "Use external current-limited motor power and a PWM+direction driver; "
            "never drive a motor from GPIO. ESP32 inputs are 3.3V only. "
            "A physical E-stop must cut driver power. Uno analog pin A0=14; "
            "classic ESP32 analog inputs: 32,33,34,35,36,39. "
            "Configure motor and PID disarmed, arm for at most 5s, run for at most 2s. "
            "GPIO goes low when the lease expires; I2C peripherals retain their own state. "
            "No hard real-time guarantee. PID uses raw ADC counts and needs physical tuning."
        )

    return mcp


def main() -> None:
    parser = argparse.ArgumentParser(description="Arduino/ESP32 HD MCP by Chessmore Chiremba")
    parser.add_argument(
        "--simulate", action="store_true", help="Use simulated boards; no USB access"
    )
    parser.add_argument(
        "--raspberry-pi", action="store_true", help="Enable local Linux BCM GPIO adapter"
    )
    parser.add_argument(
        "--list-ports", action="store_true", help="List serial ports as JSON and exit"
    )
    parser.add_argument(
        "--print-client-config",
        action="store_true",
        help="Print MCP client JSON using this installed Python executable",
    )
    args = parser.parse_args()
    if args.print_client_config:
        server_args = ["-m", "hd_mcp.server"]
        if args.simulate:
            server_args.append("--simulate")
        if args.raspberry_pi:
            server_args.append("--raspberry-pi")
        config = {"command": sys.executable, "args": server_args}
        allowed = os.getenv("HD_MCP_PORTS")
        if allowed is not None:
            config["env"] = {"HD_MCP_PORTS": allowed}
        print(json.dumps({"mcpServers": {"hd-mcp": config}}, indent=2))
        return
    allowed = os.getenv("HD_MCP_PORTS")
    bridge = Bridge(
        simulate=args.simulate,
        enable_pi=args.raspberry_pi,
        allowed_ports=(
            {p.strip() for p in allowed.split(",") if p.strip()} if allowed is not None else None
        ),
    )
    if args.list_ports:
        print(json.dumps(bridge.discover(), indent=2))
        return
    create_server(bridge).run(transport="stdio")


if __name__ == "__main__":
    main()
