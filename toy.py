"""Experimental I-Spy client. Explicit use only, independent of the MCP simulator."""
import http.client
import socket
import time
from io import BytesIO
from threading import Lock

from PIL import Image

# TankRemote protocol hypothesis. Each pair selects a motor and its state.
COMMANDS = {
    "forward": b"112130", "back": b"122230",
    "left": b"122130", "right": b"112230",
    "up": b"102031", "down": b"102032",
}
STOP = b"102030"


class Toy:
    def __init__(self, host: str, control_port=8150, video_port=8196):
        self.host = host
        self.control_port = control_port
        self.video_port = video_port
        self.lock = Lock()

    def pulse(self, action: str, milliseconds: int = 150):
        """One short manual command. A lost connection can prevent stop delivery."""
        if action not in COMMANDS or type(milliseconds) is not int or not 1 <= milliseconds <= 400:
            raise ValueError("Expected a known motion and 1..400 ms")
        if not self.lock.acquire(blocking=False):
            raise RuntimeError("Motion already in progress")
        try:
            with socket.create_connection((self.host, self.control_port), timeout=1) as sock:
                sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                sock.sendall(b"t1")
                try:
                    deadline = time.monotonic() + milliseconds / 1000
                    while time.monotonic() < deadline:
                        sock.sendall(COMMANDS[action])
                        time.sleep(max(0, min(0.1, deadline - time.monotonic())))
                finally:
                    sock.sendall(STOP)
        finally:
            self.lock.release()

    def snapshot(self) -> bytes:
        """Read a single JPEG from the HTTP MJPEG stream."""
        connection = http.client.HTTPConnection(self.host, self.video_port, timeout=2)
        try:
            connection.request("GET", "/")
            with connection.getresponse() as response:
                if response.status != 200:
                    raise OSError(f"Camera returned HTTP {response.status}")
                return read_frame(response)
        finally:
            connection.close()


def read_frame(stream) -> bytes:
    return next(frames(stream))


def frames(stream):
    """Preserve unread bytes when one HTTP read contains several JPEGs."""
    data = bytearray()
    deadline = time.monotonic() + 3
    while len(data) < 2_097_152 and time.monotonic() < deadline:
        chunk = stream.read1(8192)
        if not chunk:
            raise EOFError("Camera closed before a complete JPEG arrived")
        data.extend(chunk)
        while True:
            start = data.find(b"\xff\xd8")
            if start < 0:
                break
            end = data.find(b"\xff\xd9", start + 2)
            if end < 0:
                break
            frame = bytes(data[start:end + 2])
            with Image.open(BytesIO(frame)) as image:
                if image.format != "JPEG" or image.width * image.height > 4_000_000:
                    raise ValueError("Unexpected frame format or dimensions")
                image.load()
            del data[:end + 2]
            yield frame
            deadline = time.monotonic() + 3
    raise ValueError("Camera frame exceeded time or size limit")


if __name__ == "__main__":
    import argparse
    from pathlib import Path

    parser = argparse.ArgumentParser(description="Capture one toy camera frame without moving.")
    parser.add_argument("host", help="Toy address on your local Wi-Fi")
    parser.add_argument("output", type=Path, help="New .jpg file")
    args = parser.parse_args()
    jpeg = Toy(args.host).snapshot()
    with args.output.open("xb") as output:
        output.write(jpeg)
    print(f"Saved {len(jpeg)} bytes to {args.output}")
