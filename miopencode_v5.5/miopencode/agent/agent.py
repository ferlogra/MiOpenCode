# -*- coding: utf-8 -*-
# FUNCIONALIDAD: Agente LLM + bucle PLAN/REFLECT + ejecución de skills + tools.
# REQUERIDO POR: miopencode/cli/main.py (REPL) y miopencode/http/daemon.py (API).
# NOTA LOG: emite log('debug', ...) para trazabilidad con /levellog debug/all.
# NOTA ENS: cada decisión registra timestamp, decisión, contexto, razón (si trace-agent activo).
from __future__ import print_function, unicode_literals

import json
import os
import time
import inspect

from miopencode.agent.backends import build_backend
from miopencode.agent.loop import reflect_prompt, extract_json, content
from miopencode.agent_trace import use_skill, action, reflect, is_enabled
from miopencode.core.context_meter import emit_usage
from miopencode.core.skill_selector import select
from miopencode.core.skill_loader import load_body
from miopencode.core.telemetry import append_jsonl
from miopencode.core.lifecycle import lifecycle_state, allowlisted
from miopencode.core.logger import log
from miopencode.core.stager import Stager

_ENS_LOG = []


def _ens_log(decision, contexto, razon):
    # Se activa con --trace-agent (CLI)
    try:
        from miopencode.cli.main import _TRACE_AGENT
    except Exception:
        _TRACE_AGENT = False
    if _TRACE_AGENT:
        entry = {
            'ts': time.time(),
            'decision': decision,
            'contexto': contexto,
            'razon': razon
        }
        _ENS_LOG.append(entry)
        try:
            log('trace', json.dumps(entry, ensure_ascii=False))
        except Exception:
            pass


def _safe_json(obj):
    try:
        return json.dumps(obj, ensure_ascii=False, indent=2)
    except Exception:
        try:
            return json.dumps(obj)
        except Exception:
            return str(obj)


def _detect_url(text):
    try:
        import re
        m = re.search(r'(https?://[^\s]+)', text or '')
        return m.group(1) if m else None
    except Exception:
        return None


def _strip_html_for_llm(html):
    """
    v4.42: Limpia HTML para pasarlo al LLM.
    - Elimina bloques <script>, <style>, <noscript>, <iframe>, <svg>
    - Elimina comentarios HTML
    - Compacta espacios multiples
    - PRESERVA la estructura HTML (headings, enlaces, etc.)
      para que el LLM pueda aplicar las reglas de conversion del skill.
    """
    if not html:
        return ''
    import re
    # Eliminar bloques no deseados (no son contenido util)
    for tag in ('script', 'style', 'noscript', 'iframe', 'svg'):
        html = re.sub(r'<%s[^>]*>.*?</%s>' % (tag, tag), '', html,
                      flags=re.DOTALL | re.IGNORECASE)
    # Eliminar comentarios HTML
    html = re.sub(r'<!--.*?-->', '', html, flags=re.DOTALL)
    # Compactar lineas en blanco multiples
    html = re.sub(r'\n\s*\n', '\n\n', html)
    # Compactar espacios en linea
    html = re.sub(r'[ \t]+', ' ', html)
    return html.strip()


def _detect_role_from_prompt(prompt):
    """
    Heurística: detecta rol sugerido por el texto del usuario.
    - web si hay URL o términos 'descargar html', 'web', 'url'
    - fs si aparecen 'fichero', 'archivo', 'directorio', 'carpeta', 'listar', 'read', 'stat'
    - default en otro caso
    """
    t = (prompt or '').lower()
    if _detect_url(prompt):
        return 'web'
    for k in ('descargar', 'html', 'url=', 'http://', 'https://', 'webfetch', 'web-loader'):
        if k in t:
            return 'web'
    for k in ('fichero', 'archivo', 'directorio', 'carpeta', 'listar', 'list_dir', 'systemfetch', 'read_file', 'stat'):
        if k in t:
            return 'fs'
    return 'default'


def _detect_role_from_override(selected_override):
    """
    Si el usuario fuerza skills, derivamos rol:
    - opencode-orchestrator => orchestrator
    - web-loader => web
    - si hay algo tipo system-* => fs
    """
    if not selected_override:
        return None
    low = [str(x).strip().lower() for x in selected_override]
    if 'opencode-orchestrator' in low:
        return 'orchestrator'
    if 'web-loader' in low:
        return 'web'
    for x in low:
        if x.startswith('system') or x.endswith('loader') and 'web' not in x:
            return 'fs'
    return None


