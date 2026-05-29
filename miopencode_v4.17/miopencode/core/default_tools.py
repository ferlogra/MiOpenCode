# -*- coding: utf-8 -*-
from __future__ import unicode_literals

import io
import subprocess
import shlex
import sys
import platform
import os
import json


# =============================================================================
# Gestión de temporales y confirmaciones
# =============================================================================

MIOPENCODE_TEMP_FILES = []


def _is_under(path, base):
    try:
        ap = os.path.abspath(path)
        bp = os.path.abspath(base)
        return ap == bp or ap.startswith(bp + os.sep)
    except Exception:
        return False


def _confirm(prompt):
    try:
        ans = input(prompt)
    except Exception:
        try:
            ans = raw_input(prompt)
        except Exception:
            ans = ''
    try:
        ans = (ans or '').strip().lower()
    except Exception:
        ans = ''
    return ans in ('y', 'yes', 's', 'si', 'sí')


def register_temp_file(path):
    try:
        p = os.path.abspath(path)
        if p not in MIOPENCODE_TEMP_FILES:
            MIOPENCODE_TEMP_FILES.append(p)
    except Exception:
        pass


def maybe_cleanup_temp_files():
    if not MIOPENCODE_TEMP_FILES:
        return
    if not _confirm('Se han creado ficheros temporales. ¿Deseas borrarlos ahora? [s/N] '):
        return
    for p in list(MIOPENCODE_TEMP_FILES):
        try:
            if os.path.isfile(p):
                os.remove(p)
        except Exception:
            pass
    del MIOPENCODE_TEMP_FILES[:]


def _decode_bytes(data):
    try:
        return data.decode('utf-8', 'replace')
    except Exception:
        try:
            return unicode(data, 'utf-8', 'replace')
        except Exception:
            return str(data)


# =============================================================================
# Tools base
# =============================================================================

def read_file(path, max_bytes=200000):
    p = os.path.abspath(os.path.expanduser(path))
    with open(p, 'rb') as f:
        data = f.read(max_bytes + 1)
    if len(data) > max_bytes:
        data = data[:max_bytes] + b"\n\n[TRUNCADO]"
    return _decode_bytes(data)


def list_dir(path='.', max_items=200):
    p = os.path.abspath(os.path.expanduser(path))
    out = []
    for i, name in enumerate(sorted(os.listdir(p))):
        if i >= max_items:
            out.append('[... truncado ...]')
            break
        full = os.path.join(p, name)
        out.append(('dir\t' if os.path.isdir(full) else 'file\t') + name)
    return '\n'.join(out)


def write_file(path, content, overwrite=False, temp=False):
    p = os.path.abspath(os.path.expanduser(path))
    cwd = os.path.abspath(os.getcwd())

    if _is_under(p, cwd):
        if not _confirm('Autoriza grabar el fichero en la carpeta de trabajo? %s [s/N] ' % p):
            raise RuntimeError('Escritura no autorizada por el usuario')

    if os.path.exists(p) and not overwrite:
        raise RuntimeError('Existe (overwrite=false): %s' % p)

    d = os.path.dirname(p)
    if d and not os.path.isdir(d):
        try:
            os.makedirs(d)
        except Exception:
            pass

    with io.open(p, 'w', encoding='utf-8') as f:
        f.write(content)

    if temp:
        register_temp_file(p)

    return 'OK'


# =============================================================================
# v4.14 – Acceso web real
# =============================================================================

def webfetch(url, max_bytes=500000, timeout=20, user_agent='miopencode/4.14'):
    if not url:
        raise RuntimeError('URL vacía')

    data = None

    try:
        import requests
        r = requests.get(url, timeout=timeout, headers={'User-Agent': user_agent})
        r.raise_for_status()
        data = r.content
    except Exception:
        pass

    if data is None:
        try:
            from urllib.request import Request, urlopen
        except ImportError:
            from urllib2 import Request, urlopen
        req = Request(url)
        req.add_header('User-Agent', user_agent)
        data = urlopen(req, timeout=timeout).read(max_bytes + 1)

    truncated = len(data) > max_bytes
    data = data[:max_bytes]
    txt = _decode_bytes(data)
    if truncated:
        txt += "\n\n[TRUNCADO]"
    return txt


# =============================================================================
# v4.14 – Acceso a sistema de ficheros
# =============================================================================

