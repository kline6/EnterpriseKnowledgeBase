#!/bin/bash

set -e

if [ ! -d /opt/kline/logs ]; then
    mkdir -p /opt/kline/logs
fi
chmod -R 700 /opt/kline/logs
if [ ! -d /opt/kline/local ]; then
    mkdir -p /opt/kline/local
    chmod 700 /opt/kline/local
fi
mkdir -p /opt/kline/python-packages

mkdir -p /opt/kline-app/tmp
rm -f /opt/kline-app/tmp/*.pid

_INIT_SHELL_DIR=${KLINE_INIT_SHELL_DIR:-/opt/kline/local/init-shells}
if [ -d "$_INIT_SHELL_DIR" ]; then
    chmod -R g-rwx "$_INIT_SHELL_DIR"
    find "$_INIT_SHELL_DIR" -maxdepth 1 -type f -name "*.sh" | sort | while IFS= read -r f; do
        if bash "$f"; then
            echo "[OK] init-shell >>> $f"
        else
            echo "[ERROR] init-shell >>> $f failed with exit code $?" >&2
        fi
    done
fi
exec python /opt/kline-app/main.py start
