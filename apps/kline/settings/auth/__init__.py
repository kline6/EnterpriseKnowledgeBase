# coding=utf-8
"""
    @project: kline
    @Author：kline
    @file： __init__.py
    @date：2025/11/5 14:50
    @desc:
"""
import os

if os.environ.get('SERVER_NAME', 'web') == 'local_model':
    from .model import *
else:
    from .web import *
