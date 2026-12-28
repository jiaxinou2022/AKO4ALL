"""Install repository-local skills and a project-scoped Qoder MCP configuration."""

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CLIENTS = {"qoder": ".qoder", "codex": ".agents", "claude": ".claude"}


def interpreter():
    for path in dict.fromkeys(
        [
            sys.executable,
            shutil.which("python3"),
            "/usr/bin/python3",
            str(Path.home() / "micromamba/envs/ml-py312/bin/python"),
        ]
    ):
        if not path or not Path(path).is_file():
            continue
        if (
            subprocess.run(
                [path, "-c", "import interfaces.service"],
                cwd=ROOT,
                env={k: v for k, v in os.environ.items() if k != "PYTHONPATH"},
                capture_output=True,
            ).returncode
            == 0
        ):
            return path
    raise RuntimeError("install requirements.txt in a Linux Python environment")


def server_config(client, windows=None, model=None):
    cmd = interpreter()
    args = [str(ROOT / "interfaces/mcp_server.py")]
    env = {"AKO_CLIENT": client}
    if os.getenv("AKO_RA_PROFILE"):
        env["AKO_RA_PROFILE"]=os.environ["AKO_RA_PROFILE"]
    if model:
        env.update(
            AKO_MODEL=model,
            AKO_INVOCATION_SOURCE="agent_autonomous",
            AKO_ORIGIN="model",
        )
    distro = os.getenv("WSL_DISTRO_NAME")
    if windows is None:
        windows = client == "qoder" and bool(distro)
    if windows:
        if not distro or not shutil.which("wsl.exe"):
            raise RuntimeError("run setup inside the WSL distribution hosting AKO")
        win = subprocess.check_output(["wslpath", "-w", ROOT], text=True).strip()
        path = subprocess.check_output(["wslpath", "-u", win], text=True).strip()
        if Path(path).resolve() != ROOT:
            raise ValueError("WSL workspace mapping failed")
        args = [
            "-d",
            distro,
            "--cd",
            str(ROOT),
            "--exec",
            "/usr/bin/env",
            *(f"{k}={v}" for k, v in env.items()),
            cmd,
            *args,
        ]
        cmd = "wsl.exe"
        env = {}
    return dict(command=cmd, args=args, env=env, timeout=300000)


def desktop(home, config, remove=False):
    """Explicit opt-in for the CN desktop client that ignores project MCP settings."""
    path = home / "settings.json"
    skill = home / "skills/ako-sim-opt/SKILL.md"
    content = (ROOT / "skills/ako-sim-opt/SKILL.md").read_bytes()
    original = path.read_bytes()
    settings = json.loads(original)
    servers = settings.setdefault("mcpServers", {})
    if "ako_sim" in servers and servers["ako_sim"] != config:
        raise FileExistsError("different ako_sim connector already configured")
    if skill.is_symlink() or (skill.exists() and skill.read_bytes() != content):
        raise FileExistsError(f"unrelated skill: {skill}")
    if remove:
        if "ako_sim" not in servers:
            raise ValueError("no matching connector to remove")
        del servers["ako_sim"]
        if not servers:
            settings.pop("mcpServers")
    else:
        servers["ako_sim"] = config
        skill.parent.mkdir(parents=True, exist_ok=True)
        skill.write_bytes(content)
    if path.read_bytes() != original:
        raise RuntimeError("settings changed during setup")
    tmp = path.with_name(".ako-settings.tmp")
    with tmp.open("x", encoding="utf-8") as stream:
        json.dump(settings, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    tmp.replace(path)
    if remove and skill.exists():
        skill.unlink()


def setup(client, dry, windows=None, model=None, desktop_home=None, remove=False):
    folder = ROOT / CLIENTS[client] / "skills"
    dest = folder / "ako-sim-opt"
    skill = ROOT / "skills/ako-sim-opt"
    if (dest.exists() or dest.is_symlink()) and dest.resolve() != skill:
        raise FileExistsError(f"unrelated path: {dest}")
    config = server_config(
        client,
        windows if client == "qoder" else False,
        model if client == "qoder" else None,
    )
    if desktop_home and not dry:
        desktop(desktop_home, config, remove)
        if remove:
            return
    if not dry and not dest.is_symlink():
        folder.mkdir(parents=True, exist_ok=True)
        dest.symlink_to(os.path.relpath(skill, folder), target_is_directory=True)
    if client == "codex":
        print(
            f"[mcp_servers.ako_sim]\ncommand = {json.dumps(config['command'])}\n"
            f"args = {json.dumps(config['args'])}\ntool_timeout_sec = 300\n"
            f'[mcp_servers.ako_sim.env]\nAKO_CLIENT = "{client}"'
        )
    else:
        if client == "qoder" and not dry:
            path = folder.parent / "settings.local.json"
            settings = json.loads(path.read_text()) if path.exists() else {}
            settings.setdefault("mcpServers", {})["ako_sim"] = config
            path.write_text(json.dumps(settings, indent=2) + "\n")
        print(json.dumps({"mcpServers": {"ako_sim": config}}, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--client", choices=[*CLIENTS, "all"], required=True)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument(
        "--windows", action=argparse.BooleanOptionalAction, default=None
    )
    parser.add_argument("--model", help="label a dedicated live Qoder experiment only")
    parser.add_argument(
        "--desktop-home",
        type=Path,
        help="explicit Windows Qoder CN user folder mounted in WSL",
    )
    parser.add_argument(
        "--remove-desktop",
        action="store_true",
        help="remove only matching desktop connector and skill copy",
    )
    args = parser.parse_args()
    if args.desktop_home and args.client != "qoder":
        parser.error("--desktop-home requires --client qoder")
    if args.remove_desktop and not args.desktop_home:
        parser.error("--remove-desktop requires --desktop-home")
    for client in CLIENTS if args.client == "all" else [args.client]:
        setup(
            client,
            args.dry_run,
            args.windows,
            args.model,
            args.desktop_home,
            args.remove_desktop,
        )
