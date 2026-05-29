# -*- coding: utf-8 -*-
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

    def chat(self, messages, model, options):
        if self.api_key_env and not self._api_key():
            raise LLMError('Falta credencial: define la variable de entorno %s' % self.api_key_env)
        url=self.base_url + '/chat/completions'
        payload={'model': model, 'messages': messages}
        if options:
            payload.update(options)
        data=json.dumps(payload).encode('utf-8')
        req=Request(url, data=data, headers=self._headers())
        try:
            resp=urlopen(req, timeout=120)
            raw=resp.read().decode('utf-8','replace')
            return json.loads(raw)
        except HTTPError as e:
            try:
                body=e.read().decode('utf-8','replace')
            except Exception:
                body=str(e)
            raise LLMError('HTTP %s: %s' % (getattr(e,'code','?'), body))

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