def _tools_brief(tools):
    """
    Resume tools disponibles (ToolRegistry.list()) si existe.
    Incluye parametros de cada tool para que el LLM genere
    llamadas con nombres de parametro correctos (v4.31).
    """
    try:
        rows = tools.list()  # [(name, help), ...]
    except Exception:
        return ''
    out = []
    for name, help_text in rows:
        try:
            fn = tools._tools[name]['fn']
            sig = inspect.signature(fn)
            params = ', '.join(str(p) for p in sig.parameters.values())
        except Exception:
            params = ''
        if params:
            out.append('- %s(%s) :: %s' % (name, params, help_text or ''))
        else:
            out.append('- %s :: %s' % (name, help_text or ''))
    return '\n'.join(out)


def plan_prompt_for_role(role, user, skills_brief, tools_brief):
    """
    PLAN parametrizado por rol.
    - default: plan general
    - web: fuerza web-loader/webfetch
    - fs: fuerza systemfetch para lectura/listado/stat
    - orchestrator: exige plan inicial + revisión de skills/tools + plan refinado
    """
    role = (role or 'default').strip().lower()

    base = []
    base.append("SYSTEM CONTEXT")
    base.append("Eres un generador de planes ejecutables. NO eres un chatbot.")
    base.append("Devuelve SOLO un bloque ```json ...``` con acciones.")
    base.append("")
    base.append("AVAILABLE TOOLS (name + help)")
    base.append(tools_brief or '')
    base.append("")
    base.append("AVAILABLE SKILLS (name + description only)")
    base.append(skills_brief or '')
    base.append("")
    base.append("REGLAS GENERALES")
    base.append("- Si hay acciones ejecutables, NO respondas con texto explicativo.")
    base.append("- Acciones permitidas:")
    base.append("  - {\"type\":\"respond\",\"text\":\"...\"}")
    base.append("  - {\"type\":\"skill\",\"name\":\"<skill>\",\"input\":\"<texto opcional>\"}")
    base.append("  - {\"type\":\"tool\",\"name\":\"<tool>\",\"args\":{...}}")
    base.append("")
    base.append("ESQUEMA")
    base.append("```json")
    base.append("{")
    base.append("  \"actions\": [],")
    base.append("  \"done\": false")
    base.append("}")
    base.append("```")
    base.append("")

    if role == 'web':
        base.append("ROL=WEB")
        base.append("Reglas WEB:")
        base.append("- Si el usuario menciona una URL (http/https) o pide descargar HTML, usa:")
        base.append("  {\"type\":\"skill\",\"name\":\"web-loader\",\"input\":\"<url>\"}")
        base.append("- Alternativamente puedes usar tool directamente:")
        base.append("  {\"type\":\"tool\",\"name\":\"webfetch\",\"args\":{\"url\":\"<url>\"}}")
        base.append("")

    elif role == 'fs':
        base.append("ROL=FS")
        base.append("Reglas FS:")
        base.append("- Para listar/leer/stat ficheros, usa tool systemfetch:")
        base.append("  {\"type\":\"tool\",\"name\":\"systemfetch\",\"args\":{\"action\":\"list|read|stat\",\"path\":\"...\"}}")
        base.append("- Para escribir, usa tool write_file (pedirá autorización si escribe en cwd):")
        base.append("  {\"type\":\"tool\",\"name\":\"write_file\",\"args\":{\"path\":\"...\",\"content\":\"...\",\"overwrite\":false,\"temp\":false}}")
        base.append("")

    elif role == 'orchestrator':
        base.append("ROL=ORCHESTRATOR")
        base.append("Reglas ORCHESTRATOR:")
        base.append("- Debes proponer un PLAN inicial (interno) y luego un PLAN refinado final (el JSON que devuelves).")
        base.append("- Revisa TODOS los skills disponibles y selecciona los convenientes.")
        base.append("- Si la tarea requiere herramientas (webfetch/systemfetch), úsala con acciones type=tool.")
        base.append("- Devuelve SOLO el PLAN FINAL como JSON (actions/done).")
        base.append("")

    else:
        base.append("ROL=DEFAULT")
        base.append("Reglas DEFAULT:")
        base.append("- Elige skills relevantes; si hay URL considera web-loader/webfetch.")
        base.append("- Si hay tareas de FS considera systemfetch.")
        base.append("")

    base.append("USUARIO:")
    base.append(user or '')
    return '\n'.join(base)


