"""Indoor toy rover simulator. Coordinates grow east and south."""
from dataclasses import dataclass
from io import BytesIO
from threading import RLock
from typing import Literal

from PIL import Image, ImageDraw

Action = Literal["forward", "back", "left", "right", "stop"]
ROOM = (
    "#########",
    "#......G#",
    "#..##...#",
    "#.......#",
    "#....#..#",
    "#....#..#",
    "#########",
)
DIRECTIONS = ("north", "east", "south", "west")
VECTORS = ((0, -1), (1, 0), (0, 1), (-1, 0))


@dataclass(frozen=True)
class Pose:
    x: int = 1
    y: int = 5
    heading: int = 0


class Simulator:
    def __init__(self):
        self.pose = Pose()
        self.lock = RLock()

    def step(self, action: Action) -> dict:
        with self.lock:
            current = self.pose
            blocked = False
            if action in ("left", "right"):
                turn = 1 if action == "right" else -1
                self.pose = Pose(current.x, current.y, (current.heading + turn) % 4)
            elif action in ("forward", "back"):
                dx, dy = VECTORS[current.heading]
                sign = 1 if action == "forward" else -1
                x, y = current.x + dx * sign, current.y + dy * sign
                blocked = ROOM[y][x] == "#"
                if not blocked:
                    self.pose = Pose(x, y, current.heading)
            elif action != "stop":
                raise ValueError("Unknown action")
            pose = self.pose
            return {
                "mode": "simulation", "x": pose.x, "y": pose.y,
                "heading": DIRECTIONS[pose.heading], "blocked": blocked,
                "at_goal": ROOM[pose.y][pose.x] == "G", "moving": False,
            }

    def snapshot(self) -> bytes:
        with self.lock:
            pose = self.pose
        size = 56
        image = Image.new("RGB", (len(ROOM[0]) * size, len(ROOM) * size))
        draw = ImageDraw.Draw(image)
        colors = {"#": "#25354b", ".": "#edf3fa", "G": "#39c890"}
        for row, line in enumerate(ROOM):
            for column, cell in enumerate(line):
                x, y = column * size, row * size
                draw.rectangle((x, y, x + size - 1, y + size - 1),
                               fill=colors[cell], outline="#bdcbda")
        cx, cy = pose.x * size + size // 2, pose.y * size + size // 2
        dx, dy = VECTORS[pose.heading]
        draw.polygon([(cx + dx * a - dy * b, cy + dy * a + dx * b)
                      for a, b in [(22, 0), (-16, 16), (-10, 0), (-16, -16)]],
                     fill="#e44822")
        output = BytesIO()
        image.save(output, "PNG")
        return output.getvalue()
