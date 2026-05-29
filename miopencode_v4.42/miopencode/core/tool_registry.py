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
    def call(self, tool_name, **kwargs):
        if tool_name not in self._tools:
            raise KeyError('Tool no registrada: %s' % tool_name)
        # v4.31: aplicar alias de parametros
        if tool_name in self._PARAM_ALIASES:
            for old, new in self._PARAM_ALIASES[tool_name].items():
                if old in kwargs and new not in kwargs:
                    kwargs[new] = kwargs.pop(old)
        # v4.32: se renombro name→tool_name para evitar conflicto con
        # tools cuyo primer parametro se llama 'name' (ej: stage_save)
        return self._tools[tool_name]['fn'](**kwargs)
    def list(self):
        return sorted([(k,v.get('help','')) for k,v in self._tools.items()])
