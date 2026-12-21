import unittest
from unittest.mock import patch
import live_rover as live


class LiveTest(unittest.TestCase):
    def test_approval(self):
        with patch.object(live, "confirm", return_value=False) as approval, patch.object(live, "rover") as toy:
            live.move_live("forward")
            toy.snapshot.assert_not_called()
            toy.pulse.assert_not_called()
            approval.return_value = True
            toy.snapshot.side_effect = TimeoutError()
            with self.assertRaises(TimeoutError):
                live.move_live("left")
            toy.pulse.assert_not_called()
            toy.snapshot.side_effect = None
            live.move_live("right")
            toy.pulse.assert_called_once_with("right", 100)
            toy.pulse.side_effect = OSError()
            self.assertIn("switch off", live.move_live("back"))
            self.assertEqual(toy.pulse.call_count, 2)

    def test_busy(self):
        with live.busy, patch.object(live, "confirm") as approval:
            self.assertIn("Busy", live.move_live("forward"))
            approval.assert_not_called()
