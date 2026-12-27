import hashlib
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from installer import station, setup, voice

FW = "0.372.1.21.4818286074.20261030.136"
GOOD = b"yandex,station-lite2\0yandex,prune\0"

class InstallerTests(unittest.TestCase):
    def test_identify_and_reject_mismatch_even_manual(self):
        for requested in ("auto", "lite2"):
            self.assertEqual(station.identify(GOOD, FW, requested), "lite2")
            for dt, fw in ((b"yandex,prune\0", FW), (b"not-yandex,station-lite2", FW),
                           (GOOD, "unknown"), (b"amlogic\0", FW)):
                with self.assertRaises(ValueError):
                    station.identify(dt, fw, requested)
        with self.assertRaises(ValueError):
            station.identify(GOOD, FW, "max")

    def test_target_must_be_one_pinned_alias(self):
        for target in ("-Fconfig", "user@server", "a b", "a;id", "bad\n", ""):
            with self.assertRaises(ValueError):
                station.ssh(target, "true")
        command = station.ssh("my-speaker", "true")
        self.assertIn("StrictHostKeyChecking=yes", command)
        self.assertIn("BatchMode=yes", command)
        self.assertIn("ForwardAgent=no", command)

    def test_readonly_probe_fails_before_upload(self):
        with patch.object(station, "read", side_effect=[GOOD, FW.encode(), b"busy"]) as read:
            with self.assertRaises(ValueError):
                station.probe("speaker", "auto")
            self.assertEqual(read.call_count, 3)
            self.assertFalse(any("mktemp -d" in c.args[1] for c in read.call_args_list))

    def test_secret_is_separate_and_private(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "new"
            cfg = {"mode":"pc", "model":"lite2", "alias":"speaker"}
            value = os.urandom(20).hex()
            setup.save(root, cfg, value)
            self.assertEqual(root.stat().st_mode & 0o777, 0o700)
            self.assertEqual((root/"key").stat().st_mode & 0o777, 0o600)
            self.assertEqual((root/"key").read_text(), value)
            self.assertNotIn(value, (root/"config.json").read_text())
            with self.assertRaises(FileExistsError):
                setup.save(root, cfg, "")
            self.assertEqual((root/"key").read_text(), value)

    def test_assets_pinned_and_reject_escape(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "model.zip"
            with zipfile.ZipFile(path,"w") as z:
                z.writestr("vosk-model-small-ru-0.22/../../oops", b"bad")
            with self.assertRaises(ValueError):
                setup.verify(path, "0"*64)
            setup.verify(path, hashlib.sha256(path.read_bytes()).hexdigest())
            with self.assertRaises(ValueError):
                setup.extract(path, Path(tmp)/"model")
            self.assertFalse((Path(tmp)/"oops").exists())

    def test_server_only_service_and_no_interpolated_inputs(self):
        self.assertIsNone(setup.unit("pc"))
        unit = setup.unit("server")
        self.assertIn("Restart=on-failure", unit)
        self.assertIn("UMask=0077", unit)
        self.assertNotIn("Environment=", unit)
        self.assertNotIn("sudo", unit)
        with self.assertRaises(ValueError):
            setup.unit("wrong")

    def test_stop_stale_completion_echo_resume_and_timeout(self):
        s = voice.Conversation()
        self.assertIsNone(s.hear("привет", 0))
        self.assertEqual(s.hear("саймон", 1), "")
        turn = s.hear("расскажи о себе", 2)
        self.assertEqual(turn[1], "расскажи о себе")
        self.assertIsNone(s.hear("я саймон", 3))
        self.assertIsNone(s.hear("скажи слово стоп", 3))
        self.assertEqual(s.hear("стоп", 4), "stop")
        self.assertFalse(s.finish(turn, "late", 5))
        self.assertIsNone(s.hear("продолжай", 6))
        turn = s.hear("саймон который час", 7)
        self.assertTrue(s.finish(turn, "ответ", 9))
        self.assertEqual(s.hear("ещё", 12)[1], "ещё")
        s.cancel()
        self.assertIsNone(s.hear("ещё", 13))
        s.hear("саймон", 14)
        self.assertIsNone(s.hear("ещё", 20))

    def test_cancel_drops_state_on_disconnect_or_mute(self):
        s = voice.Conversation()
        turn = s.hear("саймон кто ты", 1)
        s.cancel()
        self.assertIsNone(s.hear("кто ты", 2))
        self.assertFalse(s.finish(turn, "late", 3))
        self.assertEqual(s.history, [])

    def test_offline_answer(self):
        answer = voice.answer("который час", (), None, "Europe/Moscow")
        self.assertTrue(answer)
        self.assertNotIn(":", answer)
        self.assertIn("Саймон", voice.answer("кто ты", (), None, "UTC"))
