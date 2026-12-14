# Kline 候选版验收记录

2026-12-12 · 分支 `v2` · 基线 `649c9b995` 加本地未提交改动

**结论：可继续隔离验收，暂不放行商业交付。** 本次没有发布镜像、改动生产环境或替换现有数据库。基线提交号不能单独复现工作区。各项数字按场景记录，重复执行和不同粒度的断言不求和。

## 已验证的范围

| 范围 | 结果 | 验证边界 |
| --- | --- | --- |
| 系统管理 | `scripts/verify_system_admin.py` 21/21；`scripts/verify_admin_database.py` 20/20 | 组、角色与批量操作、设置、版别、品牌、OIDC 未配置与取消；含回滚与查询约束。 |
| 路由和 HTTP | `scripts/test_resource_routes.py` 16/16；`scripts/test_http_admin.py` 39 次请求通过 | 临时反向代理与 Django WSGI，检查 SPA、资源、管理端 API 及错误响应；非客户网关。 |
| 前端 | `ui/tests/{system-navigation,branding,oidc-login}.test.mjs` 19/19；应用、Node 两套 TypeScript 检查通过 | Vue、Element Plus 与 jsdom 模拟。11 项 Vite 回环探针通过。含 SSO 的同源快照 `66694711c6a70768` 内存构建：管理端 453 文件（56.81 秒）、聊天端 455 文件（56.31 秒），哈希入口和静态、动态分块引用已核对；未覆盖现有静态目录。 |
| SSO | `scripts/test_http_sso.py`：3 个虚构部门各 10 人，28 人首次登录和再次单点登录均成功；停用和未分配各 1 人均返回 403，未建立会话 | 1 名管理员、27 名普通员工。58 次 PKCE S256 与 RS256/JWKS 交换、56 次角色及登出核对、58 条审计。顺序执行，非 30 并发；临时 IdP、回环 HTTP、内存 SQLite 与进程内缓存，未验证客户 IdP、TLS、共享 Redis 或浏览器端到端。详见 [OIDC 部署说明](KLINE-OIDC.md)。 |
| PostgreSQL | `scripts/verify_admin_postgres.py`：6 个同名并发创建、6 组 12 人 × 2 角色幂等批次通过；2 万行分页由排序转为索引扫描，样本共享缓存命中块 308 → 3 | PostgreSQL 16.14 临时库上的执行计划样本，不是生产延迟或吞吐保证。 |
| 全库升级 | `scripts/verify_full_postgres.py --download-pgvector`：PG 16.14 与校验过的 pgvector 0.8.3，项目迁移 49 项、含框架共 81 项 | 独立新装、从 0001 样本升级、系统管理 0010/0011 回退并重放，无待执行迁移或无效索引。已运行旧版 0005 的现有库不会重放修正，升级前需只读核对。未验证镜像 PG 17 和真实生产副本。 |
| 音频 | Windows x64 临时环境 `scripts/test_audio_delivery.py` 11/11。独立 Linux x64 的标准与微信 SILK 两类各 7 档原生解码、FFmpeg 7.1.6 的 MP3 转码和反解通过 | Linux 仅测官方轮包和合成夹具，未运行完整项目镜像；该环境缺 AMR 编码器。ARM64 未实机执行。 |
| 部署脚本 | `installer/test_deployment.py` 18/18；4 份 Bash、3 份 PowerShell 语法检查；3 个构建工作流共 4 个作业、2 份问题模板解析通过 | 5 个模拟启停、5 个模拟健康分支通过。Windows 路径按脚本位置计算，未运行本地服务脚本；镜像源、卷名、环境变量和迁移标识保持兼容。 |
| 健康与恢复 | 对 Dockerfile 探针执行 6 项真实回环 HTTP 检查：健康 200，候选 503，模拟切回 200，拒绝 404、302 和缺少前端目录的情况 | 使用临时 HTTP 夹具和 curl，验证了探针判断，未进行真实容器切换、整机恢复或生产回滚。 |
| 授权预检 | `node --test scripts/check_release_compliance.test.mjs` 10/10；实际 `node scripts/check_release_compliance.mjs` 返回 1，阻止发布 | 当前工作区不是经批准的干净快照，缺少有效 `docs/release/approval.json`，其五份配套证据尚未核准。检查已接入两个主应用镜像作业，早于仓库登录；不代替法律审查，也不约束手工发布。详见 `scripts/check_release_compliance.mjs`。 |

