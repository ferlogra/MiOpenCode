# -*- coding: utf-8 -*-
# FUNCIONALIDAD: Trazas del agente para agent_trace (v4.10).
# REQUERIDO POR: miopencode/agent/agent.py
# NOTA: Soporta volcado JSON estructurado skill -> accion -> resultado.
from __future__ import print_function
import json
import logging
import time

log = logging.getLogger('miopencode.agent')
_trace_data = []
_trace_enabled = False

def set_trace_enabled(enabled):
    global _trace_enabled
    _trace_enabled = enabled
    if enabled:
        _trace_data = []

def is_enabled():
    return _trace_enabled

def thinking(msg):
    log.info('Thinking: %s', msg)
    if _trace_enabled:
        _trace_data.append({'type': 'thinking', 'ts': time.time(), 'msg': msg})

def use_skill(name):
    log.info('use_skill [skill=%s]', name)
    if _trace_enabled:
        _trace_data.append({'type': 'skill_selection', 'ts': time.time(), 'skill': name})

def action(name, action_type, result=None):
    log.info('action [skill=%s] -> %s: %s', name, action_type, result)
    if _trace_enabled:
        _trace_data.append({'type': 'action', 'ts': time.time(), 'skill': name, 'action': action_type, 'result': result})

def plan(plan_json):
    log.info('plan: %s', json.dumps(plan_json, ensure_ascii=False)[:200])
    if _trace_enabled:
        _trace_data.append({'type': 'plan', 'ts': time.time(), 'plan': plan_json})

def reflect(step, result):
    log.info('reflect [step=%d]: %s', step, result[:200] if result else '')
    if _trace_enabled:
        _trace_data.append({'type': 'reflect', 'ts': time.time(), 'step': step, 'result': result})

def get_trace_data():
    return _trace_data

def dump_json():
    return json.dumps(_trace_data, ensure_ascii=False, indent=2)
