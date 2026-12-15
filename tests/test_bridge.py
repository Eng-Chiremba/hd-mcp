import math

import pytest

from hd_mcp.bridge import Bridge, integer, number
from hd_mcp.simulator import SimulatedTransport
from hd_mcp.transport import HardwareError


@pytest.fixture
def board():
    bridge = Bridge(simulate=True)
    bridge.connect("sim://uno")
    bridge.configure_motor("sim://uno", 3, 5, 0.25)
    yield bridge
    bridge.close()


@pytest.mark.parametrize("bad", [True, 1.1, -1, 5001, "1000", None])
def test_lease_integer_rejects_invalid(bad):
    with pytest.raises(ValueError):
        integer(bad, 100, 5000, "lease_ms")


@pytest.mark.parametrize("bad", [True, math.nan, math.inf, -math.inf, 1.1, "0.2", None])
def test_duty_rejects_nonfinite_and_outside_range(bad):
    with pytest.raises(ValueError):
        number(bad, -1, 1, "duty")


def test_allowlist_and_simulation_cannot_open_physical_ports():
    bridge = Bridge(simulate=True, allowed_ports={"sim://uno"})
    with pytest.raises(HardwareError, match="allowlist"):
        bridge.connect("COM1")
    with pytest.raises(HardwareError, match="sim://"):
        Bridge(simulate=True).connect("COM1")
    assert Bridge(simulate=True, allowed_ports=set()).sessions == {}


def test_disarmed_motor_rejected(board):
    with pytest.raises(HardwareError, match="Arm"):
        board.call("sim://uno", "motor", duty=0.1, duration_ms=100)


def test_stop_latch_cannot_be_bypassed_by_rearm(board):
    board.call("sim://uno", "arm", lease_ms=1000)
    board.call("sim://uno", "motor", duty=0.1, duration_ms=100)
    board.call("sim://uno", "estop")
    with pytest.raises(HardwareError, match="latched"):
        board.call("sim://uno", "arm", lease_ms=1000)
    board.call("sim://uno", "reset_estop")
    status = board.call("sim://uno", "status")
    assert status["armed"] is False and status["duty"] == 0


def test_lease_and_motion_deadlines_are_independent():
    now = [10.0]
    sim = SimulatedTransport(clock=lambda: now[0])
    sim.request("configure_motor", pwm_pin=3, direction_pin=5, max_duty=0.25)
    sim.request("arm", lease_ms=1000)
    sim.request("motor", duty=0.2, duration_ms=200)
    now[0] += 0.201
    assert sim.request("status")["duty"] == 0
    assert sim.request("status")["armed"] is True
    sim.request("motor", duty=0.2, duration_ms=2000)
    sim.request("digital_write", pin=6, value=1)
    now[0] += 0.8
    status = sim.request("status")
    assert status["armed"] is False and status["duty"] == 0
    assert sim.outputs[6] == 0


def test_motor_limits_and_pin_conflicts(board):
    with pytest.raises(ValueError, match="differ"):
        board.configure_motor("sim://uno", 3, 3)
    with pytest.raises(ValueError, match="Unsupported"):
        board.configure_motor("sim://uno", 0, 5)
    board.call("sim://uno", "arm", lease_ms=1000)
    with pytest.raises(HardwareError, match="limit"):
        board.call("sim://uno", "motor", duty=0.5, duration_ms=100)
    with pytest.raises(HardwareError, match="reserved"):
        board.call("sim://uno", "digital_write", pin=3, value=1)
    with pytest.raises(HardwareError, match="Disarm"):
        board.configure_motor("sim://uno", 6, 9)


def test_gpio_claim_blocks_motor_reassignment(board):
    board.call("sim://uno", "arm", lease_ms=1000)
    board.call("sim://uno", "digital_write", pin=6, value=1)
    board.call("sim://uno", "disarm")
    with pytest.raises(HardwareError, match="GPIO"):
        board.configure_motor("sim://uno", 6, 9)


def test_pid_saturates_and_stops_on_lease_loss():
    now = [10.0]
    sim = SimulatedTransport(clock=lambda: now[0])
    sim.request("configure_motor", pwm_pin=3, direction_pin=5, max_duty=0.25)
    sim.request("configure_pid", sensor_pin=14, setpoint=1000, kp=1, ki=1, kd=0, sample_ms=20)
    sim.request("arm", lease_ms=100)
    sim.request("pid_start", duration_ms=1000)
    now[0] += 0.021
    assert sim.request("status")["duty"] == 0.25
    assert sim.integral == 0  # Does not integrate farther into saturation.
    now[0] += 0.1
    status = sim.request("status")
    assert status["duty"] == 0 and status["pid_active"] is False


def test_disconnect_removes_session_and_stops_outputs(board):
    sim = board.sessions["sim://uno"]
    board.call("sim://uno", "arm", lease_ms=1000)
    board.call("sim://uno", "motor", duty=0.1, duration_ms=1000)
    board.disconnect("sim://uno")
    assert sim.duty == 0 and not board.sessions


def test_failed_handshake_closes_transport(monkeypatch):
    class WrongVersion(SimulatedTransport):
        closed = False

        def request(self, command, **params):
            return {"protocol": 9000}

        def close(self):
            WrongVersion.closed = True

    monkeypatch.setattr("hd_mcp.bridge.SimulatedTransport", WrongVersion)
    bridge = Bridge(simulate=True)
    with pytest.raises(HardwareError, match="Incompatible"):
        bridge.connect("sim://uno")
    assert WrongVersion.closed and not bridge.sessions
