"""Exact expense questions: local ledger, no LLM call or new credentials.

The ordinary speech layer still charges approved TTS and may refuse at the cap.
This is conservative Simon-only accounting, never a provider bill or balance.
"""
import re
from .budget import BudgetedLLM, BudgetDenied
from .dialogue import validate_history


# Fixed public vocabulary only. 0 masks every unknown word, including names.
_WORDS=('сколько','потрачено','потрачены','затрачено','денег','деньги','расходы',
        'бюджет','баланс','лимит','лимиты','потратили','потратил','потратила',
        'мы','я','ты','сегодня','месяц','на','апи','покажи','отчёт','о','за','всего')


def usage_diagnostic(text):
    words=re.findall(r'\w+',text.casefold())
    codes=[_WORDS.index(word)+1 if word in _WORDS else 0 for word in words[:32]]
    return {'version':1,'words':len(words),'codes':codes,'unknown':codes.count(0)}


def usage_command(text, name):
    if not isinstance(text,str) or len(text)>200 or any(c in text for c in '[]()'):return False
    command=' '.join(re.sub(r'[^\w]+',' ',text.casefold()).split())
    names={name.casefold()}
    if name=='Саймон':names.add('сайман')
    first,_,rest=command.partition(' ')
    if first in names:command=rest
    if command.endswith(' пожалуйста'):command=command[:-11]
    return command in {'бюджет','расходы','отчёт о расходах','отчет о расходах',
                       'сколько потрачено','сколько денег потрачено','сколько потрачено на апи',
                       'сколько мы потратили','сколько денег потратили','сколько потратили',
                       'какие расходы на апи','покажи расходы','сколько осталось бюджета'}


def usage_text(snapshot, day_limit, month_limit):
    values=[snapshot.get('day_micro_usd'),snapshot.get('month_micro_usd'),day_limit,month_limit]
    if any(type(v) is not int or not 0<=v<=1_000_000_000 for v in values):
        raise ValueError('invalid_usage_snapshot')
    def cents(micro):
        hundredths=(micro+99)//100
        return f'{hundredths//100},{hundredths%100:02d}'
    day,month=values[:2]
    return (f'До этого ответа сегодня учтено {cents(day)} цента из {cents(day_limit)}, '
            f'за месяц — {cents(month)} из {cents(month_limit)} центов. '
            'Это учёт Саймона с запасом, не счёт провайдера.')


class UsageAwareLLM(BudgetedLLM):
    """Preserves the real budgeted type/role path used by SpeechSession."""
    def __init__(self, wrapped, diagnostic=None):
        if not isinstance(wrapped,BudgetedLLM):raise ValueError('budgeted_client_required')
        super().__init__(wrapped.ledger,wrapped.factory,wrapped.settings)
        self.guard=wrapped.guard
        if diagnostic is not None and not callable(diagnostic):raise ValueError('diagnostic_callback_required')
        self.diagnostic=diagnostic

    def iter_reply_with_history(self,text,history=()):
        self.last_usage={};self._require_allowed()
        try:history=validate_history(text,history)
        except ValueError:raise BudgetDenied('invalid_bounded_context') from None
        matched=usage_command(text,self.settings.assistant_name)
        if self.diagnostic is not None:
            try:self.diagnostic({**usage_diagnostic(text),'matched':matched})
            except Exception:pass
        if matched:
            limits=self.ledger.limits
            report=usage_text(self.ledger.snapshot(),limits.day_micro_usd,limits.month_micro_usd)
            self._require_allowed();yield report
        else:yield from super().iter_reply_with_history(text,history)

    def reply_with_history(self,text,history):
        self.last_usage={}
        self._require_allowed()
        try:history=validate_history(text,history)
        except ValueError:raise BudgetDenied('invalid_bounded_context') from None
        matched=usage_command(text,self.settings.assistant_name)
        if self.diagnostic is not None:
            try:self.diagnostic({**usage_diagnostic(text),'matched':matched})
            except Exception:pass  # numeric diagnostics must not interrupt speech
        if not matched:
            return super().reply_with_history(text,history)
        limits=self.ledger.limits
        report=usage_text(self.ledger.snapshot(),limits.day_micro_usd,limits.month_micro_usd)
        self._require_allowed()
        return report
