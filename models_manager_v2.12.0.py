"""
models_manager — Clase Python para gestionar, filtrar, ordenar y serializar modelos de IA.

Características:
  - Load:    Carga modelos desde un archivo JSON local o desde una URL remota.
  - Filter:  Filtra por cualquier campo con operadores (exact, gte, lte, in, contains, regex, etc.).
  - Sort:    Ordenación multicriterio con SortSpec (varios campos, direcciones, por orden de importancia).
  - Iter:    El manager y los resultados filtrados son iterables directamente.
  - First:   Devuelve el primer modelo que cumple los criterios como objeto Model tipado.
  - Save:    Guarda el JSON original o el resultado filtrado en disco.
  - Load:    Carga los modelos del fichero o de url

Ejemplo de filtrado + ordenación (name contiene "free", ordenado por
streams > reasoning > tool_call > no deprecated)::

    mgr = ModelManager()
    mgr.load("models.json")

    # Filtra modelos cuyo nombre contenga "free" (sin distinguir mayúsculas)
    # y ordénalos por importancia: primero los que soportan stream,
    # luego reasoning, luego tool_call, y finalmente los no deprecados.
    from models_manager import SortSpec

    resultados = mgr.filter(
        Filter("name", "regex", "(?i)free"),          # (?i) = case insensitive
        sort_by=[
            SortSpec("stream",      ascending=False),  # 1º: soporta stream
            SortSpec("reasoning",   ascending=False),  # 2º: soporta razonamiento
            SortSpec("tool_call",   ascending=False),  # 3º: soporta tool calling
            SortSpec("status",      missing_last=False), # 4º: no deprecado (status=null, no None)
        ]
    )

    for m in resultados:
        print(f"{m.name:50s} | stream={getattr(m,'stream','?')} "
              f"reasoning={m.reasoning} tool={m.tool_call} status={m.status}")
"""

from __future__ import annotations

__version__ = "2.12.0"
__User_Agent__ = "ModelManager/" + __version__

"""Versión del script. Incrementar con cada modificación."""

import json
import operator
import os
import sys
import threading
import time
from datetime import datetime

import requests

# Detección de teclas en Windows (para interrupción con ESC)
try:
    import msvcrt
    _HAVE_MSVCRT = True
except ImportError:
    _HAVE_MSVCRT = False
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Any, Callable, Literal, Optional, Union
from urllib.request import urlopen, Request
from urllib.error import URLError

# Mapa de proveedores Litellm → base URL para chat/completions.
# Se usa al enriquecer modelos descargados desde el JSON de precios
# de Litellm. NO se usa litellm.get_api_base() porque activa flujos
# de autenticación interactiva para ciertos proveedores (github_copilot).
_LITELLM_BASE_URLS: dict[str, str] = {
    "anthropic":            "https://api.anthropic.com/v1",
    "cerebras":             "https://api.cerebras.ai/v1",
    "cohere":               "https://api.cohere.ai/v1",
    "cohere_chat":          "https://api.cohere.ai/v1",
    "deepseek":             "https://api.deepseek.com/beta",
    "replicate":            "https://api.replicate.com/v1",
    "fireworks_ai":         "https://api.fireworks.ai/inference/v1",
    "ai21":                 "https://api.ai21.com/studio/v1",
    "amazon_nova":          None,  # dinámico via AWS Bedrock
    "anyscale":             "https://api.endpoints.anyscale.com/v1",
    "assemblyai":           "https://api.assemblyai.com/v2",
    "aws_polly":            None,
    "azure":                None,  # dinámico: https://{resource}.openai.azure.com
    "azure_ai":             None,
    "azure_text":           None,
    "baseten":              "https://user.baseten.co",
    "bedrock":              None,  # dinámico via AWS
    "bedrock_converse":     None,
    "bedrock_mantle":       None,
    "black_forest_labs":    "https://api.bfl.ml/v1",
    "chatgpt":              "https://chatgpt.com",
    "cloudflare":           "https://api.cloudflare.com/client/v4",
    "codestral":            "https://api.codestral.ai/v1",
    "crusoe":               "https://api.crusoecloud.com/v1",
    "dashscope":            "https://dashscope.aliyuncs.com/compatible-mode/v1",
    "databricks":           "https://{workspace}.cloud.databricks.com/serving-endpoints",
    "deepgram":             "https://api.deepgram.com/v1",
    "deepinfra":            "https://api.deepinfra.com/v1/openai",
    "elevenlabs":           "https://api.elevenlabs.io/v1",
    "fal_ai":               "https://api.fal.ai/v1",
    "featherless_ai":       "https://api.featherless.ai/v1",
    "firecrawl":            "https://api.firecrawl.dev/v1",
    "friendliai":           "https://api.friendli.ai/serverless/v1",
    "gemini":               "https://generativelanguage.googleapis.com/v1beta/openai",
    "gigachat":             "https://gigachat.devices.sberbank.ru/api/v1",
    "groq":                 "https://api.groq.com/openai/v1",
    "github_copilot":       "https://api.githubcopilot.com",
    "gradient_ai":          "https://api.gradient.ai/v1",
    "heroku":               "https://ai-model-proxy-{app}.herokuapp.com",
    "hyperbolic":           "https://api.hyperbolic.xyz/v1",
    "jina_ai":              "https://api.jina.ai/v1",
    "lambda_ai":            "https://api.lambdalabs.com/v1",
    "lemonade":             "https://api.lemonade.ai/v1",
    "llamagate":            "https://api.llamagate.com/v1",
    "meta_llama":           "https://api.llama.com/v1",
    "minimax":              "https://api.minimax.chat/v1",
    "moonshot":             "https://api.moonshot.cn/v1",
    "morph":                "https://api.morphllm.com/v1",
    "mistral":              "https://api.mistral.ai/v1",
    "nebius":               "https://api.studio.nebius.ai/v1",
    "nlp_cloud":            "https://api.nlpcloud.io/v1",
    "novita":               "https://api.novita.ai/v3/openai",
    "nscale":               "https://api.nscale.com/v1",
    "nvidia_nim":           "https://integrate.api.nvidia.com/v1",
    "oci":                  None,
    "octoai":               "https://text.octoai.run/v1",
    "ollama":               "http://localhost:11434/v1",
    "openai":               "https://api.openai.com",
    "openai_like":          None,
    "openrouter":           "https://openrouter.ai/api/v1",
    "ovhcloud":             "https://{}.endpoints.ai.cloud.ovh.net/api/v1",
    "palm":                 None,
    "parallel_ai":          "https://api.parallel.ai/v1",
    "perplexity":           "https://api.perplexity.ai",
    "predibase":            None,
    "publicai":             "https://api.publicai.co/v1",
    "recraft":              "https://api.recraft.ai/v1",
    "runwayml":             "https://api.runwayml.com/v1",
    "sagemaker":            None,
    "sarvam":               "https://api.sarvam.ai/v1",
    "searxng":              None,
    "serper":               "https://api.serper.dev",
    "snowflake":            None,
    "stability":            "https://api.stability.ai/v1",
    "tavily":               "https://api.tavily.com/v1",
    "together_ai":          "https://api.together.xyz/v1",
    "text-completion-codestral": "https://api.codestral.ai/v1",
    "text-completion-openai":    "https://api.openai.com/v1",
    "v0":                   "https://api.v0.ai/v1",
    "vercel_ai_gateway":    None,
    "vertex_ai":            None,  # dinámico: https://{region}-aiplatform.googleapis.com
    "vertex_ai-ai21_models":    None,
    "vertex_ai-anthropic_models": None,
    "vertex_ai-deepseek_models": None,
    "vertex_ai-embedding-models": None,
    "vertex_ai-image-models":    None,
    "vertex_ai-language-models": None,
    "vertex_ai-llama_models":    None,
    "vertex_ai-minimax_models":  None,
    "vertex_ai-mistral_models":  None,
    "vertex_ai-moonshot_models": None,
    "vertex_ai-openai_models":   None,
    "vertex_ai-qwen_models":     None,
    "vertex_ai-text-models":     None,
    "vertex_ai-video-models":    None,
    "vertex_ai-zai_models":      None,
    "volcengine":           "https://ark.cn-beijing.volces.com/api/v3",
    "voyage":               "https://api.voyageai.com/v1",
    "wandb":                "https://api.wandb.ai",
    "watsonx":              None,
    "xai":                  "https://api.x.ai/v1",
    "zai":                  None,
}


# ──────────────────────────────────────────────
#  Dataclasses de soporte (sub-objetos del modelo)
# ──────────────────────────────────────────────


@dataclass
class Modalities:
    """Modalidades de entrada/salida que soporta el modelo."""
    input: list[str] = field(default_factory=list)
    output: list[str] = field(default_factory=list)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Modalities:
        return cls(input=data.get("input", []), output=data.get("output", []))


@dataclass
class Limits:
    """Límites de contexto y salida del modelo (en tokens)."""
    context: Optional[int] = None
    output: Optional[int] = None

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Limits:
        return cls(context=data.get("context"), output=data.get("output"))


@dataclass
class Cost:
    """Costes por token (input, output, caché) en dólares por millón de tokens."""
    input: Optional[float] = None
    output: Optional[float] = None
    cache_read: Optional[float] = None
    cache_write: Optional[float] = None

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Cost:
        return cls(
            input=data.get("input"),
            output=data.get("output"),
            cache_read=data.get("cache_read"),
            cache_write=data.get("cache_write"),
        )


@dataclass
class Interleaved:
    """Configuración de interleaved (p.ej. reasoning_content)."""
    field: Optional[str] = None

    @classmethod
    def from_dict(cls, data: Optional[dict[str, Any]]) -> Optional[Interleaved]:
        if data is None:
            return None
        return cls(field=data.get("field"))


# ──────────────────────────────────────────────
#  Dataclass principal del modelo
# ──────────────────────────────────────────────


