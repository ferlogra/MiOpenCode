# -*- coding: utf-8 -*-
# FUNCIONALIDAD: CLI/REPL de miopencode y comandos internos (/help, /config, /models, /skills, /skillrole...).
# REQUERIDO POR: python -m miopencode.cli.main ; deploy/systemd/miopencode.service ; deploy/windows/install-service.ps1
# NOTA LOG: trazas log('debug', ...) visibles con /levellog debug o /levellog all.
from __future__ import print_function, unicode_literals
import argparse, os, sys, json, csv, io
from datetime import datetime
from miopencode import __version__
from miopencode.core.config import load_config_with_provenance
from miopencode.core.eventbus import EventBus
from miopencode.core.tool_registry import ToolRegistry
from miopencode.core.command_registry import CommandRegistry
from miopencode.core import default_tools
from miopencode.core.skill_loader import SkillRegistry
from miopencode.core.opencode_commands import CommandCatalog, substitute
from miopencode.core.scores import AutoScoreStore, HumanFeedbackStore, DisableStore, HistoryStore, combined_score
from miopencode.core.skill_linter import discover_skill_paths, lint
from miopencode.core.legacy_normalizer import normalize_tree
from miopencode.agent.agent import Agent
from miopencode.agent_trace import set_trace_enabled
from miopencode.plugins.loader import load_plugins
from miopencode.http.daemon import DaemonServer
from miopencode.core.compat import input_fn, PY2, to_text
from miopencode.core.logger import log, set_level, get_level, TokenCounter, set_trace_file, close_trace_file, get_trace_file
from miopencode.core.stager import Stager
from miopencode.core.skill_loader import load_body

TOKEN_COUNTER = TokenCounter()
_TRACE_AGENT = False
_STATE_DIR = None


# Persistencia de modelo por defecto (estado): permite /models <nuevo_modelo>
# Guardado en <state_dir>/default_model.json y aplicado al arrancar.

def _default_model_file():
    global _STATE_DIR
    if not _STATE_DIR:
        return None
    try:
        return os.path.join(_STATE_DIR, 'default_model.json')
    except Exception:
        return None


def load_persisted_default_model():
    path=_default_model_file()
    if not path:
        return None
    try:
        if os.path.isfile(path):
            with io.open(path,'r',encoding='utf-8',errors='replace') as f:
                raw=f.read().strip()
            if not raw:
                return None
            try:
                data=json.loads(raw)
                if isinstance(data, dict):
                    return data.get('model')
                if isinstance(data, (str, bytes)):
                    return data
            except Exception:
                # compat: fichero plano
                return raw
    except Exception:
        return None
    return None


def save_persisted_default_model(model_id):
    path=_default_model_file()
    if not path:
        return False
    try:
        d=os.path.dirname(path)
        if d and not os.path.isdir(d):
            os.makedirs(d)
    except Exception:
        pass
    tmp=path + '.tmp'
    try:
        with io.open(tmp,'w',encoding='utf-8') as f:
            f.write(json.dumps({'model': model_id}, ensure_ascii=False, indent=2))
        try:
            os.replace(tmp, path)
        except Exception:
            try:
                os.rename(tmp, path)
            except Exception:
                return False
        return True
    except Exception:
        return False


def _cell_text(x):
    try:
        return to_text(x)
    except Exception:
        try:
            return to_text(str(x))
        except Exception:
            return to_text(repr(x))


def _ascii_table(headers, rows):
    headers = [_cell_text(h) for h in headers]
    norm_rows = [[_cell_text(c) for c in r] for r in rows]
    widths = [len(h) for h in headers]
    for r in norm_rows:
        for i, c in enumerate(r):
            if i >= len(widths):
                widths.append(len(c))
            else:
                widths[i] = max(widths[i], len(c))
    sep = '+-' + '-+-'.join(['-' * w for w in widths]) + '-+'
    out = [sep,
           '| ' + ' | '.join([headers[i].ljust(widths[i]) for i in range(len(headers))]) + ' |',
           sep]
    for r in norm_rows:
        out.append('| ' + ' | '.join([r[i].ljust(widths[i]) for i in range(len(headers))]) + ' |')
    out.append(sep)
    return '\n'.join(out)


def _strip_quotes(s):
    s = (s or '').strip()
    if len(s) >= 2 and ((s[0] == s[-1] == '"') or (s[0] == s[-1] == "'")):
        return s[1:-1]
    return s


def _csv_path_from_arg(arg):
    a = _strip_quotes(arg)
    return a.strip() if a.strip() else None


def _parse_csv_path(arg):
    # Admite: "<ruta.csv>", "csv <ruta.csv>", y rutas entre comillas
    a=(arg or '').strip()
    if not a:
        return None
    parts=a.split()
    if len(parts) >= 2 and parts[0].lower() == 'csv':
        return _strip_quotes(' '.join(parts[1:]))
    for t in parts:
        tt=_strip_quotes(t)
        if tt.lower().endswith('.csv'):
            return tt
    return None


