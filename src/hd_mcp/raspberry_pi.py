"""Optional Raspberry Pi Linux adapter. GPIO watchdog runs on the HOST, not a separate MCU."""

from __future__ import annotations

import threading
import time
from typing import Any

from .transport import HardwareError


class RaspberryPiTransport:
    """BCM GPIO numbering; fixed allowlist avoids I2C/SPI/UART pins. No built-in ADC/PID."""

    PINS = [12, 13, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27]

    def __init__(self, output_factory=None, pwm_factory=None):
        if output_factory is None or pwm_factory is None:
            try:
                from gpiozero import DigitalOutputDevice, PWMOutputDevice
            except ImportError as exc:
                raise HardwareError(
                    "Install hd-mcp[raspberry-pi] on a Raspberry Pi Linux host"
                ) from exc
            output_factory, pwm_factory = DigitalOutputDevice, PWMOutputDevice
        self._output_factory = output_factory
        self._pwm_factory = pwm_factory
        self._outputs: dict[int, Any] = {}
        self._pwm = None
        self._dir = None
        self._motor = None
        self._duty = 0.0
        self._armed_until = 0.0
        self._run_until = 0.0
        self._latched = False
        self._fault: str | None = None
        self._lock = threading.RLock()
        self._closed = threading.Event()
        self._watchdog = threading.Thread(
            target=self._watch, daemon=True, name="hd-mcp-pi-watchdog"
        )
        self._watchdog.start()

    def _stop(self):
        errors = []
        for output in [self._pwm, self._dir, *self._outputs.values()]:
            if output is not None:
                try:
                    output.value = 0
                except Exception as exc:
                    errors.append(str(exc))
        self._duty = 0.0
        self._run_until = 0.0
        if errors:
            self._fault = "; ".join(errors)
            self._latched = True
            self._armed_until = 0
            raise HardwareError("GPIO stop failed; electrical state unknown: " + self._fault)

    def _expire(self):
        now = time.monotonic()
        if now >= self._armed_until:
            self._stop()
            self._armed_until = 0
        elif self._run_until and now >= self._run_until:
            self._stop()

    def _watch(self):
        while not self._closed.wait(0.01):
            with self._lock:
                try:
                    self._expire()
                except Exception as exc:
                    # Keep retrying safe-state writes; one faulty pin must not kill the watchdog.
                    self._fault = str(exc)
                    self._latched = True
                    self._armed_until = 0

    def request(self, command: str, **p: Any) -> dict[str, Any]:
        with self._lock:
            self._expire()
            now = time.monotonic()
            if command == "hello":
                return {
                    "protocol": 1,
                    "board": "raspberry-pi-linux",
                    "firmware": "host-adapter-0.1.1",
                    "output_pins": self.PINS,
                    "analog_pins": [],
                    "adc_max": 1,
                    "watchdog": "host-thread-only",
                    "simulated": False,
                }
            if command == "status":
                return {
                    "armed": now < self._armed_until,
                    "estop": self._latched,
                    "duty": self._duty,
                    "pid_active": False,
                    "watchdog": "host-thread-only",
                    "fault": self._fault,
                    "remaining_ms": max(0, int((self._armed_until - now) * 1000)),
                }
            if command in {"stop", "disarm", "estop", "reset_estop"}:
                self._stop()
                if command != "stop":
                    self._armed_until = 0
                if command == "estop":
                    self._latched = True
                elif command == "reset_estop":
                    self._latched = False
                    self._fault = None
                return {"stopped": True, "estop": self._latched}
            if command == "arm":
                if self._latched:
                    raise HardwareError("Emergency stop is latched")
                self._armed_until = now + p["lease_ms"] / 1000
                return {"armed": True, "lease_ms": p["lease_ms"]}
            if command == "configure_motor":
                if now < self._armed_until:
                    raise HardwareError("Disarm before configuring")
                if any(pin in self._outputs for pin in (p["pwm_pin"], p["direction_pin"])):
                    raise HardwareError("Pin already used by GPIO")
                self._stop()
                for output in (self._pwm, self._dir):
                    if output is not None:
                        output.close()
                self._pwm, self._dir = None, None
                try:
                    self._pwm = self._pwm_factory(p["pwm_pin"], initial_value=0, frequency=1000)
                    self._dir = self._output_factory(p["direction_pin"], initial_value=False)
                except Exception:
                    if self._pwm is not None:
                        self._pwm.close()
                    self._pwm, self._dir, self._motor = None, None, None
                    raise
                self._motor = p
                return {"configured": True}
            if command == "digital_read":
                output = self._outputs.get(p["pin"])
                if output is None:
                    raise HardwareError("Configure this GPIO with write_digital before reading it")
                return {"pin": p["pin"], "value": int(output.value)}
            if command not in {"motor", "digital_write"}:
                raise HardwareError(
                    "This Pi adapter supports GPIO and PWM motors; use an MCU for ADC/PID/I2C"
                )
            if self._latched or now >= self._armed_until:
                raise HardwareError("Arm board before writing outputs")
            if command == "digital_write":
                pin = p["pin"]
                if self._motor and pin in (self._motor["pwm_pin"], self._motor["direction_pin"]):
                    raise HardwareError("Pin reserved for motor")
                if pin not in self._outputs:
                    self._outputs[pin] = self._output_factory(pin, initial_value=False)
                self._outputs[pin].value = p["value"]
            else:
                if not self._motor:
                    raise HardwareError("Configure motor first")
                if abs(p["duty"]) > self._motor["max_duty"]:
                    raise HardwareError("Duty exceeds configured limit")
                self._pwm.value = 0
                self._dir.value = int(p["duty"] >= 0) if p["duty"] else 0
                self._pwm.value = abs(p["duty"])
                self._duty = p["duty"]
                self._run_until = now + p["duration_ms"] / 1000
            return {"accepted": True}

    def close(self):
        self._closed.set()
        self._watchdog.join(timeout=1)
        with self._lock:
            errors = []
            try:
                self._stop()
            except Exception as exc:
                errors.append(str(exc))
            for output in [*self._outputs.values(), self._pwm, self._dir]:
                if output is not None:
                    try:
                        output.close()
                    except Exception as exc:
                        errors.append(str(exc))
            if errors:
                raise HardwareError(
                    "GPIO cleanup failed; electrical state unknown: " + "; ".join(errors)
                )
