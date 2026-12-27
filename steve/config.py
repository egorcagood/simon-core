"""Non-secret TOML settings. Credentials are read only by the chosen provider."""
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit
import tomllib


def endpoint_is_local(url: str) -> bool:
    return urlsplit(url).hostname in ('127.0.0.1', 'localhost', '::1')


def validate_url(url: str) -> None:
    u = urlsplit(url)
    if (u.scheme not in ('http','https') or not u.hostname or u.username or u.password
            or u.query or u.fragment or (u.scheme == 'http' and not endpoint_is_local(url))):
        raise ValueError('API needs HTTPS, or HTTP on exact loopback; no URL credentials/query')
    _ = u.port


@dataclass(frozen=True)
class Settings:
    llm: str = 'mock'
    stt: str = 'mock'
    tts: str = 'mock'
    wake: str = 'mock'
    base_url: str = 'http://localhost:1234/v1'
    model: str = ''
    assistant_name: str = 'Саймон'
    conversation_style: str = 'plain'
    home_city: str = ''
    time_zone: str = 'Europe/Moscow'
    currency_facts: bool = False
    allow_remote: bool = False
    region_supported: bool = False
    timeout: int = 20
    max_requests: int = 20
    max_output_tokens: int = 128
    token_parameter: str = 'max_completion_tokens'
    reasoning_effort: str = ''
    whisper_model: str = ''
    vosk_model: str = ''
    vosk_library: str = ''
    vosk_manifest: str = ''
    vosk_manifest_sha256: str = ''
    vosk_reuse_recognizer: bool = False
    vosk_release_heap: bool = False
    dialogue_normalization: bool = False
    idle_normalization: bool = False
    piper_model: str = ''
    wake_model: str = ''
    say_voice: str = ''
    budget_day_micro_usd: int = 100_000
    budget_month_micro_usd: int = 3_000_000
    budget_requests_per_day: int = 100
    speech_resampler: str = 'ffmpeg'
    soxr_library: str = ''
    soxr_library_sha256: str = ''
    short_stop: bool = False
    speech_streaming: bool = False
    speech_continuous_frames: bool = False
    speech_leveling: bool = False
    first_sentence_pipeline: bool = False
    local_stop: bool = False
    fast_wake: bool = False
    streaming_stop: bool = False
    speech_whole_reply: bool = False
    speech_brief_reply: bool = False
    realtime_reply: bool = False
    realtime_vendor_dir: str = ''
    realtime_vendor_sha256: str = ''

    def __post_init__(self):
        from zoneinfo import ZoneInfo,ZoneInfoNotFoundError
        if (type(self.home_city) is not str or len(self.home_city)>64
                or any(not (c.isalpha() or c in ' -') for c in self.home_city)):
            raise ValueError('invalid_home_city')
        if type(self.time_zone) is not str or not 1<=len(self.time_zone)<=64:raise ValueError('invalid_time_zone')
        try:ZoneInfo(self.time_zone)
        except (ZoneInfoNotFoundError,ValueError):raise ValueError('invalid_time_zone') from None
        for name in ('currency_facts','allow_remote','region_supported','vosk_reuse_recognizer','vosk_release_heap','dialogue_normalization','idle_normalization','short_stop','speech_streaming','speech_continuous_frames','speech_leveling','first_sentence_pipeline','fast_wake','speech_whole_reply','speech_brief_reply','realtime_reply','local_stop','streaming_stop'):
            if type(getattr(self,name)) is not bool:
                raise ValueError('expected boolean: '+name)
        if type(self.realtime_vendor_dir) is not str or type(self.realtime_vendor_sha256) is not str:
            raise ValueError('realtime_vendor_strings_required')
        if self.streaming_stop and not (self.local_stop and self.fast_wake):raise ValueError('streaming_stop_requires_both_protocols')
        if self.local_stop and self.fast_wake and not self.streaming_stop:raise ValueError('separate_protocol_trial_required')
        if self.realtime_reply:
            import re
            if not Path(self.realtime_vendor_dir).is_absolute() or not re.fullmatch('[0-9a-f]{64}',self.realtime_vendor_sha256):
                raise ValueError('realtime_vendor_pin_required')
        if self.speech_brief_reply and not self.speech_whole_reply:
            raise ValueError('brief_voice_requires_whole_reply')
        if self.speech_whole_reply and (self.speech_streaming or self.first_sentence_pipeline):
            raise ValueError('whole_reply_requires_buffered_speech')
        if self.speech_continuous_frames and not self.speech_streaming:raise ValueError('streaming_voice_required')
        if self.first_sentence_pipeline and not self.speech_streaming:raise ValueError('streaming_voice_required')
        for name,limit in [('timeout',120),('max_requests',10000),('max_output_tokens',4096),
                           ('budget_day_micro_usd',1_000_000_000),('budget_month_micro_usd',1_000_000_000),
                           ('budget_requests_per_day',10000)]:
            v=getattr(self,name)
            if type(v) is not int or not 1 <= v <= limit:
                raise ValueError('invalid limit: '+name)
        for name,choices in [('llm',('mock','openai')),('stt',('mock','whisper','vosk')),
                             ('conversation_style',('plain','sarcastic')),
                             ('tts',('mock','say','piper')),('wake',('mock','openwakeword','whisper_keyword')),
                             ('token_parameter',('max_tokens','max_completion_tokens')),
                             ('reasoning_effort',('', 'none','low','medium','high','xhigh','max'))]:
            if getattr(self,name) not in choices:
                raise ValueError('unknown provider/setting: '+name)
        if self.speech_resampler not in ('ffmpeg','soxr'):raise ValueError('unknown_speech_resampler')
        if type(self.soxr_library) is not str or type(self.soxr_library_sha256) is not str:
            raise ValueError('soxr_path_and_pin_strings_required')
        for name in ('base_url','model','whisper_model','vosk_model','vosk_library','vosk_manifest','vosk_manifest_sha256','piper_model','wake_model','say_voice'):
            if type(getattr(self,name)) is not str:
                raise ValueError('expected string: '+name)
        if type(self.assistant_name) is not str or not 1<=len(self.assistant_name)<=32 or not self.assistant_name.isalpha():
            raise ValueError('one_word_assistant_name_required')
        validate_url(self.base_url)


def load_settings(path: Path | None = None) -> Settings:
    if path is None:
        return Settings()
    with path.open('rb') as f:
        values=tomllib.load(f)
    unknown=set(values) - set(Settings.__dataclass_fields__)
    if unknown:
        raise ValueError('unknown configuration fields')
    return Settings(**values)
