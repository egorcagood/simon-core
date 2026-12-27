import os
import tempfile
import unittest
from pathlib import Path
from engine import Conversation, action, plan, defaults, read, write, validate, normalize

class StudioTests(unittest.TestCase):
    def test_routing(self):
        p = defaults()
        self.assertEqual(normalize("Саймон, Открой ютуб!"), "саймон открой ютуб")
        self.assertEqual(plan(p, "открой ютуб")[0], ["/usr/bin/xdg-open","https://www.youtube.com/"])
        self.assertIsNone(plan(p, "игра"))
        self.assertIsNone(plan(p, "я сказал открой ютуб"))
        self.assertEqual(action("Steam", "730")[-1],"steam://rungameid/730")
        self.assertEqual(action("Громкость", "20")[-1],"20%")
        for kind,value in [("Steam","2;uname"),("Steam","-1"),("Громкость","101"),
                           ("Сайт","file:///bin"),("Сайт","https://user:x@host"),("Сайт","https://x\n"),
                           ("Сайт","https:///"),("Программа","ls"),("Shell","date")]:
            with self.subTest(value=value), self.assertRaises(ValueError):
                action(kind,value)

    def test_profile(self):
        with tempfile.TemporaryDirectory() as tmp:
            file=Path(tmp)/"config"/"p.json"
            p=defaults()
            write(file,p)
            self.assertEqual(file.stat().st_mode & 0o777,0o600)
            self.assertEqual(read(file),p)
            for bad in ("стоп","саймон","ютуб",""):
                p["rules"][1]["phrase"]=bad
                with self.assertRaises(ValueError):
                    validate(p)
            self.assertEqual(read(file),defaults())

    def test_stop(self):
        c=Conversation()
        self.assertIsNone(c.hear("ютуб",1))
        self.assertEqual(c.hear("саймон",2),"")
        first=c.hear("кто ты",3)
        self.assertEqual(c.hear("стоп",4),"stop")
        self.assertFalse(c.finish(first,"поздно",5))
        self.assertIsNone(c.hear("игра",6))
        turn=c.hear("саймон который час",7)
        self.assertTrue(c.finish(turn,"время",9))
        self.assertIsNone(c.hear("продолжай",15))



class AlphaTests(unittest.TestCase):
    def test_replies(self):
        p=defaults()
        validate(p)
        self.assertEqual(plan(p,'открой юту')[0],plan(p,'ютуб')[0])
        self.assertIsNone(plan(p,'открой эту'))
        old=None
        for _ in range(20):
            r=plan(p,'пора деградировать')[1]
            self.assertNotEqual(r,old)
            old=r

    def test_no_substitution(self):
        from engine import linked
        p=defaults()
        self.assertTrue(linked(p,"MONEY"))
        self.assertTrue(linked(p,"RELAX"))
        p["rules"][0]["target"]="https://example.org/"
        self.assertIsNone(linked(p,"WATCH"))
        p["rules"][3]["target"]="/usr/bin/false"
        self.assertIsNone(linked(p,"MONEY"))
        self.assertIsNone(linked(p,"RUN"))

if __name__=="__main__":
    unittest.main()
