# -*- coding: utf-8 -*-
from __future__ import unicode_literals

import io
import re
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

# =============================================================================
# v4.18 – Gestión de ficheros temporales de etapas (stage temp store)
# =============================================================================

_STAGE_SESSION_PATH = None


def set_stage_session_path(path):
    global _STAGE_SESSION_PATH
    _STAGE_SESSION_PATH = path


def get_stage_session_path():
    return _STAGE_SESSION_PATH


def stage_save(name, content):
    """
    Guarda contenido en un fichero temporal de etapa.
    name: nombre descriptivo (ej: 'html_crudo', 'contenido_extraido')
    content: texto a guardar
    Devuelve ruta del fichero creado.
    """
    import re, io
    from datetime import datetime

    session = get_stage_session_path()
    if not session:
        raise RuntimeError('No hay sesion de etapas activa. Usa /staged primero.')

    safe = re.sub(r'[^a-zA-Z0-9_\-]+', '_', name)[:40]
    ts = datetime.now().strftime('%H%M%S')
    filename = 'temp_%s_%s.txt' % (safe, ts)
    fpath = os.path.join(session, filename)

    if not os.path.isdir(session):
        os.makedirs(session)

    with io.open(fpath, 'w', encoding='utf-8') as f:
        f.write(content)

    register_temp_file(fpath)
    return fpath


def stage_read(name=None, stage_number=None):
    """
    Lee contenido de ficheros temporales de etapa.
    - name: busca por nombre parcial en el filename
    - stage_number: busca por numero de etapa
    Si no se especifica filtro, devuelve listado de todos los ficheros.
    """
    import io

    session = get_stage_session_path()
    if not session:
        raise RuntimeError('No hay sesion de etapas activa.')

    if not os.path.isdir(session):
        return '(sin ficheros de etapa)'

    files = sorted(os.listdir(session))
    if not files:
        return '(sin ficheros de etapa)'

    if name:
        matching = [f for f in files if name.lower() in f.lower()]
        if not matching:
            return '(no se encontro fichero con: %s)' % name
        fpath = os.path.join(session, matching[0])
        with io.open(fpath, 'r', encoding='utf-8', errors='replace') as f:
            return f.read()

    if stage_number is not None:
        prefix = 'stage_%04d_' % int(stage_number)
        matching = [f for f in files if f.startswith(prefix)]
        if not matching:
            return '(no se encontro etapa %d)' % stage_number
        fpath = os.path.join(session, matching[0])
        with io.open(fpath, 'r', encoding='utf-8', errors='replace') as f:
            return f.read()

    parts = []
    for f in files:
        fpath = os.path.join(session, f)
        try:
            st = os.stat(fpath)
            parts.append('- %s (%d bytes)' % (f, st.st_size))
        except Exception:
            parts.append('- %s' % f)
    return 'Ficheros de etapa:\n' + '\n'.join(parts)


def stage_list():
    """Lista todas las etapas completadas en la sesion actual."""
    session = get_stage_session_path()
    if not session:
        return '(sin sesion activa)'

    from miopencode.core.stager import Stager
    stager = Stager(os.path.dirname(session))
    stages = stager.list_stages(session)

    if not stages:
        return '(sin etapas completadas)'

    parts = ['Etapas completadas (%d):' % len(stages)]
    for s in stages:
        parts.append('  Etapa %d: %s (%d bytes)' %
                     (s['stage'], s['file'], s['size']))
    return '\n'.join(parts)


def stage_status():
    """Estado completo de la sesion de etapas."""
    session = get_stage_session_path()
    if not session:
        return 'Sesion de etapas: INACTIVA'

    from miopencode.core.stager import Stager
    stager = Stager(os.path.dirname(session))

    plan = stager.load_plan(session)
    stages = stager.list_stages(session)

    lines = ['Sesion de etapas: ACTIVA']
    lines.append('Directorio: %s' % session)

    if plan:
        lines.append('Plan: %d etapas definidas' % len(plan.stages))
        for s in plan.stages:
            done = any(st['stage'] == s.number for st in stages)
            status = 'COMPLETADA' if done else 'PENDIENTE'
            lines.append('  Etapa %d [%s]: %s - %s' %
                        (s.number, status, s.name, s.description))

    lines.append('')
    lines.append('Ficheros temporales: %d' % len(stages))
    for s in stages:
        lines.append('  %s' % s['file'])

    return '\n'.join(lines)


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