def systemfetch(action, path='.', pattern=None, max_bytes=200000, max_items=500, recursive=False):
    p = os.path.abspath(os.path.expanduser(path))
    a = (action or '').lower().strip()

    if a == 'list':
        out = []
        for root, dirs, files in os.walk(p) if recursive else [(p, [], os.listdir(p))]:
            for name in sorted(dirs + files):
                full = os.path.join(root, name)
                rel = os.path.relpath(full, p)
                out.append(('dir\t' if os.path.isdir(full) else 'file\t') + rel)
                if len(out) >= max_items:
                    out.append('[... truncado ...]')
                    return '\n'.join(out)
            if not recursive:
                break
        return '\n'.join(out)

    if a == 'read':
        with open(p, 'rb') as f:
            data = f.read(max_bytes + 1)
        truncated = len(data) > max_bytes
        data = data[:max_bytes]
        txt = _decode_bytes(data)
        if truncated:
            txt += "\n\n[TRUNCADO]"
        return txt

    if a == 'stat':
        st = os.stat(p)
        return json.dumps({
            'path': p,
            'is_file': os.path.isfile(p),
            'is_dir': os.path.isdir(p),
            'size': st.st_size,
            'mtime': st.st_mtime
        }, indent=2, ensure_ascii=False)

    raise RuntimeError('Acción systemfetch no soportada: %s' % action)
# -----------------------------------------------------------------------------
# v4.17: Ejecución segura de comandos del S.O. (herramientas externas)
# -----------------------------------------------------------------------------

_ALLOWED_EXTERNAL = set([
    'python', 'pip', '7zip', 'go', 'npm', 'bun', 'bash', 'powershell',
    # utilidades de resolución
    'where', 'which'
])


def _is_windows():
    try:
        return platform.system().lower().startswith('win')
    except Exception:
        return (os.name == 'nt')


def _which(cmd):
    """Resolución simple de ejecutables compatible Py2/Py3."""
    # Si cmd es ruta absoluta
    try:
        if os.path.isabs(cmd) and os.path.exists(cmd):
            return cmd
    except Exception:
        pass

    path = os.environ.get('PATH', '')
    if not path:
        return None

    exts = ['']
    if _is_windows():
        pathext = os.environ.get('PATHEXT', '.EXE;.BAT;.CMD')
        exts = [e.lower() for e in pathext.split(';') if e]

    for d in path.split(os.pathsep):
        d = d.strip('"')
        if not d:
            continue
        for ext in exts:
            cand = os.path.join(d, cmd + ext)
            try:
                if os.path.exists(cand) and os.path.isfile(cand):
                    return cand
            except Exception:
                pass
    return None


def system_exec(cmd, args=None, timeout=60, cwd=None, max_output=200000):
    """Ejecuta un comando externo de forma controlada.

    - cmd: uno de los allowlisted en _ALLOWED_EXTERNAL
    - args: lista de argumentos (NO texto libre)
    - devuelve JSON con: resolved_path, returncode, stdout, stderr

    Seguridad:
    - no shell=True
    - allowlist estricta
    - límite de salida
    """
    c = (cmd or '').strip().lower()
    if c not in _ALLOWED_EXTERNAL:
        raise RuntimeError('Comando externo no permitido: %s' % c)

    a = args or []
    if not isinstance(a, list):
        raise RuntimeError('args debe ser lista')

    # Resolver binario real
    resolved = None
    if c in ('where', 'which'):
        resolved = c
    elif c == '7zip':
        # nombre común en Windows: 7z / 7za / 7zr
        resolved = _which('7z') or _which('7za') or _which('7zr')
    elif c == 'powershell':
        resolved = _which('powershell') or _which('pwsh')
    else:
        resolved = _which(c)

    if not resolved:
        raise RuntimeError('No se encontró en PATH: %s' % c)

    argv = [resolved] + [str(x) for x in a]

    # Ejecutar
    p = subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd=cwd or os.getcwd())
    try:
        out, err = p.communicate(timeout=int(timeout))
    except TypeError:
        # Py2 no tiene timeout
        out, err = p.communicate()

    try:
        if out is None:
            out = b''
        if err is None:
            err = b''
    except Exception:
        pass

    # truncar
    try:
        if len(out) > int(max_output):
            out = out[:int(max_output)] + b'[TRUNCADO]'
    except Exception:
        pass
    try:
        if len(err) > int(max_output):
            err = err[:int(max_output)] + b'[TRUNCADO]'
    except Exception:
        pass

    def _dec(b):
        try:
            return b.decode('utf-8', 'replace')
        except Exception:
            try:
                return unicode(b, 'utf-8', 'replace')
            except Exception:
                return str(b)

    res = {
        'cmd': c,
        'resolved_path': resolved,
        'argv': argv,
        'returncode': int(p.returncode or 0),
        'stdout': _dec(out),
        'stderr': _dec(err)
    }
    return json.dumps(res, ensure_ascii=False, indent=2)
