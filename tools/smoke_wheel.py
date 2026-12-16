"""Install the current wheel in a fresh environment and exercise simulated MCP."""

import json
import os
import subprocess
import tempfile
import tomllib
import venv
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    distribution = project["name"].replace("-", "_")
    wheel = ROOT / "dist" / f"{distribution}-{project['version']}-py3-none-any.whl"
    if not wheel.is_file():
        raise SystemExit(f"Run python -m build first. Missing wheel: {wheel.name}")

    with tempfile.TemporaryDirectory(prefix="hd-mcp-wheel-") as temporary:
        directory = Path(temporary)
        environment = directory / "venv"
        venv.EnvBuilder(with_pip=True).create(environment)
        if os.name == "nt":
            commands = environment / "Scripts"
            python = commands / "python.exe"
            hd_mcp = commands / "hd-mcp.exe"
        else:
            commands = environment / "bin"
            python = commands / "python"
            hd_mcp = commands / "hd-mcp"

        subprocess.run(
            [python, "-I", "-m", "pip", "install", wheel],
            cwd=directory,
            check=True,
            timeout=300,
        )

        clean_env = os.environ.copy()
        clean_env.pop("PYTHONPATH", None)
        clean_env.pop("PYTHONHOME", None)
        subprocess.run(
            [python, "-I", "-m", "pip", "check"],
            cwd=directory,
            env=clean_env,
            check=True,
            timeout=90,
        )
        discovery = subprocess.run(
            [hd_mcp, "--simulate", "--list-ports"],
            cwd=directory,
            env=clean_env,
            check=True,
            capture_output=True,
            text=True,
            timeout=90,
        )
        if not any(
            entry.get("port") == "sim://uno" and entry.get("simulated") is True
            for entry in json.loads(discovery.stdout)
        ):
            raise SystemExit("Installed hd-mcp entry point did not discover the simulated Uno")

        # The public 0.1.1 CLI predates the peripheral and mission examples.
        if project["version"] != "0.1.1":
            config = directory / "vscode.json"
            clean_env["HD_MCP_PORTS"] = "sim://uno"
            config.write_bytes(
                subprocess.check_output(
                    [hd_mcp, "--simulate", "--print-client-config", "--client-format", "vscode"],
                    cwd=directory,
                    env=clean_env,
                    timeout=90,
                )
            )
            subprocess.run(
                [
                    python,
                    "-I",
                    ROOT / "examples/bench_stdio.py",
                    config,
                    ROOT / "examples/bench.json",
                ],
                cwd=directory,
                env=clean_env,
                check=True,
                timeout=90,
            )
            for example in ("hardware_tasks_demo.py", "mission_recovery_demo.py"):
                subprocess.run(
                    [python, "-I", ROOT / "examples" / example],
                    cwd=directory,
                    env=clean_env,
                    check=True,
                    timeout=90,
                )
    print(f"Clean wheel smoke test passed: {wheel.name}")


if __name__ == "__main__":
    main()
