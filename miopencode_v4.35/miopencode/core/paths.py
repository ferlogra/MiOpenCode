# -*- coding: utf-8 -*-
from __future__ import unicode_literals
import os

def walk_up_dirs(start, stop_at_git=True):
    cur = os.path.abspath(start)
    git_root = None
    if stop_at_git:
        tmp = cur
        for _ in range(80):
            if os.path.exists(os.path.join(tmp, '.git')):
                git_root = tmp
                break
            parent = os.path.dirname(tmp)
            if parent == tmp:
                break
            tmp = parent
    while True:
        yield cur
        if git_root and cur == git_root:
            break
        parent = os.path.dirname(cur)
        if parent == cur:
            break
        cur = parent
