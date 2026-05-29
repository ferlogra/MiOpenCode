# -*- coding: utf-8 -*-
from __future__ import unicode_literals
class ToolRegistry(object):
    def __init__(self):
        self._tools={}
    def register(self,name,fn,help_text=''):
        self._tools[name]={'fn':fn,'help':help_text}
    def call(self,name,**kwargs):
        if name not in self._tools:
            raise KeyError('Tool no registrada: %s' % name)
        return self._tools[name]['fn'](**kwargs)
    def list(self):
        return sorted([(k,v.get('help','')) for k,v in self._tools.items()])
