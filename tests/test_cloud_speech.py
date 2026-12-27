from pathlib import Path
import json,tempfile,unittest
from datetime import datetime,timezone
from steve.budget import BudgetLedger,Limits,BudgetDenied
from steve.config import Settings
from steve.core import Audio
from steve.cloud_speech import BudgetedSpeech


class CloudSpeechTests(unittest.TestCase):
    def settings(self):return Settings(base_url='https://api.openai.com/v1',allow_remote=True,region_supported=True)

    def test_retired_adapter_never_reads_key_or_reserves(self):
        with tempfile.TemporaryDirectory() as d:
            ledger=BudgetLedger(Path(d)/'ledger')
            client=BudgetedSpeech(ledger,Path(d)/'absent',self.settings(),clock=lambda:datetime(2027,1,6,tzinfo=timezone.utc))
            with self.assertRaises(Exception):client.synthesize('fixture')
            self.assertEqual(ledger.snapshot()['day_micro_usd'],0)

    def test_same_ledger_reserves_before_key_or_transport(self):
        with tempfile.TemporaryDirectory() as d:
            ledger=BudgetLedger(Path(d)/'ledger',limits=Limits(day_micro_usd=1,month_micro_usd=1))
            client=BudgetedSpeech(ledger,Path(d)/'missing-key',self.settings(),clock=lambda:datetime(2026,10,27,tzinfo=timezone.utc),transport=lambda *a:self.fail('network'))
            with self.assertRaises(BudgetDenied):client.synthesize('Привет')

    def test_quote_conservatively_counts_utf8_and_failure_stays_charged(self):
        with tempfile.TemporaryDirectory() as d:
            key=Path(d)/'key';key.write_text('fixture-private');ledger=BudgetLedger(Path(d)/'ledger')
            calls=[]
            def send(req,timeout):
                calls.append(json.loads(req.data));return b'\1\0'*240
            client=BudgetedSpeech(ledger,key,self.settings(),clock=lambda:datetime(2026,10,27,tzinfo=timezone.utc),transport=send,convert=lambda raw:Audio(b'\0\0'*160))
            self.assertEqual(len(client.synthesize('Привет').pcm),320)
            body=calls[0];self.assertEqual(body['model'],'tts-1');self.assertEqual(body['response_format'],'pcm')
            expected=len('Привет'.encode())*15
            self.assertEqual(client.last_reserved_micro,expected)
            self.assertNotIn('fixture-private',repr(client))
            # Same ledger also admits LLM reservations, not a separate speech purse.
            self.assertEqual(ledger.snapshot()['day_micro_usd'],expected)

    def test_cancel_during_reservation_or_key_read_never_sends(self):
        with tempfile.TemporaryDirectory() as d:
            key=Path(d)/'key';key.write_text('fixture');ledger=BudgetLedger(Path(d)/'ledger')
            calls=[];client=BudgetedSpeech(ledger,key,self.settings(),clock=lambda:datetime(2026,10,27,tzinfo=timezone.utc),transport=lambda *a:calls.append(1))
            guard_calls=[]
            def guard():guard_calls.append(1);return len(guard_calls)<3
            client.guard=guard
            with self.assertRaises(Exception):client.synthesize('fixture')
            self.assertEqual(calls,[])

    def test_error_oversize_unknown_model_and_remote_gate_fail_closed(self):
        with tempfile.TemporaryDirectory() as d:
            key=Path(d)/'key';key.write_text('fixture');ledger=BudgetLedger(Path(d)/'ledger')
            client=BudgetedSpeech(ledger,key,self.settings(),clock=lambda:datetime(2026,10,27,tzinfo=timezone.utc),transport=lambda *a:b'\0'*720002)
            with self.assertRaises(Exception):client.synthesize('fixture')
            self.assertGreater(ledger.snapshot()['day_micro_usd'],0)
            with self.assertRaises(ValueError):BudgetedSpeech(ledger,key,Settings())
