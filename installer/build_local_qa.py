"""Build a local-only Kline QA overlay. Never pull, push, launch a service, or read deployment settings."""

import argparse
import re
import ctypes
import time
import hashlib
import io
import json
import os
from pathlib import Path
import secrets
import subprocess
import tarfile
import tempfile

ROOT = Path(__file__).resolve().parents[1]
BASE = "kline-local:ftixsj55-fix1"
BASE_ID = "sha256:311e15a630af9955531564191078499417dc85a76c8cb61ecd4b8ffe4ff0bb8e"
CTX = "desktop-linux"
STARTUP_ID = "cfe23c7a27bf4b047a0e4ca90610e3c524a0449c9c286f66d108723fd0a2eb41"
UI_FILES = {
    "env/.env": "aa9872fd9db22cfb8f9588133cbda7f03424d3c095f5b7e5e67d0542e72fb84b",
    "env/.env.chat": "87ae34cfe74c0c24a268aed8c6a4dc5c3a9c86f2ab6cab42750247b5c43b0371",
    "vite.config.ts": "ecc9b7d794bcf89fa8be95a0e277ce34ee8d7166809069d4470a317bbc31ada0",
    "package-lock.json": "313afea0bc3fe2b8b13793559c05d591505833af03e56ea99d99ba889f371471",
}
UI_TYPES = set(".vue .ts .js .css .scss .svg .ico .jpg .png .gif .eot .otf .ttf .woff .woff2 .md .json".split())

# Run Vite from the existing, reviewed local toolchain. The real rename plugin
# points at ui/dist, so replace it with a rename strictly inside the new output.
VITE = """
import assert from 'node:assert/strict'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { build, loadConfigFromFile } from 'vite'
const [app, outDir] = process.argv.slice(2)
const mode = app === 'admin' ? 'production' : 'chat'
const free = Math.floor(os.freemem()/1048576)
assert(free >= 2050, 'Insufficient available RAM for a serial build: ' + free + ' MiB')
assert(!fs.existsSync(outDir))
const {config} = await loadConfigFromFile({command:'build',mode}, './vite.config.ts', undefined,'error',undefined,'runner')
assert.equal(config.base, '/'+app+'/')
assert.equal(config.build.rollupOptions.input, app+'.html')
const plugins = config.plugins.filter(p=>p?.name!=='rename-html')
assert.equal(plugins.length,config.plugins.length-1)
const {output} = await build({...config, configFile:false, mode, logLevel:'error', plugins,
    build:{...config.build,outDir,write:true,emptyOutDir:false,reportCompressedSize:false}})
const names = new Set(output.map(f=>f.fileName))
for(const f of output.filter(f=>f.type==='chunk')){
  for(const refs of [f.imports,f.dynamicImports,f.implicitlyLoadedBefore,
                    f.viteMetadata?.importedCss,f.viteMetadata?.importedAssets]){
    for(const ref of refs??[]) assert(names.has(ref),'Missing build dependency: '+ref)
  }
}
const entry = output.find(f=>f.type==='chunk' && f.isEntry)
const html = path.join(outDir,app+'.html')
const index = fs.readFileSync(html,'utf8')
assert(index.includes('<title>Kline</title>') && index.includes(config.base+entry.fileName))
fs.renameSync(html,path.join(outDir,'index.html'))
console.log(JSON.stringify({app,entry:entry.fileName,outputs:names.size,freeBeforeMiB:free,
  peakMiB:Math.round(process.resourceUsage().maxRSS/1024)}))
"""


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def digest(blob):
    return hashlib.sha256(blob).hexdigest()


def regular(base, path):
    require(path.is_file() and path.resolve() == path and path.is_relative_to(base), f"Not a regular input: {path}")
    return path.read_bytes()


def ui_fingerprint():
    ui = ROOT / "ui"
    require({p.name for p in (ui / "env").iterdir()} == {".env", ".env.chat"}, "Unreviewed UI env file")
    files = {}
    for name in (*UI_FILES, "admin.html", "chat.html", "package.json", "tsconfig.app.json", "tsconfig.node.json"):
        files[name] = digest(regular(ui, ui / name))
        if name in UI_FILES:
            require(files[name] == UI_FILES[name], f"Review changed build input: {name}")
    for name in ("src", "public"):
        for path in (ui / name).rglob("*"):
            require(path.resolve() == path, "Linked UI input")
            if path.is_file():
                key = path.relative_to(ui).as_posix()
                require(path.suffix in UI_TYPES and "/." not in key, f"Unexpected UI input: {key}")
                files[key] = digest(regular(ui, path))
    return digest(json.dumps(files, sort_keys=True).encode())


