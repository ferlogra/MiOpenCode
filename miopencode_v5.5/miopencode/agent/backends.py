# -*- coding: utf-8 -*-
"""
v5.5: Streaming SSE con soporte de "fichas de razonamiento" (reasoning tokens).
- chat() acepta reasoning_fn=None. Si se proporciona y el modelo envia
  delta.reasoning_content o delta.reasoning en los chunks SSE, se llama
  a reasoning_fn(text_chunk) para cada fragmento de razonamiento.
- El razonamiento NO se incluye en el contenido final devuelto (full_content).
  Solo se muestra en tiempo real a traves de reasoning_fn.
- Modelos que usan reasoning_content: DeepSeek-R1, DeepSeek Reasoner, QwQ, etc.
- Modelos que usan reasoning: OpenAI o1, o3, etc.
v5.0: Streaming SSE para chat().
- chat() acepta write_fn=None. Si se proporciona, activa streaming SSE
  y llama write_fn(content_delta) por cada fragmento de texto recibido.
- Si write_fn es None, mantiene el comportamiento bloqueante original.
"""
from __future__ import unicode_literals
import json, os
from miopencode.core.logger import log
try:
    from urllib.request import Request, urlopen
    from urllib.error import HTTPError
except Exception:
    from urllib2 import Request, urlopen, HTTPError

class LLMError(RuntimeError):
    pass

