#!/bin/bash

set -e

mkdir -p /opt/kline/data/postgresql
exec docker-entrypoint.sh postgres -c max_connections=${POSTGRES_MAX_CONNECTIONS} -c jit=off
