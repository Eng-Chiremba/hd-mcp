"""Fail AVR builds if static SRAM exceeds 80%; leave stack headroom on small boards."""

import json
import re
import subprocess
from pathlib import Path

Import("env")  # noqa: F821


def check_avr_sram(source, target, env):
    if env.BoardConfig().get("build.mcu", "").startswith("atmega"):
        executable = env.WhereIs(env.subst("$SIZETOOL"))
        if not executable:
            raise RuntimeError("Cannot locate AVR size tool")
        result = subprocess.run(
            [executable, "-A", str(target[0])],
            capture_output=True,
            text=True,
            check=True,
        )
        sections = dict(re.findall(r"^\.(data|bss|noinit)\s+(\d+)", result.stdout, re.M))
        used = sum(int(v) for v in sections.values())
        maximum = int(env.BoardConfig().get("upload.maximum_ram_size"))
        print(f"HD MCP SRAM guard: {used}/{maximum} bytes")
        Path(str(target[0])).with_name("memory.json").write_text(
            json.dumps({"static_ram": used, "maximum_ram": maximum}), encoding="utf-8"
        )
        if used > maximum * 0.8:
            raise RuntimeError("Static SRAM exceeds 80%; reserve stack headroom before release")


env.AddPostAction("$BUILD_DIR/${PROGNAME}.elf", check_avr_sram)  # noqa: F821
