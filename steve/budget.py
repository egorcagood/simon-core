"""Durable, conservative request reservations. Never stores speech or credentials.

Micro USD are integer millionths of one dollar. A reservation remains charged after
a crash, timeout or missing usage; only a successful complete report reduces it.
This limits this application's requests, not the provider's invoicing system.
"""
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
import math
from pathlib import Path
import sqlite3
import time
import uuid
from zoneinfo import ZoneInfo

from .config import Settings
from .persona import system_prompt


class BudgetDenied(RuntimeError):
    pass


@dataclass(frozen=True)
class Limits:
    day_micro_usd: int = 100_000
    month_micro_usd: int = 3_000_000
    requests_per_day: int = 100
    requests_per_minute: int = 10

    def __post_init__(self):
        for value in vars(self).values():
            if type(value) is not int or not 1 <= value <= 1_000_000_000:
                raise ValueError('invalid_budget_limit')


class BudgetLedger:
    def __init__(self, path: Path, limits=Limits(), clock=time.time):
        self.path, self.limits, self.clock = Path(path), limits, clock
        if self.path.is_symlink():
            raise BudgetDenied('budget_symlink_refused')
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with self._transaction() as db:
            db.execute('CREATE TABLE IF NOT EXISTS meta (id INTEGER PRIMARY KEY CHECK(id=1), last_ms INTEGER NOT NULL, locked INTEGER NOT NULL)')
            db.execute('INSERT OR IGNORE INTO meta VALUES (1, 0, 0)')
            db.execute('CREATE TABLE IF NOT EXISTS reservations (id TEXT PRIMARY KEY, ms INTEGER NOT NULL, day TEXT NOT NULL, month TEXT NOT NULL, charge INTEGER NOT NULL CHECK(charge>=0), reserved INTEGER NOT NULL, settled INTEGER NOT NULL DEFAULT 0)')

    @contextmanager
    def _transaction(self):
        db = None
        try:
            db = sqlite3.connect(self.path, timeout=5, isolation_level=None)
            self.path.chmod(0o600)
            db.execute('PRAGMA synchronous=FULL')
            db.execute('BEGIN IMMEDIATE')
            yield db
            db.execute('COMMIT')
        except (sqlite3.Error, OSError):
            raise BudgetDenied('budget_storage_unavailable') from None
        finally:
            if db is not None:
                db.close()  # rolls back an incomplete transaction

    def _period(self, db):
        now = self.clock()
        if type(now) not in (int, float) or not math.isfinite(now) or now < 0:
            raise BudgetDenied('budget_clock_invalid')
        ms = int(now * 1000)
        last, locked = db.execute('SELECT last_ms, locked FROM meta WHERE id=1').fetchone()
        if ms < last:
            raise BudgetDenied('budget_clock_rollback')
        date = datetime.fromtimestamp(now, ZoneInfo('Europe/Moscow'))
        return ms, date.strftime('%Y-%m-%d'), date.strftime('%Y-%m'), locked

    @staticmethod
    def _totals(db, day, month):
        day_charge, day_count = db.execute('SELECT COALESCE(SUM(charge),0),COUNT(*) FROM reservations WHERE day=?', (day,)).fetchone()
        month_charge = db.execute('SELECT COALESCE(SUM(charge),0) FROM reservations WHERE month=?', (month,)).fetchone()[0]
        return day_charge, month_charge, day_count

    def reserve(self, micro_usd: int) -> str:
        if type(micro_usd) is not int or not 1 <= micro_usd <= 1_000_000_000:
            raise BudgetDenied('invalid_reservation')
        with self._transaction() as db:
            ms, day, month, locked = self._period(db)
            spent_day, spent_month, count = self._totals(db, day, month)
            recent = db.execute('SELECT COUNT(*) FROM reservations WHERE ms>?', (ms - 60_000,)).fetchone()[0]
            if (locked or spent_day + micro_usd > self.limits.day_micro_usd
                    or spent_month + micro_usd > self.limits.month_micro_usd
                    or count >= self.limits.requests_per_day or recent >= self.limits.requests_per_minute):
                raise BudgetDenied('budget_or_rate_limit')
            rid = uuid.uuid4().hex
            db.execute('INSERT INTO reservations(id,ms,day,month,charge,reserved) VALUES(?,?,?,?,?,?)', (rid,ms,day,month,micro_usd,micro_usd))
            db.execute('UPDATE meta SET last_ms=? WHERE id=1', (ms,))
            return rid

    def settle(self, reservation: str, actual_micro_usd: int):
        if type(actual_micro_usd) is not int or not 0 <= actual_micro_usd <= 1_000_000_000:
            raise BudgetDenied('invalid_usage_cost')
        with self._transaction() as db:
            ms, _, _, _ = self._period(db)
            row = db.execute('SELECT reserved,settled FROM reservations WHERE id=?', (reservation,)).fetchone()
            if row is None or row[1]:
                raise BudgetDenied('reservation_not_pending')
            db.execute('UPDATE reservations SET charge=?,settled=1 WHERE id=?', (actual_micro_usd,reservation))
            db.execute('UPDATE meta SET last_ms=?,locked=MAX(locked,?) WHERE id=1', (ms,int(actual_micro_usd > row[0])))

    def snapshot(self):
        with self._transaction() as db:
            _, day, month, locked = self._period(db)
            spent_day, spent_month, count = self._totals(db, day, month)
            return {'day_micro_usd':spent_day,'month_micro_usd':spent_month,
                    'day_requests':count,'locked':bool(locked)}


