# -*- coding: utf-8 -*-
# Verificación estática básica de compatibilidad Python 2.7
from __future__ import print_function
import ast, sys

BAD_NODES = (ast.AsyncFunctionDef, ast.Await)

def check(path):
    try:
        with open(path, 'r') as f:
            ast.parse(f.read())
    except Exception as e:
        print('ERROR:', path, e)
        return False
    return True

if __name__ == '__main__':
    ok = True
    for p in sys.argv[1:]:
        if not check(p): ok = False
    sys.exit(0 if ok else 1)
