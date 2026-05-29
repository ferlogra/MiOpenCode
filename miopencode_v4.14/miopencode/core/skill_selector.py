# -*- coding: utf-8 -*-
from __future__ import unicode_literals
import re
from miopencode.core.lifecycle import allowlisted, lifecycle_state
STOP = set(['de','la','el','y','o','a','en','para','con','sin','un','una','que','the','and','or','to','in','for','with','on','of'])

def tok(s):
    s = (s or '').lower()
    s = re.sub(r'[^a-z0-9áéíóúüñ\- ]+',' ', s)
    return [t for t in s.split() if t and t not in STOP]

def relevance(prompt, text):
    p=set(tok(prompt)); d=set(tok(text))
    if not p or not d:
        return 0.0
    return float(len(p.intersection(d))) / float(max(1, len(p.union(d))))

def select(prompt, registry, combined_score_fn, disabled_store, history_store, cfg):
    scfg = cfg.get('skills') or {}
    top_k = int(scfg.get('top_k', 3))
    threshold = float(scfg.get('threshold', 0.12))
    out=[]
    for idx in registry.all():
        name = idx.name
        if disabled_store.is_disabled(name) and not allowlisted(name, cfg):
            continue
        state, _ = lifecycle_state(name, history_store.get(name), cfg)
        penalty = 0.15 if state == 'quarantine' else 0.0
        r = relevance(prompt, name + ' ' + (idx.description or ''))
        if r <= 0:
            continue
        s = float(combined_score_fn(name))
        final = 0.7*r + 0.3*s - penalty
        if final >= threshold:
            out.append((final, r, s, state, idx))
    out.sort(key=lambda x: x[0], reverse=True)
    return out[:top_k]
