"""Setup preferences and desktop integration, without Tk or real audio."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import setup_state as state


class Settings(unittest.TestCase):
    def test_roundtrip_preserves_profile(self):
        with tempfile.TemporaryDirectory() as d:
            old = Path(d)/"profile.json"
            old.write_text("unchanged")
            path = old.with_name("setup-v1.json")
            self.assertFalse(state.read(path)["done"])
            prefs = dict(state.DEFAULTS, mode="lite", source="alsa",
                         sink="pulse:bluez_output.00.1", done=True, voice=False)
            state.save(path, prefs)
            self.assertEqual(state.read(path), prefs)
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            self.assertEqual(old.read_text(), "unchanged")
            self.assertNotIn("mic_on", json.loads(path.read_text()))
            for bad in ({"mode":"reflash"}, {"source":"pulse:x;run"}, {"done":1},
                        {"sink":"pulse:bad.monitor"}, {"voice":"yes"}, {"history":["private"]}):
                with self.assertRaises(ValueError):
                    state.save(path, dict(prefs, **bad))
                self.assertEqual(state.read(path), prefs)
            for raw in (b"{", b"\xff", b"[]", b'{"voice":1}'):
                path.write_bytes(raw)
                self.assertEqual(state.read(path), state.DEFAULTS)

    def test_missing_device_is_not_defaulted(self):
        options = [("default", "По умолчанию"), ("pulse:s", "Динамик")]
        self.assertEqual(state.selection(options, "pulse:missing"), -1)
        self.assertEqual(state.selection(options, "pulse:s"), 1)
        self.assertEqual(state.selection(options, "default"), 0)

    @patch("setup_state.sp.Popen")
    @patch("setup_state.os.access", return_value=True)
    def test_only_desktop_settings_can_open(self, access, popen):
        self.assertFalse(state.open_panel("shell"))
        popen.assert_not_called()
        self.assertTrue(state.open_panel("bluetooth"))
        self.assertEqual(list(popen.call_args.args[0]), ["/usr/bin/blueman-manager"])
        self.assertFalse(popen.call_args.kwargs.get("shell"))
        access.return_value = False
        self.assertFalse(state.open_panel("audio"))

if __name__ == "__main__":
    unittest.main()
