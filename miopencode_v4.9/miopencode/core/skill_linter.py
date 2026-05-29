# -*- coding: utf-8 -*-
from __future__ import print_function, unicode_literals
import io, os, re
try:
    import yaml
except Exception:
    yaml = None
FRONT = re.compile(r'^---\s*\n(.*?)\n---\s*\n?(.*)$', re.DOTALL)
NAME = re.compile(r'^[a-z0-9]+(-[a-z0-9]+)*$')

def _read(path):
    return io.open(path, 'r', encoding='utf-8', errors='replace').read()

def discover_skill_paths(cwd='.'):
    paths = []
    p = os.path.join(os.path.abspath(cwd), '.opencode', 'skills')
    if os.path.isdir(p):
        for child in sorted(os.listdir(p)):
            sp = os.path.join(p, child, 'SKILL.md')
            if os.path.isfile(sp):
                paths.append(sp)
    g = os.path.expanduser('~/.config/opencode/skills')
    if os.path.isdir(g):
        for child in sorted(os.listdir(g)):
            sp = os.path.join(g, child, 'SKILL.md')
            if os.path.isfile(sp):
                paths.append(sp)
    return paths

def _frontmatter(path):
    txt = _read(path)
    m = FRONT.match(txt)
    if not m or yaml is None:
        return None
    try:
        return yaml.safe_load(m.group(1)) or {}
    except Exception:
        return {}

def lint(skill_paths, score_fn, min_score=0.4):
    report = {'ok': True, 'min_score': float(min_score), 'skills': []}
    for sp in skill_paths:
        fm = _frontmatter(sp)
        dir_name = os.path.basename(os.path.dirname(sp))
        issues = []
        if fm is None:
            name = dir_name
            desc = '(legacy/no-frontmatter)'
            issues.append('missing_frontmatter')
        else:
            name = (fm.get('name') or '').strip() or dir_name
            desc = (fm.get('description') or '').strip()
        if not NAME.match(name):
            issues.append('invalid_name_kebab_case')
        if not desc:
            issues.append('missing_description')
        if dir_name != name:
            issues.append('dir_name_mismatch')
        score = float(score_fn(name))
        if score < float(min_score):
            issues.append('score_below_min')
        report['skills'].append({'name': name, 'path': sp, 'score': score, 'issues': issues})
        if issues:
            report['ok'] = False
    return report
