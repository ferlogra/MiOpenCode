# -*- coding: utf-8 -*-
# FUNCIONALIDAD: Agente LLM + bucle PLAN/REFLECT + ejecución de skills.
# REQUERIDO POR: miopencode/cli/main.py (REPL) y miopencode/http/daemon.py (API).
# NOTA LOG: emite log('debug', ...) para trazabilidad con /levellog debug/all.
# NOTA ENS (v4.10): cada decision registra timestamp, decision, contexto, razon.
from __future__ import print_function, unicode_literals
import json
import time
from miopencode.agent.backends import build_backend
from miopencode.agent.loop import plan_prompt, reflect_prompt, extract_json, content
from miopencode.agent_trace import use_skill, action, plan, reflect, is_enabled, set_trace_enabled
from miopencode.core.context_meter import emit_usage
from miopencode.core.skill_selector import select
from miopencode.core.skill_loader import load_body
from miopencode.core.telemetry import append_jsonl
from miopencode.core.lifecycle import lifecycle_state, allowlisted
from miopencode.core.logger import log
_ENS_LOG = []

def _ens_log(decision, contexto, razon):
    from miopencode.cli.main import _TRACE_AGENT
    if _TRACE_AGENT:
        entry = {'ts': time.time(), 'decision': decision, 'contexto': contexto, 'razon': razon}
        _ENS_LOG.append(entry)
        log('trace', json.dumps(entry, ensure_ascii=False))

