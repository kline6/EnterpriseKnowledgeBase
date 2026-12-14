# coding=utf-8
"""
    @project: kline
    @Author：kline
    @file： model.py
    @date：2025/11/5 15:14
    @desc:
"""
import os

from django.core.wsgi import get_wsgi_application

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'kline.settings')

application = get_wsgi_application()