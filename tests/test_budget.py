from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
import tempfile
import unittest

from steve.budget import BudgetDenied, BudgetLedger, BudgetedLLM, Limits, token_quote
from steve.config import Settings


class BudgetTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / 'budget.sqlite'
        self.now = [datetime(2026, 10, 27, 12, tzinfo=timezone.utc).timestamp()]

    def ledger(self, **kw):
        return BudgetLedger(self.path, limits=Limits(**kw), clock=lambda: self.now[0])

    def test_day_limit_survives_restart_and_failure(self):
        b = self.ledger(day_micro_usd=100, month_micro_usd=300)
        b.reserve(60)
        with self.assertRaises(BudgetDenied):
            self.ledger(day_micro_usd=100, month_micro_usd=300).reserve(41)
        self.assertEqual(b.snapshot()['day_micro_usd'], 60)

    def test_month_limit_survives_moscow_day_boundary(self):
        b = self.ledger(day_micro_usd=100, month_micro_usd=110)
        self.now[0] = datetime(2026, 10, 27, 20, 59, tzinfo=timezone.utc).timestamp()
        b.reserve(70)
        self.now[0] += 120  # next Moscow day
        b.reserve(40)
        with self.assertRaises(BudgetDenied):
            b.reserve(1)
        self.assertEqual(b.snapshot()['day_micro_usd'], 40)
        self.assertEqual(b.snapshot()['month_micro_usd'], 110)

    def test_month_reset_does_not_reuse_previous_month(self):
        b = self.ledger(day_micro_usd=100, month_micro_usd=100)
        b.reserve(100)
        self.now[0] = datetime(2026, 11, 1, tzinfo=timezone.utc).timestamp()
        b.reserve(10)
        self.assertEqual(b.snapshot()['month_micro_usd'], 10)

    def test_request_count_and_sliding_minute_limit(self):
        b = self.ledger(requests_per_day=3, requests_per_minute=2)
        b.reserve(1); b.reserve(1)
        with self.assertRaises(BudgetDenied): b.reserve(1)
        self.now[0] += 61
        b.reserve(1)
        self.now[0] += 61
        with self.assertRaises(BudgetDenied): b.reserve(1)

    def test_concurrent_reservations_share_one_atomic_cap(self):
        self.ledger()
        def reserve(_):
            try:
                self.ledger(day_micro_usd=100, month_micro_usd=300, requests_per_minute=100).reserve(30)
                return True
            except BudgetDenied: return False
        with ThreadPoolExecutor(8) as pool:
            accepted = list(pool.map(reserve, range(12)))
        self.assertEqual(sum(accepted), 3)
        self.assertEqual(self.ledger().snapshot()['day_micro_usd'], 90)

    def test_settle_once_and_no_refund_without_complete_usage(self):
        b = self.ledger(); rid = b.reserve(100)
        b.settle(rid, 20)
        with self.assertRaises(BudgetDenied): b.settle(rid, 0)
        self.assertEqual(b.snapshot()['day_micro_usd'], 20)

    def test_unexpected_provider_cost_locks_future_requests(self):
        b = self.ledger(); rid = b.reserve(5)
        b.settle(rid, 6)
        with self.assertRaises(BudgetDenied): b.reserve(1)
        self.assertEqual(b.snapshot()['day_micro_usd'], 6)

    def test_clock_rollback_and_corrupt_database_fail_closed(self):
        b = self.ledger(); b.reserve(1)
        self.now[0] -= 100
        with self.assertRaises(BudgetDenied): b.reserve(1)
        bad = Path(self.tmp.name) / 'corrupt.sqlite'; bad.write_bytes(b'not a sqlite database')
        with self.assertRaises(BudgetDenied): BudgetLedger(bad)

    def test_no_client_creation_when_budget_denies(self):
        b = self.ledger(day_micro_usd=1, month_micro_usd=1)
        def forbidden(): self.fail('client/key accessed before budget')
        llm = BudgetedLLM(b, forbidden, Settings(llm='openai', model='gpt-6-luna'))
        with self.assertRaises(BudgetDenied): llm.reply('Саймон, привет')

    def test_timeout_and_missing_usage_keep_full_reserve(self):
        b = self.ledger()
        settings = Settings(llm='openai', model='gpt-6-luna')
        class Client:
            last_usage = {}
            def reply(self, text): return 'Ответ'
        c = Client(); c.settings = settings
        llm = BudgetedLLM(b, lambda: c, settings)
        llm.reply('Саймон, привет')
        quote = token_quote('Саймон, привет', settings)
        self.assertEqual(b.snapshot()['day_micro_usd'], quote)
        def fail(): raise TimeoutError('fixture')
        c.reply = lambda text: fail()
        with self.assertRaises(TimeoutError): llm.reply('Саймон, привет')
        self.assertEqual(b.snapshot()['day_micro_usd'], 2 * quote)

    def test_usage_refund_only_after_success_and_matching_model(self):
        b = self.ledger(); settings = Settings(llm='openai', model='gpt-6-luna')
        class Client:
            last_usage = {'prompt_tokens': 55, 'completion_tokens': 8}
            def reply(self, text): return 'Четыре'
        c = Client(); c.settings = settings
        llm = BudgetedLLM(b, lambda: c, settings)
        self.assertEqual(llm.reply('Саймон, два плюс два'), 'Четыре')
        self.assertEqual(b.snapshot()['day_micro_usd'], 10)  # round $0.0000095 up

    def test_unknown_model_and_oversized_input_never_access_key(self):
        b = self.ledger()
        def forbidden(): self.fail('client accessed')
        with self.assertRaises(BudgetDenied):
            BudgetedLLM(b, forbidden, Settings(llm='openai', model='other')).reply('Привет')
        with self.assertRaises(BudgetDenied):
            BudgetedLLM(b, forbidden, Settings(llm='openai', model='gpt-6-luna')).reply('я' * 4001)

    def test_database_is_private_and_contains_no_transcripts(self):
        b = self.ledger(); b.reserve(20)
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)
        self.assertNotIn('Саймон'.encode(), self.path.read_bytes())

    def test_cancellation_during_client_construction_never_sends(self):
        b=self.ledger();allowed=[True];sent=[]
        settings=Settings(llm='openai',model='gpt-6-luna')
        class Client:
            last_usage={}
            def reply(self,text):sent.append(text);return 'Ответ'
        client=Client();client.settings=settings
        def factory():allowed[0]=False;return client
        llm=BudgetedLLM(b,factory,settings);llm.guard=lambda:allowed[0]
        with self.assertRaises(BudgetDenied):llm.reply('Саймон, привет')
        self.assertEqual(sent,[])

    def test_cancellation_while_reserving_does_not_read_key(self):
        b=self.ledger();allowed=[True];reserve=b.reserve
        def cancel_after_reserve(quote):
            rid=reserve(quote);allowed[0]=False;return rid
        b.reserve=cancel_after_reserve
        settings=Settings(llm='openai',model='gpt-6-luna')
        def forbidden():self.fail('key accessed after mute')
        llm=BudgetedLLM(b,forbidden,settings);llm.guard=lambda:allowed[0]
        with self.assertRaises(BudgetDenied):llm.reply('Саймон, привет')


if __name__ == '__main__': unittest.main()
