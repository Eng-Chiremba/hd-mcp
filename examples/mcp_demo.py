"""Exercise actual MCP tool discovery/calls in memory with an explicitly simulated board."""

import asyncio
import json

from fastmcp import Client

from hd_mcp.bridge import Bridge
from hd_mcp.server import create_server


async def main():
    async with Client(create_server(Bridge(simulate=True))) as client:
        tools = await client.list_tools()
        print(f"HD MCP exposes {len(tools)} tools")
        commands = [
            ("discover_devices", {}),
            ("connect_device", {"port": "sim://uno"}),
            ("read_analog", {"device": "sim://uno", "pin": 14}),
            (
                "configure_motor",
                {"device": "sim://uno", "pwm_pin": 3, "direction_pin": 5, "max_duty": 0.25},
            ),
            (
                "configure_pid",
                {"device": "sim://uno", "sensor_pin": 14, "setpoint": 520, "kp": 0.001},
            ),
            ("arm_device", {"device": "sim://uno", "lease_ms": 2000}),
            ("start_pid", {"device": "sim://uno", "duration_ms": 250}),
            ("device_status", {"device": "sim://uno"}),
            ("emergency_stop", {"device": "sim://uno"}),
            ("device_status", {"device": "sim://uno"}),
        ]
        for name, args in commands:
            result = await client.call_tool(name, args)
            print(name + ": " + json.dumps(result.data))


if __name__ == "__main__":
    asyncio.run(main())
