"""Reproduce an offline-build OCR dependency layer on an approved local Windows Docker cache."""

import argparse
import io
import re
import secrets
import subprocess
import sys
import tarfile
from pathlib import Path
from urllib.parse import unquote

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_local_qa as qa  # noqa: E402

OCR = qa.ROOT / "installer" / "ocr"
LOCK_SHA = "90ac31e3d7dfdcd63fc795cab6ed3ffc13bdacc0746f366be17e38d397fddd2a"
SCRIPT_SHA = "6e27fc1de8a0b526c287b4a3ea8596d2a9d84c6380211d92dadd1cdb4ba28eae"
# Do not mix in existing third-party sources, user apt config or host paths.
FETCH = r"""
set -euo pipefail
export LC_ALL=C DEBIAN_FRONTEND=noninteractive
grep -qx VERSION_CODENAME=trixie /etc/os-release
test "$(dpkg --print-architecture)" = amd64
test -r /usr/share/keyrings/debian-archive-keyring.gpg
work=$(mktemp -d)
cd "$work"
printf '%s\n' \
  'deb [signed-by=/usr/share/keyrings/debian-archive-keyring.gpg] https://deb.debian.org/debian trixie main' \
  'deb [signed-by=/usr/share/keyrings/debian-archive-keyring.gpg] https://deb.debian.org/debian-security trixie-security main' > "$work/debian.list"
debian() {
  apt-get -o Dir::Etc::sourcelist="$work/debian.list" -o Dir::Etc::sourceparts=- \
    -o Acquire::Languages=none -o Acquire::Retries=2 -o Acquire::https::Timeout=30 \
    -o Acquire::https::AllowRedirect=false -o APT::Update::Error-Mode=any "$@" >&2
}
debian update
mkdir archives
chmod 755 "$work"
chown _apt archives
cd archives
debian download "$@"
tar -cf - *.deb
"""


def inputs():
    lock = qa.regular(qa.ROOT, OCR / "trixie-amd64.sha256").replace(b"\r\n", b"\n")
    script = qa.regular(qa.ROOT, OCR / "install.sh").replace(b"\r\n", b"\n")
    qa.require(qa.digest(lock) == LOCK_SHA and qa.digest(script) == SCRIPT_SHA, "Review changed OCR inputs")
    pins = {}
    for row in lock.decode("ascii").splitlines():
        digest, name = row.split()
        qa.require(re.fullmatch(r"[0-9a-f]{64}", digest) and
                   re.fullmatch(r"[a-z0-9.+-]+_[a-zA-Z0-9%~.+-]+_(amd64|all)\.deb", name), "Bad lock row")
        qa.require(name not in pins, "Duplicate package in lock")
        pins[name] = digest
    qa.require(len(pins) == 59, "Unexpected Debian package count")
    return lock, script, pins


def fetch(pins):
    specs = []
    for filename in pins:
        name, version, _ = filename.split("_")
        specs.append(f"{name}={unquote(version)}")
    name = "kline-ocr-fetch-" + secrets.token_hex(6)
    cmd = [
        "docker", "--context", qa.CTX, "run", "--rm", "--pull=never", "--name", name,
        "--label", "kline.local.test=" + name, "--memory=384m", "--cpus=1", "--pids-limit=64",
        "--tmpfs=/var/lib/postgresql/data:size=4m",
        "--entrypoint=bash", qa.BASE_ID, "-ec", FETCH, "bash", *specs,
    ]
    return subprocess.run(cmd, check=True, stdout=subprocess.PIPE, timeout=360).stdout


def context_bytes(raw, name, lock, script, pins):
    recipe = f"""FROM {qa.BASE}
LABEL kline.local.test="{name}" kline.local.ocr="{LOCK_SHA}" kline.local.install="{SCRIPT_SHA}"
RUN --mount=type=bind,source=packages,target=/tmp/kline-ocr /bin/bash /tmp/kline-ocr/install.sh --offline
"""
    context = io.BytesIO()
    with tarfile.open(mode="w", fileobj=context) as output, tarfile.open(mode="r:", fileobj=io.BytesIO(raw)) as src:
        qa.require(len(src.getmembers()) == len(pins) and set(src.getnames()) == set(pins), "Missing/extra package")
        for member in src:
            qa.require(member.isfile() and 0 < member.size <= 32 * 1024 * 1024, "Invalid package")
            blob = src.extractfile(member).read()
            qa.require(qa.digest(blob) == pins[member.name], f"Wrong hash: {member.name}")
            qa.add(output, "packages/" + member.name, blob)
        qa.add(output, "packages/trixie-amd64.sha256", lock)
        qa.add(output, "packages/install.sh", script)
        qa.add(output, "Dockerfile", recipe.encode())
    return context.getvalue()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prepare", action="store_true", help="Download signed Debian packages and build locally")
    args = parser.parse_args()
    lock, script, pins = inputs()
    if not args.prepare:
        print("Offline OCR pins:", len(pins), LOCK_SHA)
        return
    qa.check_base()
    name = "kline-ocrqa-" + secrets.token_hex(6)
    tag = name + ":local"
    qa.require(not qa.docker("image", "ls", "-q", tag), "Tag already exists")
    context = context_bytes(fetch(pins), name, lock, script, pins)
    qa.check_base()
    qa.docker("buildx", "build", "--builder", qa.CTX, "--load", "--pull=false", "--network=none",
              "--provenance=false", "--tag", tag, "-", data=context)
    print("Local OCR layer:", qa.check_ocr(tag), file=sys.stderr)
    print(tag)


if __name__ == "__main__":
    main()
