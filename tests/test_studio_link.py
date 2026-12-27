import base64, os, tempfile, threading, time, unittest, subprocess, sys
from pathlib import Path
from unittest.mock import patch
from installer import studio_link as link, runtime, voice

class LinkTest(unittest.TestCase):
    def test_phrases(self):
        for phrase,verb in [('пора считать деньги','MONEY'),('открой калькулятор','MATH'),('пора деградировать','RELAX'),('открой юту','WATCH'),('ютуб','WATCH')]:
            self.assertEqual(link.intent(phrase),verb)
        for text in ['стоп','открой эту','открой','юту','ютуб стоп','покажи тут','не открой ютуб','почему ютуб','открой ютуб;pwd','ютуб https://example.com']:
            self.assertIsNone(link.intent(text))
    def test_scope(self):
        s=voice.Conversation()
        self.assertIsNone(s.hear('ютуб',0))
        self.assertEqual(s.hear('саймон',1),'')
        t=s.hear('открой юту',2)
        self.assertTrue(s.studio_allowed)
        s.finish(t,'ok',2.5)
        s.hear('ютуб',3)
        self.assertFalse(s.studio_allowed)
        self.assertEqual(s.hear('стоп',4),'stop')
        self.assertIsNone(s.hear('ютуб',5))
    def test_route(self):
        with patch.object(link,'answer',return_value='Выбрано') as send, patch.object(voice,'synth',return_value=b'pcm'):
            self.assertEqual(runtime.generate((1,'ютуб',[]),None,'UTC',lambda:True,True),('Выбрано',b'pcm'))
            send.assert_called_once()
            self.assertIsNone(runtime.generate((1,'ютуб',[]),None,'UTC',lambda:False,True))
    def test_wire(self):
        with tempfile.TemporaryDirectory(dir='/tmp') as tmp,patch.object(link,'ROOT',Path(tmp)):
            code="from pathlib import Path;from installer import studio_link as s;s.ROOT=Path("+repr(tmp)+");s.serve()"
            with subprocess.Popen([sys.executable,'-B','-c',code],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True) as p:
                try:
                    self.assertEqual(p.stdout.readline().strip(),'READY studio')
                    for phrase,cmd in [('открой юту','WATCH'),('пора деградировать','RELAX'),('открой калькулятор','MATH'),('пора считать деньги','MONEY')]:
                        result=[]
                        th=threading.Thread(target=lambda:result.append(link.answer(phrase,lambda:True)))
                        th.start()
                        import select
                        self.assertTrue(select.select([p.stdout],[],[],3)[0])
                        verb,tag=p.stdout.readline().split()
                        self.assertEqual(verb,'CHECK')
                        print('OK',tag,file=p.stdin,flush=True)
                        self.assertEqual(p.stdout.readline().strip(),cmd+' '+tag)
                        print('DONE',tag,base64.b64encode('Привет!'.encode()).decode(),file=p.stdin,flush=True)
                        th.join(3);self.assertEqual(result,['Привет!'])
                finally:p.stdin.close();p.wait(timeout=3)
    def test_response(self):
        for phrase in ['\nRUN',' ', 'a'*200, '\x00']:
            self.assertIsNone(link.decode_response(base64.b64encode(phrase.encode())))
        self.assertIsNone(link.decode_response(b'%%%'))
        self.assertIsNone(link.answer('ютуб',lambda:False))
