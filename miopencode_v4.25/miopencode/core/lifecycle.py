# -*- coding: utf-8 -*-
from __future__ import unicode_literals

def allowlisted(name, cfg):
    return name in ((cfg.get('skills') or {}).get('allowlist') or [])

def lifecycle_state(name, history, cfg):
    if allowlisted(name, cfg):
        return 'ok', 'allowlisted'
    lc = cfg.get('lifecycle') or {}
    window = int(lc.get('window', 10))
    recent = (history or [])[-window:]
    if len(recent) < window:
        return 'ok', None
    fails = recent.count(False)
    if fails == window:
        return 'disabled', 'window_fail_%d' % window
    if fails > window // 2:
        return 'quarantine', 'degraded_%d_of_%d' % (fails, window)
    return 'ok', None