def _sort_rows_by_first(rows):
    def keyfn(r):
        try:
            return _cell_text(r[0]).lower()
        except Exception:
            return ''
    return sorted(rows, key=keyfn)


def _truncate64(s):
    t = _cell_text(s)
    return (t[:64] + '...') if len(t) > 64 else t


def _ensure_dir_for(path):
    d = os.path.dirname(path)
    if d and not os.path.isdir(d):
        try:
            os.makedirs(d)
        except Exception:
            pass


def _write_csv(csv_path, headers, rows):
    _ensure_dir_for(csv_path)
    if PY2:
        f = open(csv_path, 'wb')
        try:
            w = csv.writer(f)
            w.writerow([_cell_text(h).encode('utf-8') for h in headers])
            for r in rows:
                w.writerow([_cell_text(c).encode('utf-8') for c in r])
        finally:
            try:
                f.close()
            except Exception:
                pass
    else:
        with io.open(csv_path, 'w', encoding='utf-8', newline='') as f:
            w = csv.writer(f)
            w.writerow([_cell_text(h) for h in headers])
            for r in rows:
                w.writerow([_cell_text(c) for c in r])


def _render_table(headers, rows, csv_path=None):
    rows = _sort_rows_by_first(list(rows))
    headers2 = ['#'] + list(headers)
    rows2 = []
    for i, r in enumerate(rows, start=1):
        rows2.append([str(i)] + list(r))
    table = _ascii_table(headers2, rows2)
    if csv_path:
        _write_csv(csv_path, headers2, rows2)
        table += '\nCSV generado: %s (%d registros)' % (csv_path, len(rows2))
    return table


def _context_banner(app):
    d = app.cfg.get('defaults') or {}
    backend = d.get('backend', '')
    model = d.get('model', '')
    state_dir = os.path.expanduser((app.cfg.get('state') or {}).get('dir', '~/.local/state/miopencode'))
    layers = list(app.cfg_layers or [])
    lines = []
    lines.append('[CTX] directorio_actual: %s' % os.getcwd())
    lines.append('[CTX] backend: %s' % (backend or '-'))
    lines.append('[CTX] modelo: %s' % (model or '-'))
    lines.append('[CTX] skills: %d' % (len(app.skills.all()) if app.skills else 0))
    lines.append('[CTX] comandos(md): %d' % (len(getattr(app.oc_cmds, '_cmds', {}) or {})))
    lines.append('[CTX] dir_estado: %s' % state_dir)
    if layers:
        lines.append('[CTX] capas config (de menor a mayor prioridad):')
        for ly in layers:
            lines.append('  - %s' % ly)
    return '\n'.join(lines)


def _parse_flags_and_csv(arg):
    a=(arg or '').strip()
    toks=a.split()
    flags=set(); kv={}; csv_path=None
    i=0
    while i < len(toks):
        t=toks[i]
        if t.startswith('--'):
            if '=' in t:
                k,v=t.split('=',1)
                kv[k]=v
            else:
                flags.add(t)
                if t=='--only' and i+1 < len(toks):
                    kv['--only']=toks[i+1]
                    i += 2
                    continue
            i += 1
            continue
        if csv_path is None and (t.lower().endswith('.csv') or ('/' in t) or ('\\' in t)):
            csv_path=t
        i += 1
    return flags, kv, csv_path


def _flatten(obj, prefix=''):
    # returns list of (path, value)
    items=[]
    if isinstance(obj, dict):
        for k in sorted(obj.keys()):
            p = (prefix + '.' + k) if prefix else k
            items.extend(_flatten(obj[k], p))
    elif isinstance(obj, list):
        items.append((prefix, obj))
    else:
        items.append((prefix, obj))
    return items


def _stringify(v):
    if isinstance(v, (dict, list)):
        return json.dumps(v, ensure_ascii=False)
    try:
        return str(v)
    except Exception:
        return repr(v)


