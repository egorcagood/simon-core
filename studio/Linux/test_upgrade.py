"""Regression checks for a user upgrading a local installation. No real profile."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import engine
import profiles
import setup_state


class Upgrade(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.profile = self.root / "profile.json"
        self.audio = self.root / "setup-v1.json"
        self.old = {"persona":"Старый характер", "rules":[dict(
            phrase="мой сайт",kind="Сайт",target="https://example.org/",reply="Привет!",enabled=False)]}
        engine.write(self.profile, self.old)
        self.pref = dict(setup_state.DEFAULTS, sink="pulse:saved", done=True, voice=False)
        setup_state.save(self.audio, self.pref)

    def test_backup_before_reset_and_restore(self):
        other = self.root / "other"
        other.write_text("untouched")
        before = self.profile.read_bytes()
        snap = profiles.reset(self.profile)
        self.assertEqual(profiles.latest(self.profile), snap)
        self.assertEqual((snap/"profile.json").read_bytes(), before)
        self.assertEqual(snap.stat().st_mode & 0o777, 0o700)
        self.assertTrue(all(f.stat().st_mode & 0o777 == 0o600 for f in snap.iterdir()))
        self.assertEqual(engine.read(self.profile), engine.defaults())
        self.assertEqual(setup_state.read(self.audio), setup_state.DEFAULTS)
        self.assertFalse((snap/"other").exists())
        previous = profiles.restore(self.profile)
        self.assertEqual(profiles.latest(self.profile), snap)
        self.assertNotEqual(snap, previous)
        self.assertEqual(engine.read(self.profile), self.old)
        self.assertEqual(setup_state.read(self.audio), self.pref)
        self.assertEqual(other.read_text(),"untouched")

    def test_profile_only_and_repeat(self):
        self.audio.unlink()
        first = profiles.reset(self.profile)
        self.assertFalse((first/"setup-v1.json").exists())
        profiles.restore(self.profile)
        self.assertEqual(engine.read(self.profile), self.old)
        self.assertEqual(setup_state.read(self.audio), setup_state.DEFAULTS)
        second = profiles.reset(self.profile)
        self.assertTrue(first.exists())
        self.assertEqual(profiles.latest(self.profile), second)

    def test_bad_profile_preserved_but_never_restored(self):
        self.profile.write_bytes(b"{invalid")
        snap = profiles.reset(self.profile)
        self.assertEqual((snap/"profile.json").read_bytes(), b"{invalid")
        with self.assertRaises(ValueError):
            profiles.restore(self.profile)
        self.assertEqual(engine.read(self.profile), engine.defaults())

    def test_damaged_backup_rejected_before_change(self):
        backup = profiles.reset(self.profile)
        engine.write(backup/"profile.json", dict(self.old, persona="Changed after backup"))
        with self.assertRaises(ValueError):
            profiles.restore(self.profile)
        self.assertEqual(engine.read(self.profile), engine.defaults())

    def test_no_change_if_copy_fails(self):
        with patch.object(profiles,"snapshot",side_effect=OSError()), self.assertRaises(OSError):
            profiles.reset(self.profile)
        self.assertEqual(engine.read(self.profile), self.old)
        self.assertEqual(setup_state.read(self.audio), self.pref)

    def test_failed_second_write_rolls_back_first(self):
        before = self.profile.read_bytes()
        replace = profiles.os.replace
        def fail_second(file, dest):
            if Path(dest)==self.audio:
                raise OSError("failure")
            replace(file,dest)
        with patch.object(profiles.os,"replace",side_effect=fail_second), self.assertRaises(OSError):
            profiles.reset(self.profile)
        self.assertEqual(self.profile.read_bytes(), before)
        self.assertEqual(setup_state.read(self.audio), self.pref)

    def test_no_symlinks(self):
        external = self.root/"external"
        self.audio.rename(external)
        self.audio.symlink_to(external)
        with self.assertRaises((ValueError,OSError)):
            profiles.reset(self.profile)
        self.assertEqual(engine.read(self.profile), self.old)
        self.assertTrue(self.audio.is_symlink())
        self.assertEqual(setup_state.read(external), self.pref)

    def test_shape_validation(self):
        for rules in ("",{}, None, [None], [dict(self.old["rules"][0],target=22)],
                      [dict(self.old["rules"][0],phrase=False)], [dict(self.old["rules"][0],kind={})]):
            with self.subTest(rules=rules), self.assertRaises(ValueError):
                engine.validate(dict(self.old,rules=rules))


if __name__=="__main__":
    unittest.main()
