"""Loopback-only diagnostics. Never issues rover commands."""
import argparse
import asyncio
import base64
import http.client
import json
import socket
import time
import webbrowser
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
from pathlib import Path
from threading import Lock, Thread

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from PIL import Image

from toy import Toy, frames

MCP = "http://127.0.0.1:8765/mcp"


class Monitor:
    def __init__(self, toy=None):
        self.toy = toy
        self.lock = Lock()
        self.times = deque(maxlen=600)
        self.data = dict(source=toy.host if toy else "MCP · симулятор",
                         control="Проверка…", video="Ожидание кадра", count=0,
                         size="—", frame=None, retries=0, error="", connected=False)

    def update(self, **fields):
        with self.lock:
            self.data.update(fields)

    def receive(self, frame):
        with Image.open(BytesIO(frame)) as image:
            width, height = image.size
            mime = image.get_format_mimetype()
        encoded = base64.b64encode(frame).decode()
        with self.lock:
            self.times.append(time.monotonic())
            self.data.update(frame=f"data:{mime};base64,{encoded}", size=f"{width} × {height}",
                             video="Есть кадры", count=self.data["count"] + 1)

    def status(self):
        with self.lock:
            now = time.monotonic()
            age = now - self.times[-1] if self.times else None
            recent = [t for t in self.times if now - t < 3]
            fps = (len(recent) - 1) / (recent[-1] - recent[0]) if len(recent) > 1 else 0
            return dict(self.data, age=age, fps=round(fps, 1))

    def check_tcp(self):
        try:
            with socket.create_connection((self.toy.host, self.toy.control_port), timeout=2):
                self.update(control="TCP доступен", connected=True)
        except OSError as exc:
            self.update(control=f"TCP · {exc}", connected=False)

    def camera(self):
        connection = http.client.HTTPConnection(self.toy.host, self.toy.video_port, timeout=3)
        try:
            connection.request("GET", "/")
            with connection.getresponse() as response:
                if response.status != 200:
                    raise OSError(f"HTTP {response.status}")
                for jpeg in frames(response):
                    self.receive(jpeg)
        finally:
            connection.close()

    async def simulate(self):
        async with (
            httpx.AsyncClient(trust_env=False, timeout=4) as http,
            streamable_http_client(MCP, http_client=http) as (reader, writer, _),
            ClientSession(reader, writer) as session,
        ):
            await session.initialize()
            names = {tool.name for tool in (await session.list_tools()).tools}
            if not {"observe", "step"} <= names:
                raise RuntimeError("MCP: отсутствует observe или step")
            self.update(control="MCP · observe + step", connected=True)
            while True:
                result = await asyncio.wait_for(session.call_tool("observe", {}), 4)
                if result.isError:
                    raise RuntimeError(result.content[0].text)
                self.receive(base64.b64decode(result.content[0].data))
                await asyncio.sleep(0.5)

    def run(self):
        retries = 0
        while True:
            try:
                if self.toy:
                    self.camera()
                else:
                    asyncio.run(self.simulate())
            except Exception as exc:
                while isinstance(exc, BaseExceptionGroup):
                    exc = exc.exceptions[0]
                retries += 1
                if not self.toy:
                    self.update(control="MCP недоступен", connected=False)
                self.update(video="Переподключение", retries=retries,
                            error=f"{time.strftime('%H:%M:%S')} · {type(exc).__name__} {exc}")
                time.sleep(2)


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        port = self.server.server_port
        if self.headers.get("Host") not in (f"127.0.0.1:{port}", f"localhost:{port}"):
            self.send_error(403)
            return
        if self.path == "/":
            data = Path(__file__).with_name("dashboard.html").read_bytes()
            mime = "text/html; charset=utf-8"
        elif self.path == "/status":
            data = json.dumps(self.server.monitor.status()).encode()
            mime = "application/json"
        else:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--toy", metavar="HOST", help="Use a real camera and probe TCP once")
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()
    monitor = Monitor(Toy(args.toy) if args.toy else None)
    with ThreadingHTTPServer(("127.0.0.1", 8766), Handler) as server:
        server.monitor = monitor
        if monitor.toy:
            Thread(target=monitor.check_tcp, daemon=True).start()
        Thread(target=monitor.run, daemon=True).start()
        url = "http://127.0.0.1:8766/"
        print(url, flush=True)
        if not args.no_browser:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