class Agent(object):

    def _add_tokens_from_resp(self, resp, skill_name=None):
        from miopencode.cli.main import TOKEN_COUNTER
        if TOKEN_COUNTER is None:
            return
        try:
            usage = resp.get('usage') if isinstance(resp, dict) else None
            total = None
            if isinstance(usage, dict):
                total = usage.get('total_tokens')
                if total is None:
                    pt = int(usage.get('prompt_tokens',0) or 0)
                    ct = int(usage.get('completion_tokens',0) or 0)
                    total = pt + ct
            if total is None:
                total = int((len(str(resp)) + 3) / 4)
            TOKEN_COUNTER.add(int(total or 0), skill=skill_name)
            log('debug','Tokens +%d (skill=%s) total_sesion=%d' % (int(total or 0), (skill_name or '-'), TOKEN_COUNTER.session_total))
        except Exception:
            pass

    def __init__(self, cfg, skill_registry, command_catalog, tools, commands, events, stores):
        self.cfg=cfg
        self.skills=skill_registry
        self.cmds=command_catalog
        self.tools=tools
        self.commands=commands
        self.events=events
        self.stores=stores
        self.backend, self.backend_name = build_backend(cfg)
        d=cfg.get('defaults') or {}
        self.model=d.get('model','')
        self.options=d.get('options') or {}
        self.max_steps=int((cfg.get('agent') or {}).get('max_steps', 10))
        self.messages=[{'role':'system','content': d.get('system_prompt','Eres un asistente útil.')}]

    def list_models(self):
        return self.backend.list_models()

    def probe_model(self, model_id, timeout_tokens=1):
        try:
            _=self.backend.chat([{'role':'user','content':'ping'}], model=model_id, options={'max_tokens': int(timeout_tokens), 'temperature': 0})
            return True, None
        except Exception as e:
            return False, str(e)

    def _call_llm(self, scope, prompt):
        emit_usage(self.model, scope, prompt)
        self.messages.append({'role':'user','content': prompt})
        try:
            resp=self.backend.chat(self.messages, model=self.model, options=self.options)
        except Exception as e:
            return None, '[ERROR LLM] %s' % e
        msg=content(resp)
        self.messages.append({'role':'assistant','content': msg})
        return msg, None

    def _skills_brief(self, picked):
        lines=[]
        for final,r,s,state,idx in picked:
            tag=(' [QUARANTINE]' if state=='quarantine' else '')
            lines.append('- %s :: %s%s' % (idx.name, idx.description, tag))
        return '\n'.join(lines)

    def run(self, user_prompt, selected_override=None):
        """Agente PLAN/REFLECT con ejecución de skills.

        v4.14:
        - Tool `webfetch` + skill `web-loader` para acceso web real.
        - Tool `systemfetch` para acceso a sistema de ficheros.
        """
        weight=float((self.cfg.get('score') or {}).get('human_weight',0.7))
        from miopencode.core.scores import combined_score

        def comb(name):
            return combined_score(name, self.stores['auto'], self.stores['human'], human_weight=weight)

        if selected_override:
            picked=[]
            selected=[]
            for name in list(selected_override):
                idx=self.skills.get(name)
                if not idx:
                    continue
                picked.append((1.0, 1.0, 1.0, 'ok', idx))
                selected.append(idx.name)
        else:
            picked=select(user_prompt, self.skills, comb, self.stores['disabled'], self.stores['history'], self.cfg)
            selected=[p[4].name for p in picked]

        skills_brief=self._skills_brief(picked)

        plan_text, err = self._call_llm('PLAN', plan_prompt(user_prompt, '', skills_brief))
        if err:
            return err

        plan_obj=extract_json(plan_text)
        if not isinstance(plan_obj, dict):
            plan_obj={}

        actions=plan_obj.get('actions') or []
        has_skill=False
        for a in actions:
            if isinstance(a, dict) and (a.get('type') or '').strip()=='skill':
                has_skill=True
                break

        if (not actions) or (not has_skill):
            direct, derr = self._call_llm('RESPOND', user_prompt)
            if derr:
                return derr
            return direct or ''

        try:
            import re as _re
            _URL_RE=_re.compile(r'(https?://[^\s]+)')
        except Exception:
            _URL_RE=None

        last_output=None
        observations=[]

        for step in range(1, int(self.max_steps)+1):
            actions=plan_obj.get('actions') or []
            done=bool(plan_obj.get('done'))

            for act in actions:
                if not isinstance(act, dict):
                    continue
                atype=(act.get('type') or '').strip()

                if atype=='respond':
                    return act.get('text') or ''

                if atype=='skill':
                    sname=(act.get('name') or '').strip()
                    if not sname:
                        continue
                    if sname not in selected:
                        continue

                    if sname=='web-loader':
                        sinput=(act.get('input') or '').strip()
                        cand=sinput or user_prompt or ''
                        url=None
                        if _URL_RE:
                            m=_URL_RE.search(cand)
                            if m:
                                url=m.group(1)
                        if not url:
                            return 'ERROR: web-loader no encontró ninguna URL en el prompt.'
                        try:
                            use_skill('web-loader')
                        except Exception:
                            pass
                        try:
                            html=self.tools.call('webfetch', url=url)
                        except Exception as e:
                            return 'ERROR: webfetch fallo: %s' % e
                        return html

                    idx=self.skills.get(sname)
                    if not idx:
                        continue
                    body=load_body(idx)
                    try:
                        use_skill(sname)
                    except Exception:
                        pass

                    sinput=(act.get('input') or '').strip()
                    task=user_prompt if not sinput else (user_prompt + "\n\n[INPUT]\n" + sinput)
                    prompt=(u"""SKILL: %s\n\n%s\n\nTAREA DEL USUARIO\n%s\n\nDevuelve salida final.""" % (sname, body, task))
                    out, oerr = self._call_llm('SKILL:%s'%sname, prompt)
                    if not oerr:
                        last_output=out
                        observations.append({'step':step,'skill':sname,'preview': (out or '')[:200]})

            if done:
                break

            obs_txt=json.dumps({'step':step,'observations':observations[-5:]}, ensure_ascii=False, indent=2)
            ref_text, rerr = self._call_llm('REFLECT', reflect_prompt(obs_txt, skills_brief))
            if rerr:
                return rerr
            plan_obj=extract_json(ref_text) or {}
            if not (plan_obj.get('actions') or []):
                break

        return last_output or ''