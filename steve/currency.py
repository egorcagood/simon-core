"""Bounded public CBR facts. No credentials, free-form search, or user text in HTTP."""
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from zoneinfo import ZoneInfo
import re
import time
from threading import Lock, Thread
from queue import Queue, Empty
import urllib.request
import xml.etree.ElementTree as ET

ONES=('ноль','один','два','три','четыре','пять','шесть','семь','восемь','девять','десять','одиннадцать','двенадцать','тринадцать','четырнадцать','пятнадцать','шестнадцать','семнадцать','восемнадцать','девятнадцать')
TENS=('','','двадцать','тридцать','сорок','пятьдесят','шестьдесят','семьдесят','восемьдесят','девяносто')
HUNDREDS=('','сто','двести','триста','четыреста','пятьсот','шестьсот','семьсот','восемьсот','девятьсот')
MONTHS=('января','февраля','марта','апреля','мая','июня','июля','августа','сентября','октября','ноября','декабря')
FAILURE='Сейчас не удалось получить свежий курс. Попробуй чуть позже.'


def plural(n,forms):
    return forms[2] if 11<=n%100<=14 else forms[0] if n%10==1 else forms[1] if 2<=n%10<=4 else forms[2]


def number(n,feminine=False):
    if not 0<=n<1_000_000:raise ValueError('number_out_of_range')
    if n<20:return ('одна' if n==1 else 'две') if feminine and n in (1,2) else ONES[n]
    if n<100:return TENS[n//10]+(' '+number(n%10,feminine) if n%10 else '')
    if n<1000:return HUNDREDS[n//100]+(' '+number(n%100,feminine) if n%100 else '')
    k=n//1000
    return number(k,True)+' '+plural(k,('тысяча','тысячи','тысяч'))+(' '+number(n%1000,feminine) if n%1000 else '')


@dataclass(frozen=True)
class Request:
    code:str
    amount:Decimal=Decimal(1)
    exact:bool=False


@dataclass(frozen=True)
class Rates:
    day:date
    rates:dict


def parse_request(text):
    if type(text) is not str or len(text)>200:return None
    t=text.casefold().replace('ё','е').strip(' .,!?')
    t=re.sub(r'\s+',' ',t)
    t=re.sub(r'^(?:саймон|сайман)\b[ ,:]*','',t)
    t=re.sub(r'^пожалуйста | пожалуйста$','',t)
    t=re.sub(r'^скажи ','',t)
    if t.startswith('уточни '):t='точный '+t[len('уточни '):]
    exact=bool(re.match(r'^точн(?:о|ый) ',t))
    t=re.sub(r'^точн(?:о|ый) ','',t)
    unit=r'(евро|доллар(?:а|ов)?)'
    m=re.fullmatch(r'(?:(?:какой |сколько )?(?:сейчас )?курс |сколько стоит |почем )'+unit+r'(?: сейчас| сегодня)?',t)
    if m:return Request('EUR' if m[1]=='евро' else 'USD',exact=exact)
    amount=r'(\d{1,5}(?:[.,]\d{1,2})?|'+'|'.join(ONES[1:])+r'|одна|две|сто|тысяча)'
    m=re.fullmatch(r'(?:сколько(?: будет)? |переведи )?'+amount+' '+unit+r'(?: в рублях| в рубли)',t)
    if not m:return None
    words={v:Decimal(i) for i,v in enumerate(ONES)};words.update(одна=Decimal(1),две=Decimal(2),сто=Decimal(100),тысяча=Decimal(1000))
    a=words[m[1]] if m[1] in words else Decimal(m[1].replace(',','.'))
    if not 0<a<=10000:return None
    return Request('EUR' if m[2]=='евро' else 'USD',a,exact)


def parse_rates(raw,today):
    if type(raw) is not bytes or not 0<len(raw)<=65536 or b'<!' in raw:raise ValueError('invalid_feed')
    root=ET.fromstring(raw)
    if root.tag!='ValCurs':raise ValueError('invalid_feed')
    day=datetime.strptime(root.attrib['Date'],'%d.%m.%Y').date()
    if not 0<=(today-day).days<=7:raise ValueError('stale_or_future_feed')
    rates={}
    for row in root.findall('Valute'):
        code=row.findtext('CharCode')
        if code not in ('EUR','USD'):continue
        nominal=Decimal(row.findtext('Nominal','').replace(',','.'))
        value=Decimal(row.findtext('Value','').replace(',','.'))
        if (code in rates or not nominal.is_finite() or not value.is_finite()
                or nominal!=nominal.to_integral_value() or not 1<=nominal<=100000 or not 0<value<=1000000):raise ValueError('invalid_rate')
        rates[code]=value/nominal
    if set(rates)!={'EUR','USD'}:raise ValueError('missing_rates')
    return Rates(day,rates)


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):raise ValueError('unexpected_rate_redirect')


def fetch_cbr(day):
    url='https://www.cbr.ru/scripts/XML_daily.asp?date_req='+day.strftime('%d/%m/%Y')
    # Fixed public host, no proxy credentials, no transcript/query forwarding.
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
    with opener.open(url,timeout=2) as response:
        if response.status!=200:raise ValueError('rate_http_error')
        return response.read(65537)


class CurrencyFacts:
    def __init__(self,fetch=fetch_cbr,today=lambda:datetime.now(ZoneInfo('Europe/Moscow')).date(),clock=time.monotonic):
        self.fetch,self.today,self.clock=fetch,today,clock
        self._cached=None;self._fetched=0.;self._requested_day=None
        self.deadline_seconds=2.5
        self._fetch_lock=Lock();self._pending=None

    def _read(self,day,guard):
        # At most one detached public fetch per service. STOP never waits on DNS,
        # TLS or a stalled read; a stuck fetch cannot accumulate worker threads.
        with self._fetch_lock:
            if self._pending is not None:
                previous_day,queue,thread=self._pending
                if thread.is_alive():raise TimeoutError('rate_fetch_busy')
                self._pending=None
                if previous_day==day:
                    ok,value=queue.get_nowait()
                    if not ok:raise ValueError('rate_transport_failed')
                    return value
            queue=Queue(maxsize=1)
            def fetch():
                try:result=(True,self.fetch(day))
                except Exception:result=(False,None)
                queue.put_nowait(result)
            thread=Thread(target=fetch,daemon=True,name='public-cbr-fetch')
            self._pending=(day,queue,thread);thread.start()
        until=time.monotonic()+self.deadline_seconds
        while guard():
            remaining=until-time.monotonic()
            if remaining<=0:raise TimeoutError('rate_fetch_deadline')
            try:ok,value=queue.get(timeout=min(.025,remaining))
            except Empty:continue
            with self._fetch_lock:
                if self._pending is not None and self._pending[1] is queue:self._pending=None
            if not ok:raise ValueError('rate_transport_failed')
            return value
        raise ValueError('rate_fetch_cancelled')

    def answer(self,text,history=(),guard=lambda:True):
        req=parse_request(text)
        normalized=text.casefold().strip(' .,!?') if isinstance(text,str) else ''
        normalized=re.sub(r'^(?:саймон|сайман)\b[ ,:]*','',normalized)
        if req is None and normalized in ('точно','а точно','а если точно','скажи точно','уточни','уточни курс','а какой точно курс') and history:
            # Only the immediately preceding question; no stale cross-conversation state.
            previous=parse_request(history[-1]['user'])
            if previous:req=Request(previous.code,Decimal(1) if normalized in ('уточни курс','а какой точно курс') else previous.amount,True)
        if req is None or not guard():return None
        today=self.today();now=self.clock()
        table=self._cached
        try:
            if table is None or self._requested_day!=today or not 0<=now-self._fetched<3600:
                table=parse_rates(self._read(today,guard),today)
                if not guard():return None
                self._cached=table;self._fetched=now;self._requested_day=today
            if not guard():return None
            if not 0<=(today-table.day).days<=7:return FAILURE
            value=req.amount*table.rates[req.code]
            rounded=value.quantize(Decimal('.01') if req.exact else Decimal('1'),rounding=ROUND_HALF_UP)
            rub=int(rounded)
            if rub>=1_000_000:return 'Эта сумма слишком большая для быстрого пересчета.'
            money=number(rub)+' '+plural(rub,('рубль','рубля','рублей'))
            if req.exact:
                kopeks=int((rounded-rub)*100)
                money+=' '+number(kopeks,True)+' '+plural(kopeks,('копейка','копейки','копеек'))
            prefix='По курсу ЦБ'
            if req.exact or table.day!=today:
                prefix+=' на '+number(table.day.day)+' '+MONTHS[table.day.month-1]+' '+number(table.day.year)+' года'
            return prefix+' — '+('' if req.exact else 'примерно ')+money+'.'
        except (OSError,ValueError,KeyError,ET.ParseError,InvalidOperation):
            return FAILURE if guard() else None
