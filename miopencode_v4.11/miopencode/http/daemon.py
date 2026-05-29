# -*- coding: utf-8 -*-
from __future__ import print_function, unicode_literals
import json
from miopencode.core.compat import to_bytes, to_text
try:
    from BaseHTTPServer import HTTPServer, BaseHTTPRequestHandler
except Exception:
    from http.server import HTTPServer, BaseHTTPRequestHandler

def _read_body(h):
    try:
        length=int(h.headers.get('Content-Length') or '0')
    except Exception:
        length=0
    return h.rfile.read(length) if length>0 else b''

def _json(h, code, obj):
    body=to_bytes(json.dumps(obj, ensure_ascii=False))
    h.send_response(code)
    h.send_header('Content-Type','application/json; charset=utf-8')
    h.send_header('Content-Length', str(len(body)))
    h.end_headers()
    h.wfile.write(body)

class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        return
    def do_GET(self):
        if self.path.startswith('/v1/health'):
            return _json(self,200,{'ok':True})
        return _json(self,404,{'error':'not_found'})
    def do_POST(self):
        if self.path.startswith('/v1/chat'):
            raw=_read_body(self)
            try:
                payload=json.loads(to_text(raw)) if raw else {}
            except Exception:
                return _json(self,400,{'error':'invalid_json'})
            prompt=payload.get('prompt') or payload.get('input')
            if not prompt:
                return _json(self,400,{'error':'missing_prompt'})
            out=self.server.app.agent.run(prompt)
            return _json(self,200,{'output': out})
        return _json(self,404,{'error':'not_found'})

class DaemonServer(HTTPServer):
    def __init__(self, host, port, app):
        self.app=app
        HTTPServer.__init__(self,(host,int(port)),Handler)
