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

def append_jsonl(path, record):
    path = _expand(path)
    _ensure_dir(path)
    rec = dict(record)
    rec.setdefault('ts', time.time())
    line = json.dumps(rec, ensure_ascii=False)
    try:
        with io.open(path, 'a', encoding='utf-8') as f:
            f.write(line + '\n')
    except Exception:
        with open(path, 'ab') as f:
            f.write((line + '\n').encode('utf-8'))