@dataclass
class Model:
    """
    Representación completa de un modelo de IA con todas sus propiedades.

    Cualquier campo extra no contemplado explícitamente se conserva en
    ``extra_fields`` para no perder información al cargar desde JSON.
    """
    # --- Identificación ---
    id: str = ""
    name: str = ""
    family: str = ""

    # --- Capacidades ---
    attachment: bool = False
    reasoning: bool = False
    tool_call: bool = False
    structured_output: Optional[bool] = None
    temperature: bool = False
    interleaved: Optional[Interleaved] = None

    # --- Procedencia (origen de los datos) ---
    procedencia: str = ""

    # --- Metadatos temporales ---
    knowledge: Optional[str] = None
    release_date: Optional[str] = None
    last_updated: Optional[str] = None

    # --- Modalidades ---
    modalities: Modalities = field(default_factory=Modalities)

    # --- Pesos / licencia ---
    open_weights: bool = False
    status: Optional[str] = None

    # --- Límites ---
    limit: Limits = field(default_factory=Limits)

    # --- Costes ---
    cost: Cost = field(default_factory=Cost)

    # --- Estado de conexión (gestionado por ping() o chat) ---
    last_ping_ok: Optional[str] = None    # ISO datetime última conexión OK
    last_ping_bad: Optional[str] = None   # ISO datetime última conexión fallida
    last_chat_ok: Optional[str] = None    # ISO datetime última chat OK
    requires_registration: bool = False   # True si necesita API key
    registration_key: str = ""            # API key / token necesario

    # --- Cualquier campo extra que aparezca en el JSON y no esté modelado ---
    extra_fields: dict[str, Any] = field(default_factory=dict)

    # ──────────────────────────────────────

    @classmethod
    def from_dict(cls, data: dict[str, Any], *, procedencia: str = "") -> Model:
        """
        Construye un Model desde un diccionario raw (como el del JSON).

        Args:
            data: Diccionario con los campos del modelo.
            procedencia: URL o ruta del archivo del que se obtuvo el modelo.
        """
        known = {
            "id", "name", "family",
            "attachment", "reasoning", "tool_call", "structured_output",
            "temperature", "interleaved",
            "knowledge", "release_date", "last_updated",
            "modalities", "open_weights", "limit", "cost", "status",
            "procedencia",
            "last_ping_ok", "last_ping_bad", "last_chat_ok", "requires_registration", "registration_key",
        }

        interleaved_raw = data.get("interleaved")
        interleaved = Interleaved.from_dict(interleaved_raw) if isinstance(interleaved_raw, dict) else None

        modalities_raw = data.get("modalities", {})
        modalities = Modalities.from_dict(modalities_raw) if isinstance(modalities_raw, dict) else Modalities()

        limit_raw = data.get("limit", {})
        limit = Limits.from_dict(limit_raw) if isinstance(limit_raw, dict) else Limits()

        cost_raw = data.get("cost", {})
        cost = Cost.from_dict(cost_raw) if isinstance(cost_raw, dict) else Cost()

        extra = {k: v for k, v in data.items() if k not in known}

        return cls(
            id=data.get("id", ""),
            last_ping_ok=data.get("last_ping_ok"),
            last_ping_bad=data.get("last_ping_bad"),
            last_chat_ok=data.get("last_chat_ok"),
            requires_registration=data.get("requires_registration", False),
            registration_key=data.get("registration_key", ""),
            name=data.get("name", ""),
            family=data.get("family", ""),
            attachment=data.get("attachment", False),
            reasoning=data.get("reasoning", False),
            tool_call=data.get("tool_call", False),
            structured_output=data.get("structured_output"),
            temperature=data.get("temperature", False),
            interleaved=interleaved,
            procedencia=procedencia,
            knowledge=data.get("knowledge"),
            release_date=data.get("release_date"),
            last_updated=data.get("last_updated"),
            modalities=modalities,
            open_weights=data.get("open_weights", False),
            limit=limit,
            cost=cost,
            status=data.get("status"),
            extra_fields=extra,
        )

    def to_dict(self) -> dict[str, Any]:
        """Serializa el modelo de vuelta a diccionario (apto para JSON)."""
        base = asdict(self)
        # extra_fields ya es un dict, lo fusionamos
        extra = base.pop("extra_fields", {})
        result: dict[str, Any] = {}
        for k, v in base.items():
            if v is not None and v != [] and v != {} and v != "":
                result[k] = v
            elif k == "modalities" and isinstance(v, dict):
                mod = {mk: mv for mk, mv in v.items() if mv}
                if mod:
                    result[k] = mod
            elif k == "limit" and isinstance(v, dict):
                lim = {mk: mv for mk, mv in v.items() if mv is not None}
                if lim:
                    result[k] = lim
            elif k == "cost" and isinstance(v, dict):
                cst = {mk: mv for mk, mv in v.items() if mv is not None}
                if cst:
                    result[k] = cst
            elif k == "interleaved" and isinstance(v, dict):
                if any(v.values()):
                    result[k] = v
        result.update(extra)
        return result

    def _data_key(self) -> tuple:
        """
        Devuelve una tupla hashable con todos los campos del modelo
        EXCEPTO ``procedencia`` y los de estado de conexión.
        Sirve para detectar si dos modelos tienen los mismos datos
        aunque vengan de distinta fuente.
        """
        d = asdict(self)
        # Eliminar campos de procedencia / metadatos de carga
        d.pop("procedencia", None)
        d.pop("last_ping_ok", None)
        d.pop("last_ping_bad", None)
        d.pop("last_chat_ok", None)
        d.pop("requires_registration", None)
        d.pop("registration_key", None)

        # Aplanar todo a una estructura hashable (tuple recursiva)
        return _make_hashable(d)

    def data_equal(self, other: Model) -> bool:
        """
        ``True`` si ambos modelos tienen exactamente los mismos datos
        (ignorando el campo ``procedencia``).
        """
        return self._data_key() == other._data_key()

    # ── Ping de conectividad ──────────────────────────────────────

    @property
    def ping_url(self) -> Optional[str]:
        """
        URL candidata para hacer ping al modelo.

        Busca en este orden:
        1. ``extra_fields["base_url"]`` (asignado por Litellm)
        2. Cualquier URL directa en ``extra_fields`` con "url" en el nombre

        Returns:
            La URL o ``None`` si no se encuentra ninguna.
        """
        base = self.extra_fields.get("base_url")
        if base:
            # Limpiar comillas literales incrustadas (p.ej. '"https://..."')
            if isinstance(base, str):
                base = base.strip('"').strip("'")
            return base
        # Buscar otras URLs en extra_fields
        for k, v in self.extra_fields.items():
            if "url" in k.lower() and isinstance(v, str) and v.startswith(("http://", "https://")):
                return v
        return None

    def ping(self, timeout: float = 2.0, debug: Optional[bool] = False) -> bool:
        """
        Comprueba si el modelo responde en su ``ping_url``.

        Hace una petición HTTP GET con timeout reducido. Si el servidor
        responde (cualquier código) se considera éxito. Si hay timeout,
        error de conexión o no hay URL, se considera fallo.

        Actualiza automáticamente ``last_ping_ok`` o ``last_ping_bad`` con la
        fecha/hora ISO de la comprobación.

        Args:
            timeout: Timeout en segundos (por defecto 2.0).
            debug:   Si True, muestra detalles de la petición.

        Returns:
            ``True`` si el servidor respondió, ``False`` en caso contrario.
        """
        url = self.ping_url
        if not url:
            self.last_ping_bad = datetime.now().isoformat()
            if debug:
                print(f"  [DEBUG] Ping: sin URL base")
            return False

        if debug:
            print(f"  [DEBUG] Ping: GET {url} (timeout={timeout}s)")

        try:
            resp = requests.get(url, timeout=timeout, allow_redirects=True)
            # Cualquier respuesta (incluso 4xx/5xx) indica que el
            # servidor está operativo
            self.last_ping_ok = datetime.now().isoformat()
            if debug:
                print(f"  [DEBUG] Ping OK -> HTTP {resp.status_code}")
            return True
        except requests.RequestException as e:
            self.last_ping_bad = datetime.now().isoformat()
            if debug:
                print(f"  [DEBUG] Ping FAIL: {e}")
            return False

    def simple_chat(self, message: str, system: Optional[str] = None, timeout: float = 30.0, debug: Optional[bool] = False) -> Optional[str]:
        """
        Envia un mensaje al modelo via chat/completions y devuelve la
        respuesta (sin imprimirla).

        Usa la URL base del modelo (``ping_url``) + ``/chat/completions``
        y la ``registration_key`` como API key si ``requires_registration``
        es ``True``.

        Args:
            message:  Mensaje del usuario.
            system:   Mensaje de sistema opcional.
            timeout:  Timeout en segundos (por defecto 30.0).
            debug:    Si True, imprime los parametros de la llamada y la
                      respuesta cruda.

        Returns:
            El texto de la respuesta o ``None`` si falla.
        """
        url = self.ping_url
        if not url:
            print("  [ERR] El modelo no tiene URL base (ping_url es None)")
            return None

        endpoint = url.rstrip("/") + "/chat/completions"
        headers = {"Content-Type": "application/json"}
        if self.registration_key:
            headers["Authorization"] = f"Bearer {self.registration_key}"
        elif self.requires_registration:
            print("  [WARN] El modelo requiere registro pero no tiene registration_key")

        messages = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": message})

        payload = {
            "model": self.id,
            "messages": messages,
        }

        # ── Debug: mostrar parametros de la llamada ──
        if debug:
            print(f"\n  {'='*60}")
            print(f"  [DEBUG] Parametros de la llamada:")
            print(f"  {'-'*60}")
            print(f"  Endpoint: {endpoint}")
            print(f"  Timeout:  {timeout}s")
            print(f"  Headers:")
            for _hk, _hv in headers.items():
                if _hk.lower() == "authorization":
                    # Ocultar parte de la API key por seguridad
                    _hv_show = _hv[:15] + "..." + _hv[-4:] if len(_hv) > 25 else _hv
                    print(f"    {_hk}: {_hv_show}")
                else:
                    print(f"    {_hk}: {_hv}")
            print(f"  Payload:")
            _payload_repr = json.dumps(payload, indent=4, ensure_ascii=False)
            for _pl in _payload_repr.split("\n"):
                print(f"    {_pl}")
            print(f"  {'='*60}\n")

        try:
            resp = requests.post(endpoint, json=payload, headers=headers, timeout=timeout)

            # ── Debug: mostrar respuesta cruda ──
            if debug:
                print(f"\n  {'='*60}")
                print(f"  [DEBUG] Respuesta del servidor:")
                print(f"  {'-'*60}")
                print(f"  Status:  {resp.status_code} {resp.reason}")
                print(f"  Headers:")
                for _hk, _hv in resp.headers.items():
                    print(f"    {_hk}: {_hv}")
                # Intentar mostrar el body como JSON formateado
                try:
                    _body = resp.json()
                    _body_repr = json.dumps(_body, indent=4, ensure_ascii=False)
                    # Truncar si es muy largo
                    if len(_body_repr) > 5000:
                        _body_repr = _body_repr[:5000] + "\n    ... [truncado]"
                    print(f"  Body:")
                    for _bl in _body_repr.split("\n"):
                        print(f"    {_bl}")
                except Exception:
                    _body_raw = resp.text
                    if len(_body_raw) > 5000:
                        _body_raw = _body_raw[:5000] + "\n    ... [truncado]"
                    print(f"  Body (raw):")
                    for _bl in _body_raw.split("\n"):
                        print(f"    {_bl}")
                print(f"  {'='*60}\n")

            resp.raise_for_status()
            data = resp.json()
            if "choices" not in data or not data["choices"]:
                self.last_ping_bad = datetime.now().isoformat()
                _err_msg = data.get("error", {}).get("message", "") or ""
                _detalle = f" — {_err_msg}" if _err_msg else ""
                print(f"  [ERR] Respuesta sin 'choices'{_detalle}")
                return None
            choice = data["choices"][0]
            if "message" not in choice or "content" not in choice.get("message", {}):
                self.last_ping_bad = datetime.now().isoformat()
                print(f"  [ERR] Estructura inesperada en choice: falta 'message.content'")
                return None
            self.last_chat_ok = datetime.now().isoformat()
            return choice["message"]["content"]
        except (requests.RequestException, KeyError, IndexError, ValueError) as e:
            resp_code = getattr(e, "response", None)
            resp_code = getattr(resp_code, "status_code", None) if resp_code is not None else None
            self.last_ping_bad = datetime.now().isoformat()
            if resp_code == 400:
                print("  [ERR] Error 400 (Bad Request). Posibles causas:")
                print("         - La API key no es valida para este modelo/provider")
                print("         - El ID del modelo no es correcto para este endpoint")
                if self.registration_key:
                    print("         - La API key configurada no corresponde al endpoint")
                print(f"         Endpoint: {endpoint}")
            else:
                print(f"  [ERR] Error en simple_chat: {e}")
            return None

def _make_hashable(obj: Any) -> Any:
    """Convierte cualquier estructura en una tupla hashable para comparación."""
    if isinstance(obj, dict):
        return tuple(sorted((k, _make_hashable(v)) for k, v in obj.items()))
    if isinstance(obj, (list, tuple)):
        return tuple(_make_hashable(v) for v in obj)
    if isinstance(obj, set):
        return tuple(sorted(_make_hashable(v) for v in obj))
    if isinstance(obj, float):
        # Redondear para evitar discrepancias por precisión
        return round(obj, 10)
    return obj

    def __repr__(self) -> str:
        return (
            f"Model(id='{self.id}', name='{self.name}', "
            f"family='{self.family}', reasoning={self.reasoning}, "
            f"tool_call={self.tool_call})"
        )


# ──────────────────────────────────────────────
#  Operadores de filtrado
# ──────────────────────────────────────────────

_COMPARATORS: dict[str, Callable[[Any, Any], bool]] = {
    "eq":        operator.eq,
    "ne":        operator.ne,
    "gt":        operator.gt,
    "lt":        operator.lt,
    "gte":       operator.ge,
    "lte":       operator.le,
}

_FIELD_ALIASES: dict[str, str] = {
    "context": "limit.context",
    "output_tokens": "limit.output",
    "input_cost": "cost.input",
    "output_cost": "cost.output",
    "cache_read_cost": "cost.cache_read",
    "cache_write_cost": "cost.cache_write",
}


def _resolve_field(model: Model, field_path: str) -> Any:
    """
    Navega por campos anidados separados por punto.
    Ejemplo: "limit.context" → model.limit.context
    """
    parts = field_path.split(".")
    obj: Any = model
    for part in parts:
        if isinstance(obj, dict):
            obj = obj.get(part)
        else:
            obj = getattr(obj, part, None)
        if obj is None:
            return None
    return obj


def _matches(model: Model, field: str, op: str, value: Any) -> bool:
    """Evalúa si un modelo cumple una condición simple field op value."""
    resolved = _resolve_field(model, field)

    # --- Operadores especiales ---
    if op == "in":
        if not isinstance(value, (list, tuple, set)):
            raise TypeError("'in' requires a list/tuple/set as value")
        return resolved in value

    if op == "contains":
        if not isinstance(resolved, (list, tuple)):
            return False
        return value in resolved

    if op == "exists":
        return resolved is not None

    if op == "regex":
        import re
        if not isinstance(value, str):
            raise TypeError("'regex' requires a string pattern")
        return bool(re.search(value, str(resolved or "")))

    # --- Operadores comparativos estándar ---
    comp = _COMPARATORS.get(op)
    if comp is None:
        raise ValueError(f"Unknown operator '{op}'. "
                         f"Available: {list(_COMPARATORS)} + in, contains, exists, regex")

    # Coerción aproximada para comparaciones numéricas desde string
    if isinstance(value, (int, float)) and isinstance(resolved, str):
        try:
            resolved = float(resolved) if "." in resolved else int(resolved)
        except (ValueError, TypeError):
            pass
    elif isinstance(resolved, (int, float)) and isinstance(value, str):
        try:
            value = float(value) if "." in value else int(value)
        except (ValueError, TypeError):
            pass

    if resolved is None:
        return False

    return comp(resolved, value)


# ──────────────────────────────────────────────
#  Filtro compuesto
# ──────────────────────────────────────────────


class Filter:
    """
    Árbol de condiciones para filtrar modelos.

    Soporta operadores lógicos AND / OR y condiciones atómicas.

    Ejemplos::

        # Atómico
        Filter(family="claude-opus", reasoning=True)

        # AND explícito
        Filter.and_(
            Filter(reasoning=True),
            Filter("cost.input", "lte", 10),
        )

        # OR
        Filter.or_(
        Filter(family="claude-opus"),
        Filter(family="gpt"),
        )
    """

    def __init__(
        self,
        field: Optional[str] = None,
        op: str = "eq",
        value: Any = None,
        *,
        _type: Literal["atomic", "and", "or"] = "atomic",
        _children: Optional[list[Filter]] = None,
        **kwargs: Any,
    ):
        """
        Dos modos de uso:

        1. **kwargs (atajo):** ``Filter(family="claude-opus", reasoning=True)``
           Se traduce internamente a AND de varias condiciones ``eq``.

        2. **field/op/value:** ``Filter("cost.input", "lte", 10)``
        """
        if kwargs:
            # Modo atajo: cada kwarg es field=value con op="eq"
            self._type: Literal["atomic", "and", "or"] = "and"
            self._children: list[Filter] = [
                Filter(k, "eq", v) for k, v in kwargs.items()
            ]
        elif field is not None:
            self._type = _type
            self._children = _children or []
            self.field = field
            self.op = op
            self.value = value
        elif _type in ("and", "or") and _children:
            # Modo compuesto (usado internamente por and_() / or_())
            self._type = _type
            self._children = _children
        else:
            raise ValueError("Provide either field/op/value or keyword conditions")

    @classmethod
    def and_(cls, *filters: Filter) -> Filter:
        """Combinación lógica AND."""
        return cls(_type="and", _children=list(filters))

    @classmethod
    def or_(cls, *filters: Filter) -> Filter:
        """Combinación lógica OR."""
        return cls(_type="or", _children=list(filters))

    def evaluate(self, model: Model) -> bool:
        """Evalúa el filtro contra un modelo."""
        if self._type == "atomic":
            # Resuelve alias
            resolved_field = _FIELD_ALIASES.get(self.field, self.field)
            return _matches(model, resolved_field, self.op, self.value)

        if self._type == "and":
            return all(c.evaluate(model) for c in self._children)

        if self._type == "or":
            return any(c.evaluate(model) for c in self._children)

        return False

    def __repr__(self) -> str:
        if self._type == "atomic":
            return f"Filter({self.field!r}, {self.op!r}, {self.value!r})"
        return f"Filter.{self._type}({self._children!r})"


# ──────────────────────────────────────────────
#  Ordenación multicriterio
# ──────────────────────────────────────────────


@dataclass
class SortSpec:
    """
    Especificación de un criterio de ordenación para modelos.

    Se aplican en el orden en que se pasan a ``filter(sort_by=[...])``:
    el primer elemento es el criterio **más** importante.

    Args:
        field: Nombre del campo por el que ordenar.
               Soportan notación anidada: ``cost.input``, ``limit.context``, etc.
        ascending: ``True`` (por defecto) = ascendente (A→Z, 0→9).
                   ``False`` = descendente (Z→A, 9→0).
        missing_last: ``True`` (por defecto) = los valores ``None`` van al final.
                      ``False`` = los valores ``None`` van al principio.
        key: Función opcional que transforma el valor antes de comparar.
             Por ejemplo ``lambda v: v.lower()`` para comparar sin distinguir
             mayúsculas.

    Uso típico::

        SortSpec("reasoning", ascending=False)   # primero los que razonan
        SortSpec("cost.input", ascending=True)   # después por coste ascendente
        SortSpec("name", key=lambda v: v.lower())  # alfabético sin distinción
    """
    field: str
    ascending: bool = True
    missing_last: bool = True
    key: Optional[Callable[[Any], Any]] = None


def _sort_key_factory(specs: list[SortSpec]) -> Callable[[Model], tuple]:
    """
    Construye una key function de ordenación a partir de una lista de SortSpec.

    Cada SortSpec produce un valor en la tupla, en el orden dado.
    Los ``None`` se desplazan al final (o al principio) según ``missing_last``.
    """
    def _make_key(model: Model) -> tuple:
        keys = []
        for spec in specs:
            resolved_field = _FIELD_ALIASES.get(spec.field, spec.field)
            raw = _resolve_field(model, resolved_field)

            # Aplicar key function si existe
            if raw is not None and spec.key is not None:
                try:
                    raw = spec.key(raw)
                except Exception:
                    pass

            # Manejo de None (missing_last)
            if raw is None:
                # Si missing_last=True → (1,) va después de (0, algo)
                # Si missing_last=False → (0,) va antes de (1, algo)
                keys.append((1 if spec.missing_last else 0,))
            else:
                keys.append((0, raw))

            # Para descending invertimos el signo si es numérico
            if not spec.ascending and raw is not None:
                if isinstance(raw, (int, float)):
                    keys[-1] = (0, -raw)
                elif isinstance(raw, bool):
                    keys[-1] = (0, not raw)
                else:
                    # Para strings, invertimos con ~ a través de un orden inverso
                    keys[-1] = (0, _invert_str(str(raw)))
        return tuple(keys)

    return _make_key


def _invert_str(s: str) -> str:
    """Invierte una string para orden descendente: invierte byte a byte."""
    try:
        return "".join(chr(0xFFFF - ord(c)) for c in s)
    except Exception:
        return s[::-1]


def sort_models(models: list[Model], *specs: SortSpec) -> list[Model]:
    """
    Ordena una lista de modelos según uno o varios ``SortSpec``.

    Args:
        models: Lista de modelos a ordenar.
        *specs: Especificaciones de ordenación (primero = más importante).

    Returns:
        Nueva lista ordenada (no modifica la original).

    Ejemplo::

        ordenados = sort_models(
            resultados,
            SortSpec("reasoning", ascending=False),
            SortSpec("cost.input", ascending=True),
        )
    """
    if not specs:
        return list(models)
    key_fn = _sort_key_factory(list(specs))
    return sorted(models, key=key_fn)


