# -*- coding: utf-8 -*-
from __future__ import unicode_literals
class ToolRegistry(object):
    # v4.31: alias de parametros para compatibilidad con LLM que genera
    # nombres de parametro incorrectos (p.ej. 'name' en vez de 'path').
    _PARAM_ALIASES = {
        'write_file': {'name': 'path'},
    }

    def __init__(self):
        self._tools={}
    def register(self,name,fn,help_text=''):
        self._tools[name]={'fn':fn,'help':help_text}
    def call(self,name,**kwargs):
        if name not in self._tools:
            raise KeyError('Tool no registrada: %s' % name)
        # v4.31: aplicar alias de parametros
        if name in self._PARAM_ALIASES:
            for old, new in self._PARAM_ALIASES[name].items():
                if old in kwargs and new not in kwargs:
                    kwargs[new] = kwargs.pop(old)
        return self._tools[name]['fn'](**kwargs)
    def list(self):
        return sorted([(k,v.get('help','')) for k,v in self._tools.items()])
