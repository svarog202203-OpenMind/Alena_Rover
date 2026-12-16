"""Loopback stand-ins for the toy's TCP control and MJPEG endpoints."""
import unittest
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, HTTPServer
from io import BytesIO
from socketserver import BaseRequestHandler, TCPServer

from PIL import Image

from camera import view
from rover import Pose
from toy import Toy, read_frame


class Recorder(BaseRequestHandler):
    def handle(self):
        self.request.settimeout(2)
        with self.request.makefile("rb") as stream:
            self.server.received = stream.read()


class Video(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
        self.end_headers()
        self.wfile.write(b"--frame\r\nContent-Type: image/jpeg\r\n\r\n")
        self.wfile.write(self.server.frame + b"\r\n--frame\r\n")


class Fragmented(BytesIO):
    def read1(self, size):
        return self.read(1)


class ToyTests(unittest.TestCase):
    def test_control(self):
        with TCPServer(("127.0.0.1", 0), Recorder) as server, ThreadPoolExecutor(1) as pool:
            server.timeout = 2
            pending = pool.submit(server.handle_request)
            Toy(*server.server_address).pulse("forward", 30)
            pending.result(timeout=4)
            self.assertEqual(server.received, b"t1112130102030")

    def test_bounds_before_connection(self):
        for action, duration in [("forward", 401), ("up", 0), ("unknown", 100)]:
            with self.assertRaises(ValueError):
                Toy("127.0.0.1").pulse(action, duration)

    def test_video(self):
        jpeg = BytesIO()
        Image.open(BytesIO(view(Pose()))).save(jpeg, "JPEG")
        with HTTPServer(("127.0.0.1", 0), Video) as server, ThreadPoolExecutor(1) as pool:
            server.timeout = 2
            server.frame = jpeg.getvalue()
            pending = pool.submit(server.handle_request)
            host, port = server.server_address
            self.assertEqual(Toy(host, video_port=port).snapshot(), server.frame)
            pending.result(timeout=4)
        self.assertEqual(read_frame(Fragmented(b"header" + jpeg.getvalue())), jpeg.getvalue())

    def test_disconnect(self):
        with self.assertRaises(EOFError):
            read_frame(BytesIO(b"header\xff\xd8truncated"))

    def test_visibility(self):
        green = (20, 151, 91)
        for pose, visible in [(Pose(1, 1, 1), True), (Pose(1, 3, 1), False),
                              (Pose(1, 1, 3), False)]:
            with Image.open(BytesIO(view(pose))) as frame:
                self.assertEqual(frame.size, (640, 480))
                self.assertEqual(green in {color for _, color in frame.getcolors()}, visible)
