# Kline 安装与部署

以下命令使用 Bash。Windows 可使用 Docker Desktop 的 Linux 容器模式和 WSL。首次安装请使用新建的数据目录，升级前先备份数据库和上传文件。

```bash
git clone https://github.com/kline6/EnterpriseKnowledgeBase.git
cd EnterpriseKnowledgeBase
```

### Docker

#### 从本仓库构建

在仓库根目录使用 Docker Buildx Bake（Linux 容器）。[构建配置](../docker-bake.hcl) 按 `vector-model` → `runtime-base` → `kline` 传递构建结果，无需预先拉取 Kline 镜像或准备本机模型、前端产物。

```bash
docker buildx bake --print
docker buildx bake --load
```

`--print` 只展开配置，不验证下载或编译。`--load` 将应用镜像载入本地，默认标签为 `kline/kline:latest`，不推送也不启动容器。

- Windows 上如需指定 Docker Desktop 的 Linux 引擎，使用 `docker --context desktop-linux buildx bake --load`。
- 如需保留已有的 `latest`，将第二条命令换成 `docker buildx bake --load --set kline.tags=kline-acceptance:run01`。每次使用新的小写编号，并按[隔离验收说明](RELEASE-ACCEPTANCE.md)检查候选镜像。

**首次构建需要联网。** 默认命令沿用仓库现有的依赖源和域名，无需切换。构建时仍需下载通用基础镜像、Debian 和 PostgreSQL 软件包、npm、PyPI、PyTorch 依赖、Hugging Face 模型和 OpenAI 分词表。依赖未完全锁定，重复构建不保证镜像摘要相同。[本地增量验收](LOCAL-QA.md) 需要已有缓存，不能代替从零构建。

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
  -p 127.0.0.1:8080:8080 \
  -v ~/.kline/data:/opt/kline/data \
  -v ~/.kline/python-packages:/opt/kline/python-packages \
  --restart unless-stopped \
  kline/kline:latest
```

访问 http://127.0.0.1:8080 ，首次使用本地初始账号 `admin` 和初始密码 `kline@123..`。立即修改密码，再考虑对外提供服务。复用数据卷时沿用原密码。

内置应用商店默认关闭；需要时配置 `KLINE_APPSTORE_URL`，并把资源域名加进
`KLINE_TRUSTED_DOWNLOAD_HOSTS` / `KLINE_TRUSTED_CALLBACK_HOSTS`（逗号分隔）。

### 检查服务与保留数据

运行 `docker logs --tail 100 kline` 查看初始化进度，用 `curl -I http://127.0.0.1:8080/` 检查响应。如果端口已占用，只改映射左侧的 8080。`docker stop kline` 停止服务，`docker start kline` 恢复。不要删除挂载的数据目录。

本机验证后，如需联网使用，请在反向代理上配置 HTTPS 和访问控制。先使用脱敏文档创建测试知识库，配置嵌入模型与对话模型，确认分段完成后再提问并核对引用。

### 源码服务管理（已配置依赖和数据库后使用）

```bash
python main.py start all -d     # web + celery_default + local_model
python main.py status
python main.py stop all
```

## 源码开发

后端使用 Python 3.11 和 Django 5.2。准备 PostgreSQL、向量扩展和 Redis 后，从仓库根目录运行 `uv sync`，激活虚拟环境并配置本地服务连接。先运行下方迁移命令，再分别打开三个终端启动服务。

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

## 镜像分发检查

在干净的 Git 工作区运行 `node scripts/check_release_compliance.mjs` 检查许可证、版本、组件边界及打包规则。分发镜像前运行 `node scripts/check_release_compliance.mjs --distribution`。GitHub Actions 或已有发布材料时也会检查完整材料。

`docs/release/` 下需提供 `sbom.cdx.json`、`rights.md`、`entitlement-tests.json`、`source-delivery.md` 和 `THIRD_PARTY_NOTICES.txt`。根据实际构建和测试生成材料，不能用示例代替。详见[验收记录](RELEASE-ACCEPTANCE.md)。
