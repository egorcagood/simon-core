"""Per-turn numeric diagnostics; no utterances, credentials or audio."""
from contextlib import contextmanager
import math
import time


class Metrics:
    def __init__(self):self.reset()
    def reset(self):self.latencies={};self.status='idle'
    @contextmanager
    def measure(self,stage):
        if stage not in ('wake','stt','facts','desktop','llm','tts','voice','play','total'):raise ValueError('unknown_stage')
        start=time.perf_counter()
        try:yield
        finally:self.latencies[stage]=(time.perf_counter()-start)*1000
    def report(self):return {'status':self.status,'latency_ms':dict(self.latencies)}


def usage_cost(usage:dict,input_per_million:float|None,output_per_million:float|None)->float|None:
    if not all(k in usage for k in ('prompt_tokens','completion_tokens')):return None
    for value in (usage['prompt_tokens'],usage['completion_tokens']):
        if type(value) is not int or value<0:raise ValueError('invalid_usage')
    if input_per_million is None or output_per_million is None:return None
    for rate in (input_per_million,output_per_million):
        if type(rate) not in (int,float) or not math.isfinite(rate) or rate<0:raise ValueError('invalid_rate')
    return (usage['prompt_tokens']*input_per_million+usage['completion_tokens']*output_per_million)/1e6
