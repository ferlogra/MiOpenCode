# -*- coding: utf-8 -*-
from __future__ import unicode_literals
class CommandRegistry(object):
    def __init__(self):
        self._cmds={}
    def register(self,name,fn,help_text=''):
        if not name.startswith('/'):
            name='/' + name
        self._cmds[name.lower()]={'fn':fn,'help':help_text}
    def dispatch(self,app,line):
        if not line:
            return None
        parts=line.strip().split(None,1)
        cmd=parts[0].lower(); arg=parts[1] if len(parts)>1 else ''
        if cmd in self._cmds:
            return self._cmds[cmd]['fn'](app,arg)
        return None
    def help_lines(self):
        out=[]
        for k in sorted(self._cmds.keys()):
            out.append('%-14s %s' % (k, self._cmds[k].get('help','')))
        return '\n'.join(out)
