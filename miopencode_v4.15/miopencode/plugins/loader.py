# -*- coding: utf-8 -*-
from __future__ import unicode_literals
import os, sys

def _load_module(mod_name, path):
    if sys.version_info[0]==2:
        import imp
        return imp.load_source(mod_name, path)
    else:
        import importlib.util
        spec=importlib.util.spec_from_file_location(mod_name, path)
        mod=importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod

def load_plugins(cfg, app, events, commands, tools):
    for rel in (cfg.get('plugins') or []):
        p=rel
        if not os.path.isabs(p):
            p=os.path.join(app.base_dir, p)
        if not os.path.isfile(p):
            continue
        try:
            mod=_load_module('miopencode_plugin_'+os.path.basename(p).replace('.','_'), p)
            if hasattr(mod,'register'):
                mod.register(app, events, commands, tools)
        except Exception:
            pass
