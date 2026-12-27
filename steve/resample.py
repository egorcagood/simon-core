"""Explicit hash-pinned libsoxr 0.1.3; bounded in-process mono PCM conversion.

No library discovery, downloads, subprocess, audio files or automatic fallback.
The owning application pins an existing trusted library before opting in.
"""
import ctypes as C
import hashlib
from pathlib import Path
import re,sys
from .core import Audio

class _IO(C.Structure):
    _fields_=[('itype',C.c_int),('otype',C.c_int),('scale',C.c_double),('e',C.c_void_p),('flags',C.c_ulong)]

class _Quality(C.Structure):
    _fields_=[('precision',C.c_double),('phase',C.c_double),('passband',C.c_double),('stopband',C.c_double),('e',C.c_void_p),('flags',C.c_ulong)]

class PinnedSoxr:
    def __init__(self,path,digest):
        path=Path(path)
        if (sys.byteorder!='little' or not isinstance(digest,str) or not re.fullmatch('[0-9a-f]{64}',digest)
                or path.is_symlink() or not path.is_file() or not 0<path.stat().st_size<20_000_000):
            raise ValueError('soxr_pin_required')
        with path.open('rb') as source:actual=hashlib.file_digest(source,'sha256').hexdigest()
        if actual!=digest:raise ValueError('soxr_pin_mismatch')
        self.lib=C.CDLL(str(path.resolve()))
        self.lib.soxr_version.argtypes=[];self.lib.soxr_version.restype=C.c_char_p
        if self.lib.soxr_version()!=b'libsoxr-0.1.3':raise ValueError('unreviewed_soxr_version')
        self.lib.soxr_oneshot.argtypes=[C.c_double,C.c_double,C.c_uint,C.c_void_p,C.c_size_t,C.POINTER(C.c_size_t),
            C.c_void_p,C.c_size_t,C.POINTER(C.c_size_t),C.POINTER(_IO),C.POINTER(_Quality),C.c_void_p]
        self.lib.soxr_oneshot.restype=C.c_char_p

    def __call__(self,raw):
        if type(raw) is not bytes or not raw or len(raw)>30*48000 or len(raw)%2:
            raise ValueError('soxr_input_limit')
        count=len(raw)//2;expected=(count*2+2)//3;capacity=expected+16
        source=C.create_string_buffer(raw);output=(C.c_int16*capacity)()
        consumed=C.c_size_t();produced=C.c_size_t()
        io=_IO(3,3,1.,None,8)  # native S16 interleaved, unity, no dither.
        quality=_Quality(20.,50.,.913,1.,None,0)  # documented HQ, linear phase.
        error=self.lib.soxr_oneshot(24000.,16000.,1,source,count,C.byref(consumed),output,capacity,
            C.byref(produced),C.byref(io),C.byref(quality),None)  # default one thread.
        if (error or consumed.value!=count or not 0<produced.value<=30*16000
                or abs(produced.value-expected)>1):
            raise ValueError('soxr_conversion_failed')
        pcm=C.string_at(output,produced.value*2)
        return tuple(Audio(pcm[i:i+160000]) for i in range(0,len(pcm),160000))

    def iter_pcm(self,chunks):
        """One stateful HQ conversion; bounded buffers, flush once at EOF."""
        lib=self.lib
        lib.soxr_create.argtypes=[C.c_double,C.c_double,C.c_uint,C.POINTER(C.c_char_p),
            C.POINTER(_IO),C.POINTER(_Quality),C.c_void_p]
        lib.soxr_create.restype=C.c_void_p
        lib.soxr_process.argtypes=[C.c_void_p,C.c_void_p,C.c_size_t,C.POINTER(C.c_size_t),
            C.c_void_p,C.c_size_t,C.POINTER(C.c_size_t)]
        lib.soxr_process.restype=C.c_char_p
        lib.soxr_delete.argtypes=[C.c_void_p];lib.soxr_delete.restype=None
        error=C.c_char_p();io=_IO(3,3,1.,None,8);quality=_Quality(20.,50.,.913,1.,None,0)
        handle=lib.soxr_create(24000.,16000.,1,C.byref(error),C.byref(io),C.byref(quality),None)
        if not handle or error.value:
            if handle:lib.soxr_delete(handle)
            raise ValueError('soxr_conversion_failed')
        output=(C.c_int16*8192)();input_samples=output_samples=0
        def process(source,count):
            consumed=C.c_size_t();produced=C.c_size_t()
            failure=lib.soxr_process(handle,source,count,C.byref(consumed),output,8192,C.byref(produced))
            if failure or consumed.value>count or produced.value>8192:
                raise ValueError('soxr_conversion_failed')
            return consumed.value,produced.value
        try:
            for raw in chunks:
                if type(raw) is not bytes or not raw or len(raw)%2:
                    raise ValueError('soxr_input_limit')
                input_samples+=len(raw)//2
                if input_samples>30*24000:raise ValueError('soxr_input_limit')
                # Slice large injected chunks too; live transport reads <=16KiB.
                for offset in range(0,len(raw),16384):
                    piece=raw[offset:offset+16384];source=C.create_string_buffer(piece)
                    count=len(piece)//2;used=0
                    while used<count:
                        consumed,produced=process(C.byref(source,used*2),count-used)
                        if not consumed and not produced:raise ValueError('soxr_conversion_failed')
                        used+=consumed;output_samples+=produced
                        if output_samples>30*16000:raise ValueError('soxr_conversion_failed')
                        if produced:yield C.string_at(output,produced*2)
            while True:
                _,produced=process(None,0)
                output_samples+=produced
                if output_samples>30*16000:raise ValueError('soxr_conversion_failed')
                if not produced:break
                yield C.string_at(output,produced*2)
            if not input_samples or abs(output_samples-(input_samples*2+2)//3)>1:
                raise ValueError('soxr_conversion_failed')
        finally:lib.soxr_delete(handle)

    def single(self,raw):
        if type(raw) is not bytes or len(raw)>15*48000:raise ValueError('soxr_single_limit')
        return Audio(b''.join(a.pcm for a in self(raw)))