# ──────────────────────────────────────────────
#  Información de campos detectados
# ──────────────────────────────────────────────


class _MISSING:
    """Centinela para distinguir ``None`` de "no existe el atributo"."""
    pass


def _type_to_str(tp: Any) -> str:
    """Convierte un tipo de Python a string legible (Optional[X], list[str], etc.)."""
    origin = getattr(tp, "__origin__", None)
    args = getattr(tp, "__args__", ())
    if origin is Union and type(None) in args:
        inner = [a for a in args if a is not type(None)]
        if inner:
            return f"Optional[{_type_to_str(inner[0])}]"
        return "Optional[Any]"
    if origin is list:
        return f"list[{_type_to_str(args[0]) if args else 'Any'}]"
    if origin is dict:
        return f"dict[{_type_to_str(args[0]) if args else 'Any'}, {_type_to_str(args[1]) if len(args) > 1 else 'Any'}]"
    if origin is tuple:
        return f"tuple[{', '.join(_type_to_str(a) for a in args)}]"
    if hasattr(tp, "__name__"):
        return tp.__name__
    return str(tp)


# ──────────────────────────────────────────────
#  Información de campos detectados
# ──────────────────────────────────────────────


@dataclass
class FieldInfo:
    """
    Describe un campo detectado en los modelos cargados.

    Attributes:
        path: Ruta completa del campo (ej. ``cost.input``, ``modalities.input``).
        type_name: Representación legible del tipo (``str``, ``list[str]``, ``Optional[float]``…).
        category: ``"standard"`` (propio de Model), ``"subfield"`` (anidado), ``"extra"`` (desde extra_fields).
        coverage: Nº de modelos (de entre todos los cargados) que tienen este campo.
        example: Un valor de ejemplo representativo.
    """
    path: str
    type_name: str
    category: str  # standard | subfield | extra
    coverage: int
    example: Any = None

    def __repr__(self) -> str:
        return (
            f"FieldInfo(path='{self.path}', type='{self.type_name}', "
            f"cat='{self.category}', coverage={self.coverage})"
        )


# ──────────────────────────────────────────────
#  Clase principal: ModelManager
# ──────────────────────────────────────────────

