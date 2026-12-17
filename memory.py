"""Local knowledge for one simulated layout. No physical coordinates or sensor assumptions."""
import hashlib
import os
import sqlite3
import time
from collections import defaultdict, deque
from contextlib import contextmanager
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
from threading import RLock, Timer
from uuid import uuid4

from PIL import Image

from rover import DIRECTIONS, ROOM


def database_path():
    root = os.getenv("ALENA_ROVER_HOME")
    if not root:
        root = Path(os.getenv("LOCALAPPDATA") or Path.home()) / "AlenaRover"
    layout = hashlib.sha256("\n".join(ROOM).encode()).hexdigest()[:12]
    return Path(root).expanduser() / "simulation" / layout / "rover.db"


def point(pose):
    return f"{pose.x},{pose.y}"


def clean(text):
    text = " ".join(text.split())
    if not 1 <= len(text) <= 120:
        raise ValueError("Ожидается от 1 до 120 символов")
    return text


def timestamp():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def crop_image(frame, box):
    with Image.open(BytesIO(frame)) as image:
        left, top, right, bottom = box
        if not (0 <= left < right <= image.width and 0 <= top < bottom <= image.height):
            raise ValueError("Фрагмент выходит за границы кадра")
        output = BytesIO()
        image.crop(box).save(output, "PNG")
        return output.getvalue()


class Memory:
    def __init__(self, path, cell_cm=None):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        self.cell_cm = cell_cm
        self.pending = {}
        self.lock = RLock()
        with self.transaction() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS edges (
                    a TEXT, b TEXT, PRIMARY KEY(a,b)
                );
                CREATE TABLE IF NOT EXISTS places (
                    node TEXT PRIMARY KEY, name TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS objects (
                    id INTEGER PRIMARY KEY, name TEXT, node TEXT,
                    heading TEXT, detail TEXT, seen TEXT
                );
                CREATE TABLE IF NOT EXISTS people (
                    id TEXT PRIMARY KEY, name TEXT, sample BLOB, confirmed TEXT
                );
            """)

    @contextmanager
    def transaction(self):
        with self.lock:
            db = sqlite3.connect(self.path)
            db.row_factory = sqlite3.Row
            try:
                with db:
                    yield db
            finally:
                db.close()

    def travel(self, before, after):
        if point(before) != point(after):
            edge = sorted((point(before), point(after)))
            with self.transaction() as db:
                db.execute("INSERT OR IGNORE INTO edges VALUES (?,?)", edge)

    def locate(self, pose):
        with self.transaction() as db:
            row = db.execute("SELECT name FROM places WHERE node=?", (point(pose),)).fetchone()
            return row["name"] if row else None

    def remember_object(self, pose, name, detail):
        with self.transaction() as db:
            db.execute("INSERT INTO objects(name,node,heading,detail,seen) VALUES(?,?,?,?,?)",
                       (clean(name), point(pose), DIRECTIONS[pose.heading], clean(detail), timestamp()))

    def recall(self, pose, query):
        with self.transaction() as db:
            places = dict(db.execute("SELECT node,name FROM places"))
            edges = [list(row) for row in db.execute("SELECT a,b FROM edges ORDER BY a,b")]
            objects = db.execute("SELECT * FROM objects ORDER BY id DESC")
            matches = []
            for row in objects:
                item = dict(row, place=places.get(row["node"]))
                if query.casefold() in " ".join(str(v) for v in item.values()).casefold():
                    matches.append(item)
                if len(matches) == 30:
                    break
            people = [dict(row) for row in db.execute("SELECT id,name FROM people")
                      if query.casefold() in row["name"].casefold()]
            return dict(mode="simulation", here=point(pose), place=places.get(point(pose)),
                        heading=DIRECTIONS[pose.heading], places=places, edges=edges,
                        cells_per_edge=1, cm_per_edge=self.cell_cm, observations=matches, people=people)

    def route(self, pose, destination):
        """Shortest recorded path to any viewpoint with this confirmed place name."""
        target = clean(destination).casefold()
        with self.transaction() as db:
            targets = {node for node, name in db.execute("SELECT node,name FROM places")
                       if name.casefold() == target}
            neighbors = defaultdict(list)
            for a, b in db.execute("SELECT a,b FROM edges"):
                neighbors[a].append(b)
                neighbors[b].append(a)
        start = point(pose)
        previous = {start: None}
        pending = deque([start])
        while pending:
            node = pending.popleft()
            if node in targets:
                path = []
                while node is not None:
                    path.append(node)
                    node = previous[node]
                cells = len(path) - 1
                return dict(found=True, path=path[::-1], cells=cells,
                            cm=cells * self.cell_cm if self.cell_cm else None)
            for neighbor in neighbors[node]:
                if neighbor not in previous:
                    previous[neighbor] = node
                    pending.append(neighbor)
        return dict(found=False, reason="Нет подтверждённого маршрута")

    def expire(self):
        now = time.monotonic()
        self.pending = {key: value for key, value in self.pending.items() if value[0] > now}

    def ask(self, pose, kind, question, sample=None):
        with self.lock:
            self.expire()
            if kind not in ("place", "person") or (kind == "person") != (sample is not None):
                raise ValueError("Для человека нужен выбранный фрагмент кадра")
            if len(self.pending) >= 8:
                raise ValueError("Сначала ответьте на открытые вопросы или пропустите их")
            key = uuid4().hex
            self.pending[key] = (time.monotonic() + 180, kind, point(pose), sample)
            cleanup = Timer(180, self.clear_expired)
            cleanup.daemon = True
            cleanup.start()
            return {"question_id": key, "question": question, "expires_in_seconds": 180}

    def clear_expired(self):
        with self.lock:
            self.expire()

    def answer(self, key, name, consent):
        with self.lock:
            self.expire()
            if key not in self.pending:
                raise ValueError("Вопрос закрыт или истёк")
            _, kind, node, sample = self.pending[key]
            if not name.strip() or (kind == "person" and not consent):
                del self.pending[key]
                return {"saved": False}
            name = clean(name)
            with self.transaction() as db:
                if kind == "place":
                    db.execute("INSERT INTO places VALUES(?,?) ON CONFLICT(node) DO UPDATE SET name=excluded.name",
                               (node, name))
                else:
                    db.execute("INSERT INTO people VALUES(?,?,?,?)", (key, name, sample, timestamp()))
            del self.pending[key]
            return {"saved": True, "kind": kind, "id": key if kind == "person" else node, "name": name}

    def portrait(self, person_id):
        with self.transaction() as db:
            row = db.execute("SELECT sample FROM people WHERE id=?", (person_id,)).fetchone()
            if not row:
                raise ValueError("Профиль не найден")
            return row["sample"]

    def edit_person(self, person_id, name):
        with self.transaction() as db:
            if name is None:
                db.execute("PRAGMA secure_delete=ON")
                result = db.execute("DELETE FROM people WHERE id=?", (person_id,))
            else:
                result = db.execute("UPDATE people SET name=? WHERE id=?", (clean(name), person_id))
            return result.rowcount == 1
