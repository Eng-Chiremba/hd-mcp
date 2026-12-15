"""Real MCP/serial smoke test: no GPIO/motor/I2C writes, no flashing.

Opening serial can reset a board. Stop/disarm commands affect any managed outputs.
Run only against known boards with matching HD MCP firmware and safe wiring.
"""

import argparse
import asyncio
import json

from fastmcp import Client

from hd_mcp.bridge import Bridge
from hd_mcp.server import create_server


async def main(ports: list[str]):
    bridge = Bridge(allowed_ports=set(ports))
    report = []
    async with Client(create_server(bridge)) as client:
        for port in ports:
            info = (await client.call_tool("connect_device", {"port": port})).data
            assert info["simulated"] is False
            status = (await client.call_tool("device_status", {"device": port})).data
            assert status["armed"] is False and status["duty"] == 0
            adc = None
            if info["analog_pins"]:
                adc = (
                    await client.call_tool(
                        "read_analog",
                        {
                            "device": port,
                            "pin": info["analog_pins"][0],
                        },
                    )
                ).data
                assert 0 <= adc["value"] <= info["adc_max"]
            await client.call_tool("arm_device", {"device": port, "lease_ms": 100})
            await asyncio.sleep(0.25)
            expired = (await client.call_tool("device_status", {"device": port})).data
            assert expired["armed"] is False and expired["remaining_ms"] == 0
            await client.call_tool("emergency_stop", {"device": port})
            stopped = (await client.call_tool("device_status", {"device": port})).data
            assert stopped["estop"] is True and stopped["armed"] is False
            await client.call_tool("reset_emergency_stop", {"device": port})
            final = (await client.call_tool("device_status", {"device": port})).data
            assert final["armed"] is False and final["estop"] is False
            await client.call_tool("disconnect_device", {"device": port})
            report.append(
                {
                    "device": port,
                    "capabilities": info,
                    "adc": adc,
                    "lease_expired": True,
                    "stop_latch": True,
                    "left_disarmed": True,
                }
            )
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--port", action="append", required=True, help="Exact port; repeat for boards"
    )
    asyncio.run(main(parser.parse_args().port))
