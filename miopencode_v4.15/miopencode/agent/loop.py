# -*- coding: utf-8 -*-
from __future__ import unicode_literals
import json, re

# Extrae JSON preferentemente de un bloque ```json ...```.
# Fallback: intenta parsear el texto completo si parece JSON.
JSON_BLOCK=re.compile(r'```json\s*(\{.*?\})\s*```', re.DOTALL | re.IGNORECASE)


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
    # fallback: JSON plano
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
    # NOTA v4.15: si la tarea requiere descargar una URL, se DEBE usar web-loader/webfetch.
    return (
        """SYSTEM CONTEXT
""" + (agents_md or '') + """

AVAILABLE SKILLS (name + description only)
""" + (skills_brief or '') + """

PLAN
Devuelve SOLO ```json ...``` con este esquema.

Reglas:
- Si el usuario pide descargar HTML o menciona una URL (http/https), incluye una acción:
  {"type":"skill","name":"web-loader","input":"<url>"}
- Si necesitas acceder a ficheros/carpetas del sistema, usa acciones tool:
  {"type":"tool","name":"systemfetch","args":{"action":"list|read|stat","path":"..."}}
- Si necesitas descargar una URL directamente como tool, usa:
  {"type":"tool","name":"webfetch","args":{"url":"<url>"}}
- Para escribir ficheros, usa tool write_file (pedirá autorización si escribe en cwd):
  {"type":"tool","name":"write_file","args":{"path":"...","content":"...","overwrite":false,"temp":false}}

Tipos de action permitidos:
- {"type":"respond","text":"..."}
- {"type":"skill","name":"<skill>","input":"<texto opcional>"}
- {"type":"tool","name":"<tool>","args":{...}}

Esquema:
```json
{
  "plan": [],
  "actions": [],
  "done": false
}