import asyncio
import tempfile
import unittest
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from camera import view
from memory import Memory, crop_image
from rover import Pose
import server


class KnowledgeTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "база знаний" / "test.db"
        self.memory = Memory(self.path)
        self.pose = Pose()

    def test_delayed_answer_and_restart(self):
        question = self.memory.ask(self.pose, "place", "Где я?")
        other = Pose(1, 4)
        self.memory.travel(self.pose, other)
        self.memory.remember_object(self.pose, "Кружка", "У двери")
        self.memory.answer(question["question_id"], "Кухня", False)
        reopened = Memory(self.path)
        self.assertIsNone(reopened.locate(other))
        self.assertEqual(reopened.locate(self.pose), "Кухня")
        self.assertEqual(reopened.recall(other, "кружка")["observations"][0]["place"], "Кухня")
        with self.assertRaises(ValueError):
            reopened.answer(question["question_id"], "Другая", False)

    def test_edges(self):
        other = Pose(1, 4)
        self.memory.travel(self.pose, self.pose)
        self.memory.travel(self.pose, other)
        self.memory.travel(other, self.pose)
        graph = self.memory.recall(self.pose, "")
        self.assertEqual(len(graph["edges"]), 1)
        self.assertIsNone(graph["cm_per_edge"])

    def test_learned_path(self):
        target = Pose(1, 3)
        q = self.memory.ask(target, "place", "Где?")
        self.memory.answer(q["question_id"], "Кухня", False)
        self.assertFalse(self.memory.route(self.pose, "кухня")["found"])
        middle = Pose(1, 4)
        self.memory.travel(self.pose, middle)
        self.memory.travel(middle, target)
        route = self.memory.route(self.pose, "Кухня")
        self.assertEqual(route["path"], ["1,5", "1,4", "1,3"])
        self.assertIsNone(route["cm"])
        self.assertEqual(Memory(self.path, 25).route(self.pose, "кухня")["cm"], 50)

    def test_subject_consent(self):
        question = self.memory.ask(self.pose, "person", "Кто это?", b"test")
        self.assertFalse(self.memory.answer(question["question_id"], "Тест", False)["saved"])
        self.assertFalse(self.memory.recall(self.pose, "")["people"])
        self.assertFalse(self.memory.pending)

    def test_profile_lifecycle(self):
        crop = crop_image(view(self.pose), [10, 20, 70, 90])
        self.assertEqual(Image.open(BytesIO(crop)).size, (60, 70))
        ids = []
        for _ in range(2):
            q = self.memory.ask(self.pose, "person", "Кто?", crop)
            ids.append(self.memory.answer(q["question_id"], "Тест", True)["id"])
        self.assertNotEqual(*ids)
        self.assertEqual(Memory(self.path).portrait(ids[0]), crop)
        self.memory.edit_person(ids[0], "Другое имя")
        self.assertEqual(len(self.memory.recall(self.pose, "Тест")["people"]), 1)
        self.memory.edit_person(ids[0], None)
        with self.assertRaises(ValueError):
            self.memory.portrait(ids[0])

    def test_expired(self):
        q = self.memory.ask(self.pose, "place", "Где?")
        with patch("memory.time.monotonic", return_value=float("inf")):
            with self.assertRaises(ValueError):
                self.memory.answer(q["question_id"], "Зал", False)
        self.assertFalse(self.memory.pending)

    def test_voice_off(self):
        self.assertEqual(asyncio.run(server.say("Привет")), {"text": "Привет", "spoken": False})
