# -*- coding: utf-8 -*-
from __future__ import unicode_literals
import io, os, re
try:
    import yaml
except Exception:
    yaml=None
from miopencode.core.paths import walk_up_dirs
FRONT=re.compile(r'^---\s*\n(.*?)\n---\s*\n?(.*)$', re.DOTALL)
class CommandTemplate(object):
    def __init__(self,name,description,template,model=None,agent=None,path=None,source=None):
        self.name=name
        self.description=description
        self.template=template
        self.model=model
        self.agent=agent
        self.path=path
        self.source=source

def _read(p):
    return io.open(p,'r',encoding='utf-8',errors='replace').read()

def substitute(template,arg):
    out=(template or '').replace('$ARGUMENTS', arg or '')
    parts=(arg or '').split()
    for i in range(1,10):
        out=out.replace('$%d'%i, parts[i-1] if len(parts)>=i else '')
    return out

def discover(cwd='.'):
    out=[]
    seen=set()
    for d in walk_up_dirs(cwd, stop_at_git=True):
        base=os.path.join(d,'.opencode','commands')
        if os.path.isdir(base):
            for fn in sorted(os.listdir(base)):
                if fn.endswith('.md') and fn not in seen:
                    seen.add(fn)
                    out.append(os.path.join(base,fn))
    g=os.path.expanduser('~/.config/opencode/commands')
    if os.path.isdir(g):
        for fn in sorted(os.listdir(g)):
            if fn.endswith('.md') and fn not in seen:
                seen.add(fn)
                out.append(os.path.join(g,fn))
    return out
class CommandCatalog(object):
    def __init__(self):
        self._cmds={}
    def load(self,cwd='.'):
        for p in discover(cwd):
            self._cmds[self._parse(p).name]=self._parse(p)
    def _parse(self,p):
        txt=_read(p)
        name=os.path.splitext(os.path.basename(p))[0]
        desc=''; model=None; agent=None; body=txt
        m=FRONT.match(txt)
        if m and yaml is not None:
            try:
                fm=yaml.safe_load(m.group(1)) or {}
            except Exception:
                fm={}
            desc=(fm.get('description') or '').strip()
            model=fm.get('model') or None
            agent=fm.get('agent') or None
            body=m.group(2)
        return CommandTemplate(name, desc, body.strip(), model, agent, p, 'md')
    def get(self,name):
        return self._cmds.get(name)
