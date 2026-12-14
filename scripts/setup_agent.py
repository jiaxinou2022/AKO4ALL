"""Install only repository-local skill links. Print mergeable server snippets."""

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CLIENTS = {"qoder": ".qoder", "codex": ".agents", "claude": ".claude"}


def setup(client, dry):
    folder = ROOT / CLIENTS[client] / "skills"
    dest = folder / "ako-sim-opt"
    skill = ROOT / "skills/ako-sim-opt"
    if (dest.exists() or dest.is_symlink()) and dest.resolve() != skill:
        raise FileExistsError(f"unrelated path: {dest}")
    if not dry and not dest.is_symlink():
        folder.mkdir(parents=True, exist_ok=True)
        dest.symlink_to(os.path.relpath(skill, folder), target_is_directory=True)
    cmd = sys.executable
    server = str(ROOT / "interfaces/mcp_server.py")
    print(f"# {client} {dest} -> {skill} (recommended timeout 300 s)")
    if client == "codex":
        print(
            f"[mcp_servers.ako_sim]\ncommand = {json.dumps(cmd)}\n"
            f"args = [{json.dumps(server)}]\ntool_timeout_sec = 300\n"
            f'[mcp_servers.ako_sim.env]\nAKO_CLIENT = "{client}"'
        )
    else:
        config = dict(command=cmd, args=[server], env={"AKO_CLIENT": client})
        if client == "qoder":
            config["timeout"] = 300000
        print(json.dumps({"mcpServers": {"ako_sim": config}}, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--client", choices=[*CLIENTS, "all"], required=True)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    for client in CLIENTS if args.client == "all" else [args.client]:
        setup(client, args.dry_run)
