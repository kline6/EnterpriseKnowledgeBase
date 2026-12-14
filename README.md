<p align="center">
  <img src="ui/src/assets/logo/logo.svg" alt="Kline" width="88" />
</p>

<h1 align="center">Kline</h1>

> **Kline is the product name of this distribution.**
> Run `node scripts/check_release_compliance.mjs` before publishing a build.

<p align="center">
  A market-driven platform for building enterprise-grade AI agents — knowledge, workflows, tools and chat apps in one place.
</p>

<p align="center">
  <a href="#what-is-kline">Overview</a> ·
  <a href="#features">Features</a> ·
  <a href="#quick-start">Quick start</a> ·
  <a href="#development">Development</a> ·
  <a href="#project-layout">Project layout</a> ·
  <a href="#license">License</a>
</p>

---

## What is Kline

Kline is an open-source agent platform that turns a straight line from **knowledge → retrieval → reasoning → action** into something operable:

- **Knowledge base** — automatic splitting, embedding (pgvector) and reranking; sync from local files and web data sources.
- **Workflows** — a visual canvas with nodes for start, AI chat, knowledge search, conditions, loops, tools, MCP, forms and variable handling; concurrent execution with streaming output.
- **Applications** — wrap a workflow or a chat pipeline into a product surface: embeddable widget, standalone chat page, API keys, MCP tools, and third-party channels (WeCom, DingTalk, Lark, Slack).
- **Models** — built-in providers for OpenAI, Anthropic, Gemini, DeepSeek, Qwen, Zhipu, Wenxin, Volcengine, Kimi, MiniMax, Ollama, vLLM, Xinference and more, plus custom endpoints.
- **Operations** — users and roles, resource permissions, audit logs, scheduled triggers, rate limits and usage stats.

## Features

| Area | Capability |
| --- | --- |
| Agent apps | Chat-pipeline and workflow engines, opening remarks, recommended questions, variables and form parameters, versioning |
| Knowledge | Splitting rules, embedding and reranker model, hit testing, document sync, knowledge-write node |
| Workflow | Canvas authoring, loops and parallelism, condition/exception branches, built-in and custom tools, MCP client |
| Delivery | Embed script, standalone chat, OpenAI-compatible API, MCP server, API keys and access limits |
| System | i18n (zh-CN / zh-Hant / en-US), appearance themes (brand color, logo, login background, slogan), license and version info |

## Quick start

### Docker

#### 从本仓库构建

在仓库根目录使用 Docker Buildx Bake（Linux 容器）。[构建配置](docker-bake.hcl) 按 `vector-model` → `runtime-base` → `kline` 传递构建结果，无需预先拉取 Kline 镜像或准备本机模型、前端产物。

```bash
docker buildx bake --print
docker buildx bake --load
```

`--print` 只展开配置，不验证下载或编译。`--load` 将应用镜像载入本地，默认标签为 `kline/kline:latest`，不推送也不启动容器。

- Windows 上如需指定 Docker Desktop 的 Linux 引擎，使用 `docker --context desktop-linux buildx bake --load`。
- 如需保留已有的 `latest`，将第二条命令换成 `docker buildx bake --load --set kline.tags=kline-acceptance:run01`。每次使用新的小写编号，并按[隔离验收说明](docs/RELEASE-ACCEPTANCE.md)检查候选镜像。

**首次构建需要联网。** 默认命令沿用仓库现有的依赖源和域名，无需切换。构建时仍需下载通用基础镜像、Debian 和 PostgreSQL 软件包、npm、PyPI、PyTorch 依赖、Hugging Face 模型和 OpenAI 分词表。依赖未完全锁定，重复构建不保证镜像摘要相同。[本地增量验收](docs/LOCAL-QA.md) 需要已有缓存，不能代替从零构建。

<details>
<summary>可选：逐层构建</summary>

仅在构建器能直接读取同一 Docker 引擎的本地镜像时使用。每一步成功后再执行下一步。

```bash
docker build -f installer/Dockerfile-vector-model -t kline-vector-model:v2.0.3 .
docker build -f installer/Dockerfile-base -t kline-base:python3.11-pg17.12-20261113 .
docker build -f installer/Dockerfile -t kline/kline:latest .
```

