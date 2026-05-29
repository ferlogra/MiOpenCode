# Sesión: models_manager — Gestor de modelos multi-fuente

**Proyecto**: models_manager
**Fecha**: 2026-05-16
**Script**: `models_manager.py` (1641 líneas, 78 KB)
**Ubicación**: `C:\Users\flopez\OneDrive - TIREA\Documentos\miopencode\models_manager.py`

---

## Resumen de la sesión

Se implementó un gestor de modelos capaz de cargar datos desde **3 fuentes distintas**
(models.dev → OpenRouter → Litellm), fusionarlos campo a campo por `model_id`,
y añadir campos como `base_url`, `last_ok`, `last_bad`, `requires_registration`
y `registration_key`.

El script incluye un bloque `__main__` con pruebas de cada fuente, ejemplos de
almacenamiento en JSON, y visualización del número de modelos detectados.

---

## Observaciones

### 1. OpenRouter auth en `_load_from_url` (ID: #28)

| Campo | Valor |
|-------|-------|
| Tipo | architecture |
| Creado | 2026-05-16 22:23:34 |

**What**: `_load_from_url` detecta URLs que contienen "openrouter.ai" y usa
`requests` con Bearer token desde la variable de entorno `OPENROUTER_API_KEY`.

**Why**: La API de OpenRouter requiere autenticación vía header
`Authorization: Bearer <token>`. Las URLs genéricas siguen usando `urllib`
como antes.

**Where**: `models_manager.py` — imports (`os`, `requests`) y método
`_load_from_url`.

**Learned**: El resto de URLs (no OpenRouter) siguen usando `urllib` sin
cambios. Si en el futuro otras URLs requieren auth, habrá que extender
la detección.

---

### 2. OpenRouter test en `__main__` (ID: #29)

| Campo | Valor |
|-------|-------|
| Tipo | architecture |
| Tópico | `architecture/openrouter-test-main` |
| Creado | 2026-05-16 22:25:00 |

**What**: Sección 11 en `__main__`: prueba completa de descarga desde
OpenRouter con manejo de API key ausente, muestra del primer modelo,
filtrado de gratuitos, y guardado del JSON raw.

**Why**: El usuario pidió una prueba en el main del script para validar
la descarga autenticada desde OpenRouter.

**Where**: `models_manager.py` — secciones 11a-11d del bloque `__main__`
(líneas 1278-1335).

**Learned**: Si `OPENROUTER_API_KEY` no está definida, la prueba se omite
con un aviso claro en lugar de fallar. Se guarda el JSON raw en
`openrouter_models.json` junto al script.

---

### 3. Transformación OpenRouter data → dict flat (ID: #30)

| Campo | Valor |
|-------|-------|
| Tipo | bugfix |
| Tópico | `architecture/openrouter-transform` |
| Creado | 2026-05-16 22:27:20 |

**What**: OpenRouter API devuelve `{"data": [{id, name, ...}]}` (array de
objetos), no el formato `dict {id: {...}}` que espera `_parse_and_index`.
Se transforma en `_load_from_url` extrayendo cada item por su campo "id".

**Why**: Sin la transformación, `_parse_and_index` itera sobre las keys del
dict raíz y solo ve "data" como única clave, resultando en 0 modelos
cargados.

**Where**: `models_manager.py` — `_load_from_url`, rama OpenRouter
(línea 718-729).

**Learned**: La transformación usa `json.dumps()` para serializar de vuelta
a string antes de pasarlo a `_parse_and_index`, manteniendo el pipeline
intacto.

---

### 4. Litellm enrichment con `base_url` (ID: #31)

| Campo | Valor |
|-------|-------|
| Tipo | architecture |
| Tópico | `architecture/litellm-base-url-enrichment` |
| Creado | 2026-05-16 23:03:38 |

**What**: `_load_from_url` detecta URLs que contienen "litellm", descarga
el JSON de precios de Litellm, y enriquece cada modelo con el campo
`base_url` usando un mapa estático proveedor→URL.

**Why**: La API de Litellm devuelve 2708 modelos con precios pero sin las
URLs base para chat. El mapa `_LITELLM_BASE_URLS` (100+ proveedores)
permite añadir `base_url` a ~1610 modelos. NO se usa `litellm.get_api_base()`
porque activa flujos de autenticación interactiva (github_copilot).

**Where**: `models_manager.py` — diccionario `_LITELLM_BASE_URLS` (línea 55+),
método `_enrich_litellm()` y `_litellm_base_url_for()`.

