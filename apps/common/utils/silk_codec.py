"""Bounded SILK v3 / WeChat decoding. The native codec runs only in a short-lived process."""

import os
import subprocess
import sys
from pathlib import Path

HEADERS = (b'\x02#!SILK_V3', b'#!SILK_V3')
RATES = (8000, 12000, 16000, 24000, 32000, 44100, 48000)
MAX_INPUT_BYTES = 2 * 1024 * 1024
MAX_SECONDS = 120
MAX_PACKETS = MAX_SECONDS * 50  # SILK contains 1–5 frames of 20 ms per packet.
UNAVAILABLE = 3


class DecoderUnavailable(RuntimeError):
    """The reviewed decoder is missing or the isolated worker could not run."""


def is_silk(path):
    # WeChat audio can also be named .amr or .aud. Check before the AMR/MP3 copy shortcut.
    if str(path).lower().endswith(('.sil', '.silk', '.slk')):
        return True
    with open(path, 'rb') as stream:
        return stream.read(10).startswith(HEADERS)


def _packet_count(data):
    if len(data) > MAX_INPUT_BYTES:
        raise ValueError('SILK input limit exceeded')
    if data.startswith(HEADERS[0]):
        pos, end = 10, len(data)
    elif data.startswith(HEADERS[1]) and data.endswith(b'\xff\xff'):
        pos, end = 9, len(data) - 2
    else:
        raise ValueError('Invalid SILK container')
    count = 0
    while pos + 2 <= end:
        size = int.from_bytes(data[pos:pos + 2], 'little')
        pos += 2
        # SDK 1.0.9.6 range coder: four initial bytes, MAX_ARITHM_BYTES = 1024.
        if not 4 <= size <= 1024 or pos + size > end or count >= MAX_PACKETS:
            raise ValueError('Invalid SILK packet')
        pos += size
        count += 1
    # pilk-nogil's native jitter buffer expects two initial packets.
    if count < 2 or pos != end:
        raise ValueError('Incomplete SILK recording')
    return count


def _valid_pcm(data, rate, packets):
    frame_bytes = (rate // 50) * 2  # 20 ms, signed 16-bit mono
    return (len(data) % frame_bytes == 0 and
            packets <= len(data) // frame_bytes <= min(packets * 5, MAX_PACKETS))


def decode_pcm(path, rate):
    if rate not in RATES:
        raise ValueError('Unsupported sample rate')
    with open(path, 'rb') as stream:
        data = stream.read(MAX_INPUT_BYTES + 1)
    packets = _packet_count(data)
    try:
        # Do not pass the path, application settings, credentials or PYTHONPATH to the worker.
        result = subprocess.run(
            [sys.executable, '-I', '-B', str(Path(__file__).resolve()), str(rate)],
            input=data, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=10, check=False,
            env={key: os.environ[key] for key in ('SYSTEMROOT', 'WINDIR') if key in os.environ},
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise DecoderUnavailable() from error
    if result.returncode == UNAVAILABLE:
        raise DecoderUnavailable()
    if result.returncode or not _valid_pcm(result.stdout, rate, packets):
        raise ValueError('Invalid SILK output')
    return result.stdout


def _worker():
    from importlib.metadata import version

    try:
        if sys.byteorder != 'little' or version('pilk-nogil') != '0.4.3':
            return UNAVAILABLE
        from pilk_nogil import decode
    except (ImportError, OSError):
        return UNAVAILABLE
    try:
        rate = int(sys.argv[1])
        if rate not in RATES:
            return 1
        data = sys.stdin.buffer.read(MAX_INPUT_BYTES + 1)
        packets = _packet_count(data)
        pcm = decode(data, None, pcm_rate=rate)
        if not isinstance(pcm, bytes) or not _valid_pcm(pcm, rate, packets):
            return 1
        sys.stdout.buffer.write(pcm)
        return 0
    except Exception:
        # Do not expose native error messages or fragments of user audio.
        return 1


if __name__ == '__main__':
    sys.exit(_worker())
