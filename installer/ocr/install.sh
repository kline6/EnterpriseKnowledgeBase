#!/bin/bash
# Debian 13 only. No host packages, cloud OCR or unsigned download fallback.
set -euo pipefail
export LC_ALL=C DEBIAN_FRONTEND=noninteractive
grep -qx VERSION_CODENAME=trixie /etc/os-release
case "$(dpkg --print-architecture)" in amd64|arm64) ;; *) exit 2 ;; esac
packages=(
  'poppler-utils=25.03.0-5+deb13u4'
  'tesseract-ocr=5.5.0-1+b1'
  'tesseract-ocr-eng=1:4.1.0-2'
  'tesseract-ocr-chi-sim=1:4.1.0-2'
  'tesseract-ocr-chi-tra=1:4.1.0-2'
  'tesseract-ocr-osd=1:4.1.0-2'
)
case "$1" in
  --offline)
    # The QA build mounts only the exact .deb files in its reviewed amd64 lock.
    test "$(dpkg --print-architecture)" = amd64
    cd /tmp/kline-ocr
    sha256sum --check --strict --quiet trixie-amd64.sha256
    test "$(find . -maxdepth 1 -type f -name '*.deb' | wc -l)" -eq "$(wc -l < trixie-amd64.sha256)"
    dpkg --unpack /tmp/kline-ocr/*.deb
    dpkg --configure --pending
    test -z "$(dpkg --audit)"
    ;;
  --signed)
    # Ignore the base image's extra sources (PGDG/testing). Apt authenticates
    # Debian InRelease metadata and verifies content hashes on downloaded packages.
    test -r /usr/share/keyrings/debian-archive-keyring.gpg
    list=$(mktemp /tmp/kline-debian-XXXXXX.list)
    trap 'rm -f "$list"' EXIT
    printf '%s\n' \
      'deb [signed-by=/usr/share/keyrings/debian-archive-keyring.gpg] https://deb.debian.org/debian trixie main' \
      'deb [signed-by=/usr/share/keyrings/debian-archive-keyring.gpg] https://deb.debian.org/debian-security trixie-security main' > "$list"
    apt_debian() {
      apt-get -o Dir::Etc::sourcelist="$list" -o Dir::Etc::sourceparts=- -o Acquire::Languages=none \
        -o Acquire::Retries=2 -o Acquire::https::Timeout=30 -o Acquire::https::AllowRedirect=false \
        -o APT::Update::Error-Mode=any "$@"
    }
    apt_debian update
    apt_debian -y --no-install-recommends --no-remove install "${packages[@]}"
    # Slim legacy bases can retain gcc-14-base while removing the shared
    # copyright target of /usr/share/doc/libgomp1.
    if ! test -s /usr/share/doc/libgomp1/copyright; then
      apt_debian -y --no-install-recommends --no-remove --reinstall install gcc-14-base=14.2.0-19
    fi
    apt_debian clean
    rm -rf /var/lib/apt/lists/*
    ;;
  *) exit 2 ;;
esac

for pin in "${packages[@]}"; do
  pkg="${pin%%=*}"
  test "$(dpkg-query -W -f '${Version}' "$pkg")" = "${pin#*=}"
  test -s "/usr/share/doc/$pkg/copyright"
done
test -s /usr/share/doc/libgomp1/copyright
test -s /usr/share/common-licenses/GPL-2
test -s /usr/share/common-licenses/GPL-3
test -s /usr/share/common-licenses/Apache-2.0
pdftoppm -v
tesseract --version
langs=$(tesseract --list-langs)
for language in eng chi_sim chi_tra; do
  grep -qx "$language" <<< "$langs"
done
