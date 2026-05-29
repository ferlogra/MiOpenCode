# -*- coding: utf-8 -*-
from __future__ import unicode_literals
import threading, time
class EventBus(object):
    def __init__(self):
        self._subs={}
        self._lock=threading.Lock()
    def subscribe(self,event,fn):
        with self._lock:
            self._subs.setdefault(event, []).append(fn)
    def emit(self,event,payload):
        with self._lock:
            hs=list(self._subs.get(event, [])) + list(self._subs.get('*', []))
        for h in hs:
            try: h(event,payload)
            except Exception: pass
        return {'ts': time.time(), 'event': event, 'payload': payload}
