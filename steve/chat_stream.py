"""Bounded Chat Completions SSE; no retries, proxy, redirects or text logging."""
import http.client
import json
import time
import urllib.request
from urllib.parse import urlsplit
from .config import endpoint_is_local,validate_url
from .dialogue import validate_history
from .persona import system_prompt
from .providers import ProviderError


def chat_stream_transport(req,timeout,guard,deadline,clock=time.monotonic):
    connection=response=None
    def remaining():
        if guard() is not True:raise ProviderError('request_cancelled')
        left=deadline-clock()
        if left<=0:raise ProviderError('stream_deadline')
        return min(timeout,left)
    try:
        validate_url(req.full_url);u=urlsplit(req.full_url)
        if u.scheme=='https':kind=http.client.HTTPSConnection
        elif endpoint_is_local(req.full_url):kind=http.client.HTTPConnection
        else:raise ProviderError('insecure_stream_endpoint')
        connection=kind(u.hostname,u.port,timeout=remaining())
        connection.request('POST',u.path or '/',body=req.data,headers=dict(req.header_items()))
        sock=connection.sock;sock.settimeout(remaining());response=connection.getresponse()
        if response.status!=200:raise ProviderError('stream_http_error')
        while True:
            sock.settimeout(remaining());chunk=response.read1(8192);remaining()
            if not chunk:break
            yield chunk
    finally:
        if response is not None:response.close()
        if connection is not None:connection.close()


def _events(source,check):
    pending=bytearray();data=[];event_size=total=events=0
    for chunk in source:
        check()
        if type(chunk) is not bytes or not chunk:raise ValueError('invalid_stream_chunk')
        total+=len(chunk)
        if total>65536:raise ValueError('stream_size_limit')
        pending.extend(chunk)
        while b'\n' in pending:
            at=pending.index(10);line=bytes(pending[:at]).rstrip(b'\r');del pending[:at+1]
            if len(line)>8192:raise ValueError('stream_event_limit')
            if not line:
                if data:
                    events+=1
                    if events>1024:raise ValueError('stream_event_limit')
                    yield b'\n'.join(data).decode('utf-8')
                data=[];event_size=0
            elif line.startswith(b'data:'):
                value=line[5:].lstrip(b' ');event_size+=len(value)
                if event_size>8192:raise ValueError('stream_event_limit')
                data.append(value)
            elif not (line.startswith(b':') or line.startswith((b'event:',b'id:',b'retry:'))):
                raise ValueError('invalid_sse_field')
        if len(pending)>8192:raise ValueError('stream_line_limit')
    if pending or data:raise ValueError('incomplete_sse_event')


def iter_chat(client,text,history):
    client.last_usage={};source=events=None
    try:
        history=validate_history(text,history)
        with client._lock:
            if client._count>=client.settings.max_requests:raise ValueError('process_request_limit')
            client._count+=1
        s=client.settings
        body={'model':s.model,'messages':[{'role':'system','content':system_prompt(s)},*history,{'role':'user','content':text}],
              s.token_parameter:s.max_output_tokens,'store':False,'stream':True,'stream_options':{'include_usage':True}}
        if s.reasoning_effort:body['reasoning_effort']=s.reasoning_effort
        headers={'Content-Type':'application/json','Accept':'text/event-stream'}
        if client._key:headers['Authorization']='Bearer '+client._key
        req=urllib.request.Request(s.base_url.rstrip('/')+'/chat/completions',data=json.dumps(body).encode(),headers=headers,method='POST')
        deadline=time.monotonic()+min(s.timeout+33,55)
        def check():
            if client.cancel_guard() is not True:raise ProviderError('request_cancelled')
            if time.monotonic()>=deadline:raise ProviderError('stream_deadline')
        check();transport=client._stream_transport or chat_stream_transport
        source=iter(transport(req,s.timeout,client.cancel_guard,deadline));events=_events(source,check)
        count=0;meaningful=False;finished=False;usage={};usage_seen=False
        for data in events:
            check()
            if data=='[DONE]':
                if not finished or not meaningful:raise ValueError('incomplete_chat_stream')
                client.last_usage=usage;return
            doc=json.loads(data)
            if type(doc) is not dict or doc.get('error'):raise ValueError('chat_stream_error')
            if doc.get('usage') is not None:
                value=doc['usage']
                if usage_seen or type(value) is not dict:raise ValueError('invalid_stream_usage')
                if not all(type(value.get(k)) is int and 0<=value[k]<=1_000_000 for k in ('prompt_tokens','completion_tokens')):
                    raise ValueError('invalid_stream_usage')
                usage={k:value[k] for k in ('prompt_tokens','completion_tokens')};usage_seen=True
            choices=doc.get('choices')
            if type(choices) is not list or len(choices)>1:raise ValueError('invalid_stream_choices')
            if not choices:continue
            item=choices[0]
            if type(item) is not dict or item.get('index')!=0 or finished:raise ValueError('invalid_stream_choice')
            delta=item.get('delta')
            if type(delta) is not dict or delta.get('tool_calls') or delta.get('function_call') or delta.get('refusal'):
                raise ValueError('non_text_stream')
            if delta.get('role') not in (None,'assistant'):raise ValueError('invalid_stream_role')
            finish=item.get('finish_reason')
            if finish is not None:
                if finish!='stop':raise ValueError('incomplete_stream_finish')
                finished=True
            part=delta.get('content')
            if part is not None:
                if type(part) is not str:raise ValueError('invalid_stream_content')
                count+=len(part)
                if count>4000:raise ValueError('stream_text_limit')
                meaningful=meaningful or bool(part.strip())
                if part:yield part
        raise ValueError('stream_done_required')
    except Exception:
        client.last_usage={};raise ProviderError('provider_stream_unavailable') from None
    finally:
        for iterator in (events,source):
            close=getattr(iterator,'close',None)
            if close is not None:close()
