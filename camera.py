"""Render a 90 degree field of view using grid intersections."""
from io import BytesIO
from math import inf

from PIL import Image, ImageDraw

from rover import ROOM, VECTORS, Pose


def view(pose: Pose) -> bytes:
    width, height = 640, 480
    horizon = height // 2
    focal = width / 2
    image = Image.new("RGB", (width, height), "#dce6ed")
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, horizon, width, height), fill="#a4abb4")
    forward_x, forward_y = VECTORS[pose.heading]
    for column in range(width):
        offset = (column + 0.5 - focal) / focal
        dx = forward_x - offset * forward_y
        dy = forward_y + offset * forward_x
        delta_x = 1 / abs(dx) if dx else inf
        delta_y = 1 / abs(dy) if dy else inf
        next_x, next_y = delta_x / 2, delta_y / 2
        x, y = pose.x, pose.y
        while True:
            vertical = next_x < next_y
            if vertical:
                distance = next_x
                next_x += delta_x
                x += 1 if dx > 0 else -1
            else:
                distance = next_y
                next_y += delta_y
                y += 1 if dy > 0 else -1
            floor = int(horizon + focal * 0.35 / distance)
            if ROOM[y][x] == "#":
                top = int(horizon - focal * 0.65 / distance)
                shade = int((185 if vertical else 220) / (1 + distance * 0.16))
                draw.line((column, top, column, floor), fill=(shade-32, shade-14, shade))
                draw.point((column, floor), fill="#566477")
                break
            if ROOM[y][x] == "G":
                draw.line((column, floor, column, int(horizon + focal * 0.35 / min(next_x, next_y))),
                          fill="#14975b")
            draw.point((column, floor), fill="#818a96")
    output = BytesIO()
    image.save(output, "PNG")
    return output.getvalue()
