import unittest
from datetime import date
from decimal import Decimal
from steve import currency
from steve.core import Audio
import tests.test_realtime_session as sessions

XML = b'''<ValCurs Date="04.11.2026"><Valute><CharCode>EUR</CharCode><Nominal>1</Nominal><Value>93,4567</Value></Valute><Valute><CharCode>USD</CharCode><Nominal>10</Nominal><Value>810,1234</Value></Valute></ValCurs>'''

class CurrencyTests(unittest.TestCase):
    def test_spoken_request_and_clarification_variants(self):
        for text in ('скажи курс евро','Саймон, скажи курс евро','уточни курс евро','уточни курс доллара'):
            self.assertIsNotNone(currency.parse_request(text),text)
        s=self.service()
        history=[{'user':'скажи курс евро','assistant':s.answer('скажи курс евро')}]
        for text in ('уточни курс','уточни','а какой точно курс','Саймон, уточни курс'):
            reply=s.answer(text,history)
            self.assertIsNotNone(reply,text)
            self.assertIn('сорок шесть копеек',reply)
        self.assertIsNone(s.answer('уточни курс',[]))
        self.assertIsNone(s.answer('уточни курс',[{'user':'что такое курс программирования'}]))
        self.assertIsNone(currency.parse_request('не уточняй курс евро'))

    def test_rate_refreshes_after_hour_and_date_change(self):
        clock=[0.];day=[date(2026,11,4)];calls=[]
        def fetch(d):
            calls.append(d)
            return XML.replace(b'93,4567',b'99,0000' if len(calls)>1 else b'93,4567').replace(b'04.11.2026',d.strftime('%d.%m.%Y').encode())
        s=currency.CurrencyFacts(fetch=fetch,today=lambda:day[0],clock=lambda:clock[0])
        first=s.answer('курс евро');clock[0]=3599
        self.assertEqual(s.answer('курс евро'),first);self.assertEqual(len(calls),1)
        clock[0]=3600
        self.assertIn('девяносто девять',s.answer('курс евро'));self.assertEqual(len(calls),2)
        day[0]=date(2026,11,5)
        s.answer('курс евро');self.assertEqual(len(calls),3)

    def test_explicit_rate_followup_does_not_reuse_conversion_amount(self):
        s=self.service();history=[{'user':'переведи сто евро в рубли'}]
        for text in ('уточни курс','а какой точно курс'):
            self.assertIn('девяносто три рубля сорок шесть копеек',s.answer(text,history))
        self.assertIn('девять тысяч триста сорок пять рублей',s.answer('уточни',history))

    def service(self, fetch=None):
        return currency.CurrencyFacts(fetch=fetch or (lambda day: XML), today=lambda:date(2026,11,4))

    def test_common_intents_and_no_false_route(self):
        for text in ('курс евро', 'какой сейчас курс евро', 'сколько будет 2 евро в рублях', 'сколько два евро в рублях'):
            self.assertEqual(currency.parse_request(text).code, 'EUR')
        for text in ('расскажи про доллар', 'не говори курс евро', 'стоп', 'бюджет', 'курс программирования', 'сколько будет -2 евро', '2 евро и 5 долларов'):
            self.assertIsNone(currency.parse_request(text), text)

    def test_decimal_nominal_and_approximate_spoken_output(self):
        table=currency.parse_rates(XML,date(2026,11,4))
        self.assertEqual(table.rates['USD'],Decimal('81.01234'))
        reply=self.service().answer('сколько будет 2 евро в рублях')
        self.assertIn('сто восемьдесят семь рублей',reply)
        self.assertIn('примерно',reply)
        self.assertFalse(any(c.isdigit() for c in reply))

    def test_exact_followup_has_date_and_same_currency(self):
        s=self.service()
        history=[{'user':'Саймон сколько будет 2 евро в рублях','assistant':s.answer('сколько будет 2 евро в рублях')}]
        reply=s.answer('а точно',history=history)
        self.assertIn('сто восемьдесят шесть рублей девяносто одна копейка',reply)
        self.assertIn('четыре ноября',reply)
        self.assertIsNone(s.answer('а точно',history=[]))

    def test_cache_avoids_second_network_read(self):
        calls=[]
        s=self.service(lambda day:calls.append(day) or XML)
        s.answer('курс евро');s.answer('курс доллара')
        self.assertEqual(len(calls),1)

    def test_invalid_feed_is_not_spoken_as_fact(self):
        for xml in (b'bad',XML.replace(b'93,4567',b'NaN'),XML.replace(b'93,4567',b'-1'),XML.replace(b'<Nominal>1</Nominal>',b'<Nominal>0</Nominal>'),XML.replace(b'04.11.2026',b'05.11.2026'),b'x'*65537):
            with self.subTest(xml=xml[:20]):
                self.assertIn('не удалось',self.service(lambda day:xml).answer('курс евро'))

    def test_stale_data_disclosed_and_very_old_data_rejected(self):
        s=self.service(lambda day:XML.replace(b'04.11.2026',b'02.11.2026'))
        self.assertIn('два ноября',s.answer('курс евро'))
        self.assertIn('не удалось',self.service(lambda day:XML.replace(b'04.11.2026',b'01.10.2026')).answer('курс евро'))

    def test_fetch_failure_is_bounded_owned_reply(self):
        def failed(day):raise TimeoutError('private transport detail')
        reply=self.service(failed).answer('курс евро')
        self.assertIn('не удалось',reply);self.assertNotIn('private',reply)

    def test_cancelled_request_does_not_fetch(self):
        calls=[]
        self.assertIsNone(self.service(lambda day:calls.append(day) or XML).answer('курс евро',guard=lambda:False))
        self.assertEqual(calls,[])

    def test_currency_routes_to_literal_voice_and_stop_still_closes(self):
        s,v,played,legacy=sessions.RealtimeSessionTests().session(['Саймон сколько будет два евро в рублях','а точно','стоп','курс доллара'])
        s.facts=self.service();reads=[]
        v.read_text=lambda text,guard:reads.append(text) or Audio(bytes(320))
        self.assertEqual(s.process(Audio(bytes(320))),'ok')
        self.assertEqual(s.process(Audio(bytes(320))),'ok')
        self.assertEqual(len(reads),2);self.assertEqual(v.calls,[]);self.assertEqual(legacy,[])
        self.assertEqual(s.process(Audio(bytes(320))),'stopped')
        self.assertEqual(s.process(Audio(bytes(320))),'no_wake')

    def test_default_setting_does_not_enable_network(self):
        from steve.config import Settings
        self.assertFalse(Settings().currency_facts)
        with self.assertRaises(ValueError):Settings(currency_facts='true')

    def test_stop_during_fetch_cancels_before_voice_or_history(self):
        import threading
        entered=threading.Event();release=threading.Event()
        s,v,played,legacy=sessions.RealtimeSessionTests().session(['Саймон курс евро'])
        def fetch(day):entered.set();release.wait(2);return XML
        s.facts=self.service(fetch);reads=[]
        v.read_text=lambda text,guard:reads.append(text) or Audio(bytes(320))
        result=[];worker=threading.Thread(target=lambda:result.append(s.process(Audio(bytes(320)))))
        worker.start()
        try:
            self.assertTrue(entered.wait(1));s.stop();worker.join(.5)
            self.assertFalse(worker.is_alive(),'STOP waits for network')
        finally:release.set();worker.join(2)
        self.assertEqual(result,['cancelled']);self.assertEqual(reads,[]);self.assertEqual(played,[])

    def test_slow_fetch_has_overall_deadline_and_no_thread_accumulation(self):
        import threading,time
        release=threading.Event();calls=[]
        def fetch(day):calls.append(day);release.wait(2);return XML
        s=self.service(fetch);s.deadline_seconds=.05
        try:
            started=time.monotonic()
            self.assertIn('не удалось',s.answer('курс евро'))
            self.assertLess(time.monotonic()-started,.5)
            self.assertIn('не удалось',s.answer('курс доллара'))
            self.assertEqual(len(calls),1)
        finally:release.set()

    def test_truncated_http_is_a_spoken_failure(self):
        from http.client import IncompleteRead
        def broken(day):raise IncompleteRead(b'partial')
        self.assertEqual(self.service(broken).answer('курс евро'),currency.FAILURE)
