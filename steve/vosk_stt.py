"""Opt-in local Vosk C API adapter; pinned assets, no downloads or audio files."""
import ctypes
import hashlib
import json
import math
import os
from pathlib import Path
import re
import sys
from threading import Lock
import time
from .core import Audio
from .providers import ProviderError


def _file_digest(path):
    with path.open('rb') as source:
        return hashlib.file_digest(source,'sha256').hexdigest()


def _release_model_cache(paths):
    # Advisory and portable: resident weights stay loaded. No global cache drop.
    advise=getattr(os,'posix_fadvise',None)
    kind=getattr(os,'POSIX_FADV_DONTNEED',None)
    if not callable(advise) or kind is None:return
    for path in paths:
        try:
            with path.open('rb') as source:advise(source.fileno(),0,0,kind)
        except OSError:pass  # The kernel may ignore or reject this optimization.


def _heap_releaser():
    # Process-local advisory release of already free glibc pages. Never changes
    # global VM settings, live weights, model files or decoder parameters.
    if not sys.platform.startswith('linux'):return None
    try:
        trim=ctypes.CDLL(None).malloc_trim
        trim.argtypes=[ctypes.c_size_t];trim.restype=ctypes.c_int
        return lambda:trim(0)
    except (OSError,AttributeError):return None


def _resident_bytes():
    """Current Linux RSS, not the lifetime high-water mark."""
    if not sys.platform.startswith('linux'):return None
    pages=int(Path('/proc/self/statm').read_text().split()[1])
    return pages*os.sysconf('SC_PAGE_SIZE')


def _verify(model,library,manifest,digest):
    try:
        if (not isinstance(digest,str) or not re.fullmatch('[0-9a-f]{64}',digest)
                or manifest.is_symlink() or manifest.stat().st_size>256000):raise ValueError()
        data=manifest.read_bytes()
        if hashlib.sha256(data).hexdigest()!=digest:raise ValueError()
        record=json.loads(data)
        if (library.is_symlink() or not library.is_file() or library.stat().st_size>40_000_000
                or _file_digest(library)!=record['library_sha256']):raise ValueError()
        if model.is_symlink() or not model.is_dir():raise ValueError()
        entries=record['model_files'];names=set();total=0
        if not isinstance(entries,list) or not 1<=len(entries)<=256:raise ValueError()
        for item in entries:
            rel=Path(item['name'])
            if rel.is_absolute() or '..' in rel.parts or item['name'] in names:raise ValueError()
            path=model/rel
            if (path.is_symlink() or not path.is_file() or type(item['bytes']) is not int
                    or not 0<item['bytes']<=100_000_000 or path.stat().st_size!=item['bytes']):raise ValueError()
            total+=item['bytes']
            if total>100_000_000 or _file_digest(path)!=item['sha256']:raise ValueError()
            names.add(item['name'])
        paths=list(model.rglob('*'))
        if any(p.is_symlink() for p in paths) or {str(p.relative_to(model)) for p in paths if p.is_file()}!=names:raise ValueError()
        return tuple(model/name for name in sorted(names))
    except (OSError,ValueError,KeyError,TypeError):raise ProviderError('vosk_assets_unverified') from None