若修改中间镜像标签，请在第二步传入 `--build-arg VECTOR_MODEL_IMAGE=<镜像:标签>`，第三步传入 `--build-arg BASE_IMAGE=<镜像:标签>`。

</details>

#### 启动本地镜像（Bash）

仅在构建成功后运行。以下命令会挂载 `~/.kline` 下的数据目录，不用于隔离验收。

```bash
docker run --pull=never -d --name kline \
  -p 8080:8080 \
  -v ~/.kline/data:/opt/kline/data \
  -v ~/.kline/python-packages:/opt/kline/python-packages \
  --restart unless-stopped \
  kline/kline:latest
```

Open `http://<HOST>:8080`. Default administrator is `admin` with password `kline@123..` — change it on first login.

内置应用商店默认关闭；需要时配置 `KLINE_APPSTORE_URL`，并把资源域名加进
`KLINE_TRUSTED_DOWNLOAD_HOSTS` / `KLINE_TRUSTED_CALLBACK_HOSTS`（逗号分隔）。

### Production start (daemonized)

```bash
python main.py start all -d     # web + celery_default + local_model
python main.py status
python main.py stop all
```

## Development

Backend is Python 3.11 / Django 5.2 and runs through a single entrypoint, `main.py`. Run the three services in separate terminals:

```bash
python main.py dev             # web  (Django runserver on 0.0.0.0:8080)
python main.py dev celery      # celery worker (queues: celery, model)
python main.py dev local_model # local embedding model server on 127.0.0.1:11636
```

Database and static assets:

```bash
python main.py upgrade_db      # run migrations
python main.py collect_static  # collect static files (serves ui/dist)
```

Frontend lives in `ui/` (Vue 3 + Vite):

```bash
cd ui
npm install
npm run dev        # admin SPA, proxies /admin/api & /chat/api to :8080
npm run chat       # chat embed SPA
npm run build      # build admin dist
npm run build-chat # build chat dist
npm run lint
npm run type-check
```

The image uses `uv` with `pyproject.toml` and `installer/requirements-silk.txt`. Python is pinned to `~=3.11.0`, and Python code is formatted by `ruff` (line length 120).

## Project layout

```
apps/
  kline/            Django project config (settings split by SERVER_NAME: web / model)
  application/      Apps: chat_pipeline engine and the workflow engine flow/ (step_node/*)
  knowledge/        Knowledge base: splitting, embedding, search, reranking
  chat/             Runtime chat API, embed pages, MCP endpoint
  models_provider/  Model providers and credential abstraction
  system_manage/    Users, roles, resource permissions, system settings
  trigger/          Triggers and scheduled tasks
  ops/              Celery and scheduling
ui/                 Frontend (Vue 3 + Element Plus + Vite), two SPAs: admin / chat
installer/          Images and deployment scripts
```

Runtime configuration comes from the `CONFIG` singleton (`apps/kline/const.py`, `conf.py`): `KLINE_CONFIG_TYPE=ENV` reads environment variables, otherwise YAML is loaded. Public API prefixes are controlled by `CONFIG.get_admin_path()` (default `/admin`) and `get_chat_path()` (default `/chat`).

## Interface design

Kline follows a *content first, neutral base, brand accent* rule:

- neutral gray carries hierarchy; the brand blue-violet gradient (`#3b82f6 → #7c3aed`) is reserved for emphasis and primary actions;
- glass navigation, layered shadows and a 10 / 14 / 20px radius scale across cards, dialogs and popovers;
- design tokens live in `ui/src/styles/variables.scss` and `ui/src/styles/kline-design.scss`; theme color switches regenerate the Element Plus scale at runtime through `use-element-plus-theme`.

## License

Copyright © 2026 MoneyTrack. Released under the GNU General Public License v3.0 — see [LICENSE](LICENSE).

The [local dependency inventory](docs/DEPENDENCY-INVENTORY.csv) is not a distribution SBOM. Kline can decode standard SILK v3 and WeChat voice messages. Check the pinned audio dependencies in `installer/requirements-silk.txt` and the checks in `scripts/check_release_compliance.mjs` before upgrading. Decoding is separate from speech recognition.

The GPLv3-covered work is released under [GNU GPL version 3](LICENSE), without warranty except as required by law or agreed in writing. See [NOTICE](NOTICE) for the modification record dated 2026-12-12.
