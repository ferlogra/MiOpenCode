# -*- coding: utf-8 -*-
from __future__ import unicode_literals
import json, re
JSON_BLOCK=re.compile(r'```json\s*(\{.*?\})\s*```', re.DOTALL)

def extract_json(text):
    if not text: return None
    m=JSON_BLOCK.search(text)
    if not m: return None
    try: return json.loads(m.group(1))
    except Exception: return None

def content(resp):
    try:
        return resp['choices'][0]['message']['content']
    except Exception:
        return json.dumps(resp, ensure_ascii=False)

def plan_prompt(user, agents_md, skills_brief):
    return (
        'SYSTEM CONTEXT\n' + (agents_md or '') + '\n\n' +
        'AVAILABLE SKILLS (name + description only)\n' + (skills_brief or '') + '\n\n' +
        'PLAN\nDevuelve SOLO ```json ...``` con plan/actions/done.\n' +
        '{"plan":[],"actions":[],"done":false}\n' +
        'Usuario: ' + user
    )

def reflect_prompt(obs, skills_brief):
    return (
        'AVAILABLE SKILLS (name + description only)\n' + (skills_brief or '') + '\n\n' +
        'REFLECT\nDevuelve SOLO ```json ...```.\nObservaciones:\n' + (obs or '')
    )