class Agent(object):

    def _add_tokens_from_resp(self, resp, skill_name=None):
        try:
            from miopencode.cli.main import TOKEN_COUNTER
        except Exception:
            TOKEN_COUNTER = None
        if TOKEN_COUNTER is None:
            return
        try:
            usage = resp.get('usage') if isinstance(resp, dict) else None
            total = None
            if isinstance(usage, dict):
                total = usage.get('total_tokens')
                if total is None:
                    pt = int(usage.get('prompt_tokens', 0) or 0)
                    ct = int(usage.get('completion_tokens', 0) or 0)
                    total = pt + ct
            if total is None:
                total = int((len(str(resp)) + 3) / 4)
            TOKEN_COUNTER.add(int(total or 0), skill=skill_name)
            log('debug', 'Tokens +%d (skill=%s) total_sesion=%d' %
                (int(total or 0), (skill_name or '-'), TOKEN_COUNTER.session_total))
        except Exception:
            pass

    def __init__(self, cfg, skill_registry, command_catalog, tools, commands, events, stores):
        self.cfg = cfg
        self.skills = skill_registry
        self.cmds = command_catalog
        self.tools = tools
        self.commands = commands
        self.events = events
        self.stores = stores

        self.backend, self.backend_name = build_backend(cfg)
        d = cfg.get('defaults') or {}
        self.model = d.get('model', '')
        self.options = d.get('options') or {}
        self.max_steps = int((cfg.get('agent') or {}).get('max_steps', 10))
        self.messages = [{'role': 'system', 'content': d.get('system_prompt', 'Eres un asistente útil.')}]

        # v4.18: Stager multi-etapa con persistencia en ficheros temporales
        state_dir = os.path.expanduser((cfg.get('state') or {}).get('dir', '~/.local/state/miopencode'))
        self.stager = Stager(state_dir)

    def list_models(self):
        return self.backend.list_models()

    def probe_model(self, model_id, timeout_tokens=1):
        try:
            _ = self.backend.chat(
                [{'role': 'user', 'content': 'ping'}],
                model=model_id,
                options={'max_tokens': int(timeout_tokens), 'temperature': 0}
            )
            return True, None
        except Exception as e:
            return False, str(e)

    def _call_llm(self, scope, prompt, write_fn=None, reasoning_fn=None):
        """
        v5.5: reasoning_fn opcional para "fichas de razonamiento".
        v5.0: write_fn opcional para streaming SSE.
        """
        emit_usage(self.model, scope, prompt)
        self.messages.append({'role': 'user', 'content': prompt})
        try:
            resp = self.backend.chat(
                self.messages, model=self.model, options=self.options,
                write_fn=write_fn, reasoning_fn=reasoning_fn
            )
        except Exception as e:
            return None, '[ERROR LLM] %s' % e
        msg = content(resp)
        self._add_tokens_from_resp(resp, skill_name=scope)
        self.messages.append({'role': 'assistant', 'content': msg})
        return msg, None

    def _call_llm_fresh(self, scope, prompt, write_fn=None, reasoning_fn=None):
        """
        v4.18: LLM call con historial aislado.
        No acumula en self.messages, crea un historial temporal
        para cada llamada (system + user prompt unicamente).
        Util para etapas (Stager) donde el contexto va en el prompt
        y no queremos duplicar contenido en el historial permanente.
        """
        sys_msg = self.messages[0] if self.messages and self.messages[0]['role'] == 'system' else None
        msgs = [sys_msg] if sys_msg else []
        msgs.append({'role': 'user', 'content': prompt})
        emit_usage(self.model, scope, prompt)
        try:
            resp = self.backend.chat(
                msgs, model=self.model, options=self.options,
                write_fn=write_fn, reasoning_fn=reasoning_fn
            )
        except Exception as e:
            return None, '[ERROR LLM] %s' % e
        msg = content(resp)
        self._add_tokens_from_resp(resp, skill_name=scope)
        return msg, None

    def _find_matching_skill(self, user_prompt):
        """
        v4.25: Detecta skills existentes por coincidencia semantica
        entre el prompt del usuario y el nombre/descripcion del skill.

        Usa scoring ponderado con matching por palabras exactas
        (no substring) para evitar falsos positivos:
        - 3 puntos si la palabra del prompt aparece como palabra
          semantica en el NOMBRE del skill
        - 1 punto si aparece como palabra en la DESCRIPCION

        Normaliza acentos y divide tokens de URL para mejor matching.

        Retorna (idx, score_ratio) o (None, 0).
        """
        import unicodedata
        import re as _re

        def _norm(w):
            nfkd = unicodedata.normalize('NFKD', w)
            w = ''.join(c for c in nfkd if not unicodedata.combining(c))
            w = w.strip('.,;:!?\u00bf\u00a1"\'()[]{}')
            return w.lower()

        def _words(s):
            return set(w for w in _norm(s).split() if len(w) >= 2)

        t = _norm(user_prompt or '')

        prompt_words = set()
        for raw in t.split():
            for sep in ('/', '=', ':', '.', '-', '_', '?'):
                raw = raw.replace(sep, ' ')
            for w in raw.split():
                w = _norm(w)
                if len(w) >= 3:
                    prompt_words.add(w)

        best_idx = None
        best_score = 0

        for idx in self.skills.all():
            raw_name = idx.name or ''
            raw_desc = idx.description or ''

            # Dividir nombre en palabras semanticas
            n = raw_name
            for sep in ('-', '_', ' ', '0', '1', '2', '3', '4', '5', '6', '7', '8', '9'):
                n = n.replace(sep, ' ')
            n = _re.sub(r'([a-z])([A-Z])', r'\1 \2', n)
            name_words = _words(n)

            desc_words = _words(raw_desc)

            score = 0
            for pw in prompt_words:
                if pw in name_words:
                    score += 3
                elif pw in desc_words:
                    score += 1

            if score > best_score:
                best_score = score
                best_idx = idx

        if best_idx and best_score >= 3:
            return best_idx, best_score / (len(prompt_words) * 3 + 1)
        return None, 0

    def _skills_brief(self, picked):
        lines = []
        for final, r, s, state, idx in picked:
            tag = (' [QUARANTINE]' if state == 'quarantine' else '')
            lines.append('- %s :: %s%s' % (idx.name, idx.description, tag))
        return '\n'.join(lines)

    def _validate_skill_output(self, output, skill_name):
        """Si hay un skill activo, valida que el output no sea un error."""
        if not skill_name:
            return output
        if not output or not output.strip():
            return '[ERROR] Skill %s no produjo resultado' % skill_name
        if output.strip().startswith('[ERROR') or output.strip().startswith('ERROR'):
            return output.strip()
        return output

    def run(self, user_prompt, selected_override=None, write_fn=None, reasoning_fn=None):
        """
        v5.5: reasoning_fn opcional para "fichas de razonamiento" en verde.
        v5.0: write_fn opcional para streaming de respuestas.
        v4.18: Deteccion automatica de tareas multi-etapa.
        Si la tarea se beneficia de ejecucion por etapas (URL + transformacion),
        delega automaticamente a run_staged().

        v4.16: plan_prompt parametrizado por rol.
        - Determina rol (override > heurística prompt).
        - ROL=orchestrator: 2 fases: plan inicial + plan refinado final.
        - Ejecuta actions de tipo: respond / skill / tool.
        - Fallback web: si hay URL y no hay actions, fuerza web-loader -> webfetch.
        """
        _skill_name = None

        # v4.30: Detectar skill existente y ejecutar automaticamente
        # inyectando el cuerpo del skill en el user_prompt. El flujo
        # normal (plan->execute->reflect) tiene acceso a todas las
        # herramientas (webfetch, stage_*, etc.).
        if not selected_override and not getattr(self, '_running_stage', False):
            matched_skill, kw_score = self._find_matching_skill(user_prompt)
            if matched_skill:
                log('info', '[Agent:run] Skill detectado: %s (%.0f%%) - inyectando contexto (externo: %s)' %
                    (matched_skill.name, kw_score * 100, matched_skill.name))
                body = load_body(matched_skill)
                _skill_name = matched_skill.name
                user_prompt = (
                    "SKILL: %s\n\n%s\n\nTAREA DEL USUARIO\n%s\n\n"
                    "INSTRUCCION:\n"
                    "- Sigue el SKILL estrictamente. Usa las herramientas "
                    "disponibles para completar la tarea.\n"
                    "- Si NO puedes completar la tarea o alguna de sus partes,\n"
                    "  responde exactamente en la primera linea:\n"
                    "  [ERROR] No se puede completar: <razon>\n"
                    "  y luego explica el motivo."
                ) % (matched_skill.name, body, user_prompt)

        # v4.18: Auto-deteccion multi-etapa (solo si no estamos ya dentro de una etapa)
        # v4.32: Si un skill fue detectado, NO delegar a Stager.
        # El skill ya contiene instrucciones completas para realizar la tarea
        # (incluyendo webfetch y conversion). El Stager crearia un plan generico
        # que ignora las instrucciones detalladas del skill.
        if _skill_name is None and not selected_override and not getattr(self, '_running_stage', False):
            has_url = _detect_url(user_prompt) is not None
            if has_url:
                t = (user_prompt or '').lower()
                has_transform = any(k in t for k in
                                    ('formato', 'convertir', 'transformar', 'traducir',
                                     'wiki', 'moinmoin', 'markdown', 'html a',
                                     'resumir', 'analizar', 'extraer'))
                if has_transform:
                    log('info', '[Agent:run] Auto-detectada tarea multi-etapa (URL + transformacion). Usando run_staged() (interno)')
                    _ens_log('auto_staged', user_prompt[:120], 'run() delega a run_staged()')
                    return self._validate_skill_output(self.run_staged(user_prompt), _skill_name)

        weight = float((self.cfg.get('score') or {}).get('human_weight', 0.7))
        from miopencode.core.scores import combined_score

        def comb(name):
            return combined_score(name, self.stores['auto'], self.stores['human'], human_weight=weight)

        # -------- Selección de skills --------
        if selected_override:
            picked = []
            selected = []
            for name in list(selected_override):
                idx = self.skills.get(name)
                if not idx:
                    continue
                picked.append((1.0, 1.0, 1.0, 'ok', idx))
                selected.append(idx.name)
            log('info', '[Agent:run] Skill override activo: %s (interno)' % ','.join(selected))
        else:
            picked = select(user_prompt, self.skills, comb, self.stores['disabled'], self.stores['history'], self.cfg)
            selected = [p[4].name for p in picked]

        # v4.35: Asegurar que el skill detectado esta en la lista de seleccionados
        # para que pueda ejecutarse como accion type=skill en el plan.
        if _skill_name and _skill_name not in selected:
            selected.append(_skill_name)
            log('info', '[Agent:run] Skill detectado anyadido a selected: %s (interno)' % _skill_name)

        # Telemetría selección
        try:
            append_jsonl(self.stores.get('telemetry_path'), {
                'event': 'skill_selection',
                'prompt_preview': (user_prompt or '')[:120],
                'selected': selected,
                'model': self.model
            })
        except Exception:
            pass
        _ens_log('skill_selection', (user_prompt or '')[:120], 'seleccionadas: ' + ','.join(selected))

        for n in selected:
            try:
                self.stores['auto'].mark_selected(n)
            except Exception:
                pass
        try:
            self.stores['auto'].save()
        except Exception:
            pass

        skills_brief = self._skills_brief(picked)
        tools_brief = _tools_brief(self.tools)

        # -------- Determinar rol --------
        role = _detect_role_from_override(selected_override)
        if not role:
            role = _detect_role_from_prompt(user_prompt)

        # Si el usuario fuerza el orquestador por rol en skillrole, lo respetamos
        if 'opencode-orchestrator' in selected:
            role = 'orchestrator'

        url = _detect_url(user_prompt)

        # -------- Fase 1: PLAN inicial (según rol) --------
        log('info', '[Agent:run] PLAN - Generando plan de acciones (rol=%s, skills=%d, tools=%d) (interno)' %
            (role, len(selected), len(self.tools.list() if hasattr(self.tools, 'list') else [])))
        plan_text, err = self._call_llm('PLAN', plan_prompt_for_role(role, user_prompt, skills_brief, tools_brief))
        if err:
            return err
        plan_obj = extract_json(plan_text)
        if not isinstance(plan_obj, dict):
            plan_obj = {}

        # -------- Fase 2: Orquestador (refinado) --------
        # Si rol=orchestrator, hacemos refinado obligatorio con otra pasada.
        if role == 'orchestrator':
            # Construimos observaciones iniciales para el refinado
            obs = {
                'initial_plan': plan_obj,
                'skills_selected': selected,
                'tools_available': [x[0] for x in (self.tools.list() if hasattr(self.tools, 'list') else [])],
                'note': 'Refina el plan final ejecutable.'
            }
            ref_prompt = (
                "ORCHESTRATOR REFINE\n"
                "Devuelve SOLO ```json ...``` con {\"actions\":[],\"done\":false}.\n\n"
                "OBSERVACIONES:\n" + _safe_json(obs)
            )
            ref_text, rerr = self._call_llm('ORCHESTRATOR', ref_prompt)
            if not rerr:
                pobj = extract_json(ref_text)
                if isinstance(pobj, dict) and pobj.get('actions'):
                    plan_obj = pobj

        actions = plan_obj.get('actions') or []

        # -------- v4.35: Forzar skill detectado como accion principal --------
        # Cuando un skill fue detectado (ej: web2moinmoin), el plan generico del
        # LLM suele producir acciones como web-loader o webfetch que SOLO descargan
        # la URL pero NO ejecutan el pipeline completo del skill (fetch + convertir).
        #
        # Al forzar una accion type=skill, el agente carga el body completo del skill
        # via load_body() y llama al LLM con contexto limpio que incluye TODAS las
        # instrucciones detalladas (reglas de conversion, sintaxis, formato, etc.).
        # Dentro de esa ejecucion, el LLM puede usar webfetch, write_file y demas tools.
        #
        # Esto replica el comportamiento de OpenCode, donde el skill se ejecuta
        # como una unidad autocontenida con todas sus instrucciones.
        if _skill_name:
            log('info', '[Agent:run] Forzando skill action: %s (reemplazando plan del LLM) (interno)' % _skill_name)
            log('info', '[Agent:run]   Plan original tenia %d acciones: %s' %
                (len(actions), [a.get('name', a.get('type', '?')) for a in actions[:3]]))
            actions = [{'type': 'skill', 'name': _skill_name}]
            plan_obj['actions'] = actions
            plan_obj['done'] = True  # v4.40: salir tras ejecutar skill

        # -------- Fallback fuerte WEB --------
        # Si hay URL y el plan no trae acciones ejecutables => fuerza web-loader
        if _skill_name is None and (not actions) and url:
            actions = [{'type': 'skill', 'name': 'web-loader', 'input': url}]
            plan_obj['actions'] = actions
            _ens_log('forced_web_loader', url, 'plan vacío, forzando web-loader')

        # Si sigue vacío => RESPOND
        if not actions:
            log('info', '[Agent:run] PLAN vacio, usando RESPOND directo (interno)')
            direct, derr = self._call_llm('RESPOND', user_prompt, write_fn=write_fn, reasoning_fn=reasoning_fn)
            if derr:
                return derr
            return self._validate_skill_output(direct or '', _skill_name)

        last_output = None
        observations = []

        # -------- Ejecución --------
        for step in range(1, int(self.max_steps) + 1):
            actions = plan_obj.get('actions') or []
            done = bool(plan_obj.get('done'))

            for act in actions:
                if not isinstance(act, dict):
                    continue
                atype = (act.get('type') or '').strip()

                # RESPOND final
                if atype == 'respond':
                    resp_text = (act.get('text') or '')[:200]
                    log('info', '[Agent:run] Paso %d: RESPOND - %s (interno)' % (step, resp_text))
                    _ens_log('respond', resp_text, 'respuesta final')
                    return self._validate_skill_output(act.get('text') or '', _skill_name)

                # TOOL action
                if atype == 'tool':
                    tname = (act.get('name') or '').strip()
                    args = act.get('args') or {}
                    if not isinstance(args, dict):
                        args = {}
                    if not tname:
                        continue
                    args_preview = ', '.join('%s=%s' % (k, str(v)[:60]) for k, v in args.items())
                    log('info', '[Agent:run] Paso %d: TOOL   - %s (%s) (funcion)' % (step, tname, args_preview))
                    _ens_log('tool_execution', tname, 'ejecutando tool')
                    try:
                        # v4.32: ToolRegistry.call() renombro su parametro a tool_name,
                        # por lo que 'name' en args ya no causa conflicto.
                        # El pop ciego se elimina porque rompia tools como
                        # stage_save(name, content) que usan 'name' legitimamente.
                        tool_args = dict(args)
                        out = self.tools.call(tname, **tool_args)
                        last_output = out
                        observations.append({'step': step, 'tool': tname, 'preview': (out or '')[:300]})
                        log('info', '[Agent:run] Paso %d: TOOL OK - %s (%d bytes) (funcion)' %
                            (step, tname, len(out or '')))
                    except Exception as e:
                        observations.append({'step': step, 'tool': tname, 'error': str(e)})
                        log('info', '[Agent:run] Paso %d: TOOL ERROR - %s: %s (funcion)' %
                            (step, tname, str(e)[:200]))
                    continue

                # SKILL action
                if atype == 'skill':
                    sname = (act.get('name') or '').strip()
                    if not sname:
                        continue

                    # Permitimos web-loader aunque no esté en selected
                    if (sname != 'web-loader') and selected and (sname not in selected):
                        continue

                    # web-loader ejecuta tool webfetch directamente (para asegurar funcionalidad)
                    if sname == 'web-loader':
                        u = (act.get('input') or '').strip() or url
                        if not u:
                            return 'ERROR: web-loader no encontró URL.'
                        try:
                            use_skill('web-loader')
                        except Exception:
                            pass
                        log('info', '[Agent:run] Paso %d: SKILL  - web-loader (URL: %s) (externo: web-loader)' % (step, u[:120]))
                        _ens_log('web_loader', u, 'usando tool webfetch')
                        try:
                            html = self.tools.call('webfetch', url=u)
                        except Exception as e:
                            return 'ERROR: webfetch fallo: %s' % e
                        last_output = html
                        observations.append({'step': step, 'skill': 'web-loader', 'url': u, 'preview': (html or '')[:300]})
                        log('info', '[Agent:run] Paso %d: SKILL OK - web-loader (%d bytes) (externo: web-loader)' %
                            (step, len(html or '')))
                        continue

                    # Lifecycle control
                    state, reason = lifecycle_state(sname, self.stores['history'].get(sname), self.cfg)
                    if state == 'disabled' and not allowlisted(sname, self.cfg):
                        try:
                            self.stores['disabled'].disable(sname, 'auto-disable by lifecycle: %s' % reason)
                        except Exception:
                            pass
                        observations.append({'step': step, 'warning': 'skill_disabled', 'skill': sname, 'reason': reason})
                        continue

                    idx = self.skills.get(sname)
                    if not idx:
                        observations.append({'step': step, 'warning': 'skill_missing', 'skill': sname})
                        continue

                    body = load_body(idx)
                    sinput = (act.get('input') or '').strip()
                    task = user_prompt if not sinput else (user_prompt + "\n\n[INPUT]\n" + sinput)

                    try:
                        use_skill(sname)
                    except Exception:
                        pass

                    log('info', '[Agent:run] Paso %d: SKILL  - %s (externo: %s)' % (step, sname, sname))

                    # v4.42: Descargar RAW HTML, limpiar (scripts/style), truncar,
                    # pasar al LLM con instrucciones del skill, y escribir fichero.
                    MAX_SKILL_HTML_BYTES = 40000
                    skill_content = None
                    skill_url = _detect_url(task)
                    if skill_url:
                        log('info', '[Agent:run] Skill %s: descargando URL: %s (interno)' %
                            (sname, skill_url[:80]))
                        try:
                            raw = self.tools.call('webfetch', url=skill_url)
                            if raw and not raw.startswith('[ERROR'):
                                # Limpiar: eliminar scripts, estilos, iframes
                                cleaned = _strip_html_for_llm(raw)
                                if len(cleaned) > MAX_SKILL_HTML_BYTES:
                                    log('info',
                                        '[Agent:run] Skill %s: HTML truncado de %d a %d bytes (interno)' %
                                        (sname, len(cleaned), MAX_SKILL_HTML_BYTES))
                                    cleaned = (cleaned[:MAX_SKILL_HTML_BYTES] +
                                               '\n\n[... CONTENIDO TRUNCADO - continuar con lo disponible ...]')
                                skill_content = cleaned
                                log('info',
                                    '[Agent:run] Skill %s: HTML descargado y limpio (%d bytes) (interno)' %
                                    (sname, len(skill_content)))
                            else:
                                log('info',
                                    '[Agent:run] Skill %s: webfetch devolvio: %s (interno)' %
                                    (sname, (raw or 'None')[:100]))
                        except Exception as e:
                            log('info',
                                '[Agent:run] Skill %s: excepcion en webfetch: %s (interno)' %
                                (sname, str(e)[:100]))

                    # Construir prompt segun si hay contenido descargado
                    if skill_content:
                        skill_prompt = (
                            "SKILL: %s\n\n%s\n\n"
                            "CONTENIDO DESCARGADO (HTML):\n%s\n\n"
                            "TAREA DEL USUARIO:\n%s\n\n"
                            "INSTRUCCIONES:\n"
                            "- Sigue el SKILL estrictamente.\n"
                            "- Extrae el contenido PRINCIPAL del HTML descargado "
                            "(elimina navegacion, menues, barras laterales, pies).\n"
                            "- Convierte el contenido extraido siguiendo las reglas "
                            "de formato del SKILL.\n"
                            "- Si el HTML esta truncado, trabaja con lo disponible.\n"
                            "- Devuelve SOLO el resultado final transformado, "
                            "sin explicaciones adicionales."
                        ) % (sname, body, skill_content, task)
                    else:
                        skill_prompt = (
                            "SKILL: %s\n\n%s\n\nTAREA DEL USUARIO\n%s\n\n"
                            "INSTRUCCIONES:\n"
                            "- Sigue el SKILL estrictamente.\n"
                            "- Devuelve salida final para el usuario.\n"
                        ) % (sname, body, task)

                    out, oerr = self._call_llm('SKILL:%s' % sname, skill_prompt, write_fn=write_fn, reasoning_fn=reasoning_fn)
                    if oerr:
                        observations.append({'step': step, 'skill': sname, 'error': oerr})
                        try:
                            self.stores['history'].push(sname, False)
                        except Exception:
                            pass
                        continue

                    # v4.42: Escribir resultado a fichero .moin si hay URL
                    if out and skill_url:
                        try:
                            import re
                            # Generar nombre de fichero desde la URL
                            url_base = skill_url.rstrip('/').split('/')[-1]
                            if not url_base or url_base.startswith('www.') or '.' not in url_base:
                                url_base = 'moinmoin_output'
                            slug = re.sub(r'[^a-zA-Z0-9_\-]', '-', url_base)
                            slug = slug[:60].strip('-')
                            moin_filename = '%s.moin' % slug
                            moin_path = os.path.join(os.getcwd(), moin_filename)
                            # Escribir fichero en el directorio actual
                            import io as _io
                            _counter = 1
                            while os.path.exists(moin_path):
                                moin_filename = '%s_%d.moin' % (slug, _counter)
                                moin_path = os.path.join(os.getcwd(), moin_filename)
                                _counter += 1
                            with _io.open(moin_path, 'w', encoding='utf-8') as _f:
                                _f.write(out)
                            log('info',
                                '[Agent:run] Skill %s: fichero guardado: %s (%d bytes) (interno)' %
                                (sname, moin_path, len(out)))
                            # Anadir info del fichero al output para el usuario
                            out = out + '\n\n---\nFichero: %s' % moin_path
                        except Exception as e:
                            log('info',
                                '[Agent:run] Skill %s: no se pudo escribir fichero: %s (interno)' %
                                (sname, str(e)[:100]))

                    last_output = out
                    observations.append({'step': step, 'skill': sname, 'preview': (out or '')[:300]})
                    log('info', '[Agent:run] Paso %d: SKILL OK - %s (%d bytes) (externo: %s)' %
                        (step, sname, len(out or ''), sname))
                    try:
                        self.stores['history'].push(sname, True)
                    except Exception:
                        pass

            if done:
                log('info', '[Agent:run] Plan marcado como done=true, finalizando bucle (interno)')
                _ens_log('done', 'plan.done=true', 'bucle terminado')
                break

            # REFLECT con observaciones reales
            log('info', '[Agent:run] REFLECT - Evaluando resultados del paso %d (interno)' % step)
            obs_txt = _safe_json({'step': step, 'observations': observations[-5:]})
            ref_text, rerr = self._call_llm('REFLECT', reflect_prompt(obs_txt, skills_brief))
            if rerr:
                return rerr

            pobj = extract_json(ref_text)
            if not isinstance(pobj, dict):
                # fallback: si el modelo no devuelve JSON, devolvemos lo último útil
                if last_output:
                    return self._validate_skill_output(last_output, _skill_name)
                return self._validate_skill_output(ref_text or 'Terminado. (sin respond explícito)', _skill_name)

            plan_obj = pobj
            if is_enabled():
                try:
                    reflect(step, (ref_text or '')[:200])
                except Exception:
                    pass
            _ens_log('reflect', step, 'reflect step ' + str(step))

            if not (plan_obj.get('actions') or []):
                # sin acciones nuevas: devolvemos lo último
                if last_output:
                    return self._validate_skill_output(last_output, _skill_name)
                break

        return self._validate_skill_output(last_output or 'Terminado. (sin respond explícito)', _skill_name)

    def run_staged(self, user_prompt, session_id=None, write_fn=None, reasoning_fn=None):
        """
        v5.5: reasoning_fn opcional para fichas de razonamiento.
        v5.0: write_fn opcional para streaming.
        v4.18: Ejecucion multi-etapa con persistencia en ficheros temporales.

        Flujo:
          1. Stager genera plan de etapas (LLM descompone la tarea).
          2. Cada etapa se ejecuta secuencialmente:
             - Lee contexto acumulado de ficheros temp de etapas anteriores.
             - Ejecuta con LLM.
             - Guarda resultado en fichero temp para siguientes etapas.
          3. Sintesis final con todo el contexto acumulado.

        Beneficio: tareas largas se dividen en fragmentos manejables,
        cada etapa opera con contexto enfocado, y los resultados parciales
        se preservan en ficheros temporales persistentes.
        """
        _ens_log('staged_run', user_prompt[:120], 'iniciando ejecucion multi-etapa')

        # v4.18: auto-detectar si la tarea se beneficia de etapas
        # Forzamos stage-mode para prompts con URL + transformacion
        has_url = _detect_url(user_prompt) is not None
        has_transform = any(k in (user_prompt or '').lower() for k in
                            ('formato', 'convertir', 'transformar', 'traducir',
                             'wiki', 'moinmoin', 'markdown', 'html a',
                             'resumir', 'analizar', 'extraer'))

        # Si no hay sennal de tarea multi-paso, ejecutar modo normal
        if not (has_url and has_transform):
            log('debug', 'run_staged: tarea simple, usando run() normal')
            return self.run(user_prompt, write_fn=write_fn, reasoning_fn=reasoning_fn)

        skills_brief = ''
        tools_brief = ''
        try:
            picked = select(user_prompt, self.skills,
                            lambda n: 0.5, self.stores['disabled'],
                            self.stores['history'], self.cfg)
            skills_brief = self._skills_brief(picked)
        except Exception:
            pass
        try:
            tools_brief = _tools_brief(self.tools)
        except Exception:
            pass

        result = self.stager.run(self, user_prompt, session_id=session_id,
                                 tools_brief=tools_brief, skills_brief=skills_brief,
                                 write_fn=write_fn, reasoning_fn=reasoning_fn)

        _ens_log('staged_done', (result or '')[:120], 'ejecucion multi-etapa completada')
        return result
