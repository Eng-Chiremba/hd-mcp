"""Fault-injection regressions; these checks do not certify physical hardware behavior."""

import threading
import time

import pytest

from hd_mcp.bridge import Bridge
from hd_mcp.raspberry_pi import RaspberryPiTransport
from hd_mcp.simulator import SimulatedTransport
from hd_mcp.transport import HardwareError, SerialTransport


class SerialReplies:
    def __init__(self, replies):
        self.replies = iter(replies)
        self.writes = []
        self.is_open = True

    def write(self, value):
        self.writes.append(value)

    def read_until(self, *args):
        return next(self.replies, b"")

    def close(self):
        self.is_open = False


def fake_link(replies):
    link = SerialTransport.__new__(SerialTransport)
    link._serial = SerialReplies(replies)
    link._lock = threading.Lock()
    link._sequence = 0
    link._timeout = 0.01
    return link


def test_fragmented_response_is_reassembled_within_deadline():
    link = fake_link([b'{"id":1,"ok":true,', b'"data":{"armed":false}}\n'])
    assert link.request("status") == {"armed": False}
    assert len(link._serial.writes) == 1


def test_boolean_response_id_cannot_impersonate_integer_sequence():
    link = fake_link(
        [
            b'{"id":true,"ok":true,"data":{"forged":true}}\n',
            b'{"id":1,"ok":true,"data":{"forged":false}}\n',
        ]
    )
    assert link.request("status") == {"forged": False}


def test_disarm_failure_still_closes_and_removes_session(monkeypatch):
    class FailingDisarm(SimulatedTransport):
        def request(self, command, **params):
            if command == "disarm" and getattr(self, "connected", False):
                raise HardwareError("USB disconnected")
            result = super().request(command, **params)
            if command == "disarm":
                self.connected = True
            return result

    monkeypatch.setattr("hd_mcp.bridge.SimulatedTransport", FailingDisarm)
    bridge = Bridge(simulate=True)
    bridge.connect("sim://uno")
    sim = bridge.sessions["sim://uno"]
    sim.request("arm", lease_ms=1000)
    with pytest.raises(HardwareError, match="USB disconnected"):
        bridge.disconnect("sim://uno")
    assert not bridge.sessions and not bridge.info
    assert sim.armed_until == 0


def test_close_failure_does_not_leave_stale_connected_session(monkeypatch):
    class FailingClose(SimulatedTransport):
        def close(self):
            super().close()
            raise OSError("USB handle close failed")

    monkeypatch.setattr("hd_mcp.bridge.SimulatedTransport", FailingClose)
    bridge = Bridge(simulate=True)
    bridge.connect("sim://uno")
    with pytest.raises(OSError, match="handle close failed"):
        bridge.disconnect("sim://uno")
    assert not bridge.sessions and not bridge.info


def test_reconnecting_creates_a_fresh_disarmed_session():
    bridge = Bridge(simulate=True)
    try:
        bridge.connect("sim://uno")
        first = bridge.sessions["sim://uno"]
        bridge.configure_motor("sim://uno", 3, 5)
        bridge.call("sim://uno", "arm", lease_ms=1000)
        bridge.call("sim://uno", "motor", duty=0.1, duration_ms=1000)
        bridge.disconnect("sim://uno")
        bridge.connect("sim://uno")
        assert bridge.sessions["sim://uno"] is not first
        assert bridge.call("sim://uno", "status")["armed"] is False
        assert first.duty == 0
        with pytest.raises(HardwareError, match="Configure motor"):
            bridge.call("sim://uno", "arm", lease_ms=1000)
            bridge.call("sim://uno", "motor", duty=0.1, duration_ms=100)
    finally:
        bridge.close()


def test_two_boards_have_independent_configuration_stop_latches_and_outputs():
    bridge = Bridge(simulate=True)
    try:
        for port in ("sim://board-a", "sim://board-b"):
            bridge.connect(port)
            bridge.configure_motor(port, 3, 5)
            bridge.call(port, "arm", lease_ms=1000)
            bridge.call(port, "motor", duty=0.1, duration_ms=1000)
        bridge.call("sim://board-a", "estop")
        a = bridge.call("sim://board-a", "status")
        b = bridge.call("sim://board-b", "status")
        assert a["estop"] is True and a["duty"] == 0
        assert b["estop"] is False and b["armed"] is True and b["duty"] == 0.1
        bridge.disconnect("sim://board-a")
        assert bridge.call("sim://board-b", "status")["armed"] is True
    finally:
        bridge.close()


