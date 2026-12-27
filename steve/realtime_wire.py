"""Pinned optional WebSocket dependency and bounded text-only Realtime protocol.

No install/download, ambient proxy, redirect, retry, transcript or key logging.
A full <=15s reply is returned once: the legacy device opens its player once.
"""
import base64,hashlib,importlib,json,ssl,sys,time
from pathlib import Path
from threading import Lock
from .providers import ProviderError
from .realtime_reply import MODEL,VOICE,MAX_TOKENS,MAX_RAW,READ_INSTRUCTIONS,literal_words

_IMPORT=Lock()

# Fixed numeric diagnostics only. Never serialize provider strings or errors.
# reason: provider=1, response status=2, timeout=3, cancellation=4,
# framing=5, closed/EOF=6, other transport=7, unexpected local failure=8.
_PROVIDER_CODES={'rate_limit_exceeded':2,'insufficient_quota':3,
    'invalid_api_key':4,'authentication_error':4,'invalid_request_error':5,
    'server_error':6,'session_expired':7,'context_length_exceeded':8}
_RESPONSE_STATUSES={'completed':1,'failed':2,'cancelled':3,'incomplete':4,
    'in_progress':5,'queued':6}
_INCOMPLETE_REASONS={'max_output_tokens':1,'content_filter':2}


def _provider_code(error):
    if type(error) is not dict:return 0
    value=error.get('code')
    if type(value) is not str or not value:value=error.get('type')
    return _PROVIDER_CODES.get(value,1) if type(value) is str else 0


def _exception_reason(error):
    if isinstance(error,TimeoutError):return 3
    # Use classes from the already verified/imported vendor, never import a new
    # dependency or inspect exception messages to classify a failure.
    module=sys.modules.get('websocket')
    for name,code in [('WebSocketTimeoutException',3),('WebSocketConnectionClosedException',6),
                      ('WebSocketProtocolException',5),('WebSocketPayloadException',5)]:
        kind=getattr(module,name,None)
        if isinstance(kind,type) and isinstance(error,kind):return code
    if isinstance(error,(EOFError,StopIteration)):return 6
    if isinstance(error,OSError):return 7
    if isinstance(error,(ValueError,KeyError,TypeError,AttributeError)):return 5
    return 8


def verified_websocket(path,digest):
    try:
        root=Path(path)
        if root.is_symlink() or not root.is_dir() or len(digest)!=64:raise ValueError()
        raw=(root/'manifest.json').read_bytes()
        if len(raw)>64000 or hashlib.sha256(raw).hexdigest()!=digest:raise ValueError()
        record=json.loads(raw);files=record['files']
        if record['version']!='1.9.2' or type(files) is not dict or not 1<=len(files)<=64:raise ValueError()
        # import_module may prefer a timestamp-valid pyc over its source. The
        # pin covers source only: refuse executable caches/binaries and linked
        # directories rather than executing bytes outside that manifest.
        for p in (root/'websocket').rglob('*'):
            if p.is_symlink() or p.name=='__pycache__' or p.suffix in ('.pyc','.pyo','.so','.pyd'):raise ValueError()
        if (root/'websocket').is_symlink():raise ValueError()
        total=0
        for name,item in files.items():
            rel=Path(name)
            if (rel.is_absolute() or '..' in rel.parts or not name.startswith('websocket/')
                    or not name.endswith('.py')):raise ValueError()
            p=root/rel
            if (p.is_symlink() or not p.is_file() or type(item['bytes']) is not int
                    or not 0<=item['bytes']<=200000):raise ValueError()
            data=p.read_bytes();total+=len(data)
            if total>1000000 or len(data)!=item['bytes'] or hashlib.sha256(data).hexdigest()!=item['sha256']:raise ValueError()
        if {str(p.relative_to(root)) for p in (root/'websocket').rglob('*.py')}!=set(files):raise ValueError()
        with _IMPORT:
            existing=sys.modules.get('websocket')
            if existing is not None and Path(existing.__file__).resolve()!=root.resolve()/'websocket/__init__.py':raise ValueError()
            sys.path.insert(0,str(root))
            previous=sys.dont_write_bytecode;sys.dont_write_bytecode=True
            try:module=importlib.import_module('websocket')
            finally:
                sys.dont_write_bytecode=previous;sys.path.remove(str(root))
            if module.__version__!=record['version']:raise ValueError()
            return module
    except Exception:raise ProviderError('realtime_vendor_unverified') from None


