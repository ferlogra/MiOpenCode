# -*- coding: utf-8 -*-
from __future__ import unicode_literals
import io, json, os, time

def _expand(p):
    return os.path.abspath(os.path.expanduser(p))

def _ensure_dir(p):
    d = os.path.dirname(p)
    if d and not os.path.isdir(d):
        try:
            os.makedirs(d)
        except Exception:
            pass

def _read_json(p, default):
    try:
        with io.open(p, 'r', encoding='utf-8', errors='replace') as f:
            return json.loads(f.read())
    except Exception:
        return default

def _write_json(p, obj):
    _ensure_dir(p)
    tmp = p + '.tmp'
    with io.open(tmp, 'w', encoding='utf-8') as f:
        f.write(json.dumps(obj, ensure_ascii=False, indent=2))
    try:
        os.replace(tmp, p)
    except Exception:
        try:
            os.rename(tmp, p)
        except Exception:
            pass

class AutoScoreStore(object):
    def __init__(self, path):
        self.path=_expand(path)
        self.data=_read_json(self.path,{}) or {}
    def _ensure(self,name):
        if name not in self.data:
            self.data[name]={'selected':0,'success':0,'failure':0,'last_selected':None,'score':0.5}
    def mark_selected(self,name):
        self._ensure(name)
        self.data[name]['selected']+=1
        self.data[name]['last_selected']=time.time()
        self._recompute(name)
    def mark_outcome(self,name,ok):
        self._ensure(name)
        self.data[name]['success' if ok else 'failure']+=1
        self._recompute(name)
    def _recompute(self,name):
        s=float(self.data[name].get('success',0))
        sel=float(self.data[name].get('selected',0))
        self.data[name]['score']=(s+1.0)/(sel+2.0)
    def get(self,name,default=0.5):
        return float((self.data.get(name) or {}).get('score', default))
    def save(self):
        _write_json(self.path,self.data)

class HumanFeedbackStore(object):
    def __init__(self, path):
        self.path=_expand(path)
        self.data=_read_json(self.path,{}) or {}
    def rate(self, skill, rating, comment=None):
        try: r=float(rating)
        except Exception: r=0.0
        self.data[skill]={'rating': r,'comment': comment,'ts': time.time()}
        self.save()
    def normalized(self, skill, default=None):
        rec=self.data.get(skill)
        if not rec: return default
        r=float(rec.get('rating',0.0))
        if r<1.0: r=1.0
        if r>5.0: r=5.0
        return (r-1.0)/4.0
    def save(self):
        _write_json(self.path,self.data)

class DisableStore(object):
    def __init__(self, path):
        self.path=_expand(path)
        self.data=_read_json(self.path,{}) or {}
    def disable(self, skill, reason):
        self.data[skill]={'disabled': True,'reason': reason,'ts': time.time()}
        self.save()
    def enable(self, skill):
        if skill in self.data:
            del self.data[skill]
            self.save()
    def is_disabled(self, skill):
        return skill in self.data
    def save(self):
        _write_json(self.path,self.data)

class HistoryStore(object):
    def __init__(self, path):
        self.path=_expand(path)
        self.data=_read_json(self.path,{}) or {}
    def push(self, skill, ok, max_keep=50):
        arr=self.data.get(skill) or []
        arr.append(bool(ok))
        if len(arr)>int(max_keep):
            arr=arr[-int(max_keep):]
        self.data[skill]=arr
        self.save()
    def get(self, skill):
        return self.data.get(skill) or []
    def save(self):
        _write_json(self.path,self.data)


def combined_score(name, auto_store, human_store, human_weight=0.7):
    auto=float(auto_store.get(name,0.5))
    human=human_store.normalized(name, default=None)
    if human is None:
        return auto
    try: w=float(human_weight)
    except Exception: w=0.7
    if w<0: w=0
    if w>1: w=1
    return w*human + (1.0-w)*auto
