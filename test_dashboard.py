import unittest
from concurrent.futures import ThreadPoolExecutor
from http.server import HTTPServer
from io import BytesIO
from unittest.mock import patch

from PIL import Image

from dashboard import Monitor
from test_toy import Video
from toy import Toy, frames


class DiagnosticTests(unittest.TestCase):
    def setUp(self):
        buffer = BytesIO()
        Image.new("RGB", (640, 480)).save(buffer, "JPEG")
        self.jpeg = buffer.getvalue()

    def test_adjacent_frames(self):
        stream = BytesIO(self.jpeg + b"\r\n--frame\r\n" + self.jpeg)
        camera = frames(stream)
        self.assertEqual(next(camera), self.jpeg)
        self.assertEqual(next(camera), self.jpeg)
        with self.assertRaises(EOFError):
            next(camera)

    def test_rate_drops_when_stale(self):
        monitor = Monitor()
        with patch("dashboard.time.monotonic", side_effect=[1, 1.5, 2, 6]):
            monitor.receive(self.jpeg)
            monitor.receive(self.jpeg)
            self.assertEqual(monitor.status()["fps"], 2)
            stale = monitor.status()
            self.assertEqual(stale["age"], 4.5)
            self.assertEqual(stale["fps"], 0)

    def test_camera_preserves_last_frame_on_disconnect(self):
        with HTTPServer(("127.0.0.1", 0), Video) as server, ThreadPoolExecutor(1) as pool:
            server.timeout = 2
            server.frame = self.jpeg
            pending = pool.submit(server.handle_request)
            monitor = Monitor(Toy("127.0.0.1", video_port=server.server_port))
            with self.assertRaises(EOFError):
                monitor.camera()
            pending.result(timeout=4)
            self.assertEqual(monitor.status()["size"], "640 × 480")
            self.assertEqual(monitor.status()["count"], 1)
