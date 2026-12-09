"""Request-local real model deltas; previews never count as validated learning evidence."""
import json, os, threading, time
from contextlib import contextmanager

LOCAL = threading.local()
PATHS = {'/api/ai/help', '/api/chat', '/api/coach/chat', '/api/lab/feedback', '/api/lab/audio',
         '/api/lab/generate', '/api/vocab/feedback', '/api/vocab/explain', '/api/vocab/generate', '/api/reference/generate', '/api/manage/generate'}
# 口语提速 (2026-12-09): 情景对话 answers a scene's turn as named events (DialogTransport) when the page asks with
# Accept: text/event-stream and FLOW_DIALOG_STREAM is on (unset: the 内测版 only). Its material dialogues and the
# end-of-round summary stay one JSON answer, as does every request without the header.
DIALOG = '/api/next/dialog'
SHADOW = '/api/next/shadow'


def dialog_on():
    v = os.getenv('FLOW_DIALOG_STREAM', '').strip().lower()
    if v in ('on', '1', 'true', 'yes'): return True
    if v in ('off', '0', 'false', 'no'): return False
    return __import__('next_service')._beta()


def wants(path, accept, data):
    """Whether this request is answered as a stream (app.py): PATHS as before, and 情景对话 (its own branch in app.py,
    with the other /api/next routes) when dialog_on() and the request is a scene's turn or a material dialogue's answer."""
    if accept != 'text/event-stream': return False
    if path not in (DIALOG, SHADOW): return path in PATHS
    if path == SHADOW: return dialog_on() and isinstance(data, dict)  # 跟读: the local score first (next_service._local_early), then the result
    if not (dialog_on() and isinstance(data, dict)) or data.get('end'): return False
    # a scene's turn, and a material's dialogue from its first answer on (its opening stays whole)
    return isinstance(data.get('scenario'), str) or (isinstance(data.get('pack'), str) and bool(data.get('history')))

def events(response):
    """Bounded SSE parser, handles CRLF, multiline data, comments and Unicode."""
    lines=[]; size=0
    for raw in response:
        if len(raw)>262144: raise ValueError('Oversized stream frame')
        line=raw.decode('utf-8').rstrip('\r\n')
        if not line:
            if lines: yield '\n'.join(lines)
            lines=[];size=0
        elif line.startswith('data:'):
            value=line[5:].lstrip(' ');size+=len(value)
            if size>262144: raise ValueError('Oversized stream frame')
            lines.append(value)
    if lines: yield '\n'.join(lines)

@contextmanager
def observe(callback,structured=True):
    old=getattr(LOCAL,'callback',None); prior=getattr(LOCAL,'structured',True)
    LOCAL.callback=callback;LOCAL.structured=structured
    try: yield
    finally: LOCAL.callback=old;LOCAL.structured=prior

def active(): return bool(getattr(LOCAL,'callback',None))
def emit(event):
    callback=getattr(LOCAL,'callback',None)
    if callback: callback(event)
def named():
    """The page reads named events (DialogTransport): output_service.dialog sends heard / sentence / audio itself."""
    return bool(getattr(LOCAL,'named',False)) and active()
def release():
    """The model is done: the learner's AI queue place (ai_jobs) is given up before the stream's last waits (app.py)."""
    done=getattr(LOCAL,'release',None);LOCAL.release=None
    if done:done()

@contextmanager
def watch(callback):
    """callback(raw) with the model's whole answer so far, at each delta of a streamed call (chat_service). Server side
    only: never written to a page (output_service.dialog cuts the reply into sentences from it)."""
    old=getattr(LOCAL,'raw',None);LOCAL.raw=callback
    try: yield
    finally: LOCAL.raw=old
def partial(raw):
    callback=getattr(LOCAL,'raw',None)
    if callback: callback(raw)

