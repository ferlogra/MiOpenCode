# -*- coding: utf-8 -*-
from __future__ import print_function, unicode_literals
import sys
PY2 = (sys.version_info[0] == 2)
if PY2:
    text_type = unicode
    binary_type = str
else:
    text_type = str
    binary_type = bytes

try:
    input_fn = raw_input
except Exception:
    input_fn = input

def to_bytes(s, encoding='utf-8'):
    if s is None:
        return b''
    if isinstance(s, binary_type):
        return s
    return s.encode(encoding, 'replace')

def to_text(b, encoding='utf-8'):
    if b is None:
        return u''
    if isinstance(b, text_type):
        return b
    return b.decode(encoding, 'replace')
