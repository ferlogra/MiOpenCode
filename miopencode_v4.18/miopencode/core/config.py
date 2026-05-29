# -*- coding: utf-8 -*-
from __future__ import unicode_literals
import io, json, os, re
from miopencode.core.paths import walk_up_dirs

ENV_REF_RE = re.compile(r'\{env:([A-Za-z_][A-Za-z0-9_]*)\}')


def _read_json(path):
    with io.open(path, 'r', encoding='utf-8', errors='replace') as f:
        return json.loads(f.read())


def _deep_merge(base, overlay):
    if not isinstance(base, dict) or not isinstance(overlay, dict):
        return overlay
    out = dict(base)
    for k, v in overlay.items():
        if k in out and isinstance(out[k], dict) and isinstance(v, dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = v
    return out


def _mark_paths(obj, prefix, source, prov, prov_hist=None):
    # record the source for every leaf and intermediate key in overlay
    if isinstance(obj, dict):
        # mark container itself
        prov[prefix or '.'] = source
        if prov_hist is not None:
            try:
                k = prefix or '.'
                prov_hist.setdefault(k, []).append(source)
            except Exception:
                pass
        for k, v in obj.items():
            p = (prefix + '.' + k) if prefix else k
            _mark_paths(v, p, source, prov, prov_hist)
    elif isinstance(obj, list):
        prov[prefix or '.'] = source
        if prov_hist is not None:
            try:
                k = prefix or '.'
                prov_hist.setdefault(k, []).append(source)
            except Exception:
                pass
        # lists are atomic for provenance
    else:
        prov[prefix or '.'] = source
        if prov_hist is not None:
            try:
                k = prefix or '.'
                prov_hist.setdefault(k, []).append(source)
            except Exception:
                pass


def _subst_env_with_tracking(obj, track):
    # Replace {env:VAR} strings recursively and record substitutions
    if isinstance(obj, dict):
        return dict((k, _subst_env_with_tracking(v, track)) for k, v in obj.items())
    if isinstance(obj, list):
        return [_subst_env_with_tracking(x, track) for x in obj]
    if isinstance(obj, (str,)):
        def repl(m):
            var = m.group(1)
            track.setdefault(var, 0)
            track[var] += 1
            return os.environ.get(var, '')
        try:
            return ENV_REF_RE.sub(repl, obj)
        except Exception:
            return obj
    return obj


def _find_project_opencode_json(cwd):
    for d in walk_up_dirs(cwd, stop_at_git=True):
        p = os.path.join(d, 'opencode.json')
        if os.path.isfile(p):
            return p
    return None


def load_layers(cwd='.'):
    """Load each config layer separately (without env substitution)."""
    layers = []

    # 1) remote emulation
    remote_path = os.path.expanduser('~/.config/opencode/remote-opencode.json')
    if os.path.isfile(remote_path):
        layers.append(('remote(%s)' % remote_path, _read_json(remote_path)))
    else:
        layers.append(('remote(%s)' % remote_path, {}))

    # 2) global
    global_path = os.path.expanduser('~/.config/opencode/opencode.json')
    if os.path.isfile(global_path):
        layers.append(('global(%s)' % global_path, _read_json(global_path)))
    else:
        layers.append(('global(%s)' % global_path, {}))

    # 3) custom path
    extra = os.environ.get('OPENCODE_CONFIG')
    if extra:
        p = os.path.expanduser(extra)
        if os.path.isfile(p):
            layers.append(('custom(OPENCODE_CONFIG=%s)' % p, _read_json(p)))
        else:
            layers.append(('custom(OPENCODE_CONFIG=%s)' % p, {}))

    # 4) project walk-up
    proj = _find_project_opencode_json(cwd)
    if proj:
        layers.append(('project(%s)' % proj, _read_json(proj)))

    # 5) config dir override
    cfg_dir = os.environ.get('OPENCODE_CONFIG_DIR')
    if cfg_dir:
        p = os.path.join(os.path.expanduser(cfg_dir), 'opencode.json')
        if os.path.isfile(p):
            layers.append(('config_dir(OPENCODE_CONFIG_DIR=%s)' % p, _read_json(p)))
        else:
            layers.append(('config_dir(OPENCODE_CONFIG_DIR=%s)' % p, {}))

    # 6) inline
    inline = os.environ.get('OPENCODE_CONFIG_CONTENT')
    if inline:
        try:
            layers.append(('inline(OPENCODE_CONFIG_CONTENT)', json.loads(inline)))
        except Exception:
            layers.append(('inline(OPENCODE_CONFIG_CONTENT)', {}))

    return layers


def load_config_with_provenance(cwd='.'):
    prov_hist = {}
    """Return (merged_config, provenance_map, env_subst_usage).

    provenance_map[path] = source string of the last layer that set that path.
    env_subst_usage maps ENV VAR -> count of substitutions applied.
    """
    layers = load_layers(cwd)
    cfg = {}
    prov = {}
    for src, obj in layers:
        if obj:
            _mark_paths(obj, '', src, prov, prov_hist)
            cfg = _deep_merge(cfg, obj)

    env_track = {}
    cfg2 = _subst_env_with_tracking(cfg, env_track)

    # mark any paths containing {env:...} as env_subst as highest runtime effect
    # We can't perfectly map where each var applied, so we annotate variables used.
    try:
        prov['__history__'] = prov_hist
    except Exception:
        pass
    return cfg2, prov, env_track, [s for s,_ in layers]


def load_config(cwd='.'):
    cfg, _prov, _env, _layers = load_config_with_provenance(cwd)
    return cfg
