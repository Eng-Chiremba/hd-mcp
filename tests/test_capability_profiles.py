"""Host adapter-contract simulations; these are not MCU or electrical emulation."""

import pytest

from hd_mcp.bridge import Bridge

# Numeric capability values are fixtures reported by synthetic adapters, not wiring guidance.
PROFILES = [
    pytest.param("avr-10-bit", [3, 5, 6], [14, 15], 1023, id="avr-10-bit"),
    pytest.param("esp32-12-bit", [13, 25, 26], [32, 33], 4095, id="esp32-12-bit"),
    pytest.param("stm32-12-bit", [3, 5, 6], [0, 1], 4095, id="stm32-12-bit"),
    pytest.param("rp2040-12-bit", [6, 7, 8], [26, 27], 4095, id="rp2040-12-bit"),
    pytest.param("industrial-16-bit", [100, 101, 102], [200], 65535, id="custom-16-bit"),
]


@pytest.mark.parametrize("name,outputs,analogs,adc_max", PROFILES)
def test_bridge_uses_reported_pins_and_full_scale(monkeypatch, name, outputs, analogs, adc_max):
    class CapabilityAdapter:
        def __init__(self, port):
            self.commands = []
            self.closed = False

        def request(self, command, **params):
            self.commands.append((command, params))
            if command == "hello":
                return {
                    "protocol": 1,
                    "board": name,
                    "output_pins": outputs,
                    "analog_pins": analogs,
                    "adc_max": adc_max,
                }
            return {"accepted": True}

        def close(self):
            self.closed = True

    monkeypatch.setattr("hd_mcp.bridge.serial_ports", lambda: [{"port": "TEST_PORT"}])
    monkeypatch.setattr("hd_mcp.bridge.SerialTransport", CapabilityAdapter)
    bridge = Bridge(allowed_ports={"TEST_PORT"})
    try:
        info = bridge.connect("TEST_PORT")
        assert info["adc_max"] == adc_max
        assert bridge.sessions["TEST_PORT"].commands[:2] == [("hello", {}), ("disarm", {})]
        bridge.configure_motor("TEST_PORT", outputs[0], outputs[1], max_duty=0.1)
        bridge.configure_pid("TEST_PORT", analogs[0], setpoint=adc_max, kp=0.001)
        command, params = bridge.sessions["TEST_PORT"].commands[-1]
        assert command == "configure_pid" and params["setpoint"] == adc_max
        assert params["sensor_pin"] == analogs[0]
        with pytest.raises(ValueError, match="setpoint"):
            bridge.configure_pid("TEST_PORT", analogs[0], setpoint=adc_max + 1, kp=0.001)
        with pytest.raises(ValueError, match="Unsupported pin"):
            bridge.configure_motor("TEST_PORT", 255, outputs[1])
    finally:
        adapter = bridge.sessions["TEST_PORT"]
        bridge.close()
    assert adapter.closed


def test_adc_less_target_rejects_pid_before_sending_configuration(monkeypatch):
    class NoAdcAdapter:
        commands = []

        def __init__(self, port):
            pass

        def request(self, command, **params):
            self.commands.append(command)
            if command == "hello":
                return {
                    "protocol": 1,
                    "board": "synthetic-pi-linux",
                    "output_pins": [12, 13],
                    "analog_pins": [],
                    "adc_max": 1,
                }
            return {"accepted": True}

        def close(self):
            pass

    monkeypatch.setattr("hd_mcp.bridge.serial_ports", lambda: [{"port": "TEST_PORT"}])
    monkeypatch.setattr("hd_mcp.bridge.SerialTransport", NoAdcAdapter)
    bridge = Bridge()
    try:
        bridge.connect("TEST_PORT")
        with pytest.raises(ValueError, match="Unsupported pin"):
            bridge.configure_pid("TEST_PORT", 0, setpoint=0, kp=0)
        assert "configure_pid" not in NoAdcAdapter.commands
    finally:
        bridge.close()