def available_mib():
    # MEMORYSTATUSEX: two DWORDs followed by seven DWORDLONGs.
    status = (ctypes.c_uint64 * 8)()
    status[0] = ctypes.sizeof(status)
    require(os.name == "nt" and ctypes.windll.kernel32.GlobalMemoryStatusEx(status), "Cannot check Windows memory")
    return status[2] >> 20, status[4] >> 20


def build_ui(directory):
    before = ui_fingerprint()
    print("UI source sha256", before, flush=True)
    env = {k: v for k, v in os.environ.items() if k.upper() in {
        "PATH", "PATHEXT", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "USERPROFILE", "LOCALAPPDATA", "APPDATA",
    }}
    env.update(NODE_ENV="production", GOMAXPROCS="1", ESBUILD_WORKER_THREADS="0", UV_THREADPOOL_SIZE="2")
    for app in ("admin", "chat"):
        physical, commit = available_mib()
        require(physical >= 2160 and commit >= 5120, f"Insufficient Windows memory: {physical}/{commit} MiB")
        args = ["node", "--optimize-for-size", "--max-old-space-size=2944", "--max-semi-space-size=8",
                "--input-type=module", "-e", VITE, "qa-build", app, str(directory / app)]
        deadline = time.monotonic() + 480
        low = 0
        with subprocess.Popen(args, cwd=ROOT / "ui", env=env) as proc:
            try:
                while proc.poll() is None:
                    time.sleep(1)
                    physical, commit = available_mib()
                    low = low + 1 if physical < 550 else 0
                    require(physical > 280 and commit > 1400 and low < 4, "Build stopped: Windows memory pressure")
                    require(time.monotonic() < deadline, "Build deadline reached")
            finally:
                if proc.poll() is None:
                    proc.terminate()  # Only our own child, never a shared Node or Docker process.
            require(proc.returncode == 0, f"{app} build failed: {proc.returncode}")
        require(before == ui_fingerprint(), "UI source changed during build")
    return before


# Only these reviewed deltas may enter the pinned cache. Compare *all* non-test
# Python modules in the resulting layer with the checkout to reject stale files.
PATCHES = """
application/chat_pipeline/compound_evidence.py
application/chat_pipeline/evidence.py
application/chat_pipeline/step/chat_step/impl/base_chat_step.py
application/chat_pipeline/step/search_dataset_step/impl/base_search_dataset_step.py
application/flow/common.py
application/serializers/application.py
application/serializers/common.py
common/auth/handle/impl/user_token.py
common/chunk/impl/mark_chunk_handle.py
common/handle/impl/text/pdf_ocr.py
common/handle/impl/text/pdf_split_handle.py
common/handle/impl/text/pdf_text.py
common/job/clean_debug_file_job.py
common/middleware/operate_log_middleware.py
knowledge/api/document.py
knowledge/models/knowledge.py
knowledge/preview_files.py
knowledge/serializers/common.py
knowledge/serializers/document.py
knowledge/serializers/knowledge.py
knowledge/serializers/paragraph.py
knowledge/urls.py
knowledge/views/document.py
knowledge/vector/compound_retrieval.py
knowledge/vector/embedding_contract.py
knowledge/vector/index_ops.py
knowledge/vector/pg_vector.py
knowledge/vector/retrieval_aliases.py
ops/celery/__init__.py
system_manage/local_permissions.py
system_manage/migrations/0012_role_local_grants.py
system_manage/models/xpack.py
system_manage/serializers/xpack.py
system_manage/views/xpack.py
users/serializers/user.py
""".split()

# Same algorithm on the host and inside the build layer. Ignore CRLF-only differences.
PY_PROBE = r"""
import hashlib,json,pathlib
def python_hash(base):
    files = {}
    for path in (base / 'apps').rglob('*.py'):
        rel = path.relative_to(base)
        if rel.parts[1] == 'xpack':
            raise ValueError('Unexpected external package')
        if rel.parts[1] == 'static' or 'tests' in rel.parts or path.name.startswith('test_'):
            continue
        if path.resolve() != path or not path.is_file():
            raise ValueError('Linked source input')
        files[rel.as_posix()] = hashlib.sha256(path.read_bytes().replace(b'\r\n', b'\n')).hexdigest()
    return hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest()
"""


