import sys

import pytest
from fastmcp import Client
from fastmcp.client.transports import StdioTransport
from fastmcp.exceptions import ToolError

from hd_mcp.bridge import Bridge
from hd_mcp.server import create_server


async def test_real_mcp_tools_pid_stop_and_schema_validation():
    bridge = Bridge(simulate=True)
    async with Client(create_server(bridge)) as client:
        names = {tool.name for tool in await client.list_tools()}
        assert {"configure_pid", "run_motor", "emergency_stop", "read_i2c"} <= names
        result = await client.call_tool("connect_device", {"port": "sim://uno"})
        assert result.data["simulated"] is True
        await client.call_tool(
            "configure_motor",
            {
                "device": "sim://uno",
                "pwm_pin": 3,
                "direction_pin": 5,
                "max_duty": 0.2,
            },
        )
        await client.call_tool(
            "configure_pid",
            {
                "device": "sim://uno",
                "sensor_pin": 14,
                "setpoint": 520,
                "kp": 0.001,
            },
        )
        with pytest.raises(ToolError):
            await client.call_tool("arm_device", {"device": "sim://uno", "lease_ms": 5001})
        with pytest.raises(ToolError):
            await client.call_tool(
                "write_i2c", {"device": "sim://uno", "address": 72, "register": 0, "data": [256]}
            )
        await client.call_tool("arm_device", {"device": "sim://uno", "lease_ms": 1000})
        await client.call_tool("start_pid", {"device": "sim://uno", "duration_ms": 100})
        await client.call_tool("emergency_stop", {"device": "sim://uno"})
        status = (await client.call_tool("device_status", {"device": "sim://uno"})).data
        assert status["estop"] is True and status["duty"] == 0 and status["armed"] is False
        guide = await client.read_resource("hardware://guide")
        assert "Chessmore Chiremba" in guide[0].text
    assert not bridge.sessions  # Lifespan closes live connections.


async def test_stdio_subprocess_protocol():
    transport = StdioTransport(command=sys.executable, args=["-m", "hd_mcp.server", "--simulate"])
    async with Client(transport) as client:
        result = await client.call_tool("discover_devices", {})
        assert result.data[0]["port"] == "sim://uno"
        result = await client.call_tool("connect_device", {"port": "sim://uno"})
        assert result.data["protocol"] == 1


async def test_mcp_rejects_boolean_duty_and_string_lease():
    async with Client(create_server(Bridge(simulate=True))) as client:
        await client.call_tool("connect_device", {"port": "sim://uno"})
        await client.call_tool(
            "configure_motor",
            {
                "device": "sim://uno",
                "pwm_pin": 3,
                "direction_pin": 5,
                "max_duty": 1.0,
            },
        )
        with pytest.raises(ToolError):
            await client.call_tool("arm_device", {"device": "sim://uno", "lease_ms": "1000"})
        await client.call_tool("arm_device", {"device": "sim://uno", "lease_ms": 1000})
        with pytest.raises(ToolError):
            await client.call_tool("run_motor", {"device": "sim://uno", "duty": True})
        status = (await client.call_tool("device_status", {"device": "sim://uno"})).data
        assert status["duty"] == 0
