# -*- coding: utf-8 -*-
from __future__ import unicode_literals
import io, os, json, time, re, sys
from miopencode.core.logger import log

_ROJO = '\x1b[91m'
_RESET = '\x1b[0m'

JSON_BLOCK = re.compile(r'```json\s*(\{.*?\})\s*```', re.DOTALL | re.IGNORECASE)
JSON_BLOCK2 = re.compile(r'```\s*json\s*(\{.*?\})\s*```', re.DOTALL | re.IGNORECASE)


def _ensure_dir(path):
    if path and not os.path.isdir(path):
        try:
            os.makedirs(path)
        except Exception:
            pass


def _extract_json(text):
    if not text:
        return None
    m = JSON_BLOCK.search(text) or JSON_BLOCK2.search(text)
    if m:
        try:
            return json.loads(m.group(1))
        except Exception:
            pass
    text = text.strip()
    if text.startswith('{') and text.endswith('}'):
        try:
            return json.loads(text)
        except Exception:
            pass
    return None


class Stage(object):
    def __init__(self, number, name, description, role='default', actions=None):
        self.number = number
        self.name = name
        self.description = description
        self.role = role
        self.actions = actions or []

    @classmethod
    def from_dict(cls, d, idx):
        return cls(
            number=int(d.get('number', idx + 1)),
            name=str(d.get('name', 'etapa_%d' % (idx + 1))),
            description=str(d.get('description', '')),
            role=str(d.get('role', 'default')),
            actions=d.get('actions') or []
        )

    def to_dict(self):
        return {
            'number': self.number,
            'name': self.name,
            'description': self.description,
            'role': self.role,
            'actions': self.actions
        }


class StagePlan(object):
    def __init__(self, stages, raw_text=''):
        self.stages = stages
        self.raw_text = raw_text

    def to_dict(self):
        return {
            'stages': [s.to_dict() for s in self.stages],
            'raw_text': self.raw_text
        }

    @classmethod
    def from_dict(cls, d):
        stages = []
        raw = d.get('raw_text', '')
        for i, sd in enumerate(d.get('stages') or []):
            stages.append(Stage.from_dict(sd, i))
        return cls(stages, raw)


# ------------------------------------------------------------------
# Extraccion de texto desde HTML (v4.18)
# ------------------------------------------------------------------

def _es_html(texto):
    """Detecta si un texto parece HTML."""
    t = (texto or '').strip().lower()
    return t.startswith('<!doctype') or t.startswith('<html') or '<!DOCTYPE html' in t


def _html_to_text(html):
    """
    Extrae texto legible de HTML usando el parser de la stdlib.
    No requiere dependencias externas.
    Reduce ~500KB de HTML a ~5-10KB de texto plano.
    """
    if not html:
        return ''

    try:
        from html.parser import HTMLParser
    except ImportError:
        # Python 2
        try:
            from HTMLParser import HTMLParser
        except ImportError:
            return html

    class _TextExtractor(HTMLParser):
        def __init__(self):
            if sys.version_info[0] < 3:
                HTMLParser.__init__(self)
            else:
                super(_TextExtractor, self).__init__()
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
        parser = _TextExtractor()
        parser.feed(html)
        parser.close()
        texto = ''.join(parser.result)
        # Limpiar espacios multiples y lineas vacias
        texto = re.sub(r'[ \t]+', ' ', texto)
        texto = re.sub(r'\n\s*\n', '\n\n', texto)
        return texto.strip()
    except Exception:
        return html