def app_fingerprint():
    # The text is a constant, not loaded from the checkout, Docker, or an environment variable.
    namespace = {}
    exec(PY_PROBE, namespace)
    return namespace["python_hash"](ROOT)


def docker(*args, data=None):
    result = subprocess.run(
        ["docker", "--context", CTX, *args], cwd=ROOT, input=data, stdout=subprocess.PIPE, check=True, timeout=240,
    )
    return result.stdout.decode().strip()


def check_base():
    endpoint = docker("context", "inspect", CTX, "--format", '{{(index .Endpoints "docker").Host}}')
    require(endpoint == "npipe:////./pipe/dockerDesktopLinuxEngine", "Local Windows Docker Desktop required")
    builder = docker("buildx", "inspect", CTX).splitlines()
    require([s.split() for s in builder if s.startswith(("Driver:", "Endpoint:"))] ==
            [["Driver:", "docker"], ["Endpoint:", CTX]], "Use local Docker driver")
    image = docker("image", "inspect", BASE, "--format", "{{.Id}} {{.Os}}/{{.Architecture}} {{.Config.WorkingDir}}")
    require(image == BASE_ID + " linux/amd64 /opt/kline-app", "Reviewed local runtime cache is missing or changed")


def add(tar, name, blob):
    entry = tarfile.TarInfo(name)
    entry.size = len(blob)
    entry.mode = 0o644
    tar.addfile(entry, io.BytesIO(blob))


def validate_sources():
    require(len(PATCHES) == len(set(PATCHES)), "Duplicate source entry")
    for name in PATCHES:
        rel = Path(name)
        require(not rel.is_absolute() and ".." not in rel.parts and rel.suffix == ".py", "Invalid overlay path")
        require(rel.parts[0] not in {"xpack", "static"}, "External or stale files are not accepted")
        compile(regular(ROOT, ROOT / "apps" / rel), name, "exec")


def reviewed_startup():
    script = regular(ROOT, ROOT / "installer" / "start-all.sh").replace(b"\r\n", b"\n")
    require(digest(script) == STARTUP_ID, "Review supervisor changes before installing in a QA image")
    return script


def check_ocr(runtime):
    require(re.fullmatch(r"kline-ocrqa-[0-9a-f]{12}:local", runtime or ""), "Expected an audited local OCR tag")
    layer = ROOT / "installer" / "ocr"
    lock = digest(regular(ROOT, layer / "trixie-amd64.sha256").replace(b"\r\n", b"\n"))
    installer = digest(regular(ROOT, layer / "install.sh").replace(b"\r\n", b"\n"))
    proof = docker("image", "inspect", runtime, "--format",
                   '{{index .Config.Labels "kline.local.test"}} {{index .Config.Labels "kline.local.ocr"}} '
                   '{{index .Config.Labels "kline.local.install"}}')
    require(proof == f"{runtime.split(':')[0]} {lock} {installer}", "Unreviewed OCR inputs")
    base = json.loads(docker("image", "inspect", BASE_ID, "--format", "{{json .RootFS.Layers}}"))
    layers = json.loads(docker("image", "inspect", runtime, "--format", "{{json .RootFS.Layers}}"))
    require(len(layers) == len(base) + 1 and layers[:-1] == base, "Unexpected OCR base or extra layers")
    return docker("image", "inspect", runtime, "--format", "{{.Id}}")


