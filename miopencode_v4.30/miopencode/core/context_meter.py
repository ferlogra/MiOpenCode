# -*- coding: utf-8 -*-
from __future__ import print_function, unicode_literals

def estimate_tokens(text):
    if not text:
        return 0
    try:
        return int((len(text) + 3) / 4)
    except Exception:
        return 0

def emit_usage(model_name, scope, text):
    tok = estimate_tokens(text)
    print('[MODEL]', model_name)
    print('[SCOPE]', scope)
    print('[TOKENS_EST]', tok)
    return tok
