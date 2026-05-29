# -*- coding: utf-8 -*-
# FUNCIONALIDAD: logging en color (celeste) y contador de tokens.
# REQUERIDO POR: miopencode/cli/main.py y miopencode/agent/*.py
# NOTA: Nivel TRACE entre debug e info para agent_trace (v4.10)
from __future__ import print_function, unicode_literals
import os
import sys

LEVELS = ['trace','debug','info','warning','critical','all']
_level = 'info'
_TRACE_FILE = None
_trace_fd = None
_C = '\x1b[96m'  # celeste
_R = '\x1b[0m'

def set_trace_file(path):
    global _TRACE_FILE, _trace_fd
    _TRACE_FILE = path
    if path:
        try:
            d = os.path.dirname(path)
            if d and not os.path.isdir(d):
                os.makedirs(d)
            _trace_fd = open(path, 'a')
        except Exception:
            _trace_fd = None
    return path

def get_trace_file():
    return _TRACE_FILE

def close_trace_file():
    global _trace_fd
    if _trace_fd:
        try:
            _trace_fd.close()
        except Exception:
            pass
        _trace_fd = None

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
    idx = LEVELS.index(_level) if _level in LEVELS else 2
    lv_idx = LEVELS.index(lv) if lv in LEVELS else 2
    return lv_idx >= idx

def _safe_text(x):
    try:
        return x if isinstance(x, str) else str(x)
    except Exception:
        try:
            return repr(x)
        except Exception:
            return '<unprintable>'

def _write_trace(line):
    if _trace_fd:
        try:
            _trace_fd.write(line + '\n')
            _trace_fd.flush()
        except Exception:
            pass

def log(lv, msg):
    if not enabled(lv):
        return
    line = '[%s] %s' % (lv.upper(), _safe_text(msg))
    _write_trace(line)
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