def build_image(directory, ui_sha, *, include_startup=False, runtime):
    check_base()
    parent_id = check_ocr(runtime)
    if directory is None:
        require(ui_sha == "cached", "A backend-only image cannot claim the current UI")
    else:
        require(ui_fingerprint() == ui_sha, "UI changed since compilation")
    app_sha = app_fingerprint()
    name = "kline-ragqa-" + secrets.token_hex(6)
    tag = name + ":local"
    require(not docker("image", "ls", "-q", tag), "Local QA tag already exists")
    print("QA tag", tag, "Python sha256", app_sha, flush=True)
    target = "/opt/kline-app/ui/dist"
    # Delete only the immutable builder layer's stale hashed bundles. No host bind mounts.
    clear = f"import shutil; shutil.rmtree('{target}')"
    verify = PY_PROBE + f"""
if python_hash(pathlib.Path('/opt/kline-app')) != '{app_sha}':
    raise SystemExit('Source and image differ; review Python delta allowlist')
"""
    context = io.BytesIO()
    with tarfile.open(mode="w", fileobj=context) as tar:
        for name_in_app in PATCHES:
            path = ROOT / "apps" / name_in_app
            blob = regular(ROOT, path)
            compile(blob, name_in_app, "exec")
            add(tar, f"overlay/apps/{name_in_app}", blob)
        if directory is None:
            print("BACKEND ONLY: inherited static assets, not a current UI build", flush=True)
            assets_sha = "cached"
        else:
            ui_hashes = {}
            for path in sorted(directory.rglob("*")):
                require(path.resolve() == path, "Linked output")
                if not path.is_file():
                    continue
                key = path.relative_to(directory).as_posix()
                require(key.startswith(("admin/", "chat/")) and "/." not in key, "Unexpected output location")
                blob = regular(directory, path)
                valid = path.suffix in (UI_TYPES - {".vue", ".ts", ".scss"}) | {".html"}
                if path.suffix == ".mjs" and path.name.startswith("pdf.worker.min-"):
                    valid = digest(blob) == "b4c8353ded0d88d2e2009574a29eb4e0c3ff7e942ecdf51ef5f71566a9667f31"
                require(valid, f"Unexpected asset: {key}")
                add(tar, f"overlay/ui/dist/{key}", blob)
                ui_hashes[key] = digest(blob)
            require({"admin/index.html", "chat/index.html"} <= ui_hashes.keys(), "Incomplete dual UI build")
            assets_sha = digest(json.dumps(ui_hashes, sort_keys=True).encode())
            print("Static files", len(ui_hashes), "assets sha256", assets_sha, flush=True)
        startup = ""
        if include_startup:
            add(tar, "start-all.sh", reviewed_startup())
            startup = f"COPY --chmod=500 start-all.sh /usr/bin/start-all.sh\nLABEL kline.local.startup={STARTUP_ID}\n"
        clean = f"RUN {json.dumps(['python', '-I', '-B', '-c', clear])}\n" if directory else ""
        recipe = f"""FROM {runtime}
LABEL kline.local.runtime="{parent_id}"
LABEL kline.local.test="{name}" kline.local.python="{app_sha}" kline.local.ui="{ui_sha}" kline.local.assets="{assets_sha}"
{clean}COPY overlay/ /opt/kline-app/
{startup}RUN {json.dumps(["python", "-I", "-B", "-c", verify])}
"""
        add(tar, "Dockerfile", recipe.encode())
    require(app_fingerprint() == app_sha, "Server source changed during staging")
    docker("buildx", "build", "--builder", CTX, "--pull=false", "--network=none", "--load",
           "--provenance=false", "--tag", tag, "-", data=context.getvalue())
    check_base()
    require(check_ocr(runtime) == parent_id, "OCR tag changed during build")
    built = docker("image", "inspect", tag, "--format", '{{.Id}} {{index .Config.Labels "kline.local.test"}}')
    require(built.endswith(" " + name), "Image ownership check failed")
    require((directory is None or ui_sha == ui_fingerprint()) and app_sha == app_fingerprint(),
            "Checkout changed during build")
    print("LOCAL QA IMAGE ONLY", built, flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build", action="store_true", help="Build two temporary UIs and one local disposable image")
    parser.add_argument("--reviewed-startup", action="store_true", help="Install the reviewed shutdown-order fix")
    parser.add_argument("--ocr-runtime", help="Local tag from the signed and checksum-locked OCR preparation step")
    parser.add_argument("--backend-only", action="store_true", help="Reuse cached UI, validate current API only")
    args = parser.parse_args()
    if args.build and not args.ocr_runtime:
        parser.error("--build requires --ocr-runtime")
    if (args.backend_only or args.ocr_runtime) and not args.build:
        parser.error("Image selection requires --build")
    if args.reviewed_startup and not args.build:
        parser.error("--reviewed-startup requires --build")
    if not args.build:
        print("Offline source fingerprints:", ui_fingerprint(), app_fingerprint())
        return
    validate_sources()
    check_base()
    if args.reviewed_startup:
        reviewed_startup()
    check_ocr(args.ocr_runtime)
    if args.backend_only:
        build_image(None, "cached", include_startup=args.reviewed_startup, runtime=args.ocr_runtime)
        return
    with tempfile.TemporaryDirectory(prefix="kline-ragqa-ui-") as temporary:
        directory = Path(temporary).resolve()
        ui_sha = build_ui(directory)
        build_image(directory, ui_sha, include_startup=args.reviewed_startup, runtime=args.ocr_runtime)


if __name__ == "__main__":
    main()
