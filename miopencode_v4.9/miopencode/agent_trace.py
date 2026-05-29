# -*- coding: utf-8 -*-
from __future__ import print_function
import logging

log = logging.getLogger('miopencode.agent')

def thinking(msg):
    log.info('Thinking: %s', msg)

def use_skill(name):
    log.info('⚙ use_skill [skill=%s]', name)
