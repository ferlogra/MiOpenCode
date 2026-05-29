# -*- coding: utf-8 -*-
from __future__ import print_function, unicode_literals
import io, os

def normalize_legacy_skill(path):
    txt = io.open(path, 'r', encoding='utf-8', errors='replace').read()
    if txt.lstrip().startswith('---'):
        return False
    name = os.path.basename(os.path.dirname(path))
    lines = [ln.strip() for ln in txt.splitlines() if ln.strip()]
    desc = lines[0] if lines else 'Skill legacy (sin descripción)'
    fm = '---\nname: %s\ndescription: %s\n---\n\n' % (name, desc.replace('\n',' '))
    io.open(path, 'w', encoding='utf-8').write(fm + txt)
    return True

def normalize_tree(skill_root):
    changed = []
    if not os.path.isdir(skill_root):
        return changed
    for child in sorted(os.listdir(skill_root)):
        p = os.path.join(skill_root, child, 'SKILL.md')
        if os.path.isfile(p):
            if normalize_legacy_skill(p):
                changed.append(p)
    return changed
