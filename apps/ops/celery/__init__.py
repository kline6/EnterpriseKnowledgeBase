# -*- coding: utf-8 -*-

import os

from celery import Celery
from celery.signals import worker_init
from kombu import Exchange, Queue
from kline import settings
# Register signals without shadowing project settings with django.conf.LazySettings.
from . import heartbeat as _heartbeat  # noqa: F401
from .hmac_signed_serializer import register_hmac_signed_serializer

# set the default Django settings module for the 'celery' program.
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'kline.settings')

register_hmac_signed_serializer()

app = Celery('kline')


@worker_init.connect
def init_database_models(sender=None, **kwargs):
    from common.database_model_manage.database_model_manage import DatabaseModelManage

    DatabaseModelManage.init()


configs = {k: v for k, v in settings.__dict__.items() if k.startswith('CELERY')}
configs['worker_concurrency'] = 5
# Using a string here means the worker will not have to
# pickle the object when using Windows.
# app.config_from_object('django.conf:settings', namespace='CELERY')

configs["task_queues"] = [
    Queue("celery", Exchange("celery"), routing_key="celery"),
    Queue("model", Exchange("model"), routing_key="model")
]
app.namespace = 'CELERY'
app.conf.update(
    {key.replace('CELERY_', '') if key.replace('CELERY_', '').lower() == key.replace('CELERY_',
                                                                                     '') else key: configs.get(
        key) for
        key
        in configs.keys()})
# settings 中的键带 CELERY_ 前缀，celery 5 的顶层键不带前缀且为小写，
# 上面的 dict 推导不会把 CELERY_BROKER_URL 映射成 broker_url，导致 broker 回落到
# 默认的 amqp://guest@localhost:5672，所有 apply_async 都以 WinError 10061 失败。
# 这里显式补上映射，并支持用 KLINE_TASK_EAGER=1 在无 worker 时同步执行任务。
app.conf.broker_url = getattr(settings, 'CELERY_BROKER_URL', None) or os.environ.get('KLINE_CELERY_BROKER_URL')
app.conf.result_backend = getattr(settings, 'CELERY_RESULT_BACKEND', None) or app.conf.broker_url
if getattr(settings, 'CELERY_TASK_ALWAYS_EAGER', False) or os.environ.get('KLINE_TASK_EAGER', '0') in (
        '1', 'true', 'True', 'yes'):
    app.conf.task_always_eager = True
    app.conf.task_eager_propagates = True
app.autodiscover_tasks(lambda: [app_config.split('.')[0] for app_config in settings.INSTALLED_APPS])
