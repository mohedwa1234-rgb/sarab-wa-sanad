"""Read-only Render server. The only network read is our fixed public repo snapshot."""
import json
import os
import threading
import time
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from socketserver import ThreadingMixIn
from urllib.parse import urlsplit
from . import site,state
from .network import read

PUBLIC_SNAPSHOT='https://raw.githubusercontent.com/mohedwa1234-rgb/sarab-wa-sanad/main/public/snapshot.json'


class Snapshot:
    def __init__(self, store=state.DEFAULT_STORE, *, remote=True, transport=read,
                 clock=time.monotonic, retry=180):
        self.bundle=state.load(store)
        self.remote=remote; self.transport=transport; self.clock=clock; self.retry=retry
        self.cached=None; self.kind='baked' if remote else 'static'; self.next_attempt=-1
        self.guard=threading.Lock()

    def get(self):
        if not self.remote: return self.bundle,'static'
        if self.clock()>=self.next_attempt and self.guard.acquire(blocking=False):
            try:
                if self.clock()>=self.next_attempt:
                    self.next_attempt=self.clock()+self.retry
                    try:
                        fresh=state.decode(self.transport(PUBLIC_SNAPSHOT,allowed={PUBLIC_SNAPSHOT},limit=state.VAR_MAX,timeout=4))
                        prior=(self.cached or self.bundle)['updated']
                        if prior and (not fresh['updated'] or datetime.fromisoformat(fresh['updated']) < datetime.fromisoformat(prior)):
                            raise ValueError('snapshot rollback')
                        self.cached=fresh; self.kind='remote'
                    except Exception:
                        self.kind='last_good' if self.cached is not None else 'baked'
            finally:
                self.guard.release()
        d=self.cached if self.cached is not None else self.bundle
        if self.kind=='remote' and d['updated'] and datetime.now(timezone.utc)-datetime.fromisoformat(d['updated'])>timedelta(hours=30):
            return d,'stale'
        return d,self.kind


class Server(ThreadingMixIn, HTTPServer):
    daemon_threads=True
    request_queue_size=16
    def __init__(self,address,snapshot):
        self.snapshot=snapshot
        self.limit=threading.BoundedSemaphore(12)
        self.css=site.CSS.read_bytes()
        super().__init__(address,Handler)
    def get_request(self):
        sock,addr=super().get_request(); sock.settimeout(8); return sock,addr
    def process_request(self, request, client_address):
        if not self.limit.acquire(blocking=False):
            self.shutdown_request(request); return
        try: super().process_request(request,client_address)
        except BaseException:
            self.limit.release(); raise
    def process_request_thread(self,*args):
        try: super().process_request_thread(*args)
        finally: self.limit.release()


class Handler(BaseHTTPRequestHandler):
    server_version='SarabReadOnly/1.0'
    sys_version=''
    def log_message(self,*args): pass  # do not persist visitor paths or identifiers
    def reply(self,status,data,ctype,head=False):
        self.send_response(status)
        self.send_header('Content-Type',ctype)
        self.send_header('Content-Length',str(len(data)))
        self.send_header('Cache-Control','no-cache')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Referrer-Policy','no-referrer')
        self.send_header('Content-Security-Policy',"default-src 'none'; style-src 'self'; img-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
        self.end_headers()
        if not head: self.wfile.write(data)
    def read_path(self,head=False):
        try: u=urlsplit(self.path)
        except ValueError: u=None
        p=u.path if u and not u.netloc and not u.scheme and not u.query and not u.fragment else ''
        if p=='/health':
            return self.reply(200,b'{"status":"ok","mode":"read-only","schedule":"github-actions"}\n','application/json',head)
        if p=='/style.css': return self.reply(200,self.server.css,'text/css; charset=utf-8',head)
        if p in ('/','/index.html','/snapshot.json'):
            d,source=self.server.snapshot.get()
            if p=='/snapshot.json': return self.reply(200,json.dumps(d,ensure_ascii=False).encode(),'application/json; charset=utf-8',head)
            return self.reply(200,site.render(d,source).encode(),'text/html; charset=utf-8',head)
        return self.reply(404,b'Not found\n','text/plain',head)
    def do_GET(self): self.read_path()
    def do_HEAD(self): self.read_path(True)
    def deny(self): self.reply(405,b'Read-only\n','text/plain')
    do_POST=do_PUT=do_DELETE=do_PATCH=do_OPTIONS=deny


def main():
    port=int(os.environ.get('PORT','10000'))
    with Server(('0.0.0.0',port),Snapshot(remote=os.environ.get('SARAB_LOCAL_ONLY')!='1')) as server:
        server.serve_forever()


if __name__=='__main__': main()