def build_app():
    base_dir=os.path.dirname(os.path.abspath(__file__))
    cfg, prov, env_subst, layers = load_config_with_provenance('.')
    events=EventBus()

    skills=SkillRegistry(); skills.load(os.getcwd())
    oc=CommandCatalog(); oc.load(os.getcwd())

    tools=ToolRegistry()
    tools.register('read_file', default_tools.read_file, 'Lee un fichero')
    tools.register('list_dir', default_tools.list_dir, 'Lista un directorio')
    tools.register('write_file', default_tools.write_file, 'Escribe un fichero')

    # v4.14: tools adicionales
    tools.register('webfetch', default_tools.webfetch, 'Descarga una URL (HTML/texto)')
    tools.register('systemfetch', default_tools.systemfetch, 'Acceso a ficheros/carpetas (list/read/stat)')
    tools.register('system_exec', default_tools.system_exec, 'Ejecuta comandos externos allowlisted (seguro)')

    # v4.18: tools de gestion de etapas temp
    tools.register('stage_save', default_tools.stage_save, 'Guarda contenido en fichero temporal de etapa')
    tools.register('stage_read', default_tools.stage_read, 'Lee contenido de fichero temporal de etapa')
    tools.register('stage_list', default_tools.stage_list, 'Lista etapas completadas en la sesion')
    tools.register('stage_status', default_tools.stage_status, 'Estado completo de la sesion de etapas')

    commands=CommandRegistry()

    state_dir=os.path.expanduser((cfg.get('state') or {}).get('dir','~/.local/state/miopencode'))
    global _STATE_DIR
    _STATE_DIR = state_dir

    # Aplica modelo por defecto persistido (si existe)
    try:
        pm = load_persisted_default_model()
        if pm:
            d = cfg.get('defaults') or {}
            if not isinstance(d, dict):
                d = {}
            d['model'] = pm
            cfg['defaults'] = d
    except Exception:
        pass

    ROLE_SKILLS_FILE=os.path.join(state_dir,'role_skills.json')

    def _load_role_skills():
        defaults={'orquestador':'opencode-orchestrator', 'resumen-tareas':'task-synthesizer', 'compacta-contexto':'context-packer'}
        try:
            if os.path.isfile(ROLE_SKILLS_FILE):
                with io.open(ROLE_SKILLS_FILE,'r',encoding='utf-8',errors='replace') as f:
                    data=json.loads(f.read())
                if isinstance(data, dict):
                    defaults.update(data)
        except Exception:
            pass
        return defaults

    def _save_role_skills(data):
        try:
            d=os.path.dirname(ROLE_SKILLS_FILE)
            if d and not os.path.isdir(d):
                os.makedirs(d)
        except Exception:
            pass
        tmp=ROLE_SKILLS_FILE + '.tmp'
        try:
            with io.open(tmp,'w',encoding='utf-8') as f:
                f.write(json.dumps(data, ensure_ascii=False, indent=2))
            try:
                os.replace(tmp, ROLE_SKILLS_FILE)
            except Exception:
                try:
                    os.rename(tmp, ROLE_SKILLS_FILE)
                except Exception:
                    pass
        except Exception:
            pass

    telemetry_path=os.path.join(state_dir,'telemetry.jsonl')
    stores={
        'auto': AutoScoreStore(os.path.join(state_dir,'skill_scores.json')),
        'human': HumanFeedbackStore(os.path.join(state_dir,'skill_feedback.json')),
        'disabled': DisableStore(os.path.join(state_dir,'disabled_skills.json')),
        'history': HistoryStore(os.path.join(state_dir,'skill_history.json')),
        'telemetry_path': telemetry_path
    }

    agent=Agent(cfg, skills, oc, tools, commands, events, stores)

    class App(object):
        pass
    app=App()
    app.base_dir=base_dir
    app.cfg=cfg
    app.cfg_prov=prov
    app.cfg_layers=layers
    app.cfg_env_subst=env_subst
    app.events=events
    app.skills=skills
    app.oc_cmds=oc
    app.tools=tools
    app.commands=commands
    app.agent=agent
    app.stores=stores
    app.role_skills=_load_role_skills()
    app.version=__version__
    app.should_exit=False

    # built-in commands
    def _help(app,arg):
        return '\n'.join([
            'miopencode v%s' % app.version,
            'REPL: python -m miopencode.cli.main',
            'Un solo uso: python -m miopencode.cli.main "<prompt>"',
            '',
            'Comandos internos:',
            app.commands.help_lines(),
            '',
            'Comandos estilo OpenCode: /<nombre> desde .opencode/commands/*.md'
        ])

    def _context(app,arg):
        return _context_banner(app)

    def _levellog(app,arg):
        lv=(arg or '').strip().lower()
        cur=set_level(lv)
        return 'LOG_LEVEL=' + cur

    def _tokens(app,arg):
        return json.dumps(TOKEN_COUNTER.snapshot(), ensure_ascii=False, indent=2)

    def _skillrole(app,arg):
        a=(arg or '').strip()
        defaults={'orquestador':'', 'resumen-tareas':'task-synthesizer', 'compacta-contexto':'context-packer'}

        def _role_alias(r):
            aliases={'orchestrator':'orquestador','task-summarizer':'resumen-tareas','task-summary':'resumen-tareas',
                     'context-packer':'compacta-contexto','context':'compacta-contexto','summary':'resumen-tareas'}
            r=(r or '').strip().lower()
            return aliases.get(r, r)

        if not a:
            log('debug','/skillrole: listado de rol->skill (con source/path/description)')
            rows=[]
            for role in sorted(app.role_skills.keys()):
                sname=app.role_skills.get(role) or ''
                idx=app.skills.get(sname) if sname else None
                rows.append([role,
                             sname or '(no configurado)',
                             (idx.source if idx else ''),
                             (idx.path if idx else ''),
                             (idx.description if idx else '')])
            return _render_table(['rol','skill','source','path','description'], rows, None)

        parts=a.split()
        if parts[0] == '--reset':
            log('debug','/skillrole --reset: restaurando defaults')
            app.role_skills = dict(defaults)
            _save_role_skills(app.role_skills)
            return 'OK: mapeo restaurado a defaults'

        if parts[0] == '--export':
            if len(parts) < 2:
                return 'Uso: /skillrole --export <ruta.json>'
            out_path=_strip_quotes(' '.join(parts[1:]))
            log('debug','/skillrole --export -> %s' % out_path)
            try:
                d=os.path.dirname(out_path)
                if d and not os.path.isdir(d):
                    os.makedirs(d)
            except Exception:
                pass
            with io.open(out_path,'w',encoding='utf-8') as f:
                f.write(json.dumps(app.role_skills, ensure_ascii=False, indent=2))
            return 'Exportado: %s' % out_path

        if parts[0] == '--import':
            if len(parts) < 2:
                return 'Uso: /skillrole --import <ruta.json>'
            in_path=_strip_quotes(' '.join(parts[1:]))
            log('debug','/skillrole --import <- %s' % in_path)
            if not os.path.isfile(in_path):
                return 'No existe: %s' % in_path
            try:
                with io.open(in_path,'r',encoding='utf-8',errors='replace') as f:
                    data=json.loads(f.read())
            except Exception as e:
                return 'JSON inválido: %s' % e
            if not isinstance(data, dict):
                return 'JSON inválido: se esperaba objeto {rol:skill}'
            newmap=dict(defaults)
            for k,v in data.items():
                role=_role_alias(k)
                if role not in newmap:
                    continue
                sname=(v or '').strip()
                if sname and (app.skills.get(sname) is None):
                    return 'Skill no encontrada en import: %s' % sname
                newmap[role]=sname
            app.role_skills=newmap
            _save_role_skills(app.role_skills)
            return 'OK: importado desde %s' % in_path

        role=_role_alias(parts[0])
        rest=' '.join(parts[1:]).strip() if len(parts)>1 else ''
        if role not in app.role_skills:
            return 'Rol no válido. Usa: ' + ', '.join(sorted(app.role_skills.keys()))
        if not rest:
            return 'Rol %s -> %s' % (role, app.role_skills.get(role) or '(no configurado)')
        sname=rest
        if sname and (app.skills.get(sname) is None):
            return 'Skill no encontrada: %s' % sname
        log('debug','/skillrole: asignando rol=%s -> skill=%s' % (role, sname))
        app.role_skills[role]=sname
        _save_role_skills(app.role_skills)
        return 'OK: %s -> %s' % (role, sname or '(no configurado)')

    def _run_role(app, role, text):
        log('debug','_run_role: role=%s' % role)
        sname=app.role_skills.get(role) or ''
        if not sname:
            return 'No hay skill configurada para %s (usa /skillrole %s <skill>)' % (role, role)
        if app.skills.get(sname) is None:
            return 'Skill configurada no existe: %s' % sname
        log('info','[main:run_role] Ejecuci\u00f3n forzada rol=%s skill=%s (interno)' % (role, sname))
        return app.agent.run(text, selected_override=[sname])

    def _orquestador(app,arg):
        return _run_role(app, 'orquestador', arg or '')

    def _resumen_tareas(app,arg):
        return _run_role(app, 'resumen-tareas', arg or '')

    def _compacta_contexto(app,arg):
        return _run_role(app, 'compacta-contexto', arg or '')

    def _exit(app,arg):
        app.should_exit=True
        return 'Saliendo...'

    def _newsession(app,arg):
        global _TRACE_AGENT
        close_trace_file()
        if _TRACE_AGENT and _STATE_DIR:
            ts = datetime.now().strftime('%Y%m%d_%H%M%S')
            log_path = os.path.join(_STATE_DIR, 'session_' + ts + '.log')
            set_trace_file(log_path)
            log('info', '[main:newsession] Nueva sesion: %s (interno)' % log_path)
            return 'Nueva sesion: %s' % log_path
        return 'Sin trace_agent activo. Usa --trace-agent al iniciar.'

    def _restoressession(app,arg):
        if not arg.strip():
            return 'Uso: /restoressession <fichero> [available-skills]'
        parts = arg.strip().split(None, 1)
        sess_file = parts[0]
        avail = parts[1] if len(parts) > 1 else ''
        if not os.path.isfile(sess_file):
            return 'Fichero no encontrado: %s' % sess_file
        try:
            with io.open(sess_file, 'r', encoding='utf-8', errors='replace') as f:
                lines = f.readlines()
        except Exception as e:
            return 'Error leyendo: %s' % e
        skills = [s.strip() for s in avail.split(',')] if avail else []
        restored = {'file': sess_file, 'lines': len(lines), 'skills': skills}
        log('info', '[main:restoressession] Sesion restaurada desde: %s (interno)' % sess_file)
        return 'Sesion restaurada: %s' % json.dumps(restored, ensure_ascii=False)

    def _skills(app,arg):
        csv_path = _parse_csv_path(arg) or _csv_path_from_arg(arg)
        rows=[]
        for s in app.skills.all():
            rows.append([s.name, s.source, s.description, s.path])
        return _render_table(['name','source','description','path'], rows, csv_path)

    def _models(app,arg):
        a=(arg or '').strip()

        # /models <nuevo_modelo> -> valida (existe), prueba (responde) y persiste
        if a and not (a in ('--json','json') or '--json' in a.split() or a.lower().endswith('.csv') or a.lower().startswith('csv ') or a.lower().startswith('csv\t')):
            requested = a
            try:
                models_resp = app.agent.list_models()
            except Exception as e:
                return 'ERROR: no se pudo obtener la lista de modelos: %s' % e

            data=[]
            if isinstance(models_resp, dict) and 'data' in models_resp and isinstance(models_resp['data'], list):
                data=models_resp['data']
            elif isinstance(models_resp, list):
                data=models_resp

            if not data:
                return 'ERROR: no hay modelos disponibles para validar el cambio. Use /models para ver detalle.'

            aliases={}
            ids=set()
            for mm in data:
                if isinstance(mm, dict):
                    mid = mm.get('id') or mm.get('model') or ''
                    if mid:
                        ids.add(mid)
                    name = mm.get('name') or mm.get('display_name') or ''
                    if name and mid and name not in aliases:
                        aliases[name]=mid
                else:
                    try:
                        mid = str(mm)
                    except Exception:
                        mid = ''
                    if mid:
                        ids.add(mid)

            if requested in ids:
                model_id = requested
            elif requested in aliases:
                model_id = aliases[requested]
            else:
                return 'ERROR: modelo no disponible: %s' % requested

            try:
                ok, err = app.agent.probe_model(model_id, timeout_tokens=1)
            except Exception as e:
                ok, err = False, str(e)
            if not ok:
                return 'ERROR: el modelo no responde o no es accesible: %s (%s)' % (model_id, (err or 'sin detalle'))

            d = app.cfg.get('defaults') or {}
            if not isinstance(d, dict):
                d = {}
            d['model'] = model_id
            app.cfg['defaults'] = d
            try:
                app.agent.model = model_id
            except Exception:
                pass
            try:
                save_persisted_default_model(model_id)
            except Exception:
                pass
            return 'OK: modelo por defecto establecido: %s' % model_id

        if a in ('--json','json') or '--json' in a.split():
            return json.dumps(app.agent.list_models(), ensure_ascii=False, indent=2)

        csv_path = _parse_csv_path(arg) or _csv_path_from_arg(arg)
        models_resp=app.agent.list_models()
        data=[]
        if isinstance(models_resp, dict) and 'data' in models_resp and isinstance(models_resp['data'], list):
            data=models_resp['data']
        elif isinstance(models_resp, list):
            data=models_resp

        current=(app.cfg.get('defaults') or {}).get('model','')
        rows=[]
        for mm in data:
            if isinstance(mm, dict):
                mid=mm.get('id','') or mm.get('model','') or ''
                owned=(mm.get('owned_by') or '')
            else:
                mid=str(mm)
                owned=''
            mark='*' if (current and mid==current) else ''
            rows.append([mid, owned, mark])

        if not rows:
            rows.append([current or '(no disponible)', '', '*'])

        return _render_table(['model','owned_by','default'], rows, csv_path)

    def _models_list(app,arg):
        flags, kv, csv_path = _parse_flags_and_csv(arg)
        csv_path = _parse_csv_path(arg) or csv_path or _csv_path_from_arg(arg)
        only_default = (kv.get('--only','').lower() == 'default') or ('--only=default' in (arg or ''))

        d=app.cfg.get('defaults') or {}
        default_model=d.get('model','')
        backend_name=d.get('backend','')
        backend_cfg=(app.cfg.get('backends') or {}).get(backend_name) or {}
        api_env=backend_cfg.get('api_key_env')
        api_present = bool(os.environ.get(api_env,'')) if api_env else True
        models_resp=app.agent.list_models()
        data=[]
        if isinstance(models_resp, dict) and 'data' in models_resp and isinstance(models_resp['data'], list):
            data=models_resp['data']
        elif isinstance(models_resp, list):
            data=models_resp
        mlcfg=(app.cfg.get('models_list') or {})
        probe_limit=int(mlcfg.get('probe_limit', 10))
        do_probe=bool(mlcfg.get('probe', True))
        rows=[]
        if not data:
            note='OK' if api_present else ('Falta %s' % api_env)
            probed='no'; responds='no'
            if do_probe and api_present and default_model:
                ok, err = app.agent.probe_model(default_model)
                probed='si'; responds='si' if ok else 'no'
                if err: note=err[:80]
            rows.append([default_model or '(no configurado)', backend_name or '-', 'si' if default_model else 'no', probed, responds, note])
            if only_default:
                rows = [r for r in rows if len(r)>2 and r[2]=='si']
            return _render_table(['model','backend','default','probed','responde','nota'], rows, csv_path)

        probed_count=0
        for m in data:
            mid = m.get('id') if isinstance(m, dict) else str(m)
            owned = (m.get('owned_by') if isinstance(m, dict) else '') or ''
            is_def = (mid == default_model)
            probed='no'; responds='n/a'; note=owned
            if do_probe and api_present and (is_def or probed_count < probe_limit):
                ok, err = app.agent.probe_model(mid)
                probed='si'; responds='si' if ok else 'no'
                if err: note=(owned + ' | ' if owned else '') + err[:80]
                probed_count += 1
            rows.append([mid, backend_name, 'si' if is_def else 'no', probed, responds, note])

        if only_default:
            rows = [r for r in rows if len(r)>2 and r[2]=='si']
        return _render_table(['model','backend','default','probed','responde','nota'], rows, csv_path)

    def _config(app,arg):
        flags, kv, csv_path = _parse_flags_and_csv(arg)
        only = kv.get('--only')
        if only and only.endswith('*'):
            only = only[:-1]
        diff = ('--diff' in flags)

        items=_flatten(app.cfg, '')
        rows=[]

        if diff:
            hist = (app.cfg_prov or {}).get('__history__') or {}
            for path,val in items:
                p = path if path else '.'
                if only and not p.startswith(only):
                    continue
                chain = hist.get(p) or hist.get(path) or []
                uniq=[]
                for s in chain:
                    if s not in uniq:
                        uniq.append(s)
                if len(uniq) > 1:
                    rows.append([p, ' -> '.join(uniq), _truncate64(_stringify(val))])
            header='CONFIG DIFF ENTRE CAPAS (v4.5)'
            return header + '\n\n' + _render_table(['ruta','capas','valor'], rows, csv_path)

        for path,val in items:
            p = path if path else '.'
            if only and not p.startswith(only):
                continue
            src=app.cfg_prov.get(path,'(no definido)')
            rows.append([p, src, _truncate64(_stringify(val))])

        header='CONFIG MERGEADO (v4.5)\n' + 'Capas (baja→alta):\n- ' + '\n- '.join(app.cfg_layers)
        if app.cfg_env_subst:
            header += 'Sustituciones {env:VAR} detectadas:\n' + '\n'.join(['- %s (x%d)' % (k, app.cfg_env_subst[k]) for k in sorted(app.cfg_env_subst.keys())])
        return header + '\n\n' + _render_table(['ruta','origen','valor'], rows, csv_path)

    def _lint(app,arg):
        lcfg=(app.cfg.get('lint') or {})
        min_score=float(lcfg.get('min_score',0.4))
        weight=float((app.cfg.get('score') or {}).get('human_weight',0.7))
        def score_fn(n):
            return combined_score(n, app.stores['auto'], app.stores['human'], human_weight=weight)
        report=lint(discover_skill_paths('.'), score_fn, min_score=min_score)
        return json.dumps(report, ensure_ascii=False, indent=2)

    def _normalize(app,arg):
        changed=normalize_tree(os.path.join(os.getcwd(),'.opencode','skills'))
        return 'Normalizadas: %d\n%s' % (len(changed), '\n'.join(['- '+p for p in changed]))

    def _rate(app,arg):
        parts=arg.split(None,2)
        if len(parts)<2:
            return 'Uso: /rate <skill> <1-5> [comentario]'
        name=parts[0]; rating=parts[1]; comment=parts[2] if len(parts)>2 else None
        app.stores['human'].rate(name, rating, comment)
        return 'OK: feedback guardado'

    def _disabled(app,arg):
        return json.dumps(app.stores['disabled'].data, ensure_ascii=False, indent=2)

    
    # v4.17: comandos de rol (selected_override)
    def _web(app,arg):
        return app.agent.run(arg or '', selected_override=['web-loader'])

    def _fs(app,arg):
        # requiere skill system-loader (incluida en v4.17)
        return app.agent.run(arg or '', selected_override=['system-loader'])

    def _orquestador_cmd(app,arg):
        return app.agent.run(arg or '', selected_override=['opencode-orchestrator'])

    # v4.18: Ejecucion multi-etapa con persistencia en ficheros temporales
    def _staged(app, arg):
        return app.agent.run_staged(arg or '')

    def _stage_status(app, arg):
        return default_tools.stage_status()

    def _stage_reset(app, arg):
        default_tools.set_stage_session_path(None)
        app.agent.stager.reset_session()
        return 'Sesion de etapas reiniciada.'

    # v4.25: Ejecutar un skill especifico por nombre
    def _run_skill(app, arg):
        parts = arg.split(None, 1)
        if len(parts) < 2:
            return 'Uso: /skill <nombre> <prompt>'
        skill_name = parts[0]
        prompt = parts[1]
        idx = app.skills.get(skill_name)
        if not idx:
            return 'Skill no encontrado: %s' % skill_name
        body = load_body(idx)
        skill_prompt = (
            "SKILL: %s\n\n%s\n\nTAREA DEL USUARIO\n%s\n\n"
            "INSTRUCCION:\n"
            "- Sigue el SKILL estrictamente. Usa las herramientas "
            "disponibles para completar la tarea.\n"
            "- Si NO puedes completar la tarea o alguna de sus partes,\n"
            "  responde exactamente en la primera linea:\n"
            "  [ERROR] No se puede completar: <razon>\n"
            "  y luego explica el motivo."
        ) % (skill_name, body, prompt)
        log('info', '[main:run_skill] Ejecutando skill: %s via agent.run() (externo: %s)' % (skill_name, skill_name))
        # Usar agent.run() con todas las herramientas disponibles.
        # _running_stage=True evita re-deteccion del skill (bucle infinito).
        try:
            app.agent._running_stage = True
            result = app.agent.run(skill_prompt)
        finally:
            app.agent._running_stage = False
        if not result or not result.strip():
            return '[ERROR] Skill %s no produjo resultado' % skill_name
        if result.strip().startswith('[ERROR') or result.strip().startswith('ERROR'):
            return result.strip()
        return result

    commands.register('/help', _help, 'Ayuda')
    commands.register('/context', _context, 'Muestra control de contexto')
    commands.register('/levellog', _levellog, 'LevelLog debug|info|warning|critical|all')
    commands.register('/tokens', _tokens, 'Tokens por sesión y por skill')
    commands.register('/skillrole', _skillrole, 'Roles: --reset/--export/--import o lista/asigna')
    commands.register('/orquestador', _orquestador, 'Ejecuta usando skill del rol orquestador')
    commands.register('/resumen-tareas', _resumen_tareas, 'Ejecuta usando skill de resumen de tareas')
    commands.register('/compacta-contexto', _compacta_contexto, 'Ejecuta usando skill de compacta contexto')
    commands.register('/web', _web, 'Fuerza rol WEB (web-loader/webfetch)')
    commands.register('/fs', _fs, 'Fuerza rol FILESYSTEM (system-loader/systemfetch)')
    commands.register('/orquestador', _orquestador_cmd, 'Fuerza rol ORQUESTADOR (opencode-orchestrator)')
    commands.register('/exit', _exit, 'Salir')
    commands.register('/newsession', _newsession, 'Crea nueva sesion de log')
    commands.register('/restoressession', _restoressession, 'Restaura sesion desde fiche')
    commands.register('/skills', _skills, 'Tabla de skills (opcional: export CSV)')
    commands.register('/models', _models, 'Tabla de modelos (opcional: CSV, --json para raw)')
    commands.register('/models-list', _models_list, 'Tabla de modelos + probe (opcional: CSV)')
    commands.register('/model-list', _models_list, 'Alias de /models-list')
    commands.register('/config', _config, 'Tabla config (truncado 64) + origen (opcional: CSV)')
    commands.register('/lint', _lint, 'Linter skills (score mínimo)')
    commands.register('/normalize', _normalize, 'Normaliza skills legacy')
    commands.register('/rate', _rate, 'Feedback humano a una skill')
    commands.register('/disabled', _disabled, 'Lista skills deshabilitadas')

    # v4.18: comandos multi-etapa
    commands.register('/staged', _staged, 'Ejecuta en modo multi-etapa con ficheros temporales')
    commands.register('/stage-status', _stage_status, 'Muestra estado de la sesion de etapas')
    commands.register('/stage-reset', _stage_reset, 'Reinicia la sesion de etapas')

    # v4.25: comando para ejecutar skill por nombre
    commands.register('/skill', _run_skill, 'Ejecuta un skill por nombre: /skill <nombre> <prompt>')

    load_plugins(app.cfg, app, app.events, app.commands, app.tools)
    return app

