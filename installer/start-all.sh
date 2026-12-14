#!/bin/bash

set -e

if [ -f "/opt/kline/PG_VERSION" ] || [ -f "/var/lib/postgresql/data/PG_VERSION" ]; then
  # 如果是v1版本一键安装的的目录则退出
  echo -e "\033[1;31mFATAL ERROR: Upgrade from v1 to v2 is not supported.\033[0m"
  echo -e "\033[1;31mThe process will exit.\033[0m"
  exit 1
fi

# Keep children attached to the supervisor, including interrupted readiness checks.
kline_pid=''
shutdown() {
  trap - TERM INT
  local pid timer completed
  # The Celery shutdown hook still uses Redis and PostgreSQL. Give Kline the
  # first part of the stop grace period before signalling its dependencies.
  while read -r pid; do
    if [[ -n "$pid" && "$pid" == "$kline_pid" ]]; then
      kill -TERM "$pid" 2>/dev/null || true
      sleep 8 &
      timer=$!
      wait -n -p completed "$pid" "$timer" 2>/dev/null || true
      if [[ "$completed" == "$timer" ]]; then
        echo "Kline shutdown grace period elapsed." >&2
      else
        kill -TERM "$timer" 2>/dev/null || true
        wait "$timer" 2>/dev/null || true
      fi
      break
    fi
  done < <(jobs -pr)

  while read -r pid; do
    if [[ -n "$pid" ]]; then
      kill -TERM "$pid" 2>/dev/null || true
    fi
  done < <(jobs -pr)
  wait || true
}
trap shutdown EXIT
trap 'exit 0' TERM INT

wait_ready() {
  local service="$1" port="$2" timeout="$3" completed probe
  wait-for-it "127.0.0.1:$port" --timeout="$timeout" --strict &
  probe=$!
  # Abort immediately if any service quits before the probe completes.
  local code=0
  wait -n -p completed || code=$?
  if (( code != 0 )); then
    echo "Startup failed while waiting for $service (exit $code)." >&2
    return "$code"
  fi
  if [[ "$completed" != "$probe" ]]; then
    echo "A service exited while waiting for $service." >&2
    return 1
  fi
  echo "$service started."
}

if [ "$KLINE_DB_HOST" = "127.0.0.1" ]; then
  /usr/bin/start-postgres.sh &
  wait_ready PostgreSQL 5432 120
fi

if [ "$KLINE_REDIS_HOST" = "127.0.0.1" ]; then
  /usr/bin/start-redis.sh &
  wait_ready Redis 6379 60
fi

/usr/bin/start-kline.sh &
kline_pid=$!
wait_ready Kline "${KLINE_HTTP_LISTEN_PORT:-8080}" 180

# Even an unexpected clean exit must be visible to restart-on-failure policies.
exit_code=1
wait -n || exit_code=$?
echo "A service exited; shutting down." >&2
exit "$exit_code"