class ModelManager:
    """
    Gestor de modelos con carga, filtrado y persistencia.

    Uso básico::

        mgr = ModelManager()
        mgr.load("models.json")

        # Primer modelo que cumple
        m = mgr.first(family="claude-sonnet", reasoning=True)
        if m:
            print(m.name, m.cost.input)

        # Todos los modelos que cumplen
        cheap_reasoning = mgr.filter(Filter("cost.input", "lte", 5), reasoning=True)

        # Guardar filtrados
        mgr.save_filtered("cheap_reasoning.json", Filter(reasoning=True, tool_call=True))
    """

    def __init__(self, debug: Optional[bool] = False ) -> None:
        self._raw_data: dict[str, dict[str, Any]] = {}
        self._models: dict[str, Model] = {}
        self._loaded: bool = False
        self._source: str = ""
        self._openrouter_ids: set[str] = set()

    @staticmethod
    def _ts() -> str:
        """Devuelve AAAAMMDD_HHMMSS para usar como sufijo en ids duplicadas."""
        from datetime import datetime
        return datetime.now().strftime("%Y%m%d_%H%M%S")

    # ── Carga ──────────────────────────────────

    def load(self, source: Union[str, Path], encoding: str = "utf-8", debug: Optional[bool] = False) -> None:
        """
        Carga modelos desde un archivo JSON local o una URL remota.

        Args:
            source: Ruta local (str o Path) o URL comenzando con ``http://`` o ``https://``.
            encoding: Codificación del archivo (por defecto utf-8).

        Raises:
            FileNotFoundError: Si la ruta local no existe.
            URLError: Si la URL no es accesible.
            json.JSONDecodeError: Si el contenido no es JSON válido.
        """
        self._source = str(source)
        if self._source.startswith(("http://", "https://")):
            if debug:
                print(f"  [DEBUG] Carga desde WEB: {source}")
            self._load_from_url(self._source, encoding, debug)
        else:
            if debug:
                print(f"  [DEBUG] Carga desde fichero: {source}")
            self._load_from_file(Path(self._source), encoding, debug)
        self._enrich_all_base_urls()

    def _load_from_file(self, path: Path, encoding: str, debug: Optional[bool] = False) -> None:
        if not path.exists():
            raise FileNotFoundError(f"File not found: {path}")
        raw = path.read_text(encoding="utf-8-sig" if encoding.lower() in ("utf-8", "utf8") else encoding)
        self._parse_and_index(raw, debug=debug)

    def _load_from_url(self, url: str, encoding: str, debug: Optional[bool] = False) -> None:
        try:
            # ── OpenRouter: requiere Bearer token via requests ──
            if "openrouter.ai" in url.lower():
                if debug:
                    print(f"  [DEBUG] Carga desde OpenRouter.ai")
                api_key = os.environ.get("OPENROUTER_API_KEY")
                if not api_key:
                    raise ValueError(
                        "OpenRouter URLs require the environment variable "
                        "OPENROUTER_API_KEY to be set."
                    )
                resp = requests.get(
                    url,
                    headers={
                        "Authorization": f"Bearer {api_key}",
                        "User-Agent": __User_Agent__,
                    },
                    timeout=60,
                )
                resp.raise_for_status()
                # OpenRouter devuelve {"data": [{id, name, ...}, ...]}, no un dict clave->modelo.
                # Lo transformamos al formato plano que espera _parse_and_index.
                body = resp.json()
                if isinstance(body, dict) and "data" in body and isinstance(body["data"], list):
                    transformed: dict[str, Any] = {}
                    for item in body["data"]:
                        item_id = item.get("id")
                        if item_id:
                            transformed[item_id] = item
                    raw = json.dumps(transformed, ensure_ascii=False)
                else:
                    raw = resp.text
            elif "litellm" in url.lower():
                # ── Litellm: JSON de precios + enriquecer con base_url ──
                if debug:
                    print(f"  [DEBUG] Carga desde LiteLLM")
                resp = requests.get(
                    url,
                    headers={"User-Agent": __User_Agent__},
                    timeout=60,
                )
                resp.raise_for_status()
                body: dict[str, Any] = resp.json()
                if not isinstance(body, dict):
                    raise TypeError("Litellm JSON root must be an object")
                self._enrich_litellm(body)
                raw = json.dumps(body, ensure_ascii=False)
            elif "models.dev" in url.lower():
                # ── models.dev: formato familia → models anidados ──
                if debug:
                    print(f"  [DEBUG] Carga desde models.dev")
                req = Request(url, headers={"User-Agent": __User_Agent__})
                with urlopen(req, timeout=60) as resp:
                    raw_bytes = resp.read()
                    if raw_bytes.startswith(b'\xef\xbb\xbf'):
                        raw_str = raw_bytes.decode("utf-8-sig")
                    else:
                        raw_str = raw_bytes.decode(encoding)
                body = json.loads(raw_str)
                if not isinstance(body, dict):
                    raise TypeError("models.dev JSON root must be an object")
                if debug:
                    n_fam = len(body)
                    n_mod = sum(len(f.get("models", {})) for f in body.values() if isinstance(f, dict))
                    print(f"  [DEBUG] models.dev: {n_fam} familias, {n_mod} modelos totales")
                flattened = ModelManager._flatten_models_dev(body, source=url)
                raw = json.dumps(flattened, ensure_ascii=False)
                if debug:
                    print(f"  [DEBUG] models.dev aplanado: {len(flattened)} modelos planos")
            else:
                # ── URLs genéricas: urllib sin autenticación ──
                if debug:
                    print(f"  [DEBUG] Carga desde {url}")
                req = Request(url, headers={"User-Agent": __User_Agent__})
                with urlopen(req, timeout=60) as resp:
                    raw_bytes = resp.read()
                    # Detección automática de BOM
                    if raw_bytes.startswith(b'\xef\xbb\xbf'):
                        raw2 = raw_bytes.decode("utf-8-sig")
                    else:
                        raw2 = raw_bytes.decode(encoding)
                    raw = raw2
        except URLError as e:
            raise URLError(f"Failed to fetch {url}: {e.reason}") from e
        self._parse_and_index(raw, debug=debug)

    # ── Enriquecimiento Litellm ─────────────────────────────────

    @staticmethod
    def _litellm_base_url_for(provider: str, model_id: str) -> Optional[str]:
        """Obtiene la base URL para un modelo de Litellm.

        Usa el mapa estático ``_LITELLM_BASE_URLS`` indexado por el
        ``litellm_provider`` del modelo. Los proveedores con URLs
        dinámicas (Azure, Bedrock, Vertex…) devuelven ``None``.
        """
        _ = model_id  # por si en el futuro se necesita lógica extra
        return _LITELLM_BASE_URLS.get(provider)

    @staticmethod
    def _enrich_litellm(body: dict[str, Any]) -> None:
        """Recorre el JSON de Litellm y añade ``base_url`` a cada modelo.

        Modifica el diccionario *in-place*. Los modelos cuyo proveedor
        no tenga una base URL conocida se dejan sin el campo.
        """
        for model_id, model_data in body.items():
            if not isinstance(model_data, dict):
                continue
            provider = model_data.get("litellm_provider")
            if not provider:
                continue
            base = ModelManager._litellm_base_url_for(provider, model_id)
            if base:
                model_data["base_url"] = base

    @staticmethod
    def _flatten_models_dev(data: dict[str, Any], *, source: str = "") -> dict[str, Any]:
        """Transforma el formato de models.dev (top-level: familias/provider)

        Cada familia contiene sus propios campos (id, name, api, env, ...)
        más un campo ``models`` con un dict de modelo_id → modelo_data.
        Devuelve un dict plano modelo_id → modelo_data, añadiendo a cada
        modelo los campos de su familia con prefijo ``family_``.

        Args:
            data: Dict crudo del JSON de models.dev.
            source: Identificador de la fuente (URL o nombre descriptivo).
                    Se inyecta como campo ``procedencia`` en cada modelo.

        Ejemplo::

            {
              "helicone": {
                "id": "helicone",
                "name": "Helicone",
                "api": "https://...",
                "models": {
                  "gpt-4": {"name": "GPT-4", ...}
                }
              }
            }

            → {"gpt-4": {"name": "GPT-4", ..., "family_id": "helicone", "family_name": "Helicone", "family_api": "https://...", "procedencia": "https://models.dev/api.json"}}
        """
        result: dict[str, Any] = {}
        for family_id, family_data in data.items():
            if not isinstance(family_data, dict):
                continue
            models = family_data.get("models", {})
            if not isinstance(models, dict):
                continue

            # Campos de la familia con prefijo family_ (excluyendo el propio models)
            family_fields = {}
            for k, v in family_data.items():
                if k == "models":
                    continue
                family_fields[f"family_{k}"] = v

            for model_id, model_data in models.items():
                if not isinstance(model_data, dict):
                    continue
                # Fusionar: modelo gana sobre familia si hay conflicto
                merged: dict[str, Any] = {}
                merged.update(family_fields)
                merged.update(model_data)
                # Inyectar procedencia explícitamente para que persista en _raw_data
                merged["procedencia"] = source
                result[model_id] = merged

        return result

    @staticmethod
    def _enrich_base_url_from_id(data: dict[str, Any], source: str = "", debug: Optional[bool] = False) -> None:
        """Añade ``base_url`` automáticamente según la fuente o el ID del modelo.

        - Si la fuente es OpenRouter (``source`` contiene ``openrouter.ai``),
          asigna ``base_url = "https://openrouter.ai/api/v1"`` a **todos**
          los modelos (incluso si ya tenían base_url de otro origen).
        - Para cualquier otra fuente, extrae el prefijo del ``model_id``
          (primer segmento antes de ``/``) y lo busca en
          ``_LITELLM_BASE_URLS``. Solo asigna si el modelo aún no tiene
          ``base_url``.

        Modifica el diccionario *in-place*.
        """
        if "openrouter.ai" in source.lower():
            
            or_base = "https://openrouter.ai/api/v1"
            if debug:
                print(f"  [DEBUG] Actualizando base_url con OpenRouter")
            for model_data in data.values():
                if isinstance(model_data, dict):
                    model_data["base_url"] = or_base
            return

        for model_id, model_data in data.items():
            if not isinstance(model_data, dict):
                continue
            if "base_url" in model_data:
                continue
            provider = str(model_id).split("/")[0] if "/" in model_id else ""
            if not provider:
                continue
            base = _LITELLM_BASE_URLS.get(provider)
            if base:
                model_data["base_url"] = base

    def _enrich_all_base_urls(self, debug: Optional[bool] = False) -> None:
        """Paso final de enriquecimiento sobre ``_raw_data``.

        Recorre **todos** los modelos ya fusionados en ``_raw_data``,
        asigna ``base_url`` según ``_openrouter_ids`` y el ID del modelo,
        y para modelos de OpenRouter rellena los campos de registro solo
        si ``OPENROUTER_API_KEY`` está definida:

        - Si el modelo está en ``_openrouter_ids``:

          - ``base_url`` se **sobrescribe** siempre
            con ``"https://openrouter.ai/api/v1"``.
          - Si ``OPENROUTER_API_KEY`` está definida, asigna
            ``requires_registration=True`` y
            ``registration_key = OPENROUTER_API_KEY``.

        - Si el modelo no tiene ``base_url`` → extrae el prefijo del
          ``model_id`` y lo busca en ``_LITELLM_BASE_URLS``.

        - Si tras lo anterior sigue sin ``base_url`` y tiene ``family_api``
          (inyectado por ``_flatten_models_dev`` desde models.dev),
          se usa ese valor como ``base_url``.

        - Para modelos que NO son de OpenRouter, los campos
          ``requires_registration`` y ``registration_key`` **no se
          tocan**: solo se conservan si ya venían en los datos
          descargados desde internet.

        Esto corrige el caso en que ``_deep_merge`` de una fuente posterior
        (p.ej. Litellm) haya sobrescrito el ``base_url`` de OpenRouter.
        """
        or_base = "https://openrouter.ai/api/v1"
        or_key = os.environ.get("OPENROUTER_API_KEY", "")
        
        if debug:
            print(f"  [DEBUG] Enriqueciendo con registration_key")
        for mid, mdata in self._raw_data.items():
            if not isinstance(mdata, dict):
                continue
            if mid in self._openrouter_ids:
                mdata["base_url"] = or_base
                if or_key:
                    mdata["requires_registration"] = True
                    mdata["registration_key"] = or_key
            elif "base_url" not in mdata:
                provider = str(mid).split("/")[0] if "/" in mid else ""
                if provider:
                    base = _LITELLM_BASE_URLS.get(provider)
                    if base:
                        mdata["base_url"] = base

            # Fallback: usar family_api de models.dev como base_url
            # Models.dev inyecta family_api en cada modelo aplanado,
            # pero no lo mapea a base_url. Si ningún otro método
            # pudo establecer base_url, usar ese valor.
            if "base_url" not in mdata:
                family_api = mdata.get("family_api")
                if family_api and isinstance(family_api, str):
                    mdata["base_url"] = family_api
                    if debug:
                        print(f"  [DEBUG] base_url desde family_api: {mid} → {family_api}")

        # Reconstruir _models para que refleje los cambios en _raw_data
        self._rebuild_models()

    # ── Fusión profunda de diccionarios ───────────────────────────

    @staticmethod
    def _deep_merge(base: dict[str, Any], overlay: dict[str, Any]) -> dict[str, Any]:
        """Fusión recursiva de dos diccionarios.

        - ``overlay`` gana sobre ``base`` cuando ambos tienen la misma clave.
        - Si el valor es un dict en ambos, se fusiona recursivamente.
        - Si el valor es cualquier otro tipo, ``overlay`` reemplaza a ``base``.
        - Claves de ``overlay`` que no existen en ``base`` se añaden.
        - Claves de ``base`` que no están en ``overlay`` se conservan.
        """
        result = base.copy()
        for key, val in overlay.items():
            if key in result and isinstance(result[key], dict) and isinstance(val, dict):
                result[key] = ModelManager._deep_merge(result[key], val)
            else:
                result[key] = val
        return result

    # ── Fusión de datos (por campo, no reemplazo) ─────────────────

    def _parse_and_merge(self, raw: str, *, source: str = "", debug: Optional[bool] = False) -> None:
        """Parsea JSON y FUSIONA los campos con los modelos existentes.

        A diferencia de ``_parse_and_index`` (que reemplaza o archiva),
        este método añade/actualiza campos a nivel de diccionario,
        conservando los campos previos que el nuevo origen no tenga.
        Los modelos nuevos se añaden; los existentes se fusionan.

        Args:
            raw:    String JSON a parsear.
            source: Identificador del origen (URL/ruta).
            debug:  Si True, muestra detalles de la fusión.
        """
        data = json.loads(raw)
        if not isinstance(data, dict):
            raise TypeError("Root JSON must be an object (dict) of model_id → model_data")

        src = source or self._source
        self._enrich_base_url_from_id(data, src)

        if debug:
            print(f"  [DEBUG] Fusionando desde: {src} ({len(data)} modelos raw)")

        # Registrar modelos de OpenRouter para el paso final de enriquecimiento
        if "openrouter.ai" in src.lower():
            self._openrouter_ids.update(data.keys())

        _nuevos = 0
        _fusionados = 0
        for model_id, model_data in data.items():
            if not isinstance(model_data, dict):
                continue

            proc = model_data.get("procedencia") or src

            # Asegurar que el ID del modelo esté dentro del dict
            model_data.setdefault("id", model_id)

            if model_id not in self._raw_data:
                # ── Modelo nuevo → añadirlo directamente ──
                self._raw_data[model_id] = dict(model_data)
                self._raw_data[model_id].setdefault("procedencia", proc)
                _nuevos += 1
            else:
                # ── Modelo existente → fusionar campos ──
                merged = ModelManager._deep_merge(self._raw_data[model_id], model_data)
                merged["procedencia"] = proc
                self._raw_data[model_id] = merged
                _fusionados += 1

        if debug:
            print(f"  [DEBUG] Fusion: {_nuevos} nuevos, {_fusionados} fusionados")

        # Reconstruir _models desde _raw_data fusionado
        self._rebuild_models(debug)

    def _rebuild_models(self, debug: Optional[bool] = False) -> None:
        """Reconstruye ``_models`` desde ``_raw_data``."""
        if debug:
            print( f"  [DEBUG] Inicializa campo 'procedencia'")
        self._models.clear()
        for mid, mdata in self._raw_data.items():
            proc = mdata.get("procedencia", "")
            self._models[mid] = Model.from_dict(mdata, procedencia=proc)

    # ── Carga múltiple ordenada ──────────────────────────────────

    def load_all_sources(self, sources: Optional[list[str]] = None, debug: Optional[bool] = False) -> int:
        """Carga modelos desde múltiples fuentes en orden, fusionando campos.

        La primera fuente se carga con ``load()`` (reemplazo inicial).
        Las fuentes siguientes se fusionan campo a campo con ``_parse_and_merge()``,
        de modo que los campos de fuentes posteriores se añaden/actualizan
        sin perder los campos de fuentes anteriores.

        Si una fuente falla (404, timeout, etc.) se muestra un aviso
        y se continúa con la siguiente.

        Args:
            sources: Lista de URLs/rutas a cargar en orden.
                     Por defecto::

                         [
                             "https://models.dev/api.json",
                             "https://openrouter.ai/api/v1/models",
                             "https://raw.githubusercontent.com/BerriAI/litellm/main/model_prices_and_context_window.json",
                         ]
            debug:   Si True, muestra detalles de cada paso de carga y fusión.

        Returns:
            Número total de modelos únicos tras la fusión.
        """
        if sources is None:
            sources = [
                "https://models.dev/api.json",
                "https://openrouter.ai/api/v1/models",
                "https://raw.githubusercontent.com/BerriAI/litellm/main/model_prices_and_context_window.json",
            ]

        if not sources:
            return 0

        if debug:
            print(f"  [DEBUG] load_all_sources: {len(sources)} fuentes configuradas")

        # 1a fuente → load() normal (inicializa _raw_data y _models)
        first_ok = False
        for src in sources:
            if first_ok:
                break
            try:
                if debug:
                    print(f"  [DEBUG] Cargando fuente inicial: {src}")
                self.load(src, debug=debug)
                first_ok = True
            except Exception as exc:
                print(f"    [WARN] No se pudo cargar '{src}': {exc}")
                print(f"           Intentando con la siguiente fuente...")

        if not first_ok:
            raise RuntimeError(
                "Ninguna fuente pudo cargarse. Verifica las URLs o la "
                "conexión a internet."
            )

        # Siguientes fuentes → fusión campo a campo
        started = False
        for src in sources:
            if not started:
                if src == self._source:
                    started = True
                continue
            try:
                self._source = str(src)
                if debug:
                    print(f"  [DEBUG] Fusionando fuente: {src}")
                raw = self._fetch_raw(src, debug)
                self._parse_and_merge(raw, debug=debug)
            except Exception as exc:
                print(f"    [WARN] No se pudo fusionar '{src}': {exc}")

        self._enrich_all_base_urls(debug)
        if debug:
            print(f"  [DEBUG] Total modelos tras carga: {self.count}")
        return self.count

    def _fetch_raw(self, source: str, debug: Optional[bool] = False) -> str:
        """Descarga/lee el contenido raw de una fuente y devuelve el string JSON.

        Delega en la lógica de ``_load_from_url`` / ``_load_from_file``
        pero sin pasar por ``_parse_and_index``.

        Args:
            source: URL o ruta de archivo.
            debug:  Si True, muestra detalles de la descarga.
        """
        if source.startswith(("http://", "https://")):
            return self._get_url_content(source, debug)
        path = Path(source)
        if not path.exists():
            raise FileNotFoundError(f"File not found: {source}")
        return path.read_text(
            encoding="utf-8-sig"
        )

    def _get_url_content(self, url: str, debug: Optional[bool] = False) -> str:
        """Descarga el contenido de una URL y devuelve el string JSON plano.

        Contiene la misma lógica de detección que ``_load_from_url``
        (OpenRouter auth, Litellm enrichment, transformaciones de formato)
        pero devuelve el string en vez de parsearlo directamente.

        Args:
            url:   URL a descargar.
            debug: Si True, muestra detalles de la petición y respuesta.
        """
        # ── OpenRouter ──
        if "openrouter.ai" in url.lower():
            api_key = os.environ.get("OPENROUTER_API_KEY")
            if not api_key:
                raise ValueError(
                    "OpenRouter URLs require the environment variable "
                    "OPENROUTER_API_KEY to be set."
                )
            if debug:
                _key_show = api_key[:10] + "..." + api_key[-4:] if len(api_key) > 16 else api_key
                print(f"  [DEBUG] GET {url}")
                print(f"  [DEBUG] Authorization: Bearer {_key_show}")
            resp = requests.get(
                url,
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "User-Agent": __User_Agent__,
                },
                timeout=60,
            )
            if debug:
                print(f"  [DEBUG] Response: HTTP {resp.status_code}")
            resp.raise_for_status()
            body = resp.json()
            if isinstance(body, dict) and "data" in body and isinstance(body["data"], list):
                transformed: dict[str, Any] = {}
                for item in body["data"]:
                    item_id = item.get("id")
                    if item_id:
                        transformed[item_id] = item
                result = json.dumps(transformed, ensure_ascii=False)
                if debug:
                    print(f"  [DEBUG] OpenRouter transform: {len(transformed)} modelos extraidos de 'data'")
                return result
            if debug:
                print(f"  [DEBUG] OpenRouter response: {len(body.get('data', [])) if isinstance(body, dict) else '?'} items")
            return resp.text

        # ── Litellm ──
        if "litellm" in url.lower():
            if debug:
                print(f"  [DEBUG] GET {url}")
            resp = requests.get(
                url,
                headers={"User-Agent": __User_Agent__},
                timeout=60,
            )
            if debug:
                print(f"  [DEBUG] Response: HTTP {resp.status_code}")
            resp.raise_for_status()
            body = resp.json()
            if not isinstance(body, dict):
                raise TypeError("Litellm JSON root must be an object")
            self._enrich_litellm(body)
            if debug:
                print(f"  [DEBUG] Litellm enrich: {len(body)} modelos")
            return json.dumps(body, ensure_ascii=False)

        # ── models.dev: formato familia → models anidados ──
        if "models.dev" in url.lower():
            if debug:
                print(f"  [DEBUG] GET {url}")
            req = Request(url, headers={"User-Agent": __User_Agent__})
            with urlopen(req, timeout=60) as resp:
                if debug:
                    print(f"  [DEBUG] Response: HTTP {resp.status}")
                raw_bytes = resp.read()
                if raw_bytes.startswith(b'\xef\xbb\xbf'):
                    raw_str = raw_bytes.decode("utf-8-sig")
                else:
                    raw_str = raw_bytes.decode("utf-8")
            body = json.loads(raw_str)
            if not isinstance(body, dict):
                raise TypeError("models.dev JSON root must be an object")
            if debug:
                n_fam = len(body)
                n_mod = sum(len(f.get("models", {})) for f in body.values() if isinstance(f, dict))
                print(f"  [DEBUG] models.dev: {n_fam} familias, {n_mod} modelos totales")
            flattened = ModelManager._flatten_models_dev(body)
            if debug:
                print(f"  [DEBUG] models.dev aplanado: {len(flattened)} modelos planos")
            return json.dumps(flattened, ensure_ascii=False)

        # ── URLs genéricas ──
        if debug:
            print(f"  [DEBUG] GET {url}")
        req = Request(url, headers={"User-Agent": __User_Agent__})
        with urlopen(req, timeout=60) as resp:
            if debug:
                print(f"  [DEBUG] Response: HTTP {resp.status}")
            raw_bytes = resp.read()
            if raw_bytes.startswith(b'\xef\xbb\xbf'):
                return raw_bytes.decode("utf-8-sig")
            if debug:
                print(f"  [DEBUG] Downloaded {len(raw_bytes)} bytes")
            return raw_bytes.decode("utf-8")

    def _parse_and_index(self, raw: str, *, source: str = "", debug: Optional[bool] = False) -> None:
        data = json.loads(raw)
        if not isinstance(data, dict):
            raise TypeError("Root JSON must be an object (dict) of model_id → model_data")

        src = source or self._source

        self._enrich_base_url_from_id(data, src, debug)

        # Registrar modelos de OpenRouter para el paso final de enriquecimiento
        if "openrouter.ai" in src.lower():
            self._openrouter_ids.update(data.keys())

        nuevos: dict[str, dict[str, Any]] = {}
        conflictos: list[tuple[str, str]] = []  # (old_id, new_suffixed_id)

        for model_id, model_data in data.items():
            if not isinstance(model_data, dict):
                continue

            proc = model_data.get("procedencia") or src
            # Asegurar que procedencia persista en _raw_data para que
            # _rebuild_models() la recupere correctamente.
            model_data["procedencia"] = proc

            # Asegurar que el ID del modelo esté dentro del dict
            model_data.setdefault("id", model_id)

            # ── El modelo NO existe → añadirlo directamente ──
            if model_id not in self._models:
                self._models[model_id] = Model.from_dict(model_data, procedencia=proc)
                nuevos[model_id] = model_data
                continue

            # ── El modelo YA existe → decidir según igualdad de datos ──
            existing = self._models[model_id]
            incoming = Model.from_dict(model_data, procedencia=proc)

            if existing.data_equal(incoming):
                # Mismos datos → solo actualizar procedencia
                existing.procedencia = proc
                nuevos[model_id] = model_data
            else:
                # Datos DIFERENTES → renombrar el existente con timestamp
                ts = self._ts()
                new_id = f"{model_id}_{ts}"
                self._models[new_id] = existing
                # El nuevo modelo ocupa el id original
                self._models[model_id] = incoming
                nuevos[model_id] = model_data
                conflictos.append((model_id, new_id))

        # ── Actualizar _raw_data con toda la información ──
        #   - Los modelos nuevos/actualizados se añaden/sobrescriben
        #   - Los modelos renombrados por conflicto se guardan con su nuevo id
        for old_id, new_id in conflictos:
            if old_id in self._raw_data:
                self._raw_data[new_id] = self._raw_data.pop(old_id)
        self._raw_data.update(nuevos)

        self._loaded = True

    # ── Iteración / protocolo de secuencia ─────

    def __iter__(self):
        """Itera sobre todos los modelos cargados (``for m in mgr:``)."""
        return iter(self._models.values())

    def __len__(self) -> int:
        """Número de modelos cargados (``len(mgr)``)."""
        return len(self._models)

    def __getitem__(self, key: Union[str, int]) -> Model:
        """
        Acceso por ID (``mgr["gpt-4o"]``) o por índice entero (``mgr[0]``).
        """
        if isinstance(key, str):
            return self._models[key]
        # key es int → lo tratamos como índice sobre la lista de valores
        return list(self._models.values())[key]

    # ── Propiedades ────────────────────────────

    @property
    def models(self) -> dict[str, Model]:
        """Diccionario ``{model_id: Model}`` de todos los modelos cargados."""
        return dict(self._models)

    @property
    def count(self) -> int:
        """Número total de modelos cargados."""
        return len(self._models)

    @property
    def loaded(self) -> bool:
        """``True`` si hay datos cargados."""
        return self._loaded

    @property
    def model_ids(self) -> list[str]:
        """Lista de IDs de todos los modelos cargados."""
        return list(self._models.keys())

    @property
    def source(self) -> str:
        """URL o ruta del archivo del que se cargaron los modelos."""
        return self._source

    # ── Descubrimiento de campos ───────────────

    def detected_fields(self) -> list[FieldInfo]:
        """
        Escanea todos los modelos cargados y devuelve un listado completo
        de los campos disponibles, incluyendo:

        - Campos **standard** de la dataclass ``Model`` (``id``, ``name``, ``reasoning``…)
        - **Subcampos** anidados (``limit.context``, ``cost.input``, ``modalities.input``…)
        - Campos **extra** que aparecen en ``extra_fields`` de cualquier modelo
          (ej. ``stream``, ``vision``, etc.)

        Para cada campo indica:
        - ``path``: nombre para usar en ``Filter()`` o ``SortSpec()``
        - ``type_name``: tipo de dato legible
        - ``category``: ``"standard"``, ``"subfield"`` o ``"extra"``
        - ``coverage``: cuántos modelos lo tienen (de entre los cargados)
        - ``example``: un valor de ejemplo representativo

        Returns:
            Lista de ``FieldInfo`` ordenada por categoría y luego alfabéticamente.
        """
        if not self._loaded:
            return []

        total = self.count
        STANDARD_NESTED: dict[str, type] = {
            "limit": Limits,
            "cost": Cost,
            "modalities": Modalities,
            "interleaved": Interleaved,
        }

        # ── 1. Campos standard planos ──
        import typing
        std_types = typing.get_type_hints(Model)
        # Excluimos los que son sub-objetos (se recorren aparte)
        planos = {k: v for k, v in std_types.items()
                  if k not in STANDARD_NESTED and k != "extra_fields"}

        field_counts: dict[str, dict] = {}
        example_values: dict[str, list] = {}
        extra_keys: set[str] = set()

        for m in self._models.values():
            # --- Standard planos ---
            for fname in planos:
                val = getattr(m, fname, _MISSING)
                if val is not _MISSING and val is not None and val != "" and val != [] and val != {} and not (
                        isinstance(val, (list, dict)) and not val):
                    field_counts.setdefault(fname, 0)
                    field_counts[fname] += 1
                    example_values.setdefault(fname, [])
                    if len(example_values[fname]) < 3:
                        example_values[fname].append(val)
                elif val is not None and fname not in field_counts:
                    # también contamos None como "tiene el campo"
                    field_counts.setdefault(fname, 0)
                    field_counts[fname] += 1

            # --- Subcampos anidados (limit, cost, modalities, interleaved) ---
            for sub_name, sub_cls in STANDARD_NESTED.items():
                sub_obj = getattr(m, sub_name, None)
                if sub_obj is None:
                    continue
                if hasattr(sub_obj, "__dataclass_fields__"):
                    for sfname in sub_obj.__dataclass_fields__:
                        sf_path = f"{sub_name}.{sfname}"
                        sval = getattr(sub_obj, sfname, None)
                        if sval is not None and sval != "" and sval != [] and not (
                                isinstance(sval, (list, dict)) and not sval):
                            field_counts.setdefault(sf_path, 0)
                            field_counts[sf_path] += 1
                            example_values.setdefault(sf_path, [])
                            if len(example_values[sf_path]) < 3:
                                example_values[sf_path].append(sval)
                        else:
                            field_counts.setdefault(sf_path, 0)
                            field_counts[sf_path] += 1

            # --- Extra fields ---
            for ek, ev in m.extra_fields.items():
                extra_keys.add(ek)
                field_counts.setdefault(ek, 0)
                field_counts[ek] += 1
                example_values.setdefault(ek, [])
                if len(example_values[ek]) < 3:
                    example_values[ek].append(ev)

        # ── 2. Construir FieldInfo ──
        results: list[FieldInfo] = []

        # Standard planos
        for fname in planos:
            path = fname
            cat = "standard"
            coverage = field_counts.get(fname, 0)
            examples = example_values.get(fname, [])
            example = examples[0] if examples else None
            raw_type = std_types.get(fname, str)
            type_name = _type_to_str(raw_type)
            results.append(FieldInfo(path, type_name, cat, coverage, example))

        # Subcampos
        for sub_name, sub_cls in STANDARD_NESTED.items():
            for sfname in sub_cls.__dataclass_fields__:
                path = f"{sub_name}.{sfname}"
                cat = "subfield"
                coverage = field_counts.get(path, 0)
                examples = example_values.get(path, [])
                example = examples[0] if examples else None
                raw_type = sub_cls.__dataclass_fields__[sfname].type
                type_name = _type_to_str(raw_type)
                results.append(FieldInfo(path, type_name, cat, coverage, example))

        # Extra
        for ek in sorted(extra_keys):
            cat = "extra"
            coverage = field_counts.get(ek, 0)
            examples = example_values.get(ek, [])
            example = examples[0] if examples else None
            type_name = type(example).__name__ if example is not None else "unknown"
            results.append(FieldInfo(ek, type_name, cat, coverage, example))

        # ── Ordenar: standard → subfield → extra; luego alfabético ──
        cat_order = {"standard": 0, "subfield": 1, "extra": 2}
        results.sort(key=lambda fi: (cat_order.get(fi.category, 99), fi.path))

        return results

    # ── Filtrado ───────────────────────────────

    def filter(
        self,
        *filters: Filter,
        sort_by: Optional[list[SortSpec]] = None,
        **conditions: Any,
    ) -> list[Model]:
        """
        Devuelve todos los modelos que cumplen TODAS las condiciones.

        Args:
            *filters: Objetos ``Filter`` para condiciones complejas.
            sort_by: Lista opcional de ``SortSpec`` para ordenar el resultado.
                     El primer elemento es el criterio **más** importante.
            **conditions: Atajo ``campo=valor`` (equivale a ``Filter(campo, "eq", valor)``).

        Returns:
            Lista de modelos que cumplen todas las condiciones, ordenados
            si se especificó ``sort_by``.

        Ejemplos::

            mgr.filter(reasoning=True, tool_call=True)
            mgr.filter(Filter("cost.input", "lte", 5), reasoning=True)
            mgr.filter(
                Filter("cost.input", "lte", 5),
                sort_by=[SortSpec("reasoning", ascending=False)],
            )
            mgr.filter(
                Filter("name", "regex", "(?i)free"),
                sort_by=[
                    SortSpec("stream",      ascending=False),
                    SortSpec("reasoning",   ascending=False),
                    SortSpec("tool_call",   ascending=False),
                    SortSpec("status",      missing_last=False),
                ],
            )
        """
        if not self._loaded:
            return []

        combined = list(filters)
        if conditions:
            combined.append(Filter(**conditions))

        if not combined:
            results = list(self._models.values())
        else:
            results = [
                m for m in self._models.values()
                if all(f.evaluate(m) for f in combined)
            ]

        if sort_by:
            key_fn = _sort_key_factory(sort_by)
            results.sort(key=key_fn)

        return results

    def first(
        self,
        *filters: Filter,
        sort_by: Optional[list[SortSpec]] = None,
        **conditions: Any,
    ) -> Optional[Model]:
        """
        Devuelve el **primer** modelo que cumple los criterios.

        Args:
            *filters: Objetos ``Filter``.
            sort_by: Lista opcional de ``SortSpec`` para controlar qué modelo
                     es el "primero".
            **conditions: Atajo ``campo=valor``.

        Returns:
            ``Model`` si hay match, ``None`` si no.
        """
        results = self.filter(*filters, sort_by=sort_by, **conditions)
        return results[0] if results else None

    def first_or_raise(
        self,
        *filters: Filter,
        sort_by: Optional[list[SortSpec]] = None,
        **conditions: Any,
    ) -> Model:
        """
        Como ``first()`` pero lanza ``LookupError`` si no encuentra nada.
        """
        m = self.first(*filters, sort_by=sort_by, **conditions)
        if m is None:
            cond_repr = ", ".join(
                [str(f) for f in filters]
                + [f"{k}={v!r}" for k, v in conditions.items()]
            )
            raise LookupError(f"No model matches: {cond_repr}")
        return m

    # ── Persistencia ───────────────────────────

    def save_raw(self, path: Union[str, Path], encoding: str = "utf-8", debug: Optional[bool] = False) -> None:
        """
        Guarda el JSON original (tal cual se cargó) en disco.

        Args:
            path:     Ruta de destino.
            encoding: Codificación del archivo.
            debug:    Si True, muestra detalles de la escritura.
        """
        if not self._loaded:
            raise RuntimeError("No data loaded. Call load() first.")

        dest = Path(path)
        dest.parent.mkdir(parents=True, exist_ok=True)
        _json_str = json.dumps(self._raw_data, indent=2, ensure_ascii=False)
        dest.write_text(_json_str, encoding=encoding)
        if debug:
            print(f"  [DEBUG] Guardados {len(self._raw_data)} modelos en: {dest} ({len(_json_str)} bytes)")

    def save_filtered(
        self,
        path: Union[str, Path],
        *filters: Filter,
        sort_by: Optional[list[SortSpec]] = None,
        encoding: str = "utf-8",
        **conditions: Any,
    ) -> int:
        """
        Filtra los modelos y guarda el resultado como JSON en disco.

        Args:
            path: Ruta de destino.
            *filters: Objetos ``Filter``.
            sort_by: Lista opcional de ``SortSpec`` para ordenar antes de guardar.
            encoding: Codificación del archivo.
            **conditions: Atajo ``campo=valor``.

        Returns:
            Número de modelos guardados.
        """
        results = self.filter(*filters, sort_by=sort_by, **conditions)
        output = {m.id: m.to_dict() for m in results}

        dest = Path(path)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(
            json.dumps(output, indent=2, ensure_ascii=False),
            encoding=encoding,
        )
        return len(results)

    def save_enriched(self, path: Union[str, Path], encoding: str = "utf-8", debug: Optional[bool] = False) -> int:
        """
        Guarda el estado actual de los modelos (con campos enriquecidos como
        ``last_ping_ok``, ``last_ping_bad``, ``last_chat_ok``,``procedencia``, ``registration_key``, etc.)
        en disco como JSON.

        A diferencia de :meth:`save_raw` (que guarda los datos originales tal
        cual se cargaron de las fuentes), este método serializa los objetos
        ``Model`` en memoria con TODOS sus campos actualizados.

        Args:
            path:     Ruta de destino.
            encoding: Codificación del archivo.
            debug:    Si True, muestra detalles de la escritura.

        Returns:
            Número de modelos guardados.
        """
        if not self._models:
            raise RuntimeError("No models in memory. Load data first.")

        output = {mid: m.to_dict() for mid, m in self._models.items()}
        dest = Path(path)
        dest.parent.mkdir(parents=True, exist_ok=True)
        _json_str = json.dumps(output, indent=2, ensure_ascii=False)
        dest.write_text(_json_str, encoding=encoding)
        if debug:
            print(f"  [DEBUG] Guardados {len(output)} modelos en: {dest} ({len(_json_str)} bytes)")
        return len(output)

    def fetch_and_save(
        self,
        url: str,
        path: Union[str, Path],
        encoding: str = "utf-8",
    ) -> None:
        """
        Atajo: descarga desde una URL y guarda el JSON directamente en disco.

        También deja los datos cargados en memoria para usarlos después.
        """
        self.load(url, encoding)
        self.save_raw(path, encoding)


