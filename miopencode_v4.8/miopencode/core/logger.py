# -*- coding: utf-8 -*-
# FUNCIONALIDAD: logging en color (celeste) y contador de tokens.
# REQUERIDO POR: miopencode/cli/main.py y miopencode/agent/*.py
from __future__ import print_function, unicode_literals
import os

LEVELS = ['debug','info','warning','critical','all']
_level = 'info'
_C = '[96m'  # celeste
_R = '[0m'

def set_level(lv):
    global _level
    lv = (lv or '').strip().lower()
    if lv in LEVELS:
        _level = lv
    return _level

def get_level():
    return _level

def enabled(lv):
    lv = (lv or '').strip().lower()
    if _level == 'all':
        return True
    return lv == _level

def _safe_text(x):
    try:
        return x if isinstance(x, str) else str(x)
    except Exception:
        try:
            return repr(x)
        except Exception:
            return '<unprintable>'

def log(lv, msg):
    if not enabled(lv):
        return
    line = '[%s] %s' % (lv.upper(), _safe_text(msg))
    try:
        if os.environ.get('NO_COLOR'):
            print(line)
        else:
            print(_C + line + _R)
    except Exception:
        try:
            print(line)
        except Exception:
            pass

class TokenCounter(object):
    def __init__(self):
        self.session_total = 0
        self.by_skill = {}

    def add(self, n, skill=None):
        try:
            n = int(n)
        except Exception:
            n = 0
        if n < 0:
            n = 0
        self.session_total += n
        if skill:
            self.by_skill[skill] = int(self.by_skill.get(skill, 0)) + n

    def snapshot(self):
        return {'session_total': int(self.session_total), 'by_skill': dict(self.by_skill)}