def repl(app):
    print('miopencode v%s' % app.version)
    print('Escribe /help. Ctrl+D para salir.\n')
    print(_context_banner(app))
    print('')
    while not app.should_exit:
        try:
            line=input_fn('miopencode> ')
        except (EOFError, KeyboardInterrupt):
            print('')
            break
        if not line.strip():
            continue
        try:
            if line.startswith('/'):
                res=app.commands.dispatch(app, line)
                if res is not None:
                    print('\n'+res+'\n')
                    # v4.14: tras cada interacción, si hay temporales, preguntar borrado
                    try:
                        default_tools.maybe_cleanup_temp_files()
                    except Exception:
                        pass
                    continue

                name=line.split(None,1)[0].lstrip('/')
                arg=line.split(None,1)[1] if len(line.split(None,1))>1 else ''
                cmd=app.oc_cmds.get(name)
                if cmd:
                    prompt=substitute(cmd.template, arg)
                    # Comandos internos: sin streaming
                    out=app.agent.run(prompt)
                    print('\n'+out+'\n')
                    try:
                        default_tools.maybe_cleanup_temp_files()
                    except Exception:
                        pass
                else:
                    print('\nComando desconocido\n')
                continue

            # v5.5: streaming SSE + fichas de razonamiento en verde
            _DARK_GREEN = '\033[32m'
            _RESET = '\033[0m'
            _streamed_buf = []
            def _write_fn(chunk):
                _streamed_buf.append(chunk)
                sys.stdout.write(chunk)
                sys.stdout.flush()
            def _reasoning_fn(chunk):
                sys.stdout.write(_DARK_GREEN + chunk + _RESET)
                sys.stdout.flush()

            out=app.agent.run(line, write_fn=_write_fn, reasoning_fn=_reasoning_fn)
            _streamed = ''.join(_streamed_buf)

            if _streamed:
                # El contenido principal ya se imprimio durante el streaming.
                # Solo mostrar el sufijo no stremeado (ej: informacion de fichero).
                if out and len(out) > len(_streamed) and out.startswith(_streamed):
                    sys.stdout.write(out[len(_streamed):])
                sys.stdout.write('\n')
            else:
                # Sin streaming (plan directo, error, etc.): salida normal
                print('\n'+ (out or '') +'\n')

            # v4.14: tras cada interacción, si hay temporales, preguntar borrado
            try:
                default_tools.maybe_cleanup_temp_files()
            except Exception:
                pass

        except Exception as e:
            print('\n[ERROR] %s\n' % e)