**Learned**: Proveedores dinámicos (vertex_ai*, azure, bedrock, sagemaker,
watsonx) no tienen base URL fija → se quedan sin el campo. El mapa usa
`None` para esos casos.

---

### 5. `load_all_sources` con fusión campo a campo (ID: #32)

| Campo | Valor |
|-------|-------|
| Tipo | architecture |
| Tópico | `architecture/load-all-sources-merge` |
| Creado | 2026-05-16 23:15:14 |

**What**: Nuevo método `load_all_sources()` que carga **3 fuentes en orden**
y fusiona campos por `model_id` vía `_deep_merge()` y `_parse_and_merge()`.
Primera fuente usa `load()` normal, las siguientes se fusionan campo a
campo. Si una fuente falla, salta a la siguiente.

**Why**: Unificar datos de múltiples proveedores (models.dev, OpenRouter,
Litellm) en un solo conjunto, donde cada fuente aporta campos distintos
sin perder los existentes.

**Flujo**:
```
1. models.dev (JSON público)        → load() inicial
2. OpenRouter (API autenticada)     → _parse_and_merge() fusión campo a campo
3. Litellm (JSON precios + base_url)→ _parse_and_merge() fusión campo a campo
       ↓
_rebuild_models() → todos los modelos unificados con datos de las 3 fuentes
```

**Where**: `models_manager.py` — `load_all_sources()`, `_deep_merge()`,
`_parse_and_merge()`, `_rebuild_models()`, `_fetch_raw()`, `_get_url_content()`.

**Learned**: `_deep_merge` hace fusión recursiva de dicts (overlay gana
sobre base). `_parse_and_merge` opera a nivel de `_raw_data` para evitar
el reemplazo/archivado de `_parse_and_index`. Las fuentes con IDs diferentes
(openai/gpt-4o vs gpt-4o) no se fusionan porque el matching es por clave
exacta.

---

### 6. Campos de conexión y método `ping()` (ID: #33)

| Campo | Valor |
|-------|-------|
| Tipo | architecture |
| Tópico | `architecture/model-ping-connection-fields` |
| Creado | 2026-05-17 09:38:16 |

**What**: Se añadieron **4 campos** a `Model`:
- `last_ok`: timestamp del último ping exitoso
- `last_bad`: timestamp del último ping fallido
- `requires_registration`: booleano, indica si el modelo requiere registro
- `registration_key`: string con la clave de registro (si aplica)

Y el método `ping()` con timeout de 2s.

También se inyecta automáticamente el `id` del modelo en `model_data`
desde la clave del dict en `_parse_and_index` y `_parse_and_merge`.

**Why**: Los modelos necesitan trackear estado de conexión y saber si
requieren registro. El ping permite comprobar si el servidor del modelo
responde.

**Where**:
- `Model` class: 4 nuevos campos, `ping()` method (usa `requests.get`
  con timeout), `ping_url` property
- `from_dict`: nuevos campos en known y en constructor
- `_data_key`: excluye los 4 campos de la comparación de identidad
- `_parse_and_index` / `_parse_and_merge`: `model_data.setdefault("id", model_id)`

**Learned**: Litellm JSON no lleva "id" dentro de cada modelo (la clave
del dict es el id). Hubo que inyectarlo manualmente. Ping usa GET genérico
— cualquier respuesta (incluso 4xx/5xx) cuenta como éxito porque el
servidor está operativo.

---

## Estructura del script `models_manager.py`

```
models_manager.py (1641 líneas)
├── _LITELLM_BASE_URLS (mapa 100+ proveedores → URL)
├── class Model
│   ├── __init__ (id, name, description, base_url, last_ok, last_bad, ...)
│   ├── from_dict()
│   ├── ping()
│   └── ping_url property
├── class ModelsManager
│   ├── load()
│   ├── load_all_sources()      ← carga 3 fuentes en orden y fusiona
│   ├── _fetch_raw()
│   ├── _get_url_content()
│   ├── _load_from_url()        ← detecta OpenRouter/Litellm/genérica
│   ├── _enrich_litellm()
│   ├── _litellm_base_url_for()
│   ├── _parse_and_index()
│   ├── _parse_and_merge()      ← fusión sin reemplazar
│   ├── _deep_merge()
│   ├── _rebuild_models()
│   └── _data_key()
└── __main__
    ├── 11a. Prueba OpenRouter (descarga + save JSON raw)
    ├── 11b. Filtrado de modelos gratuitos
    ├── 11c. Test Litellm (2708 modelos + base_url)
    ├── 11d. Test models.dev
    └── 11e. load_all_sources completo (las 3 fuentes)
```