class Stager(object):
    """
    v4.18: Orquestador multi-etapa con persistencia en ficheros temporales.

    Cada etapa:
      1. Lee contexto acumulado de ficheros temporales de etapas anteriores.
      2. Ejecuta la etapa (llamada LLM con contexto acumulado).
      3. Guarda resultado en fichero temporal para etapas posteriores.

    Al finalizar, sintetiza todos los resultados en una respuesta final.
    """

    STAGES_SUBDIR = 'stages'

    def __init__(self, state_dir):
        self.state_dir = state_dir
        self._session_path = None

    # ------------------------------------------------------------------
    # Gestión de sesión y rutas
    # ------------------------------------------------------------------

    def session_path(self, session_id=None):
        if self._session_path and not session_id:
            return self._session_path
        if not session_id:
            session_id = str(int(time.time() * 1000))
        path = os.path.join(self.state_dir, self.STAGES_SUBDIR, session_id)
        _ensure_dir(path)
        if not session_id:
            self._session_path = path
        return path

    def reset_session(self):
        self._session_path = None

    # ------------------------------------------------------------------
    # Limpieza de ficheros temporales caducados (v4.18)
    # ------------------------------------------------------------------

    @staticmethod
    def cleanup_stale_stages(state_dir, retention_days=7):
        """
        Elimina ficheros temporales de etapas cuya fecha de modificacion
        supere 'retention_days'. Se ejecuta al arrancar el programa.
        retention_days por defecto: 7 (una semana).
        """
        stages_root = os.path.join(state_dir, Stager.STAGES_SUBDIR)
        if not os.path.isdir(stages_root):
            return 0

        import time as time_module
        ahora = time_module.time()
        segundos_limite = float(retention_days) * 86400  # 24*60*60
        eliminados = 0

        for sesion_dir in os.listdir(stages_root):
            sesion_path = os.path.join(stages_root, sesion_dir)
            if not os.path.isdir(sesion_path):
                continue
            for fname in os.listdir(sesion_path):
                fpath = os.path.join(sesion_path, fname)
                if not os.path.isfile(fpath):
                    continue
                try:
                    mtime = os.path.getmtime(fpath)
                    if (ahora - mtime) > segundos_limite:
                        os.remove(fpath)
                        log('info', '[Stager:cleanup_stale_stages] Eliminado fichero caducado: %s (%.1f dias) (funcion)' %
                            (fpath, (ahora - mtime) / 86400))
                        eliminados += 1
                except Exception:
                    pass

            # Si el directorio de sesion quedo vacio, lo eliminamos
            try:
                if os.path.isdir(sesion_path) and not os.listdir(sesion_path):
                    os.rmdir(sesion_path)
                    log('debug', '[CLEANUP] Directorio de sesion vacio eliminado: %s' %
                        sesion_path)
            except Exception:
                pass

        if eliminados:
            log('info', '[Stager:cleanup_stale_stages] Limpieza completada: %d ficheros eliminados (funcion)' % eliminados)
        else:
            log('debug', '[CLEANUP] No se encontraron ficheros caducados')
        return eliminados

    # ------------------------------------------------------------------
    # Generación del plan de etapas (LLM descompone la tarea)
    # ------------------------------------------------------------------

    def generate_plan(self, agent, user_prompt, tools_brief='', skills_brief=''):
        """
        Pide al LLM que descomponga la tarea en etapas secuenciales.
        Devuelve (StagePlan, error_string).
        """
        prompt = (
            "SISTEMA DE ETAPAS (STAGES)\n"
            "Eres un planificador. Descompón la siguiente tarea del usuario en ETAPAS secuenciales.\n"
            "Cada etapa debe ser autocontenida: generar un resultado parcial que la siguiente etapa pueda usar.\n\n"
            "REGLAS:\n"
            "- 2-5 etapas como máximo.\n"
            "- Cada etapa tiene: number, name, description, role (web/fs/default).\n"
            "- Las etapas deben ser secuenciales: la etapa N depende del resultado de la etapa N-1.\n"
            "- La última etapa debe producir la respuesta final para el usuario.\n"
            "- Si la tarea implica descargar una URL y transformarla, ejemplo:\n"
            "    Etapa 1: Descargar HTML (role=web)\n"
            "    Etapa 2: Extraer contenido relevante (role=default)\n"
            "    Etapa 3: Transformar a formato destino (role=default)\n\n"
            "HERRAMIENTAS DISPONIBLES:\n%s\n\n"
            "SKILLS DISPONIBLES:\n%s\n\n"
            "TAREA DEL USUARIO:\n%s\n\n"
            "Devuelve SOLO un bloque ```json con este esquema:\n"
            "```json\n"
            "{\n"
            '  "stages": [\n'
            '    {"number": 1, "name": "descargar_html", "description": "Descargar la pagina web", "role": "web"},\n'
            '    {"number": 2, "name": "extraer_contenido", "description": "Extraer el contenido principal del HTML", "role": "default"},\n'
            '    {"number": 3, "name": "convertir_formato", "description": "Convertir a MoinMoin", "role": "default"}\n'
            "  ]\n"
            "}\n"
            "```"
        ) % (tools_brief, skills_brief, user_prompt)

        text, err = agent._call_llm_fresh('STAGE_PLAN', prompt)
        if err:
            return None, err

        obj = _extract_json(text)
        if not obj or 'stages' not in obj:
            return None, 'El plan no contiene stages: %s' % (text[:300] if text else 'vacio')

        stages = []
        for i, sd in enumerate(obj['stages']):
            stages.append(Stage.from_dict(sd, i))

        if not stages:
            return None, 'Plan vacio (0 stages)'

        return StagePlan(stages, text), None

    # ------------------------------------------------------------------
    # Contexto acumulado desde ficheros de etapas previas
    # ------------------------------------------------------------------

    def accumulated_context(self, session_path, up_to_stage=None):
        """
        NO incluye el contenido completo de etapas anteriores en el prompt
        (evita desbordar el contexto). En su lugar, genera una referencia
        a los ficheros temporales disponibles para que la etapa actual
        pueda leerlos bajo demanda via stage_read().
        """
        if not os.path.isdir(session_path):
            return ''

        files = sorted(os.listdir(session_path))
        refs = []
        for fname in files:
            if not fname.endswith('.txt') and not fname.endswith('.json'):
                continue
            if fname == 'done.txt' or fname == 'plan.json':
                continue
            if up_to_stage is not None:
                prefix = 'stage_%04d_' % up_to_stage
                if fname >= prefix:
                    continue

            fpath = os.path.join(session_path, fname)
            try:
                st = os.stat(fpath)
                if st.st_size == 0:
                    continue
                # Solo nombre y tamaño, NO el contenido
                preview = ''
                with io.open(fpath, 'r', encoding='utf-8', errors='replace') as fh:
                    first_line = fh.readline().strip()[:120]
                if first_line:
                    preview = ' (primeros caracteres: %s ...)' % first_line
                refs.append('  - %s (%d bytes)%s' % (fname, st.st_size, preview))
            except Exception:
                refs.append('  - %s' % fname)

        if not refs:
            return ''

        txt = (
            "FICHEROS TEMPORALES DISPONIBLES (resultados de etapas anteriores):\n"
            + '\n'.join(refs) +
            "\n\nPara leer el contenido de cualquier fichero, usa stage_read(stage_number=N) "
            "o stage_read(name='nombre_parcial'). El contenido NO se incluye aqui "
            "para ahorrar tokens; leelo solo si es necesario para la etapa actual."
        )
        return txt

    def save_stage_result(self, session_path, stage_num, stage_name, content):
        """
        Guarda el resultado de una etapa en un fichero temporal.
        Si el contenido es HTML, extrae automaticamente el texto legible
        antes de guardarlo, reduciendo drásticamente el tamaño.
        Devuelve la ruta del fichero.
        """
        # Auto-extraer texto si es HTML (v4.18)
        saved_content = content
        if _es_html(content):
            extracted = _html_to_text(content)
            if extracted and len(extracted) < len(content) * 0.5:
                log('info', '[Stager:save_stage_result] Stage %d: HTML detectado, texto extraido (%d → %d bytes, %.1fx menor) (funcion)' %
                    (stage_num, len(content), len(extracted),
                     len(content) / max(1, len(extracted))))
                saved_content = extracted

        safe_name = re.sub(r'[^a-zA-Z0-9_\-]+', '_', stage_name)[:40]
        filename = 'stage_%04d_%s.txt' % (int(stage_num), safe_name)
        fpath = os.path.join(session_path, filename)
        with io.open(fpath, 'w', encoding='utf-8') as f:
            f.write(saved_content)
        log('debug', 'Stage %d resultado guardado: %s (%d bytes)' %
            (stage_num, filename, len(saved_content)))
        return fpath

    def stage_file_path(self, session_path, stage_num):
        """Busca el fichero de una etapa por número."""
        if not os.path.isdir(session_path):
            return None
        prefix = 'stage_%04d_' % int(stage_num)
        for fname in os.listdir(session_path):
            if fname.startswith(prefix):
                return os.path.join(session_path, fname)
        return None

    def read_stage_result(self, session_path, stage_num):
        """Lee el resultado de una etapa específica."""
        fpath = self.stage_file_path(session_path, stage_num)
        if not fpath:
            return None
        try:
            with io.open(fpath, 'r', encoding='utf-8', errors='replace') as f:
                return f.read()
        except Exception:
            return None

    def list_stages(self, session_path):
        """Lista las etapas completadas con metadatos."""
        if not os.path.isdir(session_path):
            return []
        result = []
        for fname in sorted(os.listdir(session_path)):
            if not fname.startswith('stage_') or not fname.endswith('.txt'):
                continue
            fpath = os.path.join(session_path, fname)
            try:
                st = os.stat(fpath)
                size = st.st_size
                mtime = st.st_mtime
                # Extraer número de etapa del nombre
                parts = fname.split('_', 2)
                stage_num = int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else 0
                result.append({
                    'stage': stage_num,
                    'file': fname,
                    'size': size,
                    'mtime': mtime,
                    'path': fpath
                })
            except Exception:
                pass
        return result

    def load_plan(self, session_path):
        """Carga el plan guardado."""
        fpath = os.path.join(session_path, 'plan.json')
        if not os.path.isfile(fpath):
            return None
        try:
            with io.open(fpath, 'r', encoding='utf-8', errors='replace') as f:
                data = json.loads(f.read())
            return StagePlan.from_dict(data)
        except Exception:
            return None

    # ------------------------------------------------------------------
    # Ejecución completa multi-etapa
    # ------------------------------------------------------------------

    def run(self, agent, user_prompt, session_id=None, tools_brief='', skills_brief='', write_fn=None, reasoning_fn=None):
        """
        v5.5: reasoning_fn opcional para fichas de razonamiento.
        v5.0: write_fn opcional para streaming en agent.run().
        Pipeline completo de ejecucion por etapas con ciclo completo PLAN→EXECUTE→REFLECT
        en cada etapa, permitiendo uso de tools (webfetch, systemfetch, etc.).

        1. Generar plan de etapas (LLM descompone la tarea)
        2. Guardar plan en fichero temporal
        3. Ejecutar cada etapa secuencialmente via agent.run():
           - Leer contexto acumulado de ficheros temp de etapas anteriores
           - Construir prompt enfocado para la etapa
           - Ejecutar con agent.run() (PLAN→EXECUTE→REFLECT completo)
           - Guardar resultado en fichero temporal para siguiente etapa
           - Restaurar historial de mensajes entre etapas
        4. Sincronizar ruta de sesion para tools stage_*
        5. Devolver el resultado de la ultima etapa (que incluye la sintesis)
        """
        log('info', '[Stager:run] Generando plan de etapas... (interno)')

        plan, err = self.generate_plan(agent, user_prompt, tools_brief, skills_brief)
        if err:
            return '[ERROR STAGE PLAN] %s' % err

        log('info', '[Stager:run] Plan generado con %d etapas (interno)' % len(plan.stages))
        for s in plan.stages:
            log('info', '[Stager:run]   Etapa %d: %s (interno)' % (s.number, s.name))
            log('info', '[Stager:run]     Actividad: %s' % s.description)
            log('info', '[Stager:run]     Rol: %s' % s.role)

        session_path = self.session_path(session_id)

        # Sincronizar ruta de sesion en default_tools
        try:
            from miopencode.core import default_tools
            default_tools.set_stage_session_path(session_path)
        except Exception:
            pass

        # Guardar plan
        plan_data = plan.to_dict()
        with io.open(os.path.join(session_path, 'plan.json'), 'w', encoding='utf-8') as f:
            f.write(json.dumps(plan_data, ensure_ascii=False, indent=2))
        log('debug', '[STAGER] Plan guardado en: %s' % session_path)

        # Guardar historial original para restaurar entre etapas
        original_messages = list(agent.messages)

        # Ejecutar cada etapa con agent.run() completo (PLAN→EXECUTE→REFLECT)
        results = []
        for stage in plan.stages:
            log('info', '[Stager:run] ============================================')
            log('info', '[Stager:run] Ejecutando etapa %d/%d: %s (interno)' %
                (stage.number, len(plan.stages), stage.name))
            log('info', '[Stager:run] Actividad: %s' % stage.description)
            log('info', '[Stager:run] ============================================')

            context = self.accumulated_context(session_path)

            prev_files = []
            if os.path.isdir(session_path):
                for fname in sorted(os.listdir(session_path)):
                    if fname.startswith('stage_') and fname.endswith('.txt'):
                        prev_files.append(os.path.join(session_path, fname))
            if prev_files:
                log('info', '[Stager:run] Etapa %d requiere ficheros de entrada (%d) (funcion):' %
                    (stage.number, len(prev_files)))
                for fp in prev_files:
                    fsize = 0
                    try:
                        fsize = os.path.getsize(fp)
                    except Exception:
                        pass
                    log('info', '[Stager:run]   + [INPUT]  %s (%d bytes)' % (fp, fsize))
            else:
                log('info', '[Stager:run] Etapa %d: sin ficheros de entrada de etapas previas (funcion)' %
                    stage.number)

            # Solo incluir la tarea original completa en etapa 1 para evitar
            # que etapas posteriores re-ejecuten acciones (ej: re-descargar URL)
            # v4.32: Si el prompt contiene un skill (SKILL:), incluirlo completo
            # en TODAS las etapas. El resultado de etapas previas ya esta
            # disponible via stage_read() - no es necesario re-descargar.
            tarea_ref = ""
            if stage.number == 1 or "SKILL:" in (user_prompt or ""):
                tarea_ref = (
                    "TAREA ORIGINAL COMPLETA:\n"
                    "%s\n\n"
                ) % user_prompt
            else:
                tarea_ref = (
                    "[Tarea original: %s]\n\n"
                ) % (user_prompt[:200] + '...' if len(user_prompt) > 200 else user_prompt)

            stage_prompt = (
                "[ETAPA %d DE %d]\n"
                "Nombre: %s\n"
                "Descripcion: %s\n"
                "Rol: %s\n\n"
                "CONTEXTO DE ETAPAS ANTERIORES:\n"
                "%s\n\n"
                "OBJETIVO DE ESTA ETAPA:\n"
                "Completa el proposito de esta etapa usando el contexto acumulado.\n"
                "Genera un resultado parcial que sirva como entrada para la siguiente etapa.\n"
                "NO hagas el trabajo de etapas posteriores. Solo completa lo que corresponde\n"
                "a esta etapa numero %d.\n\n"
                "%s"
                "IMPORTANTE:\n"
                "- Usa herramientas (webfetch, stage_save, stage_read, etc.) si son necesarias.\n"
                "- El resultado de esta etapa debe ser UTIL para la siguiente etapa.\n"
                "- No incluyas explicaciones del proceso, solo el resultado de la etapa."
            ) % (stage.number, len(plan.stages),
                 stage.name, stage.description, stage.role,
                 context if context else '(sin contexto previo - primera etapa)',
                 stage.number,
                 tarea_ref)

            # Ejecutar etapa con ciclo completo (con bandera anti-recurrencia)
            stage_ok = False
            out = None
            try:
                agent._running_stage = True
                out = agent.run(stage_prompt, write_fn=write_fn, reasoning_fn=reasoning_fn)
                stage_ok = bool(out) and not out.startswith('[ERROR') and not out.startswith('ERROR')
            except Exception as e:
                out = '[ERROR ETAPA %d] %s' % (stage.number, e)
                stage_ok = False
            finally:
                agent._running_stage = False

            # Restaurar historial (cada etapa es independiente)
            agent.messages = list(original_messages)

            if stage_ok:
                fpath = self.save_stage_result(session_path, stage.number, stage.name, out)
                results.append(out)
                fsize = 0
                try:
                    fsize = os.path.getsize(fpath)
                except Exception:
                    pass
                log('info', '[Stager:run] Etapa %d completada -> [OUTPUT] %s (%d bytes) (funcion)' %
                    (stage.number, fpath, fsize))
            else:
                err_msg = (out or 'None')[:500]
                print('\n' + _ROJO + '=' * 70 + _RESET)
                print(_ROJO + 'ERROR IRRECUPERABLE EN ETAPA %d/%d' % (stage.number, len(plan.stages)) + _RESET)
                print(_ROJO + 'Etapa: %s' % stage.name + _RESET)
                print(_ROJO + 'Actividad: %s' % stage.description + _RESET)
                print(_ROJO + 'Detalle: %s' % err_msg + _RESET)
                print(_ROJO + '=' * 70 + _RESET)
                log('error', '%sSTAGE FAIL: Etapa %d - %s%s' % (_ROJO, stage.number, err_msg, _RESET))

                # Cancelar el resto de etapas
                if stage.number < len(plan.stages):
                    print(_ROJO + 'CANCELANDO RESTO DE ETAPAS POR ERROR IRRECUPERABLE' + _RESET)
                    for s in plan.stages:
                        if s.number > stage.number:
                            print(_ROJO + '  - Etapa %d cancelada: %s (%s)' %
                                  (s.number, s.name, s.description) + _RESET)
                    print(_ROJO + '=' * 70 + '\n' + _RESET)

                return '%s\n\n[ERROR IRRECUPERABLE] Etapa %d fallo: %s\n\nResto de etapas canceladas.' % (
                    err_msg, stage.number, err_msg)

        return results[-1] if results else '[ERROR] No se produjeron resultados'
