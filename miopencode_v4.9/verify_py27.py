# -*- coding: utf-8 -*-
# Verificador estático para compatibilidad Python 2.7.
# Uso (en host con python2.7): python2.7 verify_py27.py miopencode
# Comprueba patrones de sintaxis no soportada en 2.7 y ejecuta py_compile.
from __future__ import print_function, unicode_literals
import os, sys, re, py_compile

BANNED = [
  (re.compile(r"(^|[^A-Za-z0-9_])f(['"])"), 'f-string'),
  (re.compile(r"async"), 'async'),
  (re.compile(r"await"), 'await'),
  (re.compile(r"nonlocal"), 'nonlocal'),
  (re.compile(r"yield\s+from"), 'yield from'),
  (re.compile(r"def\s+\w+\([^\)]*:[^\)]*\)"), 'type annotation (param)'),
  (re.compile(r"def\s+\w+\([^\)]*\)\s*->"), 'type annotation (return)'),
]

ROOT = sys.argv[1] if len(sys.argv)>1 else 'miopencode'

bad=[]
for base,dirs,files in os.walk(ROOT):
  for fn in files:
    if fn.endswith('.py'):
      p=os.path.join(base,fn)
      try:
        txt=open(p,'rb').read().decode('utf-8','replace')
      except Exception:
        try:
          txt=open(p,'r').read()
        except Exception:
          txt=''
      for rgx,name in BANNED:
        if rgx.search(txt):
          bad.append((p,name))

errs=[]
for base,dirs,files in os.walk(ROOT):
  for fn in files:
    if fn.endswith('.py'):
      p=os.path.join(base,fn)
      try:
        py_compile.compile(p, doraise=True)
      except Exception as e:
        errs.append((p, str(e)))

if bad:
  print('BANNED SYNTAX FOUND:')
  for p,n in bad:
    print(' -', p, '=>', n)

if errs:
  print('PY_COMPILE ERRORS:')
  for p,e in errs:
    print(' -', p, '=>', e)

if bad or errs:
  sys.exit(2)
print('OK: static checks + py_compile passed for', ROOT)