def configured_ledger(path: Path, settings: Settings) -> BudgetLedger:
    # Same durable counters and rate guards for LLM, TTS and local usage report.
    return BudgetLedger(path,limits=Limits(day_micro_usd=settings.budget_day_micro_usd,
                                           month_micro_usd=settings.budget_month_micro_usd,
                                           requests_per_day=settings.budget_requests_per_day))


def _cost(input_tokens: int, output_tokens: int) -> int:
    # Official Standard GPT-6 Luna short-context tariff, checked 2026-10-27.
    # $0.10 / $0.50 per million tokens. Round conservatively UP to a micro-dollar.
    return (input_tokens * 100_000 + output_tokens * 500_000 + 999_999) // 1_000_000


def token_quote(text: str, settings: Settings) -> int:
    if (settings.model != 'gpt-6-luna' or settings.llm != 'openai'
            or not isinstance(text,str) or not text.strip() or len(text)>4000
            or settings.max_output_tokens > 128 or settings.reasoning_effort not in ('', 'none')):
        raise BudgetDenied('unpriced_or_unbounded_request')
    # Quote the same complete system prompt actually sent by OpenAIChat. The
    # extra allowance covers framing for at most4 history messages, not persona.
    upper_input = len(text.encode('utf-8')) + len(system_prompt(settings).encode('utf-8')) + 2048
    return _cost(upper_input, settings.max_output_tokens)


class BudgetedLLM:
    simulated = False

    def __init__(self, ledger: BudgetLedger, factory, settings: Settings):
        self.ledger, self.factory, self.settings = ledger, factory, settings
        self.last_usage = {}
        self.guard = lambda: True

    def _require_allowed(self):
        if self.guard() is not True:raise BudgetDenied('request_cancelled_before_send')

    def reply(self, text: str) -> str:
        return self.reply_with_history(text,())

    def iter_reply_with_history(self,text,history=()):
        from .dialogue import validate_history
        self.last_usage={};self._require_allowed()
        try:history=validate_history(text,history)
        except ValueError:raise BudgetDenied('invalid_bounded_context') from None
        quoted=text+''.join(m['content'] for m in history)
        rid=self.ledger.reserve(token_quote(quoted,self.settings));self._require_allowed()
        client=self.factory();self._require_allowed()
        if client.settings!=self.settings:raise BudgetDenied('budgeted_client_settings_changed')
        client.cancel_guard=self.guard
        output=client.iter_reply_with_history(text,history)
        try:
            for part in output:
                self._require_allowed();yield part
            self._require_allowed();usage=client.last_usage
            if isinstance(usage,dict) and all(type(usage.get(k)) is int and 0<=usage[k]<=1_000_000 for k in ('prompt_tokens','completion_tokens')):
                self.last_usage={k:usage[k] for k in ('prompt_tokens','completion_tokens')}
                self.ledger.settle(rid,_cost(usage['prompt_tokens'],usage['completion_tokens']))
        finally:
            close=getattr(output,'close',None)
            if close is not None:close()

    def reply_with_history(self,text,history):
        from .dialogue import validate_history
        self.last_usage = {}
        self._require_allowed()
        try:history=validate_history(text,history)
        except ValueError:raise BudgetDenied('invalid_bounded_context') from None
        quoted=text+''.join(m['content'] for m in history)
        rid = self.ledger.reserve(token_quote(quoted, self.settings))
        self._require_allowed()
        client = self.factory()  # key access/client construction AFTER reservation
        self._require_allowed()
        if client.settings != self.settings:
            raise BudgetDenied('budgeted_client_settings_changed')
        client.cancel_guard=self.guard
        # Snapshot validation above precedes key/client access and quotes every byte.
        result = client.reply_with_history(text,history) if history else client.reply(text)
        # No retry; exceptions retain the full reservation.
        usage = client.last_usage
        if (isinstance(usage,dict) and all(type(usage.get(k)) is int and 0 <= usage[k] <= 1_000_000
                                         for k in ('prompt_tokens','completion_tokens'))):
            self.last_usage = {k:usage[k] for k in ('prompt_tokens','completion_tokens')}
            self.ledger.settle(rid, _cost(usage['prompt_tokens'], usage['completion_tokens']))
        return result
