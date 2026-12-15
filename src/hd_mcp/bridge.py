"""Board sessions and validation shared by MCP tools and tests."""

from __future__ import annotations

import math
import threading
from typing import Any

from .simulator import SimulatedTransport
from .transport import PROTOCOL_VERSION, HardwareError, SerialTransport, serial_ports


def integer(value: int, lo: int, hi: int, label: str) -> int:
    if type(value) is not int or not lo <= value <= hi:
        raise ValueError(f"{label} must be an integer from {lo} to {hi}")
    return value


def number(value: float, lo: float, hi: float, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{label} must be numeric")
    if not math.isfinite(value) or not lo <= value <= hi:
        raise ValueError(f"{label} must be finite and from {lo} to {hi}")
    return float(value)


class Bridge:
    def __init__(
        self, simulate: bool = False, allowed_ports: set[str] | None = None, enable_pi: bool = False
    ):
        self.simulate = simulate
        self.allowed_ports = allowed_ports
        self.enable_pi = enable_pi
        self.sessions: dict[str, Any] = {}
        self.info: dict[str, dict[str, Any]] = {}
        self._lock = threading.RLock()

    def discover(self) -> list[dict[str, Any]]:
        if self.simulate:
            return [
                {"port": "sim://uno", "description": "Simulated Arduino Uno", "simulated": True}
            ]
        ports = serial_ports()
        if self.enable_pi:
            ports.append({"port": "pi://gpio", "description": "Local Raspberry Pi BCM GPIO"})
        return ports

    def connect(self, port: str) -> dict[str, Any]:
        with self._lock:
            if port in self.sessions:
                return self.info[port]
            if self.allowed_ports is not None and port not in self.allowed_ports:
                raise HardwareError("Port is outside HD_MCP_PORTS allowlist")
            if self.simulate:
                if not port.startswith("sim://"):
                    raise HardwareError("Simulation mode accepts sim:// ports only")
                transport = SimulatedTransport()
            elif port == "pi://gpio" and self.enable_pi:
                from .raspberry_pi import RaspberryPiTransport

                transport = RaspberryPiTransport()
            else:
                if port not in {p["port"] for p in serial_ports()}:
                    raise HardwareError("Choose an exact serial port from discover_devices")
                transport = SerialTransport(port)
            try:
                info = transport.request("hello")
                if info.get("protocol") != PROTOCOL_VERSION:
                    raise HardwareError("Incompatible firmware protocol; install matching firmware")
                for key in ("output_pins", "analog_pins"):
                    if not isinstance(info.get(key), list) or not all(
                        type(pin) is int for pin in info[key]
                    ):
                        raise HardwareError("Firmware did not report valid pin capabilities")
                integer(info.get("adc_max"), 1, 65535, "adc_max")
                transport.request("disarm")
            except Exception:
                transport.close()
                raise
            self.sessions[port] = transport
            self.info[port] = info
            return info

    def call(self, device: str, cmd: str, **params: Any) -> dict[str, Any]:
        with self._lock:
            if device not in self.sessions:
                raise HardwareError("Connect this device first")
            return {
                "device": device,
                "simulated": self.simulate,
                **self.sessions[device].request(cmd, **params),
            }

    def pin(self, device: str, pin: int, kind: str) -> int:
        integer(pin, 0, 255, "pin")
        if device not in self.info:
            raise HardwareError("Connect this device first")
        if pin not in self.info[device][kind]:
            raise ValueError(f"Unsupported pin; choose from {self.info[device][kind]}")
        return pin

    def configure_motor(
        self, device: str, pwm_pin: int, direction_pin: int, max_duty: float = 0.5
    ) -> dict[str, Any]:
        self.pin(device, pwm_pin, "output_pins")
        self.pin(device, direction_pin, "output_pins")
        if pwm_pin == direction_pin:
            raise ValueError("PWM and direction pins must differ")
        return self.call(
            device,
            "configure_motor",
            pwm_pin=pwm_pin,
            direction_pin=direction_pin,
            max_duty=number(max_duty, 0.01, 1.0, "max_duty"),
        )

    def configure_pid(
        self,
        device: str,
        sensor_pin: int,
        setpoint: float,
        kp: float,
        ki: float = 0.0,
        kd: float = 0.0,
        sample_ms: int = 20,
    ) -> dict[str, Any]:
        self.pin(device, sensor_pin, "analog_pins")
        return self.call(
            device,
            "configure_pid",
            sensor_pin=sensor_pin,
            setpoint=number(setpoint, 0, self.info[device]["adc_max"], "setpoint"),
            kp=number(kp, 0, 100, "kp"),
            ki=number(ki, 0, 100, "ki"),
            kd=number(kd, 0, 100, "kd"),
            sample_ms=integer(sample_ms, 10, 1000, "sample_ms"),
        )

    def disconnect(self, device: str) -> dict[str, Any]:
        with self._lock:
            transport = self.sessions.get(device)
            if transport is None:
                raise HardwareError("Connect this device first")
            try:
                transport.request("disarm")
            finally:
                del self.sessions[device]
                del self.info[device]
                transport.close()
            return {"disconnected": device}

    def close(self) -> None:
        for device in list(self.sessions):
            try:
                self.disconnect(device)
            except Exception:
                pass  # Hardware lease remains the independent fail-safe on a broken link.
