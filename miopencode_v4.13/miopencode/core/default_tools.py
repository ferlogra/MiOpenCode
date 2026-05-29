# -*- coding: utf-8 -*-
from __future__ import unicode_literals
import io, os

def read_file(path, max_bytes=200000):
    p=os.path.abspath(os.path.expanduser(path))
    with open(p,'rb') as f:
        data=f.read(max_bytes+1)
    if len(data)>max_bytes:
        data=data[:max_bytes] + b"\n\n[TRUNCADO]"
    try:
        return data.decode('utf-8','replace')
    except Exception:
        return str(data)

def list_dir(path='.', max_items=200):
    p=os.path.abspath(os.path.expanduser(path))
    out=[]
    for i,name in enumerate(sorted(os.listdir(p))):
        if i>=max_items:
            out.append('[... truncado ...]')
            break
        full=os.path.join(p,name)
        out.append(('dir\t' if os.path.isdir(full) else 'file\t') + name)
    return '\n'.join(out)

def write_file(path, content, overwrite=False):
    p=os.path.abspath(os.path.expanduser(path))
    if os.path.exists(p) and not overwrite:
        raise RuntimeError('Existe (overwrite=false): %s' % p)
    d=os.path.dirname(p)
    if d and not os.path.isdir(d):
        try: os.makedirs(d)
        except Exception: pass
    with io.open(p,'w',encoding='utf-8') as f:
        f.write(content)
    return 'OK'
