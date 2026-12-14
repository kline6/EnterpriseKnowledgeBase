"""Bounded supervisor checks with short-lived shell fixtures, never real services or ports."""
import os
from pathlib import Path
import subprocess
import unittest


BASH = Path("C:/Program Files/Git/bin/bash.exe") if os.name == "nt" else Path("/bin/bash")
SCRIPT = Path(__file__).with_name("start-all.sh")
FIXTURE = r"""
KLINE_DB_HOST=127.0.0.1
KLINE_REDIS_HOST=127.0.0.1
KLINE_HTTP_LISTEN_PORT=8080
fake_service() {
  local name=$1
  trap 'echo "stopping $name"; if [[ "$name" = app ]]; then sleep 0.25; fi; echo "stopped $name"; exit 0' TERM
  if [[ "$name" = app && "$case" = early ]]; then exit 23; fi
  for ((i=0; i<50; i++)); do sleep 0.05; done
  exit 99
}
wait-for-it() {
  sleep 0.12
  if [[ "$1" = *:6379 && "$case" = probe ]]; then return 41; fi
  return 0
}
"""


@unittest.skipUnless(BASH.is_file(), "Bash 5.1+ required")
class ShutdownTests(unittest.TestCase):
    def run_case(self, case):
        source = SCRIPT.read_text(encoding="utf-8")
        for service, label in (("postgres", "pg"), ("redis", "redis"), ("kline", "app")):
            original = f"/usr/bin/start-{service}.sh &"
            self.assertEqual(source.count(original), 1)
            source = source.replace(original, f"fake_service {label} &")
        self.assertNotIn("/usr/bin/start-", source)
        source = source.replace('if [ -f "/opt/kline/PG_VERSION" ] || [ -f "/var/lib/postgresql/data/PG_VERSION" ];',
                                "if false;")
        self.assertNotIn("PG_VERSION", source)
        source = source.replace("wait -n || exit_code=$?", "exit 0")
        result = subprocess.run(
            [str(BASH), "--noprofile", "--norc", "-s"],
            input=f"case={case}\n{FIXTURE}\n{source}",
            env={k: v for k, v in os.environ.items() if k.upper() in {"SYSTEMROOT", "WINDIR", "TEMP", "TMP", "PATH"}},
            timeout=10, text=True, capture_output=True,
        )
        return result.returncode, result.stdout + result.stderr

    def test_celery_can_finish_before_database_and_cache_stop(self):
        status, log = self.run_case("normal")
        self.assertEqual(status, 0, log)
        for dependency in ("pg", "redis"):
            self.assertIn("stopped app", log)
            self.assertIn("stopping " + dependency, log)
            self.assertLess(log.index("stopped app"), log.index("stopping " + dependency), log)

    def test_failed_readiness_preserves_status_and_cleans_up(self):
        status, log = self.run_case("probe")
        self.assertEqual(status, 41, log)
        self.assertNotIn("stopping app", log)
        self.assertIn("stopped redis", log)
        self.assertIn("stopped pg", log)

    def test_early_application_failure_preserves_status(self):
        status, log = self.run_case("early")
        self.assertEqual(status, 23, log)
        self.assertIn("stopped redis", log)
        self.assertIn("stopped pg", log)


if __name__ == "__main__":
    unittest.main()