class RealtimeSocket:
    def __init__(self,socket,instructions,guard,clock=time.monotonic):
        self.socket=socket;self.clock=clock;self.closed=False;self.instructions=instructions
        self.deadline=clock()+30;self.received=0
        self._failure_reason=self._provider_failure=self._response_status=self._incomplete_reason=0
        try:
            created=self._recv(guard)
            if created.get('type')!='session.created' or created.get('session',{}).get('model')!=MODEL:raise ValueError()
            self._send({'type':'session.update','session':{'type':'realtime','instructions':instructions,
                'output_modalities':['audio'],'max_output_tokens':MAX_TOKENS,'reasoning':{'effort':'minimal'},
                'audio':{'input':{'turn_detection':None},'output':{'format':{'type':'audio/pcm','rate':24000},'voice':VOICE}}}},guard)
            for _ in range(32):
                event=self._recv(guard)
                if event.get('type')=='session.updated':
                    session=event['session'];output=session['audio']['output']
                    if (session['model']!=MODEL or session['max_output_tokens']!=MAX_TOKENS
                            or session['output_modalities']!=['audio'] or output['voice']!=VOICE
                            or output['format']!={'type':'audio/pcm','rate':24000}):raise ValueError()
                    break
            else:raise ValueError()
        except Exception:
            self.close();raise ProviderError('realtime_wire_unavailable') from None

    def close(self):
        self.closed=True
        try:self.socket.shutdown()
        except Exception:pass

    def _check(self,guard):
        if self.closed:self._failure_reason=6;raise ValueError()
        if guard() is not True:self._failure_reason=4;raise ValueError()
        if self.clock()>=self.deadline:self._failure_reason=3;raise ValueError()

    def _send(self,value,guard):
        self._check(guard);self.socket.send(json.dumps(value));self._check(guard)

    def _recv(self,guard):
        self._check(guard);self.socket.settimeout(min(15,max(.001,self.deadline-self.clock())))
        raw=self.socket.recv();self._check(guard)
        if raw=='':self._failure_reason=6;raise ValueError()
        if type(raw) is not str or not 0<len(raw)<=2000000:raise ValueError()
        self.received+=len(raw)
        if self.received>3000000:raise ValueError()
        event=json.loads(raw)
        if type(event) is not dict:raise ValueError()
        if event.get('type')=='error':
            self._failure_reason=1;self._provider_failure=_provider_code(event.get('error'))
            raise ValueError()
        return event

    def reply(self,items,guard):
        return self._response(items,guard,self.instructions)

    def read(self,text,guard):
        literal_words(text)
        return self._response(({'role':'user','content':text},),guard,READ_INSTRUCTIONS)

    def _response(self,items,guard,instructions):
        self.deadline=self.clock()+45;self.received=0
        self._failure_reason=self._provider_failure=self._response_status=self._incomplete_reason=0
        try:
            content=[{'type':'message','role':m['role'],'content':[{
                'type':'output_text' if m['role']=='assistant' else 'input_text','text':m['content']}]} for m in items]
            self._send({'type':'response.create','response':{'conversation':'none','instructions':instructions,
                'output_modalities':['audio'],'max_output_tokens':MAX_TOKENS,'input':content}},guard)
            raw=bytearray();text='';response_id=None;audio_done=False
            for _ in range(2048):
                event=self._recv(guard);kind=event.get('type')
                if kind=='response.created':
                    if response_id is not None:raise ValueError()
                    response_id=event['response']['id']
                    if type(response_id) is not str or not 1<=len(response_id)<=256:raise ValueError()
                elif kind=='response.done':
                    response=event['response']
                    if response_id is None or response.get('id')!=response_id:raise ValueError()
                    status=response.get('status')
                    self._response_status=_RESPONSE_STATUSES.get(status,7) if type(status) is str else 7
                    if status!='completed':
                        self._failure_reason=2
                        details=response.get('status_details')
                        if type(details) is dict:
                            self._provider_failure=_provider_code(details.get('error'))
                            reason=details.get('reason')
                            self._incomplete_reason=_INCOMPLETE_REASONS.get(reason,3) if type(reason) is str else 0
                        raise ValueError()
                    if not raw or not text.strip() or not audio_done:raise ValueError()
                    self._check(guard)
                    return text,bytes(raw),response.get('usage',{})
                elif type(kind) is str and kind.startswith('response.'):
                    if response_id is None or event.get('response_id')!=response_id:raise ValueError()
                    if kind=='response.output_audio.delta':
                        if audio_done:raise ValueError()
                        part=base64.b64decode(event['delta'],validate=True)
                        if not part or len(part)%2 or len(raw)+len(part)>MAX_RAW:raise ValueError()
                        raw.extend(part)
                    elif kind=='response.output_audio.done':audio_done=True
                    elif kind=='response.output_audio_transcript.delta':
                        if type(event.get('delta')) is not str:raise ValueError()
                        text+=event['delta']
                        if len(text)>600:raise ValueError()
                    elif kind=='response.output_audio_transcript.done':
                        if type(event.get('transcript')) is not str or event['transcript']!=text:raise ValueError()
            raise ValueError()
        except Exception as error:
            self.close()
            try:
                print(json.dumps({'realtime_wire_failure':{
                    'reason':self._failure_reason or _exception_reason(error),
                    'provider_code':self._provider_failure,'response_status':self._response_status,
                    'incomplete_reason':self._incomplete_reason}}),file=sys.stderr,flush=True)
            except Exception:pass  # Optional diagnostics must preserve failure semantics.
            raise ProviderError('realtime_wire_unavailable') from None


def connect_realtime(settings,key,instructions,guard):
    if guard() is not True:raise ProviderError('realtime_cancelled')
    if type(key) is not str or not key or any(x in key for x in '\r\n\0'):raise ProviderError('realtime_key_required')
    module=verified_websocket(Path(settings.realtime_vendor_dir),settings.realtime_vendor_sha256)
    socket=None
    try:
        if guard() is not True:raise ValueError()
        socket=module.create_connection('wss://api.openai.com/v1/realtime?model='+MODEL,
            header=['Authorization: Bearer '+key],timeout=15,redirect_limit=0,suppress_origin=True,
            enable_multithread=True,http_no_proxy=['*'],http_proxy_host=None,
            sslopt={'cert_reqs':ssl.CERT_REQUIRED,'check_hostname':True})
        return RealtimeSocket(socket,instructions,guard)
    except Exception:
        if socket is not None:
            try:socket.shutdown()
            except Exception:pass
        raise ProviderError('realtime_connect_unavailable') from None