def preview(raw, structured=True):
    if not structured:return raw
    source=raw.strip()
    if source.startswith('```'):source=source[source.find('\n')+1:]
    output=[]
    labels={'reply':'','strength':'做得好的地方','next_question':'下一小步','meaning':'本句词义','explanation':'语境讲解','example':'例句','translation':'中文理解','title':'待审核标题','body':'待审核语料'}
    def visible(path,value):
        label=None
        if len(path)==1 and path[0] in labels:label=labels[path[0]]
        elif len(path)==3 and path[0]=='priorities' and isinstance(path[1],int) and path[2] in ('issue','evidence','suggestion'):
            label=str(path[1]+1)+'. '+{'issue':'修改重点','evidence':'原句依据','suggestion':'如何修改'}[path[2]]
        elif len(path)==3 and path[0]=='items' and isinstance(path[1],int) and path[2] in ('word','meaning','example'):
            label='待审核词条 '+str(path[1]+1)
        if label is not None and value:output.append((label+'\n' if label else '')+value)
    def string(i):
        start=i;i+=1;escaped=False
        while i<len(source):
            if not escaped and source[i]=='"':
                try:return json.loads(source[start:i+1]),i+1,True
                except ValueError:return '',i+1,False
            if not escaped and source[i]=='\\':escaped=True
            else:escaped=False
            i+=1
        token=source[start:]
        for cut in range(min(7,len(token))):
            try:return json.loads((token if cut==0 else token[:-cut])+'"'),i,False
            except ValueError:pass
        return '',i,False
    def skip(i):
        while i<len(source) and source[i].isspace():i+=1
        return i
    def value(i,path,depth=0):
        i=skip(i)
        if i>=len(source) or depth>16:return len(source)
        if source[i]=='"':
            text,end,complete=string(i);visible(path,text);return end
        if source[i]=='{':
            i=skip(i+1)
            while i<len(source) and source[i]=='"':
                key,i,complete=string(i)
                if not complete:return len(source)
                i=skip(i)
                if i>=len(source) or source[i]!=':':return len(source)
                i=skip(value(i+1,path+(key,),depth+1))
                if i<len(source) and source[i]==',':i=skip(i+1)
                else:break
            return i+1 if i<len(source) and source[i]=='}' else len(source)
        if source[i]=='[':
            i=skip(i+1);index=0
            while i<len(source) and source[i]!=']':
                i=skip(value(i,path+(index,),depth+1));index+=1
                if i<len(source) and source[i]==',':i=skip(i+1)
                else:break
            return i+1 if i<len(source) and source[i]==']' else len(source)
        while i<len(source) and source[i] not in ',}]':i+=1
        return i
    value(0,())
    return '\n\n'.join(output)

class Transport:
    def __init__(self,handler,path):
        self.handler=handler;self.path=path;self.lock=threading.Lock();self.closed=False
        self.stop=threading.Event();self.start=time.monotonic()
        handler.send_response(200);handler.headers_common('text/event-stream; charset=utf-8')
        handler.send_header('Cache-Control','no-store');handler.send_header('X-Accel-Buffering','no')
        handler.send_header('Connection','close');handler.end_headers();handler.close_connection=True
        self.write({'type':'status','message':'已收到，正在连接 AI；可以继续编辑或练习。'})
        threading.Thread(target=self.heartbeat,daemon=True).start()
    def write(self,event):
        with self.lock:
            if self.closed:return
            try:
                self.handler.wfile.write(('data: '+json.dumps(event,ensure_ascii=False)+'\n\n').encode());self.handler.wfile.flush()
            except (OSError,ValueError):self.closed=True
    def heartbeat(self):
        while not self.stop.wait(5):
            self.write({'type':'heartbeat','elapsed':round(time.monotonic()-self.start)})
    def finish(self,obj,status):
        self.stop.set();self.write({'type':'result','status':status,'data':obj})


class DialogTransport(Transport):
    """/api/next/dialog as named SSE events: heard, sentence, audio (sent by output_service.dialog through emit with
    {'event': name, 'data': {...}}), then result (the same JSON the page gets without the header) or error. Previews and
    status lines are not sent; a comment line keeps the connection open while the model hears the recording."""
    def __init__(self,handler,path,clean=None):
        self.clean=clean or (lambda s:s)
        super().__init__(handler,path)
    def frame(self,text):
        data=text.encode('utf-8',errors='replace')  # a lone surrogate is a '?', never taken for a closed connection
        with self.lock:
            if self.closed:return
            try:self.handler.wfile.write(data);self.handler.wfile.flush()
            except (OSError,ValueError):self.closed=True
    def write(self,event):
        if isinstance(event,dict) and isinstance(event.get('event'),str):
            self.frame('event: '+event['event']+'\ndata: '+self.clean(json.dumps(event.get('data') or {},ensure_ascii=False))+'\n\n')
    def heartbeat(self):
        while not self.stop.wait(5):self.frame(': ping\n\n')
    def finish(self,obj,status):
        self.stop.set()
        if status==200:self.write({'event':'result','data':obj})
        else:self.write({'event':'error','data':{**(obj if isinstance(obj,dict) else {}),'status':status}})
        with self.lock:self.closed=True  # result or error is the last event: a voice made later is not sent

