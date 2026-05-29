# -*- coding: utf-8 -*-
from __future__ import unicode_literals
import io, os, re
try:
    import yaml
except Exception:
    yaml=None
from miopencode.core.paths import walk_up_dirs
FRONT=re.compile(r'^---\s*\n(.*?)\n---\s*\n?(.*)$', re.DOTALL)

class SkillIndex(object):
    def __init__(self, name, description, path, source='project'):
        self.name=name
        self.description=description
        self.path=path
        self.source=source

class SkillRegistry(object):
    def __init__(self):
        self._skills={}
    def load(self, cwd='.'):
        for d in walk_up_dirs(cwd, stop_at_git=True):
            base=os.path.join(d,'.opencode','skills')
            if os.path.isdir(base):
                for child in sorted(os.listdir(base)):
                    p=os.path.join(base,child,'SKILL.md')
                    if os.path.isfile(p):
                        idx=self._parse(p,'project')
                        self._skills.setdefault(idx.name, idx)
        g=os.path.expanduser('~/.config/opencode/skills')
        if os.path.isdir(g):
            for child in sorted(os.listdir(g)):
                p=os.path.join(g,child,'SKILL.md')
                if os.path.isfile(p):
                    idx=self._parse(p,'global')
                    self._skills.setdefault(idx.name, idx)
    def _parse(self, path, source):
        txt=io.open(path,'r',encoding='utf-8',errors='replace').read()
        m=FRONT.match(txt)
        name=os.path.basename(os.path.dirname(path))
        desc='(sin description)'
        if m and yaml is not None:
            try:
                fm=yaml.safe_load(m.group(1)) or {}
            except Exception:
                fm={}
            name=(fm.get('name') or name).strip()
            desc=(fm.get('description') or desc).strip()
        return SkillIndex(name, desc, path, source)
    def all(self):
        return [self._skills[k] for k in sorted(self._skills.keys())]
    def get(self, name):
        return self._skills.get(name)

def load_body(idx):
    txt=io.open(idx.path,'r',encoding='utf-8',errors='replace').read()
    m=FRONT.match(txt)
    body=m.group(2) if m else txt
    return body.strip()