def main():
    global _TRACE_AGENT

    # v4.18: Limpieza de ficheros temporales caducados al arrancar
    # Lee config: 'stager.temp_retention_days' con default 7
    try:
        cfg_pre = load_config_with_provenance('.')[0]
        retention_days = float((cfg_pre.get('stager') or {}).get('temp_retention_days', 7))
        state_dir = os.path.expanduser((cfg_pre.get('state') or {}).get('dir', '~/.local/state/miopencode'))
        Stager.cleanup_stale_stages(state_dir, retention_days)
    except Exception:
        pass

    argv = sys.argv[1:]
    has_trace = '--trace-agent' in argv
    if has_trace:
        argv = [a for a in argv if a != '--trace-agent']
        _TRACE_AGENT = True
        set_level('trace')
        set_trace_enabled(True)

    # one-shot (v5.5: streaming + fichas de razonamiento en verde)
    if argv and argv[0] not in ('daemon',) and not argv[0].startswith('-'):
        app = build_app()
        prompt = ' '.join(argv)
        _DARK_GREEN = '\033[32m'
        _RESET = '\033[0m'
        _streamed_buf = []
        def _write_fn(chunk):
            _streamed_buf.append(chunk)
            sys.stdout.write(chunk)
            sys.stdout.flush()
        def _reasoning_fn(chunk):
            sys.stdout.write(_DARK_GREEN + chunk + _RESET)
            sys.stdout.flush()
        out = app.agent.run(prompt, write_fn=_write_fn, reasoning_fn=_reasoning_fn)
        _streamed = ''.join(_streamed_buf)
        if not _streamed:
            print(out)

        # v4.14: si se han generado temporales (write_file temp=True), preguntar borrado
        try:
            default_tools.maybe_cleanup_temp_files()
        except Exception:
            pass

        close_trace_file()
        return 0

    ap=argparse.ArgumentParser(description='miopencode v4.17')
    sub=ap.add_subparsers(dest='cmd')
    d=sub.add_parser('daemon', help='Daemon HTTP')
    d.add_argument('--host', default='127.0.0.1')
    d.add_argument('--port', default='8088')
    args=ap.parse_args(argv)

    app=build_app()
    if _TRACE_AGENT and _STATE_DIR:
        ts = datetime.now().strftime('%Y%m%d_%H%M%S')
        log_path = os.path.join(_STATE_DIR, 'session_' + ts + '.log')
        set_trace_file(log_path)
        log('info', '[main] === Sesion iniciada: %s === (interno)' % log_path)

    if args.cmd=='daemon':
        srv=DaemonServer(args.host, args.port, app)
        print('Daemon en %s:%s' % (args.host, args.port))
        srv.serve_forever()
        close_trace_file()
        return 0

    repl(app)
    close_trace_file()
    return 0


if __name__=='__main__':
    sys.exit(main())