import unittest
from unittest.mock import patch


class DemoTests(unittest.TestCase):
    def test_stop_requires_fresh_name_without_network(self):
        with patch("socket.socket.connect", side_effect=AssertionError("offline only")):
            from demo import run
            results = list(run(["Саймон", "Который час?", "стоп", "продолжай",
                                "Саймон, кто ты?"]))
        self.assertEqual([r[0] for r in results],
                         ["listening", "ok", "stopped", "no_wake", "ok"])
        self.assertIn("сейчас", results[1][1])
        self.assertEqual(results[3][1], "")
        self.assertIn("Саймон", results[4][1])