def _html_to_text(html):
    """
    v4.40: Extrae texto legible de HTML usando el parser de la stdlib.
    Similar a la funcion homonima en stager.py.
    """
    if not html:
        return ''
    try:
        from html.parser import HTMLParser
    except ImportError:
        try:
            from HTMLParser import HTMLParser
        except ImportError:
            return html

    class _Extractor(HTMLParser):
        def __init__(self):
            if sys.version_info[0] < 3:
                HTMLParser.__init__(self)
            else:
                super(_Extractor, self).__init__()
            self.result = []
            self._skip = False
            self._skip_tags = set(['script', 'style', 'nav', 'footer', 'header',
                                   'noscript', 'iframe', 'svg', 'canvas', 'title',
                                   'head', 'meta', 'link'])
            self._block_tags = set(['p', 'br', 'div', 'li', 'h1', 'h2', 'h3',
                                    'h4', 'h5', 'h6', 'tr', 'td', 'th', 'blockquote',
                                    'pre', 'hr', 'article', 'section'])

        def handle_starttag(self, tag, attrs):
            if tag in self._skip_tags:
                self._skip = True

        def handle_endtag(self, tag):
            if tag in self._skip_tags:
                self._skip = False
            if tag in self._block_tags and self.result:
                self.result.append('\n')

        def handle_data(self, data):
            if not self._skip:
                t = data.strip()
                if t:
                    self.result.append(t + ' ')

        def handle_entityref(self, name):
            if not self._skip:
                self.result.append(' ')

        def handle_charref(self, name):
            if not self._skip:
                self.result.append(' ')

        def handle_comment(self, data):
            pass

    try:
        parser = _Extractor()
        parser.feed(html)
        parser.close()
        texto = ''.join(parser.result)
        texto = re.sub(r'[ \t]+', ' ', texto)
        texto = re.sub(r'\n\s*\n', '\n\n', texto)
        return texto.strip()
    except Exception:
        return html


def webfetch(url, max_bytes=500000, timeout=20, user_agent=None, format=None):
    """
    v4.14: Descarga una URL.
    v4.40: 
    - user_agent por defecto usa un User-Agent de navegador (evita 403)
    - format='markdown' o 'text' extrae el contenido limpio del HTML
    """
    if not url:
        raise RuntimeError('URL vacía')

    if not user_agent:
        user_agent = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) '
                      'AppleWebKit/537.36 (KHTML, like Gecko) '
                      'Chrome/124.0.0.0 Safari/537.36')

    data = None
    http_error = None

    # Intentar con requests (si disponible)
    try:
        import requests
        from requests.exceptions import HTTPError as RequestsHTTPError
        try:
            r = requests.get(url, timeout=timeout, headers={
                'User-Agent': user_agent,
                'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
                'Accept-Language': 'en-US,en;q=0.5',
            })
            r.raise_for_status()
            data = r.content
        except RequestsHTTPError as e:
            status = e.response.status_code if (hasattr(e, 'response') and e.response is not None) else '?'
            http_error = 'HTTP %s al usar requests' % status
        except Exception:
            pass
    except ImportError:
        pass

    # Fallback a urllib
    if data is None and http_error is None:
        try:
            from urllib.request import Request, urlopen, HTTPError as UrllibHTTPError
        except ImportError:
            try:
                from urllib2 import Request, urlopen, HTTPError as UrllibHTTPError
            except ImportError:
                UrllibHTTPError = None
        if UrllibHTTPError is not None:
            try:
                req = Request(url)
                req.add_header('User-Agent', user_agent)
                data = urlopen(req, timeout=timeout).read(max_bytes + 1)
            except UrllibHTTPError as e:
                code = getattr(e, 'code', '?')
                reason = getattr(e, 'reason', str(e)[:200])
                http_error = 'HTTP %s al usar urllib' % code
            except Exception:
                pass

    if http_error:
        return '[ERROR HTTP] %s - URL: %s' % (http_error, url[:120])

    if data is None:
        return '[ERROR HTTP] Fallo al conectar con %s' % url[:120]

    truncated = len(data) > max_bytes
    data = data[:max_bytes]
    txt = _decode_bytes(data)

    # v4.40: Extraer texto si format lo requiere
    if format and format.lower() in ('markdown', 'text'):
        if _es_html_detect(txt):
            extracted = _html_to_text(txt)
            if extracted:
                txt = extracted

    if truncated:
        txt += "\n\n[TRUNCADO]"
    return txt


def _es_html_detect(texto):
    """Detecta si un texto parece HTML (v4.40)."""
    t = (texto or '').strip().lower()
    return t.startswith('<!doctype') or t.startswith('<html') or '<!DOCTYPE html' in t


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
