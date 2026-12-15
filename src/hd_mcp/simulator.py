"""Deterministic board model for development, explicitly marked as simulated."""

from __future__ import annotations

import time
from typing import Any, Callable

from .transport import HardwareError


class SimulatedTransport:
    def __init__(self, clock: Callable[[], float] = time.monotonic):
        self.clock = clock
        self.armed_until = 0.0
        self.latched = False
        self.outputs: dict[int, int] = {}
        self.motor: dict[str, Any] | None = None
        self.pid: dict[str, Any] | None = None
        self.duty = 0.0
        self.run_until = 0.0
        self.pid_active = False
        self.integral = 0.0
        self.previous_error = 0.0
        self.adc = 512
        self.last_tick = clock()

    def _stop(self) -> None:
        self.duty = 0.0
        self.pid_active = False
        self.run_until = 0.0
        self.outputs = {pin: 0 for pin in self.outputs}

    def _tick(self) -> None:
        now = self.clock()
        if now >= self.armed_until or (self.run_until and now >= self.run_until):
            self._stop()
        if self.pid_active and self.pid and now - self.last_tick >= self.pid["sample_ms"] / 1000:
            dt = now - self.last_tick
            self.last_tick = now
            error = self.pid["setpoint"] - self.adc
            candidate = self.integral + error * dt
            raw = (
                self.pid["kp"] * error
                + self.pid["ki"] * candidate
                + self.pid["kd"] * (error - self.previous_error) / dt
            )
            limit = self.motor["max_duty"]
            self.duty = max(-limit, min(limit, raw))
            if abs(raw) <= limit or raw * error < 0:
                self.integral = candidate
            self.previous_error = error

    def request(self, command: str, **p: Any) -> dict[str, Any]:
        self._tick()
        now = self.clock()
        if command == "hello":
            return {
                "protocol": 1,
                "board": "simulated-uno",
                "simulated": True,
                "firmware": "0.1.0",
                "adc_max": 1023,
                "output_pins": [3, 5, 6, 9, 10, 11],
                "analog_pins": [14, 15, 16, 17, 18, 19],
            }
        if command == "status":
            return {
                "simulated": True,
                "armed": now < self.armed_until,
                "estop": self.latched,
                "duty": self.duty,
                "pid_active": self.pid_active,
                "adc": self.adc,
                "remaining_ms": max(0, int((self.armed_until - now) * 1000)),
            }
        if command in {"stop", "disarm", "estop"}:
            self._stop()
            self.run_until = 0
            if command != "stop":
                self.armed_until = 0
            if command == "estop":
                self.latched = True
            return {"stopped": True}
        if command == "reset_estop":
            self._stop()
            self.armed_until = 0
            self.latched = False
            return {"armed": False, "estop": False}
        if command == "arm":
            if self.latched:
                raise HardwareError("Emergency stop is latched")
            self.armed_until = now + p["lease_ms"] / 1000
            return {"armed": True, "lease_ms": p["lease_ms"]}
        if command in {"configure_motor", "configure_pid"}:
            if now < self.armed_until:
                raise HardwareError("Disarm before configuring")
            if command == "configure_motor":
                if any(pin in self.outputs for pin in (p["pwm_pin"], p["direction_pin"])):
                    raise HardwareError("Pin already used by GPIO")
                self.motor = p
                self.pid = None
            else:
                if not self.motor:
                    raise HardwareError("Configure motor first")
                self.pid = p
            return {"configured": True}
        if command == "analog_read":
            return {"pin": p["pin"], "value": self.adc, "adc_max": 1023}
        if command == "digital_read":
            return {"pin": p["pin"], "value": self.outputs.get(p["pin"], 0)}
        if command == "i2c_scan":
            return {"addresses": [72], "simulated": True}
        if command == "i2c_read":
            return {"data": [0] * p["length"], "simulated": True}
        if self.latched or now >= self.armed_until:
            raise HardwareError("Arm board before writing outputs")
        if command == "digital_write":
            if self.motor and p["pin"] in (self.motor["pwm_pin"], self.motor["direction_pin"]):
                raise HardwareError("Pin reserved for motor")
            self.outputs[p["pin"]] = p["value"]
        elif command == "motor":
            if not self.motor:
                raise HardwareError("Configure motor first")
            if abs(p["duty"]) > self.motor["max_duty"]:
                raise HardwareError("Duty exceeds configured limit")
            self._stop()
            self.duty = p["duty"]
            self.run_until = now + p["duration_ms"] / 1000
        elif command == "pid_start":
            if not self.motor or not self.pid:
                raise HardwareError("Configure motor and PID first")
            self._stop()
            self.pid_active = True
            self.last_tick = now
            self.integral = 0
            self.previous_error = self.pid["setpoint"] - self.adc
            self.run_until = now + p["duration_ms"] / 1000
        elif command != "i2c_write":
            raise HardwareError("Unknown command")
        return {"accepted": True}

    def close(self) -> None:
        self._stop()
        self.armed_until = 0
