import json
import unittest
from steve.core import Assistant,Audio,Activation,MockDevice
from steve.providers import MockWake,MockSTT,MockLLM,MockTTS,OpenAIChat
from steve.config import Settings
from steve.metrics import Metrics,usage_cost


class MetricsTests(unittest.TestCase):
    def test_stage_times_and_error_codes_only(self):
        metrics=Metrics()
        a=Assistant(MockDevice(),MockWake(),MockSTT('PRIVATE_TRANSCRIPT'),MockLLM(),MockTTS(),metrics=metrics)
        result=a.run(Audio(b'\0\0'*1600),Activation(name='Стив',score=1,simulated=True))
        report=metrics.report()
        self.assertEqual(result.status,'ok')
        for name in ['wake','stt','llm','tts','play','total']:
            self.assertGreaterEqual(report['latency_ms'][name],0)
        self.assertNotIn('PRIVATE_TRANSCRIPT',json.dumps(report))
        self.assertNotIn('pcm',json.dumps(report))

    def test_usage_unknown_not_zero_and_known_tariff(self):
        self.assertIsNone(usage_cost({},1,2))
        self.assertIsNone(usage_cost({'prompt_tokens':100,'completion_tokens':20},None,None))
        self.assertAlmostEqual(usage_cost({'prompt_tokens':100,'completion_tokens':20},1,2),.00014)
        with self.assertRaises(ValueError):usage_cost({'prompt_tokens':-1,'completion_tokens':2},1,2)

    def test_llm_usage_recorded_without_text(self):
        raw=json.dumps({'choices':[{'message':{'content':'PRIVATE_REPLY'}}],
                        'usage':{'prompt_tokens':12,'completion_tokens':8}}).encode()
        p=OpenAIChat(Settings(llm='openai',model='stub'),transport=lambda *args:raw)
        p.reply('PRIVATE_PROMPT')
        self.assertEqual(p.last_usage,{'prompt_tokens':12,'completion_tokens':8})
