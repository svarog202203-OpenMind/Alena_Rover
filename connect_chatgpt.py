"""Start the official Secure MCP Tunnel runtime for the local simulator."""
import getpass
import os
import shutil
import subprocess
import sys

from smoke import check
import asyncio


def main():
    runtime = shutil.which("tunnel-client-runtime")
    if not runtime:
        sys.exit("Install tunnel-client-runtime and add it to PATH.")
    if not sys.stdin.isatty():
        sys.exit("Run from an interactive terminal.")
    asyncio.run(check(turns=False))
    tunnel = input("Tunnel ID: ").strip()
    if not tunnel.startswith("tunnel_") or not tunnel[7:].isalnum():
        sys.exit("Invalid tunnel ID")
    key = getpass.getpass("Runtime API key (hidden): ").strip()
    if not key:
        sys.exit("Empty key")
    env = dict(os.environ, CONTROL_PLANE_API_KEY=key, CONTROL_PLANE_TUNNEL_ID=tunnel,
               MCP_SERVER_URL="http://127.0.0.1:8765/mcp")
    return subprocess.call([runtime, "run"], env=env)


if __name__ == "__main__":
    sys.exit(main())
