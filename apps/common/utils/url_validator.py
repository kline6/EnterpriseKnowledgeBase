# coding=utf-8
"""
@project: kline
@Author：kline
@file： url_validator.py
@date：2025/7/27
@desc: Shared URL validation utilities to prevent SSRF (CWE-918)
"""
import os

from urllib.parse import urlparse

# 默认值只是占位域名；部署时用环境变量配置自己的资源域名（逗号分隔可写多个）。
DEFAULT_TRUSTED_HOSTS = {"apps.kline.local"}


def _trusted_hosts(env_name):
    extra = {host.strip().lower() for host in os.environ.get(env_name, "").split(",") if host.strip()}
    return DEFAULT_TRUSTED_HOSTS | extra


# 模板/工具/知识下载资源的可信域名（KLINE_TRUSTED_DOWNLOAD_HOSTS 追加）
ALLOWED_DOWNLOAD_HOSTS = _trusted_hosts("KLINE_TRUSTED_DOWNLOAD_HOSTS")

# 下载回调通知的可信域名（KLINE_TRUSTED_CALLBACK_HOSTS 追加）
ALLOWED_CALLBACK_HOSTS = _trusted_hosts("KLINE_TRUSTED_CALLBACK_HOSTS")


def validate_trusted_url(url, allowed_hosts):
    """Return True only if *url* is a safe HTTPS URL whose hostname is an
    exact (case-insensitive) match against *allowed_hosts*.

    Rejects:
    - Non-string or empty values.
    - Non-HTTPS schemes.
    - URLs containing userinfo (user:pass@host).
    - URLs with an explicit port number.
    - Hostnames not present in *allowed_hosts*.
    """
    if not url or not isinstance(url, str):
        return False
    try:
        parsed = urlparse(url)
    except (ValueError, TypeError):
        return False
    if parsed.scheme != "https":
        return False
    if parsed.username or parsed.password:
        return False
    if parsed.port is not None:
        return False
    hostname = (parsed.hostname or "").lower()
    return hostname in allowed_hosts
