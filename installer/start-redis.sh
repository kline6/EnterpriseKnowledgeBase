#!/bin/bash

set -e

if [ ! -d /opt/kline/data/redis ]; then
    mkdir -p /opt/kline/data/redis
    chmod 700 /opt/kline/data/redis
fi
if [ ! -d /opt/kline/logs ]; then
    mkdir -p /opt/kline/logs
    chmod 700 /opt/kline/logs
fi
if [ ! -f /opt/kline/conf/redis.conf ]; then
  mkdir -p /opt/kline/conf
  touch /opt/kline/conf/redis.conf
  chmod 700 /opt/kline/conf/redis.conf
  cat <<EOF > /opt/kline/conf/redis.conf
bind 0.0.0.0
port 6379
databases 16
maxmemory 1G
aof-use-rdb-preamble yes
save 30 1
save 10 10
save 5 20
dbfilename dump.rdb
rdbcompression yes
appendonly yes
appendfilename "appendonly.aof"
appendfsync everysec
auto-aof-rewrite-percentage 100
auto-aof-rewrite-min-size 64mb
maxmemory-policy allkeys-lru
loglevel warning
logfile /opt/kline/logs/redis.log
dir /opt/kline/data/redis
requirepass ${REDIS_PASSWORD}
EOF
fi

exec redis-server /opt/kline/conf/redis.conf