class OpenAICompatibleBackend(object):
    def __init__(self, base_url, api_key_env=None, headers=None):
        log('info','Backend openai_compatible: url_base=%s variable_api=%s' % ((base_url or ""), (api_key_env or "")))
        self.base_url=(base_url or '').rstrip('/')
        self.api_key_env=api_key_env
        self.headers=headers or {}

    def _api_key(self):
        if not self.api_key_env:
            return ''
        return os.environ.get(self.api_key_env,'')

    def _headers(self):
        h={'Content-Type':'application/json'}
        if self.api_key_env:
            k=self._api_key()
            if k:
                h['Authorization']='Bearer %s' % k
        for k,v in (self.headers or {}).items():
            h[k]=v
        return h

    def chat(self, messages, model, options, write_fn=None, reasoning_fn=None):
        """
        v5.5: Chat con soporte de streaming SSE y "fichas de razonamiento".
        
        Parametros:
            messages: lista de dicts [{'role':'user','content':'...'}, ...]
            model: string con el ID del modelo
            options: dict con opciones (max_tokens, temperature, etc.)
            write_fn: callable opcional. Si se proporciona:
                      - Se aniade "stream": true al payload
                      - Se parsea la respuesta SSE
                      - write_fn(text_chunk) se llama con cada fragmento de texto
                      - Se devuelve un dict compatible con la respuesta completa
                      Si es None: comportamiento bloqueante clasico.
            reasoning_fn: callable opcional para "fichas de razonamiento".
                      Modelos como DeepSeek-R1 o QwQ envian tokens de
                      razonamiento separados en delta.reasoning_content.
                      OpenAI o1/o3 usan delta.reasoning.
                      Si se proporciona, reasoning_fn(text_chunk) se llama
                      con cada fragmento de razonamiento recibido.
                      El razonamiento NO se incluye en el contenido final.
        """
        if self.api_key_env and not self._api_key():
            raise LLMError('Falta credencial: define la variable de entorno %s' % self.api_key_env)
        url=self.base_url + '/chat/completions'
        payload={'model': model, 'messages': messages}
        if options:
            payload.update(options)

        # Si hay write_fn, activamos streaming SSE
        if write_fn is not None:
            payload['stream'] = True

        data=json.dumps(payload).encode('utf-8')
        req=Request(url, data=data, headers=self._headers())
        try:
            resp=urlopen(req, timeout=120)
        except HTTPError as e:
            try:
                body=e.read().decode('utf-8','replace')
            except Exception:
                body=str(e)
            raise LLMError('HTTP %s: %s' % (getattr(e,'code','?'), body))

        # --- MODO STREAMING (SSE) ---
        if write_fn is not None:
            return self._chat_stream(resp, model, write_fn, reasoning_fn=reasoning_fn)

        # --- MODO BLOQUEANTE (v4 original) ---
        raw=resp.read().decode('utf-8','replace')
        return json.loads(raw)

    # =====================================================================
    # v5.0: Streaming SSE
    # =====================================================================
    def _chat_stream(self, resp, model, write_fn, reasoning_fn=None):
        """
        v5.5: Parsea SSE extrayendo tanto contenido como razonamiento.
        
        Cada chunk SSE puede contener:
            data: {"choices":[{"delta":{"content":"..."}}]}
            data: {"choices":[{"delta":{"reasoning_content":"..."}}]}  (DeepSeek, QwQ)
            data: {"choices":[{"delta":{"reasoning":"..."}}]}          (OpenAI o1/o3)
        
        El razonamiento se envia a reasoning_fn (si se proporciona) y NO se
        incluye en full_content, para que el resto del codigo solo reciba
        la respuesta final limpia.
        """
        full_content = ""
        finish_reason = "stop"
        usage_info = {}
        buf = b""

        while True:
            chunk = resp.read(4096)
            if not chunk:
                break
            buf += chunk
            # Procesar lineas completas del buffer
            while b'\n' in buf:
                line_bytes, buf = buf.split(b'\n', 1)
                line = line_bytes.decode('utf-8', errors='replace').strip()
                if not line:
                    continue
                if not line.startswith('data: '):
                    continue
                data_str = line[6:].strip()
                # Senial de fin
                if data_str == '[DONE]':
                    break
                try:
                    chunk_obj = json.loads(data_str)
                except json.JSONDecodeError:
                    continue

                choices = chunk_obj.get('choices', [])
                if not choices:
                    continue

                delta = choices[0].get('delta', {})

                # --- CONTENIDO NORMAL (respuesta final) ---
                content_piece = delta.get('content', '')
                if content_piece:
                    full_content += content_piece
                    try:
                        write_fn(content_piece)
                    except Exception:
                        pass

                # --- FICHAS DE RAZONAMIENTO (v5.5) ---
                reasoning_piece = (delta.get('reasoning_content') or
                                   delta.get('reasoning') or '')
                if reasoning_piece and reasoning_fn:
                    try:
                        reasoning_fn(reasoning_piece)
                    except Exception:
                        pass  # error en callback no rompe el streaming

                fr = choices[0].get('finish_reason')
                if fr:
                    finish_reason = fr

                # Algunos modelos envian usage en el ultimo chunk
                if chunk_obj.get('usage'):
                    usage_info = chunk_obj['usage']

        # Reconstruir respuesta completa compatible con content()
        return {
            'id': '',
            'object': 'chat.completion',
            'created': 0,
            'model': model,
            'choices': [{
                'index': 0,
                'message': {
                    'role': 'assistant',
                    'content': full_content
                },
                'finish_reason': finish_reason or 'stop'
            }],
            'usage': usage_info
        }

    def list_models(self):
        if self.api_key_env and not self._api_key():
            return {'error': 'missing_api_key', 'env': self.api_key_env}
        url=self.base_url + '/models'
        req=Request(url, headers=self._headers())
        try:
            resp=urlopen(req, timeout=60)
            raw=resp.read().decode('utf-8','replace')
            return json.loads(raw)
        except Exception as e:
            return {'error': 'list_models_failed', 'detail': str(e)}


def build_backend(cfg):
    bname=(cfg.get('defaults') or {}).get('backend','openrouter')
    bcfg=(cfg.get('backends') or {}).get(bname) or {}
    if bcfg.get('type','openai_compatible')!='openai_compatible':
        raise LLMError('Solo openai_compatible en v4.3')
    return OpenAICompatibleBackend(bcfg.get('base_url'), bcfg.get('api_key_env'), bcfg.get('headers') or {}), bname
