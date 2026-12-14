from pathlib import Path

from celery.signals import heartbeat_sent, worker_ready, worker_shutdown
from django.conf import settings


def _tmp_dir() -> Path:
    """使用项目目录下的 tmp 目录，兼容 Windows 本地运行。"""
    tmp_dir = Path(settings.PROJECT_DIR) / 'tmp'
    tmp_dir.mkdir(parents=True, exist_ok=True)
    return tmp_dir


@heartbeat_sent.connect
def heartbeat(sender, **kwargs):
    worker_name = sender.eventer.hostname.split('@')[0]
    heartbeat_path = _tmp_dir() / 'worker_heartbeat_{}'.format(worker_name)
    heartbeat_path.touch()


@worker_ready.connect
def worker_ready(sender, **kwargs):
    worker_name = sender.hostname.split('@')[0]
    ready_path = _tmp_dir() / 'worker_ready_{}'.format(worker_name)
    ready_path.touch()


@worker_shutdown.connect
def worker_shutdown(sender, **kwargs):
    worker_name = sender.hostname.split('@')[0]
    for signal in ['ready', 'heartbeat']:
        path = _tmp_dir() / 'worker_{}_{}'.format(signal, worker_name)
        path.unlink(missing_ok=True)
