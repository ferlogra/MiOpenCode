# -*- coding: utf-8 -*-
from __future__ import unicode_literals
import json, re

# Extrae JSON preferentemente de un bloque ```json ...```.
# Fallback: intenta parsear el texto completo si parece JSON.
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
        return json.dumps(resp, ensure_ascii=False)


def plan_prompt(user, agents_md, skills_brief):
    return (
        "SYSTEM CONTEXT\n" + (agents_md or "") +
        "\n\nAVAILABLE SKILLS (name + description only)\n" + (skills_brief or "") +
        "\n\nPLAN\nDevuelve SOLO ```json ...``` con este esquema.\n"
        "Tipos de action permitidos:\n"
        "- {\"type\":\"respond\",\"text\":\"...\"}\n"
        "- {\"type\":\"skill\",\"name\":\"<skill>\",\"input\":\"<texto opcional>\"}\n\n"
        "Esquema:\n```json\n"
        "{\n  \"plan\": [],\n  \"actions\": [],\n  \"done\": false\n}\n```\n\n"
        "Usuario: " + user
    )


def reflect_prompt(obs, skills_brief):
    return (
        "AVAILABLE SKILLS (name + description only)\n" + (skills_brief or "") +
        "\n\nREFLECT\nDevuelve SOLO ```json ...``` con este esquema.\n"
        "```json\n{\n  \"actions\": [],\n  \"done\": false\n}\n```\n\n"
        "Observaciones:\n" + (obs or "")
    )