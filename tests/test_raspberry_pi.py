import time

import pytest

from hd_mcp.raspberry_pi import RaspberryPiTransport
from hd_mcp.transport import HardwareError


class Output:
    def __init__(self, pin, initial_value=False, **kwargs):
        self.value = initial_value
        self.closed = False

    def close(self):
        self.closed = True


def test_pi_watchdog_operates_without_further_requests():
    pi = RaspberryPiTransport(output_factory=Output, pwm_factory=Output)
    try:
        assert pi.request("hello")["analog_pins"] == []
        assert pi.request("hello")["watchdog"] == "host-thread-only"
        pi.request("configure_motor", pwm_pin=12, direction_pin=13, max_duty=0.2)
        pi.request("arm", lease_ms=100)
        pi.request("motor", duty=0.1, duration_ms=2000)
        pwm = pi._pwm
        assert pwm.value == 0.1
        deadline = time.monotonic() + 1
        while pwm.value != 0 and time.monotonic() < deadline:
            time.sleep(0.01)
        assert pwm.value == 0
        pi.request("estop")
        with pytest.raises(HardwareError, match="latched"):
            pi.request("arm", lease_ms=100)
        pi.request("reset_estop")
        assert pi.request("status")["armed"] is False
    finally:
        pi.close()
    assert pwm.closed


def test_pi_motor_config_and_gpio_ownership():
    pi = RaspberryPiTransport(output_factory=Output, pwm_factory=Output)
    try:
        pi.request("configure_motor", pwm_pin=12, direction_pin=13, max_duty=0.2)
        pi.request("arm", lease_ms=1000)
        with pytest.raises(HardwareError, match="limit"):
            pi.request("motor", duty=0.3, duration_ms=50)
        with pytest.raises(HardwareError, match="reserved"):
            pi.request("digital_write", pin=12, value=1)
        with pytest.raises(HardwareError, match="ADC/PID"):
            pi.request("configure_pid")
    finally:
        pi.close()
