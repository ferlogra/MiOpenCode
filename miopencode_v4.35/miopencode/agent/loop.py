# -*- coding: utf-8 -*-
from __future__ import unicode_literals
import json
import re

JSON_BLOCK = re.compile(r'```json\s*(\{.*?\})\s*```', re.DOTALL | re.IGNORECASE)


def extract_json(text):
    if not text:
        return None
    try:
        t = text.strip()
    except Exception:
        t = text
    m = JSON_BLOCK.search(t)
    if m:
        try:
            return json.loads(m.group(1))
        except Exception:
            return None
    if t.startswith('{') and t.endswith('}'):
        try:
            return json.loads(t)
        except Exception:
            return None
    return None


def content(resp):
    try:
        return resp['choices'][0]['message']['content']
    except Exception:
        try:
            return json.dumps(resp, ensure_ascii=False)
        except Exception:
            return str(resp)


def plan_prompt(user, agents_md='', skills_brief='', tools_brief='', role='default'):
    """Genera prompt de PLAN. Compatible con llamadas antiguas (user, agents_md, skills_brief)."""
    role = (role or 'default').strip().lower()
    parts = []
    parts.append('SYSTEM CONTEXT')
    if agents_md:
        parts.append(agents_md)
    parts.append('')
    parts.append('ROLE=' + role)
    parts.append('')
    parts.append('AVAILABLE TOOLS (name + help)')
    parts.append(tools_brief or '')
    parts.append('')
    parts.append('AVAILABLE SKILLS (name + description only)')
    parts.append(skills_brief or '')
    parts.append('')
    parts.append('PLAN')
    parts.append('Devuelve SOLO ```json ...``` con {"actions":[],"done":false}.')
    parts.append('')
    parts.append('Acciones permitidas:')
    parts.append('- {"type":"respond","text":"..."}')
    parts.append('- {"type":"skill","name":"<skill>","input":"<texto opcional>"}')
    parts.append('- {"type":"tool","name":"<tool>","args":{...}}')
    parts.append('')
    if role == 'web':
        parts.append('REGLAS WEB:')
        parts.append('- Si hay URL (http/https) o se pide HTML, usa web-loader o tool webfetch.')
        parts.append('  {"type":"skill","name":"web-loader","input":"<url>"}')
        parts.append('  {"type":"tool","name":"webfetch","args":{"url":"<url>"}}')
    elif role == 'fs':
        parts.append('REGLAS FS:')
        parts.append('- Usa systemfetch para list/read/stat:')
        parts.append('  {"type":"tool","name":"systemfetch","args":{"action":"list|read|stat","path":"..."}}')
    elif role == 'orquestador' or role == 'orchestrator':
        parts.append('REGLAS ORQUESTADOR:')
        parts.append('- Traza plan inicial, revisa skills/tools y refina plan final antes de ejecutar.')
    else:
        parts.append('REGLAS DEFAULT:')
        parts.append('- Si hay URL, considera web-loader/webfetch; si hay FS, systemfetch.')
    parts.append('')
    parts.append('Usuario: ' + (user or ''))
    return ''.join(parts)


def reflect_prompt(obs, skills_brief=''):
    return ( 'AVAILABLE SKILLS' + (skills_brief or '') + '' + 'REFLECT Devuelve SOLO ```json ...``` con {"actions":[],"done":false}.' + 'Observaciones:' + (obs or ''))
