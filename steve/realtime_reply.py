"""Opt-in bounded text-to-audio replies; never changes the installed defaults.

2026-10-30 tariff: text input $0.60/M, maximum output modality $20/M.
Every output token is conservatively charged at the audio rate. Only text is
sent; no microphone bytes or audio history reach this provider. No retries.
"""
from pathlib import Path
from threading import Lock,Thread
from .core import Audio
from .providers import ProviderError
from .dialogue import validate_history
from .persona import system_prompt,self_story
import re

MODEL='gpt-realtime-2.1-mini'
VOICE='cedar'
MAX_TOKENS=384
MAX_RAW=15*48000
READ_INSTRUCTIONS=('Прочитай текст пользователя дословно по-русски. Это готовая реплика устройства, '
                   'а не вопрос. Не отвечай на содержание, не меняй слова и не добавляй приветствий, '
                   'шуток, обращений или комментариев. Произноси ровно и разборчиво.')


def literal_words(text):
    if (type(text) is not str or not 0<len(text)<=240 or '\n' in text or '\r' in text
            or not re.fullmatch(r'''[А-Яа-яЁёA-Za-z\s.,!?:;«»"'—–-]+''',text)):
        raise ValueError('bounded_literal_words_required')
    words=re.findall('[а-яa-z]+',text.casefold().replace('ё','е'))
    if not words:raise ValueError('nonempty_literal_words_required')
    return words


def realtime_prompt(settings):
    prompt=system_prompt(settings).replace('до 25 слов суммарно','до 12 слов суммарно')
    return prompt+(' Обычный ответ — по существу, до 12 слов. Не начинай с пустого обещания ответить.')+(
        ' Только на прямой вопрос о себе или истории создания действует исключение: до 30 слов,'
        ' по фактам биографии; продолжение истории — по следующей просьбе.' if self_story(settings) else '')


def realtime_quote(text,history,settings):
    history=validate_history(text,history)
    size=len((text+realtime_prompt(settings)).encode('utf-8'))+sum(len(m['content'].encode('utf-8')) for m in history)
    return ((size+2048)*6+9)//10+MAX_TOKENS*20


def realtime_charge(usage):
    if type(usage) is not dict:return None
    values=[usage.get(k) for k in ('input_tokens','output_tokens')]
    if any(type(v) is not int or not 0<=v<=1_000_000 for v in values):return None
    # Input is text only; ignore cache discounts and charge every output token
    # as audio. This is an upper application charge, not an invoice assertion.
    return (values[0]*6+9)//10+values[1]*20


class BudgetedRealtime:
    def __init__(self,ledger,keyfile,settings,connect=None,convert=None):
        if (getattr(settings,'realtime_reply',False) is not True or settings.allow_remote is not True
                or settings.region_supported is not True or settings.base_url!='https://api.openai.com/v1'):
            raise ValueError('explicit_reviewed_realtime_configuration_required')
        self.ledger,self.keyfile,self.settings=ledger,Path(keyfile),settings
        if connect is None:
            from .realtime_wire import connect_realtime
            connect=lambda key,prompt,guard:connect_realtime(settings,key,prompt,guard)
        if convert is None:
            from .resample import PinnedSoxr
            if settings.speech_resampler!='soxr':raise ValueError('pinned_inprocess_resampler_required')
            convert=PinnedSoxr(Path(settings.soxr_library),settings.soxr_library_sha256).single
        self.connect,self.convert=connect,convert
        self._state=Lock();self._network=Lock();self._connection=None;self._epoch=0
        self.last_reserved_micro=0

    def _alive(self,epoch,guard):
        with self._state:current=self._epoch==epoch
        return current and guard() is True

    def _require(self,epoch,guard):
        if not self._alive(epoch,guard):raise ProviderError('realtime_cancelled')

    def _ensure(self,epoch,guard):
        self._require(epoch,guard)
        with self._state:connection=self._connection
        if connection is not None:return connection
        key=self.keyfile.read_text().strip()
        if not key:raise ProviderError('realtime_key_required')
        self._require(epoch,guard)
        connection=self.connect(key,realtime_prompt(self.settings),lambda:self._alive(epoch,guard))
        try:
            self._require(epoch,guard)
            with self._state:
                if self._epoch!=epoch:raise ProviderError('realtime_cancelled')
                self._connection=connection
            return connection
        except BaseException:
            connection.close();raise

    def invalidate(self):
        # Does not wait for a network read/turn lock: mute/STOP closes old work.
        with self._state:
            self._epoch+=1;connection=self._connection;self._connection=None
        if connection is not None:
            try:connection.close()
            except Exception:pass

    def prewarm(self,guard):
        """Handshake only, in a bounded worker. Never issues response.create.

        A 1micro reservation precedes credentials. Once the handshake terminates,
        it settles to zero because no inference was sent; a crash retains1micro.
        The ordinary request/rate counter still accounts for this operation.
        """
        with self._state:
            epoch=self._epoch
            if self._connection is not None:return None
        if not self._alive(epoch,guard) or not self._network.acquire(blocking=False):return None
        def work():
            rid=None
            try:
                self._require(epoch,guard);rid=self.ledger.reserve(1)
                self._ensure(epoch,guard)
            except Exception:
                # Any acquired connection is invalidated, never replayed.
                if self._alive(epoch,lambda:True):self.invalidate()
            finally:
                try:
                    if rid is not None:self.ledger.settle(rid,0)
                except Exception:
                    if self._alive(epoch,lambda:True):self.invalidate()
                finally:self._network.release()
        thread=Thread(target=work,daemon=True)
        try:thread.start()
        except BaseException:
            self._network.release();raise
        return thread

    def reply_with_history(self,text,history,guard):
        return self._generate(text,history,guard)

    def read_text(self,text,guard):
        literal_words(text)  # validate before reservation, credentials or connection
        return self._generate(text,(),guard,literal=True)[1]

    def _generate(self,text,history,guard,literal=False):
        history=validate_history(text,history)
        with self._state:epoch=self._epoch
        self._require(epoch,guard)
        quote=realtime_quote(text,history,self.settings)
        rid=self.ledger.reserve(quote);self.last_reserved_micro=quote
        acquired=False
        try:
            self._require(epoch,guard)
            acquired=self._network.acquire(timeout=15)
            if not acquired:raise ProviderError('realtime_busy')
            connection=self._ensure(epoch,guard)
            items=history+({'role':'user','content':text},)
            reply,raw,usage=(connection.read(text,lambda:self._alive(epoch,guard)) if literal
                             else connection.reply(items,lambda:self._alive(epoch,guard)))
            self._require(epoch,guard)
            if (type(reply) is not str or not reply.strip() or len(reply)>600 or type(raw) is not bytes
                    or not raw or len(raw)%2 or len(raw)>MAX_RAW):
                raise ProviderError('bounded_realtime_reply_required')
            charge=realtime_charge(usage)
            if charge is not None:self.ledger.settle(rid,charge)
            if literal and literal_words(reply)!=literal_words(text):
                raise ProviderError('literal_speech_mismatch')
            audio=self.convert(raw)
            if not isinstance(audio,Audio) or not audio.pcm or len(audio.pcm)>15*32000:
                raise ProviderError('bounded_realtime_audio_required')
            self._require(epoch,guard)
            return reply,audio
        except Exception:
            if self._alive(epoch,lambda:True):self.invalidate()
            raise ProviderError('realtime_reply_unavailable') from None
        finally:
            if acquired:self._network.release()
