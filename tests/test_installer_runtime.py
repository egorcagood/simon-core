from concurrent.futures import Future
from pathlib import Path
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch
from installer import runtime, setup, station


class InstallerRuntimeTests(unittest.TestCase):
    def test_native_uses_only_mic_two_and_drops_short_reads(self):
        if not sys.platform.startswith("linux"):
            self.skipTest("needs Linux evdev headers")
        repo = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as d:
            exe = str(Path(d)/"audio")
            subprocess.run(["cc","-std=c11","-Wall","-Wextra","-Werror","-Wno-unused-function",
                            "-I",str(repo/"device"),str(repo/"tests/native/simon_audio.c"),
                            "-lm","-o",exe],check=True)
            subprocess.run([exe],check=True,timeout=4)

    def test_key_never_in_environment_or_command_and_api_is_opt_in(self):
        value = os.urandom(24).hex()
        self.assertIsNone(runtime.provider_for(""))
        api = runtime.provider_for(value)
        request = []
        def local(req, timeout):
            request.append(req)
            return json.dumps({"choices":[{"message":{"content":"Тест."}}]}).encode()
        api._transport = local
        self.assertEqual(api.reply("Привет"),"Тест.")
        self.assertEqual(request[0].get_header("Authorization"), "Bearer "+value)
        self.assertNotIn(value,repr(os.environ))
        self.assertNotIn(value,repr(station.ssh("speaker","true")))
        self.assertNotIn(value,request[0].data.decode())

    def test_install_rollback_failed_server_start(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)/"instance"
            service = Path(tmp)/"unit"
            keep = Path(tmp)/"unrelated"
            keep.write_text("untouched")
            def controller(*args):
                if "enable" in args:
                    raise RuntimeError
            with (patch.object(setup,"ROOT",root),patch.object(setup,"SERVICE",service),
                  patch.object(setup,"manager",controller),
                  patch.object(setup,"assets",lambda folder:(folder/"libvosk.so").write_bytes(b"test")),
                  patch.object(setup,"compile_agent",return_value="test"),
                  patch("installer.voice.Recognizer"),patch("installer.voice.synth")):
                with self.assertRaises(RuntimeError):
                    setup.install({"mode":"server","model":"lite2"},"")
            self.assertFalse(root.exists())
            self.assertFalse(service.exists())
            self.assertEqual(keep.read_text(),"untouched")

    def test_silent_audio_keeps_link_alive_and_ends_exactly_once(self):
        p=Mock()
        p.stdin=io.BytesIO()
        link=runtime.Link(p)
        with patch("installer.runtime.select.select",return_value=([],[True],[])):
            link.write(bytes(3840))
            link.write(b"")
            link.write(b"")
        self.assertEqual(p.stdin.getvalue(), b"P"+bytes(3840)+b"E")

    def test_session_stop_during_playback_mute_and_fresh_name(self):
        link, rec, pool = Mock(), Mock(), Mock()
        data = bytes(641)
        link.read.side_effect = [data]*5+[b"\1"+bytes(640)]+[data]*3+[EOFError()]
        rec.feed.side_effect = ["саймон время",None,"стоп","продолжай","саймон время",
                                "продолжай","саймон","который час"]
        def generate(*args):
            f=Future()
            f.set_result(("clock",bytes(3840*10)))
            return f
        pool.submit.side_effect=generate
        with (patch("installer.runtime.time.monotonic",side_effect=range(10,100)),
              patch("installer.runtime.ready") as ready, self.assertRaises(EOFError)):
            runtime.session(link,rec,None,"UTC",pool)
        self.assertEqual([len(c.args[0]) for c in link.write.call_args_list],
                         [3840,3840,0,0,3840,0,0,3840,3840])
        self.assertEqual(rec.feed.call_count,8)
        self.assertEqual(pool.submit.call_count,3)
        ready.assert_called_once()
        for job in pool.submit.call_args_list:
            self.assertFalse(job.args[-1]())

    def test_changed_binary_never_sent(self):
        with patch.object(station,"probe",return_value=("lite2","test")), \
             patch("subprocess.Popen") as proc, self.assertRaises(ValueError):
            station.launch("speaker","lite2",b"invalid","0"*64)
        proc.assert_not_called()