class VoskSTT:
    simulated=False
    local_only=True

    def __init__(self,model:Path,library:Path,manifest:Path,manifest_sha256:str,reuse_recognizer=False,release_heap=False,short_stop=False,recognizer_memory_ceiling=None):
        if type(reuse_recognizer) is not bool:raise ValueError('explicit_reuse_boolean_required')
        if type(release_heap) is not bool:raise ValueError('explicit_heap_boolean_required')
        if type(short_stop) is not bool:raise ValueError('explicit_short_stop_boolean_required')
        if recognizer_memory_ceiling is None:recognizer_memory_ceiling=335544320 if reuse_recognizer and release_heap else 0  # reviewed deployment profile
        if (type(recognizer_memory_ceiling) is not int or
                recognizer_memory_ceiling!=0 and not 192*1024*1024<=recognizer_memory_ceiling<=448*1024*1024 or
                recognizer_memory_ceiling and not (reuse_recognizer and release_heap)):
            raise ValueError('explicit_recognizer_memory_profile_required')
        self._memory_ceiling=recognizer_memory_ceiling;self._memory_backoff=0;self._memory_last_attempt=0
        self._short_stop=short_stop
        self._heap=_heap_releaser() if release_heap else None
        model,library,manifest=Path(model),Path(library),Path(manifest)
        verified=_verify(model,library,manifest,manifest_sha256)
        self._lock=Lock();self._model=None;self._recognizer=None;self._reuse=reuse_recognizer
        try:
            self._lib=ctypes.CDLL(str(library.resolve()));ptr=ctypes.c_void_p
            signatures=[('vosk_set_log_level',[ctypes.c_int],None),('vosk_model_new',[ctypes.c_char_p],ptr),
                        ('vosk_model_free',[ptr],None),('vosk_recognizer_new',[ptr,ctypes.c_float],ptr),
                        ('vosk_recognizer_free',[ptr],None),
                        ('vosk_recognizer_accept_waveform',[ptr,ctypes.c_char_p,ctypes.c_int],ctypes.c_int),
                        ('vosk_recognizer_result',[ptr],ctypes.c_char_p),
                        ('vosk_recognizer_final_result',[ptr],ctypes.c_char_p)]
            if self._reuse:signatures.append(('vosk_recognizer_reset',[ptr],None))
            if short_stop:signatures.extend([('vosk_recognizer_new_grm',[ptr,ctypes.c_float,ctypes.c_char_p],ptr),
                                            ('vosk_recognizer_set_words',[ptr,ctypes.c_int],None)])
            for name,args,result in signatures:
                function=getattr(self._lib,name);function.argtypes=args;function.restype=result
            self._lib.vosk_set_log_level(-1)
            self._model=self._lib.vosk_model_new(str(model.resolve()).encode())
            if not self._model:raise ProviderError('vosk_model_unavailable')
            _release_model_cache(verified)
            self._release_heap()
        except (OSError,AttributeError):raise ProviderError('vosk_native_api_unavailable') from None

    def _release_heap(self):
        if self._heap is not None:
            try:self._heap()
            except Exception:pass  # Optional advisory must not mask recognition errors.

    def _release_large_recognizer(self):
        # Called only after successful FinalResult/Reset while holding _lock.
        # Keep the model and all conversation/STOP state. This is a post-clip
        # pressure trigger, NOT a bound on the next clip's transient peak.
        if not self._memory_ceiling:return
        begun=time.monotonic()
        self._release_heap()  # Return already free pages before discarding cache.
        try:before=_resident_bytes()
        except (OSError,ValueError,IndexError):return
        if type(before) is not int or before<self._memory_ceiling:return
        if self._memory_backoff and before<self._memory_last_attempt+16*1024*1024:
            self._memory_backoff-=1;return
        self._memory_backoff=0;self._memory_last_attempt=before
        handle,self._recognizer=self._recognizer,None
        if handle is not None:self._lib.vosk_recognizer_free(handle)
        self._release_heap()
        try:after=_resident_bytes()
        except (OSError,ValueError,IndexError):after=None
        reclaimed=before-after if type(after) is int else 0
        # Unrelated allocations must not turn this into a cold graph every turn.
        if reclaimed<8*1024*1024:self._memory_backoff=16
        try:
            print(json.dumps({'vosk_memory':{'rss_before':before,
                'rss_after':after if type(after) is int else 0,
                'cleanup_ms':round((time.monotonic()-begun)*1000),
                'retry_after_clips':self._memory_backoff}}),file=sys.stderr,flush=True)
        except (OSError,ValueError):pass

    def short_stop(self,audio):
        """Optional short-command second opinion; never broadens text aliases."""
        if not self._short_stop or not isinstance(audio,Audio) or len(audio.pcm)>89600:return False
        if not self._lock.acquire(blocking=False):return False
        handle=None
        try:
            if self._model is None:return False
            grammar=json.dumps(['стоп','сто','что','топ','стол','сток','стук','суп','[unk]'],ensure_ascii=False).encode()
            handle=self._lib.vosk_recognizer_new_grm(self._model,16000.,grammar)
            if not handle:return False
            self._lib.vosk_recognizer_set_words(handle,1)
            deadline=time.monotonic()+3;documents=[]
            for offset in range(0,len(audio.pcm),8000):
                if time.monotonic()>deadline:return False
                frame=audio.pcm[offset:offset+8000]
                status=self._lib.vosk_recognizer_accept_waveform(handle,frame,len(frame))
                if status not in (0,1):return False
                if status==1:documents.append(self._lib.vosk_recognizer_result(handle))
            documents.append(self._lib.vosk_recognizer_final_result(handle))
            if time.monotonic()>deadline:return False
            words=[]
            for raw in documents:
                if type(raw) is not bytes or len(raw)>16000:return False
                doc=json.loads(raw)
                if doc.get('text','').strip()=='':continue
                if doc.get('text')!='стоп' or type(doc.get('result')) is not list:return False
                words.extend(doc['result'])
            if len(words)!=1 or words[0].get('word')!='стоп':return False
            confidence,start,end=(words[0].get(k) for k in ('conf','start','end'))
            if any(type(v) not in (float,int) or not math.isfinite(v) for v in (confidence,start,end)):return False
            return .9<=confidence<=1 and 0<=start<end<=len(audio.pcm)/32000+.05 and .12<=end-start<=1.2
        except (ValueError,TypeError,KeyError,AttributeError,OSError):return False
        finally:
            try:
                if handle:self._lib.vosk_recognizer_free(handle)
            finally:self._release_heap();self._lock.release()

    @staticmethod
    def _text(data):
        try:
            if not isinstance(data,bytes) or len(data)>16000:raise ValueError()
            text=json.loads(data)['text']
            if not isinstance(text,str) or len(text)>4000:raise ValueError()
            return text.strip()
        except (ValueError,KeyError,TypeError):raise ProviderError('invalid_vosk_result') from None

    def transcribe(self,audio:Audio)->str:
        if not isinstance(audio,Audio):raise ProviderError('bounded_PCM_required')
        if not self._lock.acquire(blocking=False):raise ProviderError('vosk_busy')
        handle=None;success=False
        try:
            if self._model is None:raise ProviderError('vosk_closed')
            handle=self._recognizer if self._reuse else None
            if handle is None:handle=self._lib.vosk_recognizer_new(self._model,16000.0)
            if not handle:raise ProviderError('vosk_recognizer_unavailable')
            if self._reuse:
                self._recognizer=handle
                try:self._lib.vosk_recognizer_reset(handle)
                except Exception:raise ProviderError('vosk_reset_failed') from None
            deadline=time.monotonic()+45;parts=[]
            for offset in range(0,len(audio.pcm),8000):
                if time.monotonic()>deadline:raise ProviderError('vosk_timeout')
                frame=audio.pcm[offset:offset+8000]
                status=self._lib.vosk_recognizer_accept_waveform(handle,frame,len(frame))
                if status not in (0,1):raise ProviderError('vosk_recognition_failed')
                if status==1:parts.append(self._text(self._lib.vosk_recognizer_result(handle)))
                if sum(map(len,parts))>4000:raise ProviderError('invalid_vosk_result')
            parts.append(self._text(self._lib.vosk_recognizer_final_result(handle)))
            if time.monotonic()>deadline:raise ProviderError('vosk_timeout')
            text=' '.join(p for p in parts if p)
            if len(text)>4000:raise ProviderError('invalid_vosk_result')
            success=True
            return text
        finally:
            try:
                if handle:
                    if self._reuse and success:
                        # FinalResult has released decoder/features; Reset clears
                        # last result, and the next clip creates a fresh pipeline.
                        try:self._lib.vosk_recognizer_reset(handle)
                        except Exception:
                            self._recognizer=None;self._lib.vosk_recognizer_free(handle)
                            raise ProviderError('vosk_reset_failed') from None
                        self._release_large_recognizer()
                    else:
                        self._recognizer=None;self._lib.vosk_recognizer_free(handle)
            finally:
                self._release_heap()
                self._lock.release()

    def close(self):
        with self._lock:
            if self._recognizer is not None:
                self._lib.vosk_recognizer_free(self._recognizer);self._recognizer=None
            if self._model is not None:
                self._lib.vosk_model_free(self._model);self._model=None
            self._release_heap()
