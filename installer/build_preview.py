"""Build both real UI entries in bounded stages. For local preview only, not a release build."""

import argparse
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_local_qa as qa  # noqa: E402

STAGES = {
    "vendor": "711b378a9750eec88b15958c1d4afe4c7541c838f2776ca291c07723c90731f2",
    "application": "deef913e577ba71e642978a1979bb741a443c1e0f5e0ebf566599cdf0876b55b",
    "verify": "fe16d89a29029e17dc670f86fdeb5bb563b80f0bbd1024921f28ea46c96fcdcd",
}
# Windows host: free physical memory, free system commit and V8 old-space ceiling, in MiB.
LIMITS = {"vendor": (1600, 3200, 1260), "application": (2630, 4500, 1430), "verify": (1150, 2100, 630)}


def reviewed_source(stage):
    path = qa.ROOT / "installer" / "preview" / (stage + ".mjs")
    data = qa.regular(qa.ROOT, path).replace(b"\r\n", b"\n")
    qa.require(qa.digest(data) == STAGES[stage], "Re-review changed preview stage: " + stage)
    return data.decode("utf-8")


def safe_window(stage):
    physical, commit, heap = LIMITS[stage]
    stable = 0
    for _ in range(30):
        free, available = qa.available_mib()
        stable = stable + 1 if free >= physical and available >= commit else 0
        if stable >= 3:
            print(f"{stage}: headroom {free}/{available} MiB", flush=True)
            return heap
        time.sleep(1)
    raise RuntimeError(f"No safe memory window for {stage}; leave other applications running")


def run_stage(stage, directory, app=None):
    source = reviewed_source(stage)
    env = {k: v for k, v in os.environ.items() if k.upper() in {
        "PATH", "PATHEXT", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "USERPROFILE", "LOCALAPPDATA",
    }}
    env.update(NODE_ENV="production", GOMAXPROCS="1", ESBUILD_WORKER_THREADS="0", UV_THREADPOOL_SIZE="1")
    heap = safe_window(stage)
    command = [
        "node", "--experimental-vm-modules", "--optimize-for-size", f"--max-old-space-size={heap}",
        "--max-semi-space-size=4", "--input-type=module", "-e", source, "qa-build", str(directory),
    ]
    if app:
        command.append(app)
    deadline = time.monotonic() + 360
    low = 0
    with subprocess.Popen(command, cwd=qa.ROOT / "ui", env=env) as proc:
        try:
            while proc.poll() is None:
                time.sleep(0.5)
                physical, commit = qa.available_mib()
                low = low + 1 if physical < 620 else 0
                qa.require(physical >= 360 and commit >= 1650 and low < 4, "Preview stopped: memory pressure")
                qa.require(time.monotonic() <= deadline, "Preview stage timed out")
        finally:
            if proc.poll() is None:
                proc.terminate()  # Only this direct build child. Never stop other Node, desktop or Docker tasks.
        qa.require(proc.returncode == 0, f"{stage} {app or ''} failed with {proc.returncode}")


def build(directory, runtime):
    qa.require(not any(directory.iterdir()), "Dedicated empty staging directory required")
    qa.validate_sources()
    qa.reviewed_startup()
    qa.check_base()
    parent_id = qa.check_ocr(runtime)
    ui_sha = qa.ui_fingerprint()
    app_sha = qa.app_fingerprint()
    print("Preview-only source: UI", ui_sha, "Python", app_sha, flush=True)
    run_stage("vendor", directory)
    vendor = directory / "vendor"
    files = {path.name: qa.digest(qa.regular(directory, path)) for path in vendor.iterdir()}
    qa.require(files and all(name.endswith(".js") for name in files), "Only local ESM vendor files are allowed")
    for app in ("admin", "chat"):
        qa.require(qa.ui_fingerprint() == ui_sha, "UI changed between stages")
        run_stage("application", directory, app)
        run_stage("verify", directory, app)
        out = directory / "dist" / app / "assets"
        for name, digest in files.items():
            qa.require(qa.digest(qa.regular(directory, out / name)) == digest, "Vendor output changed")
    qa.require(qa.ui_fingerprint() == ui_sha and qa.app_fingerprint() == app_sha, "Source changed during preview")
    qa.require(qa.check_ocr(runtime) == parent_id, "OCR runtime changed")
    safe_window("vendor")
    qa.build_image(directory / "dist", ui_sha, include_startup=True, runtime=runtime)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build", action="store_true", help="Build a disposable local image; never starts it")
    parser.add_argument("--ocr-runtime", help="Approved kline-ocrqa-<id>:local layer from prepare_local_ocr.py")
    args = parser.parse_args()
    if args.build != bool(args.ocr_runtime):
        parser.error("--build and --ocr-runtime are required together")
    for name in STAGES:
        reviewed_source(name)
    if not args.build:
        print("Offline preview inputs: UI", qa.ui_fingerprint(), "Python", qa.app_fingerprint())
        return
    with tempfile.TemporaryDirectory(prefix="kline-ui-bounded-") as tmp:
        stage = Path(tmp).resolve()
        qa.require(stage.parent == Path(tempfile.gettempdir()).resolve()
                   and stage.name.startswith("kline-ui-bounded-"), "Unexpected staging root")
        build(stage, args.ocr_runtime)


if __name__ == "__main__":
    main()