### 旧静态目录的差异

12 月 11 日的旧产物共 904 个文件（管理端 451、聊天端 453），与 `apps/static` 下同名文件逐一比对，SHA-256 全部一致。抽取的 1,770 个本地资源引用没有缺失。Django 5.2.17 在内存中实际调用 `main.py` 的 `collect_static()`，清除模拟旧文件后，904 个文件校验一致。

`apps/static` 另有 698 个未出现在旧产物中的文件（管理端 172、聊天端 526）。**未删除这些文件，也未将旧产物计入本轮新代码构建。** 新镜像排除本地静态目录与缓存，重编两端并检查入口文件。交付前应用全新输出目录验收实际版本，核对深链、异步分块和缓存刷新。

## 候选版本复验步骤

1. **先固定输入。** 保留原工作区；提交审查应涵盖新增脚本、前端测试、镜像配置、许可文件和清单。固定源码快照和依赖来源，记录实际镜像摘要，再核对 [依赖盘点](DEPENDENCY-INVENTORY.csv)。本次未创建提交。
2. **使用独立的 CPython 3.11 环境。** 现有项目 `.venv` 未改，核对时缺少 `pilk-nogil`。首次安装或升级先在独立环境验证，不要直接覆盖原环境。将 `$RcPython` 指向新的隔离解释器。在项目根目录按以下顺序安装并复测：

   ```powershell
   uv pip install --python $RcPython --require-hashes --only-binary :all: -r installer/requirements-silk.txt
   uv pip install --python $RcPython -r pyproject.toml -r installer/requirements-silk.txt
   & $RcPython -I -B installer/test_deployment.py -v
   & $RcPython -B scripts/test_audio_delivery.py
   ```

   已逐件核对 [SILK 子集](../installer/requirements-silk.txt) 的 4 个轮包 SHA-256，uv 0.11.16 针对 Windows x64、Linux x64 和 Linux ARM64 的离线解析均成功。该清单仅约束两个依赖，不是全量锁文件，不保证其他包能在目标平台完成构建。
3. **验证隔离镜像。** 在专用验收机准备已审核的本机镜像 `kline-acceptance:<运行编号>`。为每轮设置唯一的小写 `KLINE_ACCEPTANCE_RUN`，并分别生成两个仅本轮有效的随机值 `KLINE_ACCEPTANCE_PG_TMP`、`KLINE_ACCEPTANCE_REDIS_TMP`，不要用任何现有凭据。先运行：

   ```powershell
   docker compose --project-directory installer -f installer/compose.acceptance.yml --profile checks config --quiet
   ```

   [验收配置](../installer/compose.acceptance.yml) 的两个服务均禁止拉取、无外部网络、不映射端口、不挂宿主目录或已有卷，数据使用 tmpfs。已用 Compose 5.8.1 核对展开配置和缺失测试参数时的拒绝行为。候选服务使用镜像原入口与健康检查，`media-check` 单独核对许可文件、双端入口、原生模块及 MP3/AMR 往返。此清单不适用于生产或持久化。
4. **补齐上线证据。** 本机 Docker Desktop 服务未运行，Linux 引擎不可用；没有自动启动、拉取、构建或推送。仍需在隔离机完成双架构构建，验证基础镜像可取且来源可追溯、FFmpeg 可变安装脚本的来源与完整性、目标编码器可用性、PG 17 及 Redis/Celery 启停、实际镜像健康与上一版切回。另用脱敏副本演练备份恢复和升级回退，按客户 IdP 与 TLS、共享缓存及并发负载验收。通过商业授权预检并完成独立审批前，不作对外交付。
