"""Explicit home context and deterministic clock; no geolocation or network."""
import re
from datetime import datetime,timezone
from zoneinfo import ZoneInfo


def local_fact(text,settings,at=None):
    if not isinstance(text,str) or not settings.home_city:return None
    command=re.sub(r'[^\w]+',' ',text.casefold()).strip()
    if command.startswith('пожалуйста '):command=command[11:].lstrip()
    if command.endswith(' пожалуйста'):command=command[:-11].rstrip()
    if command in {'где мы','в каком городе мы','в каком мы городе','какой у нас город'}:
        return f'Домашний город — {settings.home_city}.'
    if command not in {'который час','сколько времени','сколько сейчас времени','какое сейчас время','время'}:return None
    now=(at or datetime.now(timezone.utc)).astimezone(ZoneInfo(settings.time_zone))
    place='В Москве сейчас' if settings.home_city=='Москва' else 'Местное время:'
    return f'{place} {now:%H:%M}.'


class LocalReply:
    simulated=False
    def __init__(self,text):self.text=text
    def reply(self,request):return self.text


def _number_words(number, feminine=False):
    ones=('ноль','один','два','три','четыре','пять','шесть','семь','восемь','девять',
          'десять','одиннадцать','двенадцать','тринадцать','четырнадцать',
          'пятнадцать','шестнадцать','семнадцать','восемнадцать','девятнадцать')
    if number<20:
        return ('одна' if number==1 else 'две') if feminine and number in (1,2) else ones[number]
    tens=('', '', 'двадцать','тридцать','сорок','пятьдесят')[number//10]
    return tens+(' '+_number_words(number%10,feminine) if number%10 else '')


def _plural(number, forms):
    return forms[2] if 11<=number%100<=14 else forms[0] if number%10==1 else forms[1] if 2<=number%10<=4 else forms[2]


def spoken_local_fact(fact):
    """Expand the already computed local clock; never ask a model for the time."""
    if type(fact) is not str or not 0<len(fact)<=240:raise ValueError('bounded_local_fact_required')
    clock=re.fullmatch(r'(В Москве сейчас|Местное время:) ([0-9]{2}):([0-9]{2})\.',fact)
    if not clock:return fact
    prefix,hour,minute=clock.groups();hour=int(hour);minute=int(minute)
    if hour>23 or minute>59:raise ValueError('invalid_local_clock')
    hours=_number_words(hour)+' '+_plural(hour,('час','часа','часов'))
    minutes=(_number_words(minute,True)+' '+_plural(minute,('минута','минуты','минут')) if minute else 'ровно')
    # The configured place already determines the clock; don't spend latency
    # repeating the city in each spoken answer. The factual display text stays.
    return f'{hours} {minutes}.'