def test_renewed_lease_does_not_extend_existing_motion_deadline():
    clock = [10.0]
    sim = SimulatedTransport(clock=lambda: clock[0])
    sim.request("configure_motor", pwm_pin=3, direction_pin=5, max_duty=0.5)
    sim.request("arm", lease_ms=1000)
    sim.request("motor", duty=0.1, duration_ms=200)
    clock[0] += 0.1
    sim.request("arm", lease_ms=5000)
    clock[0] += 0.101
    status = sim.request("status")
    assert status["armed"] is True and status["duty"] == 0


def test_stop_preserves_lease_but_disarm_revokes_it():
    sim = SimulatedTransport()
    sim.request("arm", lease_ms=1000)
    sim.request("digital_write", pin=6, value=1)
    sim.request("stop")
    assert sim.request("status")["armed"] is True
    assert sim.outputs[6] == 0
    sim.request("disarm")
    assert sim.request("status")["armed"] is False


def test_motor_reconfiguration_invalidates_pid():
    sim = SimulatedTransport()
    sim.request("configure_motor", pwm_pin=3, direction_pin=5, max_duty=0.5)
    sim.request("configure_pid", sensor_pin=14, setpoint=512, kp=0.001, ki=0, kd=0, sample_ms=20)
    sim.request("configure_motor", pwm_pin=6, direction_pin=9, max_duty=0.1)
    sim.request("arm", lease_ms=1000)
    with pytest.raises(HardwareError, match="Configure motor and PID"):
        sim.request("pid_start", duration_ms=100)


def test_empty_port_allowlist_denies_even_valid_simulation_port():
    bridge = Bridge(simulate=True, allowed_ports=set())
    with pytest.raises(HardwareError, match="allowlist"):
        bridge.connect("sim://uno")
    assert not bridge.sessions


def test_close_continues_to_other_boards_after_one_disconnect_failure(monkeypatch):
    bridge = Bridge(simulate=True)
    bridge.connect("sim://board-a")
    bridge.connect("sim://board-b")
    first, second = list(bridge.sessions.values())
    original = first.request

    def fail_disarm(command, **params):
        if command == "disarm":
            raise HardwareError("USB disconnected")
        return original(command, **params)

    monkeypatch.setattr(first, "request", fail_disarm)
    second.request("arm", lease_ms=1000)
    bridge.close()
    assert not bridge.sessions and second.armed_until == 0


class FaultableOutput:
    def __init__(self, pin, initial_value=False, **kwargs):
        self.pin = pin
        self._value = initial_value
        self.fail_zero = False
        self.closed = False

    @property
    def value(self):
        return self._value

    @value.setter
    def value(self, value):
        if self.fail_zero and value == 0:
            raise OSError("GPIO backend write failed")
        self._value = value

    def close(self):
        self.closed = True


def faultable_pi():
    pi = RaspberryPiTransport(output_factory=FaultableOutput, pwm_factory=FaultableOutput)
    pi.request("configure_motor", pwm_pin=12, direction_pin=13, max_duty=0.25)
    pi.request("arm", lease_ms=1000)
    pi.request("motor", duty=0.1, duration_ms=2000)
    pi.request("digital_write", pin=17, value=1)
    return pi


def test_pi_stop_attempts_healthy_outputs_when_pwm_backend_fails():
    pi = faultable_pi()
    pwm, direction, gpio = pi._pwm, pi._dir, pi._outputs[17]
    pwm.fail_zero = True
    try:
        with pytest.raises(HardwareError, match="electrical state unknown"):
            pi.request("disarm")
        assert direction.value == 0 and gpio.value == 0
        assert pi._latched is True
    finally:
        pwm.fail_zero = False
        pi.close()


def test_pi_close_attempts_every_handle_despite_one_backend_close_failure(monkeypatch):
    pi = faultable_pi()
    pwm, direction, gpio = pi._pwm, pi._dir, pi._outputs[17]

    def close_failure():
        raise OSError("PWM backend close failed")

    monkeypatch.setattr(pwm, "close", close_failure)
    with pytest.raises(HardwareError, match="cleanup failed"):
        pi.close()
    assert gpio.closed and direction.closed
    assert not pi._watchdog.is_alive()


def test_pi_watchdog_fault_does_not_kill_retry_loop_or_skip_healthy_outputs():
    pi = faultable_pi()
    pwm, gpio = pi._pwm, pi._outputs[17]
    pi.request("arm", lease_ms=100)
    pwm.fail_zero = True
    try:
        deadline = time.monotonic() + 1
        while gpio.value and time.monotonic() < deadline:
            time.sleep(0.01)
        assert gpio.value == 0
        assert pi._latched is True
        assert pi._watchdog.is_alive()
    finally:
        pwm.fail_zero = False
        pi.close()
