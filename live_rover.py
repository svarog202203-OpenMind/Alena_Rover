r"""Local hardware bridge. Run without options to test the camera only.

Windows PowerShell from the repository with dependencies installed:
  .\.venv\Scripts\python.exe live_rover.py
  codex mcp add alena-live -- (Resolve-Path .\.venv\Scripts\python.exe).Path (Resolve-Path .\live_rover.py).Path --stdio
  codex mcp remove alena-live

Close the phone app first. Keep internet on Ethernet or another adapter.
The I-Spy protocol is unverified. Lift tracks for commissioning and keep
the power switch accessible. Losing Wi-Fi can prevent the stop packet.
Calling observe_live sends a camera image to the MCP client/model.
"""
import argparse
import subprocess
import sys
import threading
import time
from typing import Literal

from mcp.server.fastmcp import FastMCP, Image
from mcp.types import ToolAnnotations
from toy import Toy

rover = Toy("192.168.29.1")
server = FastMCP("Alena Live")
busy = threading.Lock()
Motion = Literal["forward", "back", "left", "right"]


def confirm(action):
    result = subprocess.run([sys.executable, __file__, "--prompt", action],
                            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                            timeout=18, check=False)
    return result.returncode == 0


def prompt(action):
    import tkinter as tk
    root = tk.Tk()
    approved = False

    def accept():
        nonlocal approved
        approved = True
        root.destroy()

    try:
        root.title("Alena Rover")
        root.attributes("-topmost", True)
        tk.Label(root, padx=24, pady=16, text=(
            f"Реальный танк • {action} • 100 мс\n"
            "Для первого теста вывесьте гусеницы.\n"
            "При потере связи моторы могут не остановиться.\n"
            "Держите выключатель под рукой.")).pack()
        cancel = tk.Button(root, text="Отмена", command=root.destroy)
        cancel.pack(pady=5)
        cancel.focus_set()
        tk.Button(root, text="Разрешить один импульс", command=accept).pack(pady=10)
        root.bind("<Escape>", lambda event: root.destroy())
        root.after(15000, root.destroy)
        root.mainloop()
    finally:
        try:
            root.destroy()
        except tk.TclError:
            pass
    return approved


@server.tool(annotations=ToolAnnotations(readOnlyHint=True))
def observe_live() -> Image:
    """Return one private JPEG from the physical tank on explicit request."""
    if not busy.acquire(False):
        raise RuntimeError("Rover busy")
    try:
        return Image(data=rover.snapshot(), format="jpeg")
    finally:
        busy.release()


@server.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=True,
                                         idempotentHint=False, openWorldHint=True))
def move_live(action: Motion) -> str:
    """Request one physical 100 ms pulse. Requires local approval. Never auto-retry."""
    if not busy.acquire(False):
        return "Busy. No motion sent."
    try:
        start = time.monotonic()
        if not confirm(action) or time.monotonic() - start > 16:
            return "Cancelled. No motion sent."
        start = time.monotonic()
        rover.snapshot()
        if time.monotonic() - start > 3:
            return "Camera too slow. No motion sent."
        try:
            rover.pulse(action, 100)
        except OSError:
            return "Link error. Check motors and switch off immediately. Do not retry."
        return "Pulse and STOP sent. Physical motion and stop unconfirmed. Check tracks."
    finally:
        busy.release()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Test camera or run local Codex bridge")
    parser.add_argument("--stdio", action="store_true")
    parser.add_argument("--prompt", choices=["forward", "back", "left", "right"],
                        help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.prompt:
        sys.exit(0 if prompt(args.prompt) else 1)
    if args.stdio:
        server.run(transport="stdio")
    else:
        import tempfile
        try:
            frame = rover.snapshot()
        except Exception as exc:
            raise SystemExit(f"Camera 192.168.29.1:8196 failed: {exc}. No motion sent.")
        with tempfile.NamedTemporaryFile(prefix="rover-", suffix=".jpg", delete=False) as out:
            out.write(frame)
        print(f"Camera OK. No motion sent. Local JPEG: {out.name}")
