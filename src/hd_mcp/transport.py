"""Bounded, correlated JSON-line serial transport. No shell commands or raw tool passthrough."""

from __future__ import annotations

import json
import threading
import time
from typing import Any

import serial
from serial.tools import list_ports

PROTOCOL_VERSION = 1
MAX_FRAME = 384


class HardwareError(RuntimeError):
    """Hardware rejected a request, is unavailable, or returned invalid protocol data."""


def serial_ports() -> list[dict[str, Any]]:
    return [
        {
            "port": p.device,
            "description": p.description,
            "vid": p.vid,
            "pid": p.pid,
            "serial_number": p.serial_number,
        }
        for p in list_ports.comports()
    ]


class SerialTransport:
    def __init__(self, port: str, baud: int = 115200, timeout: float = 2.0):
        self._lock = threading.Lock()
        self._sequence = 0
        self._timeout = timeout
        try:
            # Avoid asserting DTR/RTS before opening where the OS driver permits it.
            # Some Windows CH340 drivers reject opening directly at 115200, but accept
            # switching an already-open 9600-baud handle. No bytes are sent at 9600.
            self._serial = serial.Serial(
                port=None, baudrate=9600, timeout=0.1, write_timeout=timeout
            )
            self._serial.dtr = False
            self._serial.rts = False
            self._serial.port = port
            self._serial.open()
            self._serial.baudrate = baud
            # Uno bootloader and some USB bridges reset on open regardless of DTR.
            time.sleep(2.0)
            self._serial.reset_input_buffer()
        except (serial.SerialException, OSError) as exc:
            self.close()
            raise HardwareError(f"Could not open {port}: {exc}") from exc

    def request(self, command: str, **params: Any) -> dict[str, Any]:
        with self._lock:
            self._sequence += 1
            seq = self._sequence
            payload = (
                json.dumps(
                    {"id": seq, "cmd": command, **params}, separators=(",", ":"), allow_nan=False
                ).encode()
                + b"\n"
            )
            if len(payload) > MAX_FRAME:
                raise HardwareError("Command exceeds maximum frame size")
            try:
                self._serial.write(payload)
                deadline = time.monotonic() + self._timeout
                pending = bytearray()
                while time.monotonic() < deadline:
                    chunk = self._serial.read_until(b"\n", MAX_FRAME + 1 - len(pending))
                    if not chunk:
                        continue
                    pending.extend(chunk)
                    if len(pending) > MAX_FRAME:
                        raise HardwareError("Oversized serial response")
                    if not pending.endswith(b"\n"):
                        continue
                    raw = bytes(pending)
                    pending.clear()
                    try:
                        reply = json.loads(raw)
                    except (ValueError, UnicodeDecodeError):
                        continue  # Boot messages are not protocol frames.
                    if (
                        not isinstance(reply, dict)
                        or type(reply.get("id")) is not int
                        or reply["id"] != seq
                    ):
                        continue
                    if reply.get("ok") is not True:
                        raise HardwareError(str(reply.get("error", "Board rejected command")))
                    data = reply.get("data")
                    if not isinstance(data, dict):
                        raise HardwareError("Invalid response data")
                    return data
                raise HardwareError(
                    f"Timed out waiting for {command}; state is unknown. "
                    "Do not retry actuator commands blindly; let the lease expire."
                )
            except (serial.SerialException, OSError) as exc:
                raise HardwareError(f"Serial connection failed: {exc}") from exc

    def close(self) -> None:
        if hasattr(self, "_serial") and self._serial.is_open:
            self._serial.close()
