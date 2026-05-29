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
            log('info','Skill override activo: %s' % ','.join(selected))
        else:
            picked=select(user_prompt, self.skills, comb, self.stores['disabled'], self.stores['history'], self.cfg)
            selected=[p[4].name for p in picked]

        append_jsonl(self.stores['telemetry_path'], {'event':'skill_selection','prompt_preview': user_prompt[:120],'selected': selected,'model': self.model})
        _ens_log('skill_selection', user_prompt[:120], 'seleccionadas: ' + ','.join(selected))
        for n in selected:
            self.stores['auto'].mark_selected(n)
        self.stores['auto'].save()
        skills_brief=self._skills_brief(picked)
        plan_text, err = self._call_llm('PLAN', plan_prompt(user_prompt, '', skills_brief))
        if err:
            return err
        plan=extract_json(plan_text) or {}
        if is_enabled():
            action('agent', 'plan_generated', plan.get('actions',[])[:3])
        _ens_log('plan_generado', json.dumps(plan.get('actions',[])[:3], ensure_ascii=False), 'plan parsed from LLM')
        for step in range(1, self.max_steps+1):
            actions=plan.get('actions') or []
            done=bool(plan.get('done'))
            for act in actions:
                if (act.get('type') or '').strip()=='respond':
                    _ens_log('respond', act.get('text','')[:80], 'respuesta final')
                    return act.get('text') or ''
                if (act.get('type') or '').strip()=='skill':
                    sname=act.get('name')
                    if sname not in selected:
                        continue
                    _ens_log('skill_execution', sname, 'ejecutando skill')
                    state, reason = lifecycle_state(sname, self.stores['history'].get(sname), self.cfg)
                    if state=='disabled' and not allowlisted(sname, self.cfg):
                        self.stores['disabled'].disable(sname, 'auto-disable by lifecycle: %s' % reason)
                        continue
                    idx=self.skills.get(sname)
                    if idx:
                        body=load_body(idx)
                        emit_usage(self.model, 'SKILL:%s'%sname, body)
                        self.messages.append({'role':'system','content':'SKILL LOADED: %s\n%s' % (sname, body)})
            if done:
                _ens_log('done', 'plan.done=true', 'bucle terminado')
                break
            ref_text, err = self._call_llm('REFLECT', reflect_prompt(json.dumps({'step':step}), skills_brief))
            if err:
                return err
            plan=extract_json(ref_text) or {}
            if is_enabled():
                reflect(step, ref_text[:200])
            _ens_log('reflect', step, 'reflexion step ' + str(step))
        return 'Terminado. (sin respond explícito)'