# ──────────────────────────────────────────────
#  Ejemplo de uso (se ejecuta si se llama como script)
# ──────────────────────────────────────────────

if __name__ == "__main__":
    import sys

    # ── Modo de ejecución ───────────────────────────────────────────
    #   "test" → ejecuta las secciones 1-15 (pruebas internas)
    #   "chat" o sin argumento → arranca el chat interactivo (sección 16)
    # ================================================================
    _mode = (sys.argv[1] if len(sys.argv) > 1 else "chat").lower()

    if _mode != "test":
        # ╔═══════════════════════════════════════════════════════════╗
        # ║  MODO CHAT: carga fuentes y arranca chat interactivo      ║
        # ╚═══════════════════════════════════════════════════════════╝

        _debug = False
        _all_mgr = ModelManager(_debug)
        try:
            _total = _all_mgr.load_all_sources()
            if _total > 0:
                print(f"[OK] {_total} modelos cargados desde internet.\n")
        except Exception as e:
            print(f"[ERR] Error al cargar fuentes: {e}")
            print("[WARN] El chat puede tener funcionalidad limitada.\n")

        # ── Chat con "openrouter/free" por defecto ─────────────────
        # Escribe /help para ver los comandos disponibles.
        # exit/quit/salir o Ctrl+C para salir.
        # ================================================================
        print(f"{'='*80}")
        print(f"  SIMPLE CHAT v{__version__} — chat interactivo (Ctrl+C para salir, /help para ayuda)")
        print(f"{'='*80}")

        _chat_model: Optional[Model] = None
        try:
            # _chat_model = _all_mgr["openrouter/free"]
            _chat_model = _all_mgr["openrouter/auto"]
        except (KeyError, AttributeError):
            pass

        if _chat_model is None:
            _chat_model = Model(
                id="openrouter/free",
                name="OpenRouter Free",
                requires_registration=True,
                registration_key=os.environ.get("OPENROUTER_API_KEY", ""),
            )
            _chat_model.extra_fields["base_url"] = "https://openrouter.ai/api/v1"
        else:
            # Asegurar API key para modelos de OpenRouter
            _key = os.environ.get("OPENROUTER_API_KEY", "")
            if _key:
                _chat_model.registration_key = _key
            if "openrouter" in (_chat_model.ping_url or ""):
                _chat_model.requires_registration = True
            # Limpiar comillas literales del base_url raw (para que /model lo muestre limpio)
            _raw_url = _chat_model.extra_fields.get("base_url")
            if isinstance(_raw_url, str) and _raw_url.startswith(('"', "'")):
                _chat_model.extra_fields["base_url"] = _raw_url.strip('"').strip("'")

        if _chat_model.requires_registration and not _chat_model.registration_key:
            print("  [WARN] OPENROUTER_API_KEY no definida. El chat puede fallar.")

        print(f"  Modelo: {_chat_model.id} ({_chat_model.name})")
        print(f"  URL:    {_chat_model.ping_url or '(sin URL)'}")
        print(f"  DEBUG:  {'ACTIVADO' if _debug else 'DESACTIVADO'}") 
        print(f"{'='*70}\n")

        try:
            import re as _re
            while True:
                try:
                    _inp = input("👤 > ").strip()
                except (EOFError, KeyboardInterrupt):
                    print()
                    break

                if not _inp:
                    continue

                if _inp.lower() in ("/exit", "/quit", "/salir", "/bye", "/adios", "exit", "quit", "salir", "bye", "adios"):
                    break

                # /model "id" | /model N
                _mc = _re.match(r'^/model\s+(?:"([^"]+)"|(\d+))', _inp)
                if _mc:
                    _mid_quoted = _mc.group(1)
                    _mid_number = _mc.group(2)
                    _nuevo: Optional[Model] = None
                    if _mid_quoted is not None:
                        # Selección por ID
                        try:
                            _nuevo = _all_mgr[_mid_quoted]
                        except KeyError:
                            pass
                        if _nuevo is None:
                            _nuevo = Model(id=_mid_quoted, name=_mid_quoted, requires_registration=True, registration_key=os.environ.get("OPENROUTER_API_KEY", ""))
                            _nuevo.extra_fields["base_url"] = "https://openrouter.ai/api/v1"
                        else:
                            # Asegurar API key si está disponible
                            _key = os.environ.get("OPENROUTER_API_KEY", "")
                            if _key:
                                _nuevo.registration_key = _key
                            if "openrouter" in (_nuevo.ping_url or ""):
                                _nuevo.requires_registration = True
                            # Limpiar comillas literales del base_url
                            _ru = _nuevo.extra_fields.get("base_url")
                            if isinstance(_ru, str) and _ru.startswith(('"', "'")):
                                _nuevo.extra_fields["base_url"] = _ru.strip('"').strip("'")
                    else:
                        # Selección por índice numérico
                        _idx = int(_mid_number) - 1
                        if 0 <= _idx < len(_all_mgr):
                            _nuevo = _all_mgr[_idx]
                            # Asegurar API key si está disponible
                            _key = os.environ.get("OPENROUTER_API_KEY", "")
                            if _key:
                                _nuevo.registration_key = _key
                            if "openrouter" in (_nuevo.ping_url or ""):
                                _nuevo.requires_registration = True
                            # Limpiar comillas literales del base_url
                            _ru = _nuevo.extra_fields.get("base_url")
                            if isinstance(_ru, str) and _ru.startswith(('"', "'")):
                                _nuevo.extra_fields["base_url"] = _ru.strip('"').strip("'")
                        else:
                            print(f"  [ERR] Indice {_idx + 1} fuera de rango (1-{len(_all_mgr)})")
                            continue
                    if _nuevo and _nuevo.ping_url:
                        _chat_model = _nuevo
                        print(f"  [OK] Modelo cambiado a: {_chat_model.id}")
                        print(f"       URL: {_chat_model.ping_url}")
                    else:
                        _etiqueta = _mid_quoted or _mid_number
                        print(f"  [ERR] El modelo '{_etiqueta}' no tiene URL base")
                        _chat_model = _nuevo
                        print(f"  [OK] Modelo cambiado a: {_chat_model.id}")
                    continue

                # /status
                if _inp.lower() in ("/status", "/estado" ):
                    print(f"  Version: {__version__}")
                    print(f"  Modelo:  {_chat_model.id} ({_chat_model.name})")
                    print(f"  DEBUG:   {'ACTIVADO' if _debug else 'DESACTIVADO'}") 
                    try: 
                        print(f"  Base_URL:{_chat_model.base_url}")
                    except Exception as _e:
                        pass
                    print(f"  URL:     {_chat_model.ping_url or '(sin URL)'}")
                    _sm = "SI" if _chat_model.requires_registration else "NO"
                    print(f"  Req.key: {_sm}")
                    try: 
                        print(f"  Descrip.:{_chat_model.Description}")
                    except Exception as _e:
                        pass
                    _lk = _chat_model.last_ping_ok or _chat_model.last_ping_bad or chr(151)
                    print(f"  Ult.Ping: {_lk}")
                    _lc = _chat_model.last_chat_ok or chr(151)
                    print(f"  Ult.Chat: {_lc}")
                    print()
                    continue

                # /debug
                if _inp.lower() == "/debug":
                    _debug = not _debug
                    print(f"  [DEBUG] Modo debug: {'ACTIVADO' if _debug else 'DESACTIVADO'}")
                    if _debug:
                        print(f"          Se mostraran los parametros de la llamada y la respuesta cruda.")
                    continue

                # /modellist | /models
                if _inp.lower() in ("/modellist", "/models"):
                    # print(f"  {'ID':45s} {'Reasoning':10s} {'Tool':10s} {'Reg':10s} {'Procedencia':25s} {'Base URL':35s} {'Ult. Conexion':25s}")
                    # print(f"  {'-'*45} {'-'*10} {'-'*10} {'-'*10} {'-'*25} {'-'*35} {'-'*25}")
                    # for _m in _libres:
                    #     print(f"  {_m.id:45s} {'SI' if _m.reasoning else 'NO':10s} {'SI' if _m.tool_call else 'NO':10s} {'SI' if _m.requires_registration else 'NO':10s} {(_m.procedencia[:25] if _m.procedencia else chr(151)):25s} {(_m.ping_url or chr(151)):35s} {(_m.last_ping_ok or _m.last_ping_bad or chr(151)):25s}")
                    
                    ## print(f"\n {'#':4s} {'ID':45s} {'Requiere registro':20s} {'Ultima conexion':25s}")
                    ## print(f"{'-'*4} {'-'*45} {'-'*20} {'-'*25}")
                    print(f"\n {'#':4s} {'ID':45s} {'Reasoning':10s} {'Tool':10s} {'Reg':10s} {'Procedencia':25s} {'Base URL':35s} {'Ult. Conexion':25s}")
                    print(f"{'-'*4} {'-'*45} {'-'*10} {'-'*10} {'-'*10} {'-'*25} {'-'*35} {'-'*25}")
                    
                    for _i, _m in enumerate(_all_mgr, 1):
                        _r = "SI" if _m.requires_registration else "NO"
                        _u = _m.last_ping_ok or _m.last_ping_bad or chr(151)
                        ## print(f"{_i:4d} {_m.id:45s} {_r:20s} {_u:25s}")
                        print(f"{_i:4d} {_m.id:45s} {'SI' if _m.reasoning else 'NO':10s} {'SI' if _m.tool_call else 'NO':10s} {'SI' if _m.requires_registration else 'NO':10s} {(_m.procedencia[:25] if _m.procedencia else chr(151)):25s} {(_m.ping_url or chr(151)):35s} {(_m.last_ping_ok or _m.last_ping_bad or chr(151)):25s}")
                    print()
                    continue

                # /ping
                if _inp.lower() == "/ping":
                    _ok = _chat_model.ping(debug=_debug)
                    _s = "OK" if _ok else "FAIL"
                    _l = _chat_model.last_ping_ok if _ok else _chat_model.last_ping_bad
                    print(f"  [{_s}] {_chat_model.id} | ping_url: {_chat_model.ping_url or '(sin URL)'} | {_l}")
                    continue

                # /pingall
                if _inp.lower() == "/pingall":
                    if not _all_mgr.count:
                        print("  [ERR] No hay modelos cargados. Usa /load o /loadallsources primero.")
                        continue
                    try:
                        import msvcrt as _ms
                        _escp = lambda: _ms.kbhit() and _ms.getch() == b'\x1b'
                    except ImportError:
                        _escp = lambda: False
                    _total = _all_mgr.count
                    _ok_n = 0
                    _fail_n = 0
                    _sin_url_n = 0
                    _interr = False
                    # Ordenar: primero los que NUNCA se han pingueado (sin last_ping_ok),
                    # luego los mas antiguos primero
                    _modelos = sorted(_all_mgr, key=lambda _m: (0, "") if not _m.last_ping_ok else (1, _m.last_ping_ok))
                    print(f"  Ping a {_total} modelos (priorizando no pingueados y mas antiguos)...")
                    print()
                    for _i, _m in enumerate(_modelos, 1):
                        # Comprobar ESC antes de cada modelo
                        if _escp():
                            _interr = True
                            break
                        if not _m.ping_url:
                            _sin_url_n += 1
                            print(f"  [{_i:4d}/{_total}] {_m.id:50s} [SIN URL]")
                            continue
                        _r = _m.ping(debug=_debug)
                        if _escp():
                            _interr = True
                            break
                        if _r:
                            _ok_n += 1
                            print(f"  [{_i:4d}/{_total}] {_m.id:50s} [OK]     {_m.last_ping_ok}")
                        else:
                            _fail_n += 1
                            print(f"  [{_i:4d}/{_total}] {_m.id:50s} [FAIL]   {_m.last_ping_bad}")
                    print()
                    if _interr:
                        print(f"  --- INTERRUMPIDO por ESC ---")
                    print(f"  Resumen: {_ok_n} OK | {_fail_n} FAIL | {_sin_url_n} sin URL | {_total} total")
                    if _interr:
                        _pendientes = _total - (_ok_n + _fail_n + _sin_url_n)
                        print(f"  Pendientes: {_pendientes} modelos no procesados")
                    continue

                # /check <texto>
                if _inp.lower().startswith("/check "):
                    _texto = _inp[len("/check "):].strip()
                    if not _texto:
                        print("  [ERR] Uso: /check <texto>")
                        print("         Consulta a todos los modelos con last_ping_ok < 24h con el texto indicado.")
                        continue
                    if not _all_mgr.count:
                        print("  [ERR] No hay modelos cargados. Usa /load o /loadallsources primero.")
                        continue
                    try:
                        import msvcrt as _ms
                        _escp = lambda: _ms.kbhit() and _ms.getch() == b'\x1b'
                    except ImportError:
                        _escp = lambda: False

                    from datetime import timedelta as _td
                    _24h_ago = datetime.now() - _td(hours=24)

                    _candidatos = []
                    for _m in _all_mgr:
                        if not _m.last_ping_ok or not _m.ping_url:
                            continue
                        try:
                            _fecha = datetime.fromisoformat(_m.last_ping_ok)
                            if _fecha >= _24h_ago:
                                _candidatos.append(_m)
                        except (ValueError, TypeError):
                            continue

                    if not _candidatos:
                        print("  No hay modelos con last_ping_ok en las ultimas 24 horas.")
                        continue

                    # Ordenar: mas antiguos primero
                    _candidatos.sort(key=lambda _m: _m.last_ping_ok)
                    _total = len(_candidatos)
                    _ok_n = 0
                    _fail_n = 0
                    _interr = False

                    print(f"  Consultando {_total} modelos (ultimas 24h, mas antiguos primero)...")
                    print(f"  Texto: {_texto}")
                    print()
                    for _i, _m in enumerate(_candidatos, 1):
                        if _escp():
                            _interr = True
                            break
                        _r = _m.simple_chat(_texto, timeout=15.0)
                        if _escp():
                            _interr = True
                            break
                        if _r is not None:
                            _ok_n += 1
                            # Mostrar solo la primera linea de la respuesta
                            _primera = _r.split("\n")[0]
                            if len(_primera) > 120:
                                _primera = _primera[:117] + "..."
                            print(f"  [{_i:4d}/{_total}] {_m.id:50s} [OK]   {_primera}")
                        else:
                            _fail_n += 1
                            print(f"  [{_i:4d}/{_total}] {_m.id:50s} [FAIL]")
                    print()
                    if _interr:
                        print(f"  --- INTERRUMPIDO por ESC ---")
                    print(f"  Resumen: {_ok_n} OK | {_fail_n} FAIL | {_total} total modelos consultados")
                    continue

                # /model (info)
                if _inp.lower() == "/model":
                    print(f"\n  Propiedades de {_chat_model.id}:")
                    print(f"  {'='*60}")
                    for _c, _v in sorted(_chat_model.to_dict().items(), key=lambda kv: (0,) if kv[0] == "id" else (1, kv[0])):
                        ## print(f"    {_c.replace('_', ' ').title():25s} = {_v}")
                        print(f"    {_c:25s} = {_v}")
                    print()
                    continue

                # /view "id" | /view N
                _vc = _re.match(r'^/view\s+(?:"([^"]+)"|(\d+))', _inp)
                if _vc:
                    _vid_quoted = _vc.group(1)
                    _vid_number = _vc.group(2)
                    _visto: Optional[Model] = None
                    if _vid_quoted is not None:
                        try:
                            _visto = _all_mgr[_vid_quoted]
                        except KeyError:
                            pass
                        if _visto is None:
                            print(f"  [ERR] No se encontro el modelo con ID '{_vid_quoted}'")
                        else:
                            print(f"\n  Propiedades de {_visto.id}:")
                            print(f"  {'='*60}")
                            for _c, _v in sorted(_visto.to_dict().items(), key=lambda kv: (0,) if kv[0] == "id" else (1, kv[0])):
                                ## print(f"    {_c.replace('_', ' ').title():25s} = {_v}")
                                print(f"    {_c:25s} = {_v}")
                            print()
                    else:
                        _idx = int(_vid_number) - 1
                        if 0 <= _idx < len(_all_mgr):
                            _visto = _all_mgr[_idx]
                            print(f"\n  Propiedades de {_visto.id} (#{_vid_number}):")
                            print(f"  {'='*60}")
                            for _c, _v in sorted(_visto.to_dict().items(), key=lambda kv: (0,) if kv[0] == "id" else (1, kv[0])):
                                ## print(f"    {_c.replace('_', ' ').title():25s} = {_v}")
                                print(f"    {_c:25s} = {_v}")
                            print()
                        else:
                            print(f"  [ERR] Indice {_vid_number} fuera de rango (1-{len(_all_mgr)})")
                    continue

                # /save_models "ruta"
                _sc = _re.match(r'^/save_models\s+"([^"]+)"', _inp)
                if _sc:
                    try:
                        _n = _all_mgr.save_enriched(_sc.group(1))
                        print(f"  [OK] {_n} modelos guardados (con campos enriquecidos) en: {_sc.group(1)}")
                    except Exception as _e:
                        print(f"  [ERR] No se pudo guardar: {_e}")
                    continue

                # /load "ruta"
                _lc = _re.match(r'^/load\s+"([^"]+)"', _inp)
                if _lc:
                    try:
                        _n_prev = _all_mgr.count
                        _all_mgr.load(_lc.group(1),debug=_debug)
                        print(f"  [OK] Cargados {_all_mgr.count - _n_prev} modelos desde: {_lc.group(1)}")
                        print(f"       Total en all_mgr: {_all_mgr.count} modelos")
                    except Exception as _e:
                        print(f"  [ERR] No se pudo cargar: {_e}")
                    continue

                # /loadallsources
                if _inp.lower() == "/loadallsources":
                    print("  Recargando todas las fuentes desde internet...")
                    try:
                        _t = _all_mgr.load_all_sources(debug=_debug)
                        print(f"  [OK] {_t} modelos cargados desde todas las fuentes.")
                    except Exception as _e:
                        print(f"  [ERR] Error al recargar fuentes: {_e}")
                    continue

                # /clearmodels
                if _inp.lower() in ("/clearmodels", "/clearmodel"):
                    _all_mgr = ModelManager()
                    print("  [OK] Todos los modelos eliminados de _all_mgr.")
                    continue

                # /modify campo valor
                _mod = _re.match(r'^/modify\s+(\S+)\s+(.+)', _inp)
                if _mod:
                    _campo = _mod.group(1).strip('"').strip("'")
                    # ── Resolución case-insensitive del campo ──
                    # Buscar en campos del dataclass (ej. "Registration_Key" → "registration_key")
                    _campo_real: str | None = None
                    for _f in _chat_model.__dataclass_fields__:
                        if _f.lower() == _campo.lower():
                            _campo_real = _f
                            break
                    if _campo_real is not None and _campo_real != _campo:
                        _campo = _campo_real
                    else:
                        # Buscar en extra_fields keys (case-insensitive)
                        for _k in _chat_model.extra_fields:
                            if _k.lower() == _campo.lower():
                                _campo_real = _k
                                break
                        if _campo_real is not None and _campo_real != _campo:
                            _campo = _campo_real
                    _val_str = _mod.group(2).strip()
                    # Valor vacío explícito: "" o '' → cadena vacía
                    if _val_str in ('""', "''"):
                        _val: Any = ""
                    else:
                        # Quitar comillas envolventes si el valor está entrecomillado
                        if len(_val_str) >= 2 and _val_str.startswith(('"', "'")) and _val_str[0] == _val_str[-1]:
                            _val_str = _val_str[1:-1]
                        # Intentar convertir el valor a tipo adecuado
                        _val: Any = _val_str
                        if _val_str.lower() in ("true", "yes", "si"):
                            _val = True
                        elif _val_str.lower() in ("false", "no"):
                            _val = False
                        elif _val_str.lower() == "none":
                            _val = None
                        else:
                            try:
                                if "." in _val_str:
                                    _val = float(_val_str)
                                else:
                                    _val = int(_val_str)
                            except ValueError:
                                pass  # se queda como string
                    # Mostrar valor viejo
                    _old = _resolve_field(_chat_model, _campo)
                    print(f"  Viejo valor de '{_campo}': {_old!r}")
                    # Asignar nuevo valor (soporta notación punto para subcampos)
                    if "." in _campo:
                        _parts = _campo.split(".")
                        _obj: Any = _chat_model
                        for _p in _parts[:-1]:
                            _obj = getattr(_obj, _p, None)
                            if _obj is None:
                                break
                        if _obj is not None:
                            setattr(_obj, _parts[-1], _val)
                            print(f"  Nuevo valor de '{_campo}': {_val!r}")
                        else:
                            print(f"  [ERR] No se pudo resolver el campo '{_campo}'")
                    else:
                        if hasattr(_chat_model, _campo):
                            setattr(_chat_model, _campo, _val)
                            print(f"  Nuevo valor de '{_campo}': {_val!r}")
                        else:
                            # Campo no existe → pedir confirmación
                            print(f"  [WARN] El campo '{_campo}' no existe en el modelo.")
                            _resp = input(f"  ¿Crear campo '{_campo}' con valor {_val!r}? (s/N): ").strip().lower()
                            if _resp in ("s", "si", "y", "yes"):
                                _chat_model.extra_fields[_campo] = _val
                                print(f"  [OK] Campo '{_campo}' creado en extra_fields con valor: {_val!r}")
                            else:
                                print("  [OK] No se creo el campo.")
                    continue

                # /changefieldname oldname newname
                _cfn = _re.match(r'^/changefieldname\s+(\S+)\s+(\S+)', _inp)
                if _cfn:
                    _old = _cfn.group(1)
                    _new = _cfn.group(2)
                    if _old == _new:
                        print(f"  [WARN] El nombre viejo y nuevo son iguales. No se hace nada.")
                        continue
                    if not _all_mgr.count:
                        print(f"  [ERR] No hay modelos cargados.")
                        continue
                    _afectados = 0
                    _en_extra = 0
                    for _mid, _mdata in _all_mgr._raw_data.items():
                        if _old in _mdata:
                            _mdata[_new] = _mdata.pop(_old)
                            _afectados += 1
                        # Tambien buscar dentro de extra_fields
                        if "extra_fields" in _mdata and isinstance(_mdata["extra_fields"], dict):
                            _ef = _mdata["extra_fields"]
                            if _old in _ef:
                                _ef[_new] = _ef.pop(_old)
                                _en_extra += 1
                    # Reconstruir _models desde _raw_data
                    _all_mgr._rebuild_models()
                    print(f"  [OK] Renombrado campo '{_old}' → '{_new}'")
                    print(f"       Afectados: {_afectados} modelos (campo raíz) + {_en_extra} (extra_fields)")
                    continue

                # /help
                if _inp.lower() in ("/help", "/ayuda", "/comandos", "help", "ayuda", "comandos"):
                    print(f"""
  Comandos disponibles:
  {'='*82}
  /help | /ayuda | /comandos         Muestra esta ayuda
  /model \"id\" | /model N             Cambia al modelo con ese ID o por numero (índice)
  /model                             Muestra todas las propiedades del modelo activo
  /view \"id\" | /view N               Muestra propiedades de un modelo especifico por ID o indice
  /search \"texto\" | /search r\"regex\" Busca modelos por texto o expresion regular en id, base_url, Description, procedencia y extra_fields
  /modellist | /models               Lista todos los modelos disponibles
  /status | /estado                  Muestra el modelo actual y su estado
  /free                              Lista modelos gratuitos (name ~ 'free')
  /lastchat                          Lista modelos con last_chat_ok valido (ordenados por fecha desc)
  /ping                              Ejecuta ping de conectividad al modelo activo
  /pingall                           Ejecuta ping a TODOS los modelos con contador X/Y y resumen final
  /check \"texto\"                     Consulta a todos los modelos con last_ping_ok < 24h (ESC interrumpe)
  /save_models \"ruta/archivo.json\"   Guarda todos los modelos en un archivo JSON
  /load \"ruta/archivo.json\"          Carga modelos desde un JSON y los fusiona
  /loadallsources                    Recarga todas las fuentes desde internet
  /clearmodels | /clearmodel         Elimina todos los modelos de la memoria
  /modify campo valor                Modifica un campo del modelo activo
  /changefieldname old new           Renombra un campo en TODOS los modelos (raw_data + extra_fields)
  /fields                            Lista todos los campos disponibles y cuantos modelos los tienen
  /debug                             Activa/desactiva modo debug (parametros y respuesta cruda)
  /exit | /quit | /salir | /bye      Sale del chat
  Ctrl+C                             Sale del chat
  {'='*82}
  Cualquier otro texto se envia como mensaje al modelo activo.
  
  Paginas conocidas con modelos para cargar con /load:

      models.dev -> "https://models.dev/api.json"
      OpenRouter -> "https://openrouter.ai/api/v1/models"
      LiteLLM    -> "https://raw.githubusercontent.com/BerriAI/litellm/main/model_prices_and_context_window.json"

""")
                    continue

                # /fields
                if _inp.lower() == "/fields":
                    if not _all_mgr.count:
                        print("  [ERR] No hay modelos cargados. Usa /load o /loadallsources primero.")
                        continue
                    _campos = _all_mgr.detected_fields()
                    # Ordenar alfabeticamente por nombre de campo
                    _campos.sort(key=lambda _fi: _fi.path)
                    print(f"\n  Campos disponibles ({len(_campos)} total):")
                    print(f"  {'Campo':40s} {'Tipo':25s} {'Categoria':12s} {'Cobertura':10s}")
                    print(f"  {'-'*40} {'-'*25} {'-'*12} {'-'*10}")
                    for _fi in _campos:
                        _cov = f"{_fi.coverage}/{_all_mgr.count}"
                        print(f"  {_fi.path:40s} {_fi.type_name:25s} {_fi.category:12s} {_cov:>10s}")
                    print()
                    continue

                # /free
                if _inp.lower() == "/free":
                    _libres = _all_mgr.filter(
                        Filter.or_(
                            Filter("name", "regex", "(?i)free"),
                            Filter("name", "regex", "(?i)free"),
                            Filter.and_(
                                Filter("cost.input", "eq", 0),
                                Filter("cost.output", "eq", 0),
                            ),
                        ),
                        sort_by=[
                            SortSpec("reasoning", ascending=False),
                            SortSpec("tool_call", ascending=False),
                        ],
                    )
                    if not _libres:
                        print("  No se encontraron modelos gratuitos.")
                    else:
                        print(f"\n  Modelos gratuitos ({len(_libres)} encontrados):")
                        print(f"  {'ID':45s} {'Reasoning':10s} {'Tool':10s} {'Reg':10s} {'Procedencia':25s} {'Base URL':35s} {'Ult. Conexion':25s} {'Ult. Chat':25s}")
                        print(f"  {'-'*45} {'-'*10} {'-'*10} {'-'*10} {'-'*25} {'-'*35} {'-'*25} {'-'*25}")
                        for _m in _libres:
                            print(f"  {_m.id:45s} {'SI' if _m.reasoning else 'NO':10s} {'SI' if _m.tool_call else 'NO':10s} {'SI' if _m.requires_registration else 'NO':10s} {(_m.procedencia[:25] if _m.procedencia else chr(151)):25s} {(_m.ping_url or chr(151)):35s} {(_m.last_ping_ok or _m.last_ping_bad or chr(151)):25s} {(_m.last_chat_ok or chr(151)):25s}")
                        print()
                    continue

                # /lastchat
                if _inp.lower() == "/lastchat":
                    _con_chat = []
                    for _m in _all_mgr:
                        if _m.last_chat_ok:
                            try:
                                datetime.fromisoformat(_m.last_chat_ok)
                                _con_chat.append(_m)
                            except (ValueError, TypeError):
                                continue
                    if not _con_chat:
                        print("  No hay modelos con last_chat_ok valido.")
                    else:
                        _con_chat.sort(key=lambda _m: _m.last_chat_ok, reverse=True)
                        print(f"\n  Modelos con last_chat_ok ({len(_con_chat)} encontrados):")
                        print(f"  {'ID':45s} {'Reasoning':10s} {'Tool':10s} {'Reg':10s} {'Procedencia':25s} {'Base URL':35s} {'Ult. Conexion':25s} {'Ult. Chat':25s}")
                        print(f"  {'-'*45} {'-'*10} {'-'*10} {'-'*10} {'-'*25} {'-'*35} {'-'*25} {'-'*25}")
                        for _m in _con_chat:
                            print(f"  {_m.id:45s} {'SI' if _m.reasoning else 'NO':10s} {'SI' if _m.tool_call else 'NO':10s} {'SI' if _m.requires_registration else 'NO':10s} {(_m.procedencia[:25] if _m.procedencia else chr(151)):25s} {(_m.ping_url or chr(151)):35s} {(_m.last_ping_ok or _m.last_ping_bad or chr(151)):25s} {(_m.last_chat_ok or chr(151)):25s}")
                        print()
                    continue

                # /search "texto" | /search r"regex"
                _scmd = _re.match(r'^/search\s+(.+)', _inp)
                if _scmd:
                    _raw_search = _scmd.group(1)
                    _es_regex = _raw_search.startswith('r"') and _raw_search.endswith('"')
                    if _es_regex:
                        _patron = _raw_search[2:-1]  # quitar r" y "
                        try:
                            _re_comp = _re.compile(_patron, _re.IGNORECASE)
                        except _re.error as _re_err:
                            print(f"  [ERR] Expresion regular invalida: {_re_err}")
                            continue
                    else:
                        _texto = _raw_search.strip('"').strip("'").lower()
                        if not _texto:
                            print("  [ERR] Debes indicar un texto de busqueda")
                            continue

                    _resultados: list[Model] = []
                    for _m in _all_mgr:
                        # Recopilar todos los textos del modelo donde buscar
                        _campos = [
                            str(_m.id or ""),
                            str(_m.procedencia or ""),
                            str(_m.ping_url or ""),
                        ]
                        # Anyadir todos los valores de extra_fields
                        for _v in _m.extra_fields.values():
                            if isinstance(_v, (str, int, float, bool)):
                                _campos.append(str(_v))

                        if _es_regex:
                            if any(_re_comp.search(c) for c in _campos):
                                _resultados.append(_m)
                        else:
                            if any(_texto in c.lower() for c in _campos):
                                _resultados.append(_m)

                    if not _resultados:
                        print(f"  No se encontraron modelos con: {_raw_search}")
                    else:
                        print(f"\n  Resultados de busqueda ({len(_resultados)} encontrados):")
                        print(f"  {'ID':45s} {'Reasoning':10s} {'Tool':10s} {'Reg':10s} {'Procedencia':25s} {'Base URL':35s} {'Ult. Conexion':25s}")
                        print(f"  {'-'*45} {'-'*10} {'-'*10} {'-'*10} {'-'*25} {'-'*35} {'-'*25}")
                        for _m in _resultados:
                            print(f"  {_m.id:45s} {'SI' if _m.reasoning else 'NO':10s} {'SI' if _m.tool_call else 'NO':10s} {'SI' if _m.requires_registration else 'NO':10s} {(_m.procedencia[:25] if _m.procedencia else chr(151)):25s} {(_m.ping_url or chr(151)):35s} {(_m.last_ping_ok or _m.last_ping_bad or chr(151)):25s}")
                        print()
                    continue

                # ── Comando desconocido ──
                if _inp.startswith("/"):
                    print(f"  Comando desconocido: {_inp}")
                    continue

                # ── Chat normal (con spinner + interrupción ESC) ──
                _chat_done = threading.Event()
                _chat_output: list[Optional[str]] = [None]

                def _chat_worker() -> None:
                    try:
                        _chat_output[0] = _chat_model.simple_chat(_inp, timeout=30.0, debug=_debug)
                    finally:
                        _chat_done.set()

                _t = threading.Thread(target=_chat_worker, daemon=True)
                _t.start()

                # Spinner + detección de ESC mientras esperamos
                _spinner = "|/-\\"
                _spi = 0
                _esc = 0
                _cancelado = False
                while not _chat_done.is_set():
                    sys.stdout.write(f"\r{'':80s}\r🤖 > {_spinner[_spi]}")
                    sys.stdout.flush()
                    _spi = (_spi + 1) % 4

                    if _HAVE_MSVCRT and msvcrt.kbhit():
                        _ch = msvcrt.getch()
                        if _ch == b'\x1b':          # ESC
                            _esc += 1
                            if _esc >= 2:
                                _cancelado = True
                                sys.stdout.write("\r  [CANCEL] Conexion interrumpida\n")
                                sys.stdout.flush()
                                break
                        elif _ch in (b'\x00', b'\xe0'):  # tecla especial (flechas, etc.)
                            msvcrt.getch()               # consumir segundo byte
                            _esc = 0
                        else:
                            _esc = 0

                    time.sleep(0.15)

                if not _cancelado:
                    # Limpiar línea del spinner
                    sys.stdout.write("\r\x1b[K" if sys.platform != "win32" else "\r" + " " * 80 + "\r")
                    sys.stdout.flush()
                    if _chat_output[0] is not None:
                        print(_chat_output[0])

        except KeyboardInterrupt:
            print("\n\n  Chat finalizado.")

        sys.exit(0)

    """
👤 > /search zen

  Resultados de busqueda (4 encontrados):
  ID                                            Reasoning  Tool       Reg        Procedencia               Base URL                            Ult. Conexion
  --------------------------------------------- ---------- ---------- ---------- ------------------------- ----------------------------------- -------------------------
  opencode-go                                   NO         NO         NO
  opencode                                      NO         NO         NO
  zenmux                                        NO         NO         NO
  openrouter/auto                               NO         NO         SI         https://openrouter.ai/api https://openrouter.ai/api/v1

👤 > /model "openrouter/auto"
  [OK] Modelo cambiado a: openrouter/auto
       URL: https://openrouter.ai/api/v1
👤 > ping
 I'm an artificial intelligence and don't have the ability to ping or access networks. However, I can explain what a ping is. A ping is a network testing utility used to measure the round-trip time of packets being sent to a specified destination on IP networks. It can be used to test the reachability of a host on an IP network and to measure the response time. The ping command sends an ICMP ECHO_REQUEST message to the specified destination and waits for an ICMP ECHO_REPLY message to be returned. The time taken for this round trip is then calculated and displayed.
👤 > Lista los modelos de IA que conoces
  [CANCEL] Conexion interrumpida
👤 > ¿Cual es la ultima version del software OpenCode?
Hasta la fecha de mi última actualización (junio 2024) no dispongo de datos en tiempo real sobre la versión más reciente de **OpenCode**, ya que mi entrenamiento no incluye información de lanzamiento posterior a esa fecha y tampoco tengo acceso a la web para consultar cambios recientes.

Sin embargo, aquí tienes algunas formas fiables de averiguarlo tú mismo:

| Método | Pasos concretos |
|--------|-----------------|
| **Sitio web oficial** | Visita la página principal o la sección de *Descargas/Release Notes* de OpenCode. Normalmente allí se indica el número de versión y la fecha de publicación. |
| **Repositorio de código** (GitHub, GitLab, Bitbucket) | Busca el proyecto “OpenCode” y revisa la pestaña **Releases** o los *tags* del repositorio. Los tags suelen estar nombrados con el número de versión (p. ej., `v2.3.1`). |
| **Gestor de paquetes** (si aplica) | - **npm**: `npm view opencode version` <br> - **PyPI**: `pip index versions opencode` <br> - **Maven**: `mvn versions:display-dependency-updates` (busca el artefacto `opencode`) |
| **Comunidad / Foros** | Pregunta en los foros oficiales, en Stack Overflow o en canales de Slack/Discord vinculados al proyecto. Los usuarios suelen anunciar rápidamente los nuevos lanzamientos. |
| **Archivo de changelog** | Busca un archivo llamado `CHANGELOG.md`, `HISTORY.rst` o `RELEASES.txt` dentro del código fuente; allí se listan las versiones con sus mejoras y correcciones. |

### Qué hacer si no encuentras la información
1. **Revisa el archivo `README`** del repositorio; a veces incluye la versión actual.
2. **Comprueba los paquetes instalados** en tu entorno:
   ```bash
   opencode --version   # o el comando equivalente
   ```
3. **Suscríbete a la newsletter** o al *RSS feed* del proyecto; así recibirás notificaciones automáticas de futuros lanzamientos.

### Última versión conocida (hasta junio 2024)
Según los registros públicos disponibles hasta mi última actualización, la versión más reciente que aparecía publicada era **OpenCode 2.5.0** (lanzada en marzo 2024). No obstante, es posible que haya habido una versión posterior (por ejemplo, 2.5.1, 2.6.0, etc.) después de esa fecha.

---

**Resumen:** Para obtener la versión exacta y más actual de OpenCode, lo más seguro es consultar directamente el sitio oficial o el repositorio del proyecto, ya que mi conocimiento está limitado a la información disponible hasta junio 2024. Si necesitas ayuda para interpretar la información que encuentres (por ejemplo, entender notas de la versión o migrar a la nueva versión), no dudes en volver a preguntar. ¡Éxitos!
👤 >
    """

    # ╔═══════════════════════════════════════════════════════════╗
    # ║  MODO TEST: secciones 1 a 15                              ║
    # ╚═══════════════════════════════════════════════════════════╝
    
    # ── 1. Cargar desde archivo ──
    mgr = ModelManager()
    mgr.load(r"C:\Users\flopez\AppData\Local\Temp\opencode\models_flat.json")
    print(f"[OK] {mgr.count} modelos cargados desde: {mgr.source}")
    
    # ── 2. Ver procedencia en modelos ──
    m0 = mgr[0]
    print(f"\n[PROCEDENCIA] {m0.name}: {m0.procedencia}")
    
    # ── 3. Filtrado simple (atajo kwargs) ──
    models = mgr.filter(reasoning=True, tool_call=True, open_weights=False)
    print(f"\n[FILTER] Modelos con reasoning + tool_call + propietarios: {len(models)}")
    for m in models[:5]:
        print(f"   * {m.name:45s} | familia: {m.family:20s} | proc: {m.procedencia}")
    
    # ── 4. Primer modelo que cumple ──
    m = mgr.first(family="claude-opus", reasoning=True)
    if m:
        print(f"\n[FIRST] Primer claude-opus con reasoning:\n   {m}")
        print(f"   -> context: {m.limit.context} | cost_in: {m.cost.input} | proc: {m.procedencia}")
    
    # ── 5. Filtro con operadores ──
    cheap = mgr.filter(
        Filter("cost.input", "lte", 1.0),
        reasoning=True,
        tool_call=True,
    )
    print(f"\n[CHEAP] Modelos con reasoning + tool_call y cost.input <= 1.0: {len(cheap)}")
    for m in cheap[:5]:
        print(f"   * {m.name:45s} | cost_in: {m.cost.input} | proc: {m.procedencia}")
    
    # ── 6. Guardar filtrados (con procedencia) ──
    n = mgr.save_filtered(
        r"C:\Users\flopez\AppData\Local\Temp\opencode\cheap_models.json",
        Filter("cost.input", "lte", 1.0),
        reasoning=True,
    )
    print(f"\n[SAVED] {n} modelos guardados en cheap_models.json (con campo procedencia)")
    
    # ── 7. Iteración directa ──
    print(f"\n[ITER] Primeros 3 modelos iterando con 'for m in mgr':")
    for i, m in enumerate(mgr):
        if i >= 3:
            break
        print(f"   * {m.name:45s} | id: {m.id}")
    
    print(f"\n[ITER] len(mgr) = {len(mgr)} | mgr[0].name = {mgr[0].name}")
    
    # ── 8. Filtrado con sort_by ──────────────────────────────────
    # Busca modelos cuyo nombre contenga "free" (sin distinguir
    # mayúsculas/minúsculas) usando regex con flag (?i).
    # Ordena por importancia: stream > reasoning > tool_call > no deprecado
    #
    # Nota: "stream" no es un campo explícito en todos los modelos;
    #       si algún modelo lo tiene en extra_fields se usará; si no,
    #       se tratará como None (missing_last=True → al final).
    # ==============================================================
    free_models = mgr.filter(
        Filter("name", "regex", "(?i)free"),
        sort_by=[
            SortSpec("stream",      ascending=False),
            SortSpec("reasoning",   ascending=False),
            SortSpec("tool_call",   ascending=False),
            SortSpec("status",      missing_last=False),  # null (no deprecado) primero
        ],
    )
    print(f"\n[SORT] Modelos con 'free' en el nombre: {len(free_models)} encontrados")
    print(f"       Orden: stream > reasoning > tool_call > no deprecado")
    for m in free_models[:10]:
        stream_val = _resolve_field(m, "stream")
        stream_str = "SI" if stream_val else ("--" if stream_val is None else "NO")
        dep_str = "DEPRECATED" if m.status == "deprecated" else "active"
        print(f"   {m.name:50s} | stream={stream_str} "
              f"reason={'SI' if m.reasoning else '--'} "
              f"tool={'SI' if m.tool_call else '--'} "
              f"[{dep_str}]")
    
    # ── 9. Test de carga múltiple (merge) ────────────────────────
    # =============================================================
    import copy, tempfile
    
    print(f"\n[MERGE] --- Test: cargar 2 veces el mismo origen ---")
    mgr2 = ModelManager()
    mgr2.load(r"C:\Users\flopez\AppData\Local\Temp\opencode\models_flat.json")
    n1 = mgr2.count
    print(f"   1a carga: {n1} modelos")
    
    mgr2.load(r"https://models.dev/api.json")
    n2 = mgr2.count
    solo_proc = sum(1 for m in mgr2 if m.procedencia != "")
    dif = n2 - n1
    print(f"   2a carga: {n2} modelos (dif={dif})")
    
    if dif > 0:
        # Buscar qué modelos se duplicaron (id con timestamp)
        conflict_ids = [m for m in mgr2.model_ids if "_202" in m or "_20260" in m]
        print(f"   IDs con timestamp: {len(conflict_ids)}")
        if conflict_ids:
            for cid in conflict_ids[:5]:
                print(f"     {cid} -> {mgr2[cid].name[:60]}")
    else:
        print(f"   OK: sin conflictos, solo actualizo procedencia. Todos: {solo_proc}")
    
    # Simulamos conflicto real: modificamos un modelo y lo cargamos
    print(f"\n[MERGE] --- Test: cargar con un modelo modificado ---")
    conflict_file = Path(tempfile.mkdtemp()) / "conflict_test.json"
    # Usamos _raw_data de mgr2 (ya sin BOM)
    base_data = copy.deepcopy(mgr2._raw_data) if dif == 0 else {}
    
    if not base_data:
        # Si hubo conflictos, releemos directamente
        with open(r"C:\Users\flopez\AppData\Local\Temp\opencode\models_flat.json", encoding="utf-8-sig") as f:
            base_data = json.load(f)
    
    sample_id = list(base_data.keys())[0]
    if sample_id in base_data:
        modified = copy.deepcopy(base_data[sample_id])
        modified["name"] = modified.get("name", "") + " (MODIFICADO)"
        modified["reasoning"] = not modified.get("reasoning", False)
        base_data[sample_id] = modified
    
    with open(str(conflict_file), "w", encoding="utf-8") as f:
        json.dump(base_data, f, ensure_ascii=False)
    
    mgr2.load(str(conflict_file))
    n3 = mgr2.count
    print(f"   3a carga (con 1 modelo modificado): {n3} modelos totales")
    archivo_fechado = [mid for mid in mgr2.model_ids if mid.startswith(f"{sample_id}_20")]
    print(f"   Original archivado: {archivo_fechado[0] if archivo_fechado else 'NO ENCONTRADO'}")
    print(f"   Modificado ocupa id original: {mgr2[sample_id].name}")
    
    conflict_file.unlink()
    
    # ── 10. Campos detectados ──
    print(f"\n[FIELDS] --- Campos detectados en todos los modelos ---")
    campos = mgr.detected_fields()
    print(f"   {'Campo':35s} {'Tipo':25s} {'Categoría':12s} {'Cobertura':10s}  Ejemplo")
    print(f"   {'-'*35} {'-'*25} {'-'*12} {'-'*10}  {'-'*30}")
    for fi in campos:
        cov_pct = f"{fi.coverage}/{mgr.count}"
        ejemplo = str(fi.example)[:35] if fi.example is not None else "—"
        print(f"   {fi.path:35s} {fi.type_name:25s} {fi.category:12s} {cov_pct:10s}  {ejemplo}")
    
    # ── 11. OpenRouter: descarga autenticada ──────────────────────
    # ==============================================================
    # NOTA: Requiere la variable de entorno OPENROUTER_API_KEY.
    #       Si no está definida, la prueba se omite con un aviso.
    # ==============================================================
    print(f"\n{'='*70}")
    print(f"  OPENROUTER: descarga autenticada desde https://openrouter.ai/api/v1/models")
    print(f"{'='*70}")
    
    openrouter_api_key = os.environ.get("OPENROUTER_API_KEY")
    if not openrouter_api_key:
        print(f"  [WARN] OPENROUTER_API_KEY no esta definida en el entorno.")
        print(f"  [WARN] Para probar esta seccion, ejecuta:")
        print(f"  [WARN]   `$env:OPENROUTER_API_KEY='tu-clave-aqui'`")
        print(f"  [WARN] y vuelve a ejecutar el script.")
    else:
        or_mgr = ModelManager()
    
        # ── 11a. Cargar desde OpenRouter ──
        print(f"\n  [11a] Cargando modelos desde OpenRouter...")
        try:
            or_mgr.load("https://openrouter.ai/api/v1/models")
            print(f"  [OK] {or_mgr.count} modelos cargados")
        except (ValueError, requests.RequestException) as e:
            print(f"  [ERR] Error al cargar: {e}")
            sys.exit(1)
    
        # ── 11b. Primer modelo ──
        print(f"\n  [11b] Primer modelo cargado:")
        m0 = or_mgr[0]
        print(f"       ID:   {m0.id}")
        print(f"       Name: {m0.name}")
        print(f"       Proc: {m0.procedencia}")
        if m0.cost:
            print(f"       Cost: input={m0.cost.input}, output={m0.cost.output}")
        if m0.limit:
            print(f"       Context: {m0.limit.context}")
    
        # ── 11c. Modelos gratuitos (name contiene "free") ──
        print(f"\n  [11c] Modelos gratuitos (name ~ 'free'):")
        free_models_or = or_mgr.filter(
            Filter("name", "regex", "(?i)free"),
            sort_by=[
                SortSpec("reasoning", ascending=False),
                SortSpec("tool_call", ascending=False),
            ],
        )
        print(f"       Encontrados: {len(free_models_or)}")
        for m in free_models_or[:5]:
            print(f"       - {m.name:50s} | reasoning={m.reasoning} | tool_call={m.tool_call}")
    
        # ── 11d. Guardar raw ──
        out_path = Path(__file__).parent / "openrouter_models.json"
        or_mgr.save_raw(str(out_path))
        n = out_path.stat().st_size
        print(f"\n  [11d] JSON crudo guardado: {out_path.name} ({n:,} bytes)")
    
    print(f"{'='*70}\n")
    
    # ── 12. Campos de OpenRouter detectados ──
    if openrouter_api_key:
        print(f"\n[FIELDS] --- Campos detectados en modelos OpenRouter ---")
        campos = or_mgr.detected_fields()
        print(f"   {'Campo':35s} {'Tipo':25s} {'Categoría':12s} {'Cobertura':10s}  Ejemplo")
        print(f"   {'-'*35} {'-'*25} {'-'*12} {'-'*10}  {'-'*30}")
        for fi in campos:
            cov_pct = f"{fi.coverage}/{or_mgr.count}"
            ejemplo = str(fi.example)[:35] if fi.example is not None else "—"
            print(f"   {fi.path:35s} {fi.type_name:25s} {fi.category:12s} {cov_pct:10s}  {ejemplo}")
    
    # ── 13. Litellm: descarga con base_url ─────────────────────────
    # ==============================================================
    # Descarga el JSON de precios de Litellm (2708 modelos) y
    # enriquece cada modelo con el campo base_url (chat endpoint)
    # usando el mapa _LITELLM_BASE_URLS.
    # ==============================================================
    print(f"\n{'='*70}")
    print(f"  LITELLM: descarga desde el JSON de precios con base_url")
    print(f"{'='*70}")
    
    lt_mgr = ModelManager()
    lt_mgr.load("https://raw.githubusercontent.com/BerriAI/litellm/main/model_prices_and_context_window.json")
    count_with_base = sum(1 for m in lt_mgr if m.extra_fields.get("base_url"))
    print(f"  [OK] {lt_mgr.count} modelos cargados")
    print(f"       {count_with_base} modelos con base_url ({lt_mgr.count - count_with_base} dinamicos sin URL fija)")
    
    # Muestra primeros modelos con base_url
    print(f"\n  [13a] Ejemplos de modelos con base_url:")
    seen_providers: set[str] = set()
    for m in lt_mgr:
        prov = m.extra_fields.get("litellm_provider", "")
        base = m.extra_fields.get("base_url", "")
        if prov and base and prov not in seen_providers:
            seen_providers.add(prov)
            print(f"       {m.id:45s} | {prov:20s} | {base}")
        if len(seen_providers) >= 8:
            break
    
    # Muestra primeros modelos SIN base_url (proveedores dinamicos)
    print(f"\n  [13b] Ejemplos de modelos SIN base_url (dinamicos):")
    count_dyn = 0
    for m in lt_mgr:
        prov = m.extra_fields.get("litellm_provider", "")
        base = m.extra_fields.get("base_url", "")
        if prov and not base:
            print(f"       {m.id:45s} | {prov:20s}")
            count_dyn += 1
            if count_dyn >= 5:
                break
    
    # Guardar raw
    out_path = Path(__file__).parent / "litellm_models.json"
    lt_mgr.save_raw(str(out_path))
    n = out_path.stat().st_size
    print(f"\n  [13c] JSON guardado: {out_path.name} ({n:,} bytes)")
    print(f"{'='*70}\n")
    
    # ── 14. Carga múltiple ordenada (fusión campo a campo) ────────
    # ==============================================================
    # Carga desde 3 fuentes en orden y FUSIONA los campos por model_id:
    #
    #   1. https://models.dev/api.json          → base inicial
    #   2. https://openrouter.ai/api/v1/models  → OpenRouter (requiere API key)
    #   3. Litellm pricing JSON                 → precios + base_url
    #
    # NOTA: La fuente 1 puede no existir (es un placeholder). Si falla,
    #       el método intenta con las siguientes fuentes.
    # ==============================================================
    print(f"\n{'='*70}")
    print(f"  CARGA MULTIPLE ORDENADA: fusión campo a campo desde 3 fuentes")
    print(f"{'='*70}")
    print(f"   1. https://models.dev/api.json")
    print(f"   2. https://openrouter.ai/api/v1/models  (requiere OPENROUTER_API_KEY)")
    print(f"   3. Litellm pricing JSON                 (pricing + base_url)")
    print(f"{'='*70}")
    
    all_mgr = ModelManager()
    
    try:
        total = all_mgr.load_all_sources()
        print(f"\n  [OK] {total} modelos únicos tras la fusión")
    except Exception as e:
        print(f"\n  [ERR] Error en carga múltiple: {e}")
        total = 0
    
    if total > 0:
        # ── Mostrar ejemplo de fusión: modelo con campos de varias fuentes ──
        print(f"\n  [14a] Ejemplo de modelo fusionado (primeros 3):")
        for i, m in enumerate(all_mgr[:3]):
            source = m.procedencia[:60] if len(m.procedencia) <= 60 else m.procedencia[:57] + "..."
            base_url = m.extra_fields.get("base_url", "")
            l_prov = m.extra_fields.get("litellm_provider", "")
            print(f"       [{i}] {m.id}")
            print(f"           procedencia: {source}")
            print(f"           capabilities: reasoning={m.reasoning} tool_call={m.tool_call}")
            print(f"           cost: in={m.cost.input} out={m.cost.output}")
            print(f"           context: {m.limit.context}")
            if base_url:
                print(f"           base_url: {base_url}")
            if l_prov:
                print(f"           litellm_provider: {l_prov}")
    
        # ── Guardar JSON completo fusionado ──
        out_path = Path(__file__).parent / "all_models_merged.json"
        all_mgr.save_raw(str(out_path))
        n = out_path.stat().st_size
        n_mb = n / (1024 * 1024)
        print(f"\n  [14b] JSON completo guardado: {out_path.name}")
        print(f"        {n:,} bytes ({n_mb:.1f} MB) — {total} modelos")
    else:
        print(f"\n  [WARN] No se pudo cargar ninguna fuente. La fusión requiere")
        print(f"         al menos una fuente accesible.")
    
    print(f"\n[FIELDS] --- Campos detectados en All modelos ---")
    campos = all_mgr.detected_fields()
    print(f"   {'Campo':35s} {'Tipo':25s} {'Categoria':12s} {'Cobertura':10s}  Ejemplo")
    print(f"   {'-'*35} {'-'*25} {'-'*12} {'-'*10}  {'-'*30}")
    for fi in campos:
        cov_pct = f"{fi.coverage}/{all_mgr.count}"
        ejemplo = str(fi.example)[:35] if fi.example is not None else chr(151)
        print(f"   {fi.path:35s} {fi.type_name:25s} {fi.category:12s} {cov_pct:10s}  {ejemplo}")
    
    print(f"{'='*70}\n")
    
    # ── 15. Ping de conectividad a modelos ─────────────────────────
    # ==============================================================
    # Usa el modelo de Litellm (tiene base_url) para hacer ping a
    # algunos servidores y comprobar si responden.
    # ==============================================================
    print(f"\n{'='*70}")
    print(f"  PING: prueba de conectividad a servidores de modelos")
    print(f"{'='*70}")
    
    ping_mgr = ModelManager()
    ping_mgr.load("https://raw.githubusercontent.com/BerriAI/litellm/main/model_prices_and_context_window.json")
    
    # Probar ping con modelos conocidos
    ping_targets = ["gpt-4o", "deepseek-chat", "claude-sonnet-4-20250514"]
    for mid in ping_targets:
        try:
            m = ping_mgr[mid]
            ok = m.ping()
            status = "OK" if ok else "FAIL"
            last = m.last_ping_ok if ok else m.last_ping_bad
            base = m.ping_url or "(sin URL)"
            print(f"  [{status}] {m.id:35s} | base: {base:35s} | requiere registro: {m.requires_registration} | {last}")
        except KeyError:
            print(f"  [--] {mid:35s} | NO ENCONTRADO en Litellm")
    
    # Demostrar campos de estado en el JSON de salida
    print(f"\n  [15a] Ejemplo de serializacion de estado de conexion:")
    m = ping_mgr["gpt-4o"]
    d = m.to_dict()
    for campo in ["last_ping_ok", "last_ping_bad", "last_chat_ok", "requires_registration", "registration_key"]:
        print(f"       {campo:25s} = {d.get(campo, 'NO PRESENTE')}")
    
    print(f"{'='*70}\n")
    
