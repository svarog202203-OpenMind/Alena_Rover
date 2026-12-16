import unittest
from io import BytesIO

from PIL import Image

from rover import Simulator


class SimulatorTests(unittest.TestCase):
    def setUp(self):
        self.room = Simulator()

    def test_wall_and_stop(self):
        start = self.room.pose
        self.assertTrue(self.room.step("back")["blocked"])
        self.assertFalse(self.room.step("stop")["moving"])
        self.assertEqual(self.room.pose, start)

    def test_obstacle(self):
        self.room.step("right")
        for _ in range(3):
            self.room.step("forward")
        self.assertTrue(self.room.step("forward")["blocked"])
        self.assertEqual(self.room.pose.x, 4)

    def test_route(self):
        for _ in range(4):
            self.room.step("forward")
        self.room.step("right")
        for _ in range(6):
            result = self.room.step("forward")
        self.assertTrue(result["at_goal"])
        self.assertEqual(self.room.step("left")["heading"], "north")

    def test_map_changes(self):
        before = self.room.snapshot()
        Image.open(BytesIO(before)).verify()
        self.room.step("left")
        self.assertNotEqual(before, self.room.snapshot())

    def test_invalid_action(self):
        with self.assertRaises(ValueError):
            self.room.step("jump")
