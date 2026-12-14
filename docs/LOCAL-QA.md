# Kline 本地隔离验收镜像（不用于发布）

这是针对当前 Windows 工作区的增量验收方式，不是 `installer/Dockerfile` 的替代发布流程。仅复用已审核的本机 Linux/amd64 运行时。只有显式准备 OCR 层时，临时容器会向 Debian 官方签名源下载固定版本的公开包。其余构建步骤禁用网络；不下载基础镜像、不改宿主软件、不执行远程安装脚本、不登录注册表、不推送镜像或自动启动服务。没有同一份缓存时应停止，不要按仓库名猜测或替换基座。

## 复核与构建

前置条件：本机 Docker Desktop 的 `desktop-linux` 管道和本地 docker builder 可用，项目已有 Python 3.11、Node 24 与相匹配的 `ui/node_modules`。本工作区验收时缓存标签为 `kline-local:ftixsj55-fix1`，镜像 ID 为 `sha256:311e15a630af9955531564191078499417dc85a76c8cb61ecd4b8ffe4ff0bb8e`。该 ID 固定的是已有应用依赖快照，不是对依赖许可或来源的重新认证。

在原工作区根目录执行：

```powershell
# 默认只读：打印当前 UI 源文件及应用 Python 文件摘要，不访问 Docker。
.\.venv\Scripts\python.exe -I -B installer\build_local_qa.py
# 离线检查本地 OCR 锁定文件和安装脚本，不访问 Docker。
.\.venv\Scripts\python.exe -I -B installer\prepare_local_ocr.py
# 仅在批准从 Debian 官方源下载公开依赖后执行。标准输出只有随机本地标签。
$ocr = .\.venv\Scripts\python.exe -I -B installer\prepare_local_ocr.py --prepare
if ($LASTEXITCODE -ne 0 -or $ocr -notmatch "^kline-ocrqa-[a-f0-9]{12}:local$") { throw "OCR preparation failed" }
# 审查应用源码差异后，串行构建两个前端和本地 kline-ragqa-*:local 镜像。
.\.venv\Scripts\python.exe -I -B installer\build_local_qa.py --build --reviewed-startup --ocr-runtime $ocr
```

`--build` 需要 `--ocr-runtime`。若同机已有审核过的 OCR 层，可以手动设置 `$ocr` 为该层的精确标签，跳过联网步骤。校验清单、安装脚本摘要、父层和层数，确认本机来源后才可使用。低内存机器如仅核验后端，可在最后一条命令末尾添加 `--backend-only`，它不会编译前端，镜像 `kline.local.ui` 及 `kline.local.assets` 明确记为 `cached`，不能用于声明新版 UI 已随镜像交付。

`prepare_local_ocr.py --prepare` 在限额、无宿主挂载、无开放端口的短生命周期容器中，使用 Debian 13 `trixie` 及 `trixie-security` 的签名索引，按 `installer/ocr/trixie-amd64.sha256` 下载 59 个精确版本的二进制包，内存校验完整文件集及 SHA-256 后再断网构建。包括为 `libgomp1` 恢复共享版权文件的 `gcc-14-base`。索引不再提供固定版本、校验失败、清单或脚本变更时，应停下并重新审核，不从其他镜像源猜测替代包，也不跳过签名或哈希检查。标准 `installer/Dockerfile` 则走 `install.sh --signed`，固定六个直接依赖，其传递依赖由受信源解析，不等同于本地 amd64 锁定清单。

本地 OCR 使用 `pdftoppm` 和 `tesseract`。`KLINE_PDF_OCR_ENABLED` 默认开启，`KLINE_PDF_OCR_LANGUAGES` 默认 `eng+chi_sim`；如需繁体应在相应验收环境显式选配 `chi_tra`，安装语言包不等于启用。`KLINE_PDF_OCR_MAX_PAGES` 默认 8、上限 20，`KLINE_PDF_OCR_TIMEOUT_SECONDS` 默认 25、上限 60。`osd` 用于方向检测。请在各目标部署环境中实测识别率、超时及内存，不将 OCR 输出当作无误转录。

`--reviewed-startup` 仅允许复制已核准的 `installer/start-all.sh`（规范化 LF 后核对 SHA-256，镜像中固定为 0500）；不加该参数则沿用已缓存的旧启动脚本。构建命令始终使用当前审查过的工作区文件，不能复现未保留源快照的历史候选。

- 仅接受预期的公开 Vite 环境文件、配置和锁文件。Vite 按管理端、对话端依次写入新临时目录，不改 `ui/dist`、`apps/static` 或冻结工作树。将输出 HTML 仅在临时目录中改名，校验入口及静态、动态分包引用。两次构建前后源码摘要必须相同。
- 每次构建前检查内存，运行中监测可用物理内存和系统提交余量，压力过高时只终止本次创建的 Node 子进程。不要与浏览器验收、向量批处理、类型检查并行运行；保护触发时应分批或换用余量更大的机器，不能关闭用户进程来腾空间。
- Docker 仅接收内存生成的 tar，不接收整个工作区。仅装入审阅过的 Python 文件、临时 UI 产物和显式启用的已核准启动脚本；PDF worker 须匹配锁定哈希。以 `--network=none --pull=false --load` 构建，双端旧产物仅在新镜像层清除。应用目录全部非测试 Python 文件按路径和内容（统一 LF）对比；缺包、残留旧模块、外部扩展或未包含的源码差异均使验收失败。清单更新必须审查路径与来源。
- 真实数据、测试账号、模型密钥、环境配置、数据库目录、挂载盘及日志绝不能加入构建上下文。测试运行应另用全新且带相同所有者标签的专用卷、网络与动态回环端口，不借用现有 PostgreSQL、Redis 或浏览器资料。只在运行时生成一次性随机凭据；不得记录原文。结束后核对标签、精确 ID 和独占挂载关系，逐项移除本次资源，不使用全局清理命令。

## 第一轮：恢复演练与运行基线

本次本地候选 `sha256:6b577de745f4bd850288fe09a912c6d4203bfa9cf29fd51a5547183480cd1df9` 由两个串行 UI 构建和 21 个允许覆盖的 Python 文件生成。镜像内外全部运行 Python 模块指纹一致。验收时用的是以下快照，后续源文件变更不自动获得这份结果：

| 范围 | SHA-256 |
| --- | --- |
| UI 构建输入 | `4b7baa22d3a4ce479529d3e1ac0d8bbf819a372cee40503ff502546afb0859ee` |
| Python 模块 | `d3ec4855f13d9a818f6bb94dd6602ff320f95da46f38ab4b4fd41f831dbcc8b0` |
| 双端静态清单（964 个文件） | `d41e7e6f7f599fc79795423bf746c8eb8b78ff4bf0eda83ea7d3b08a975318cd` |

管理端 446 项、对话端 448 项 Rollup 输出，单次峰值工作集约 3.1 GiB。部署后核对 `admin-B7NTBQ72.js`、`chat-BlkPMYgk.js` 内容与本轮产物一致。Vite 代理回归在 `ui` 下运行 `node --test tests/qa-proxy.test.mjs`：真实 Vite 中间件、合成回环上游；检查空首帧立即送达、中文错误终帧完整和空体 503 透传。两种开发入口均通过（2/2）；此项不是公网代理或付费提供商验收。

**空库启停与恢复演练在任何模型配置或业务语料写入前完成。** 资源上限 1904 MiB、1.5 CPU，单 Web worker；无主机绑定目录，单独 PostgreSQL、Redis、向量模型、唯一数据卷及回环随机端口。先在新容器内将初始库直接流式 `pg_dump | pg_restore` 到另一全新临时库，不生成主机备份文件。两库迁移集合相同（82 项，含 `system_manage.0012`）、public 表 61、索引 423、无效索引 0、三维向量检查通过。恢复库写合成标记，原容器停机退出 0，重新启动后标记仍在，迁移、健康、Redis、任务队列和 worker 心跳复核通过。这不是生产数据、对象存储或大库灾备演练。

本轮实际应用创建时须显式提交开场白参数 `prologue`。后续 `apps/application/serializers/application.py` 的可选字段修复晚于镜像构建；不能用先前的实测结论代替对该修复的镜像验收。

停机时另记录到一次 Celery 收尾阶段依赖 Redis 已离线的异常。后续源码修复先为应用预留 8 秒收尾，再通知数据服务。离线顺序用例由修复前失败改为通过，包含探针失败及早退出状态共 3 项，运行 `.\.venv\Scripts\python.exe -B installer\test_shutdown.py`。该轮仍沿用缓存启动脚本，修正后的真实复演见下一轮。

## 第二轮：最新双端、文档生命周期、PDF、检索与正常停机复演

第一轮临时环境完全回收后，在全新独立卷中运行 `sha256:251c975ecb5c159bd546117e7bc94f45ee9c6c07c27db5a6a0f6b88f2fe70dfa`。额外启用了 `--reviewed-startup`。合并前校验 16 个已知重点模块摘要，覆盖 31 个 Python 模块，并重新核对容器层内所有应用 Python 文件；本轮不配置任何外部生成服务，未复用上轮凭据或数据库。应用的本地向量服务仅使用缓存模型。

| 范围 | SHA-256 |
| --- | --- |
| UI 输入 | `1ead5d298b46ef22594fd990a0804e93aa507790284275597f6662dcf7eb39ab` |
| Python 模块 | `5ab208dc204c274780b706266d3dce13499fb37c1d23211d568a50b9290e07b7` |
| 双端 964 个静态文件清单 | `1b2318895dfc85b9e41e42c1044c700ea509cf1fa34ae0453797df1b3ad9cc1d` |
| 启动脚本（LF） | `cfe23c7a27bf4b047a0e4ca90610e3c524a0449c9c286f66d108723fd0a2eb41` |

- 管理端 `admin-DFHREBOW.js` 和对话端 `chat-Dwn7uDZC.js` 已分别在启动和重启后校验入口哈希，与新建临时构建目录一致。原仓 `ui/dist`、`apps/static` 不是构建输入。
- 首次业务测试之前，独立容器收尾 4.62 秒，退出码 0。再次启动时 82 条迁移记录与执行时间指纹一致；Redis 及 worker 心跳正常，Celery 日志未再发现之前的 Redis 连接异常。此轮验证的是重启持久性，不是再次执行第一轮的备份恢复流程。
- 真实 REST 测试：纯扫描 PDF 返回 `ocr_required`，无多余原件；同名同内容正常 PDF 两份预览只撤销指定的一份，重复撤销无额外删除。另一份成功提交后再次撤销，仍保留 1 文档和 1 已关联原件、无残留待处理预览，下载与原文件逐字节相同。
- 新解析流程另验两份公开 PDF，提交后共 2 篇文档、4 段、27 个 768 维向量，HNSW 有效，下载和原件一致。两份样本不代表所有版式均无误。
- 同一临时实例对 2 个合成知识库执行 124 次串行本地检索，无生成模型调用。次数不是命中率；这项是限定别名规则的功能回归，不代表支持任意语言通用翻译。
- 不提供 `prologue` 的简单应用已在本轮真实创建、发布并回读为空字符串，19 个无生成模型请求通过。与前一轮不同，此测试不涉及外部服务或付费调用。
- 单个 Chrome 使用本轮管理端静态入口，67 项浏览器断言通过；两轮顶栏离开并返回后均未带回已撤销的预览。未在该路径复现组件缓存造成的残留。

**预览清理前提**：所有应用进程和定时任务需要同一个持久、受保护的 `KLINE_SECRET_KEY`。不将实际值写入代码、文档或镜像。仅使用默认随机值重启可能导致既有临时清单的签名不再可验证；此时应保留未能核实的文件，恢复原先的受控配置或逐项人工核对，不能按文件年龄批量删除。定时任务只对超过 24 小时、有本版有效标记且无实际引用的预览执行有界轮转，受运行周期、批量和锁定状态影响，非精确 24 小时删除。

## 第二轮后续：只对本轮专用容器更新检索窗口

原镜像内容没有改变；正常停机后在同一可写容器层只复制以下两个项目文件并重启，未重编 UI。运行中 Python 总指纹变为 `ce4e1048b2008cc1d21e027808b8bb8f7f85f934c13f47b995d738f62a43150f`，与当时工作区一致。两次核验的临时库均为 15 篇文档、41 个段落、87 个向量；重启后队列为 0，worker 心跳正常，未发现任务错误或 OOM。

| 工作区路径 | 原镜像 SHA-256 | 同容器增量验证 SHA-256 |
| --- | --- | --- |
| `apps/knowledge/vector/pg_vector.py` | `a98207a3113bcfa5b990b882952625457716e019ba7941b7a2c985ce6d0797a0` | `d11d064751a1cf11a6331801e28154da765ee99a32415ff02ee07a82326bdf68` |
| `apps/knowledge/vector/retrieval_aliases.py` | `3d5c44bc6dec168ca80c6bee87be6eb71650939285e9b530fd49beb934344e1c` | `19c1b3414c53e4535921a9a46e3d4b664f28e33c8f7cb68f05cde36ed7915351` |

对明确启用别名且匹配规则的查询，将已过阈值的核对窗口限制为 `min(10 × K, 32)`，最终仍按请求的 K 返回。问题样本已用于定位窗口上限，复测同一批只能证明回归，不能当作全新盲测或所有跨语言问题都已解决。以后重新执行构建器会读取新版两文件；不能把第二轮原镜像 ID 当作已包含本增量的发行镜像。

同库完成 86 次只读回放及 48 次开关对照，两库配置均恢复并回读。所有访问结束后核对专用容器、卷、网络、一次性镜像与临时 UI 文件，已精确回收。原有四个运行容器 ID 和映射端口未变。

## 第三轮：本地 OCR 与双事实检索

本轮只验收 Linux/amd64 本地增量运行时，**不是正式基础镜像、完整发行构建或双端静态产物验收**。正式构建基座的获取问题、全新无缓存构建及 ARM64 尚未在此轮重验。

| 范围 | SHA-256 |
| --- | --- |
| Debian 包清单，59 条 | `90ac31e3d7dfdcd63fc795cab6ed3ffc13bdacc0746f366be17e38d397fddd2a` |
| OCR 离线安装脚本，LF | `6e27fc1de8a0b526c287b4a3ea8596d2a9d84c6380211d92dadd1cdb4ba28eae` |
| OCR 临时运行层 | `ab64ce04d417d35acb6766b216245a8e24ea8921f4f9f37050f1491183812824` |
| 本地应用镜像，34 份 Python 源覆盖 | `a626b4546cea10d729615447acce5bb1799956a27b38d96ea8d353a587446a30` |
| 实际运行的全量应用 Python 模块 | `acd309da636273252c0b84820f110da928155c086ca800a895e712a013d30a47` |
| 工作区 UI 源码，非本轮打包产物 | `f1f09e4d0c09f1485b1999e1cc67e006c2e17573bd58ac73f09c633e725cf46a` |

签名仓库实际下载、校验 59 个包后，使用本地、断网的构建步骤安装。实测 [Poppler](https://packages.debian.org/trixie/poppler-utils) `25.03.0-5+deb13u4`、[Tesseract](https://packages.debian.org/trixie/tesseract-ocr) `5.5.0-1+b1`，`eng`、`chi_sim`、`chi_tra` 和 `osd` 语言数据均为 `1:4.1.0-2`。59 项包的 `/usr/share/doc/<包名>/copyright`、共享许可文件和四个语言模型均已在运行层核实。新增复现命令在这次实测之后整理，离线输入和异常包回归 4/4、原部署回归 19/19、Bash 语法与 Ruff 通过；因宿主资源限制，没有再联网完整重跑 `--prepare`。这不是分发许可或对应源审查结论。

本轮独立新卷、环回随机端口、1.5 CPU、1904 MiB 限额。验证健康、82 条迁移、worker 心跳、空队列及本地向量任务，未发生 OOM。真实 NIST 纯扫描件入库 12 段/18 向量，混合 PDF 13 段/26 向量；均完成原件下载字节校验。独立应用证据验收 29/29。镜像继承 `admin-CkQ8fOBv.js` 与 `chat-qF4qBtuj.js`；浏览器在旧管理壳内单独加载本轮编译的上传子页，不能把该验证当成全量静态包已更新。识别结果中的指数、边缘小字及繁简字仍需人工复核。

随后仅修正 `apps/application/chat_pipeline/compound_evidence.py` 与 `apps/knowledge/vector/compound_retrieval.py` 对格式后缀的处理。与实测镜像核对，两个文件以外的 Python 模块一致，修复后指纹 `f676ca2bfe31fee3a1d536b04c24ff107af72d9fab4875ef1a37a4d908262ecd`。受限于宿主可用内存，未将此增量投入运行中实例，A7 仅有离线回归，不能算作实测镜像已通过。停机状态 0、专属容器及临时账号、专属卷、桥接网络和两个一次性镜像标签均已核对并回收。原有四个容器 ID 和端口不变。

## 第四轮：A7、同页混合 OCR 与语言选择

只在独立容器内复验。缓存父层以 `kline-ocrqa-aa056b89da74:local` 解析并核对 SHA-256、Debian 清单和父层结构；未复用任何在线服务的数据或身份。构建器新增 `knowledge/api/document.py`，与 `knowledge/views/document.py`、`knowledge/serializers/document.py` 及两个解析模块一起入镜。清单检查先复现缺项，然后部署测试 19/19、模拟停机 3/3、OCR 工具与校验 7/7 通过，Ruff 通过。

| 验收对象 | SHA-256 |
| --- | --- |
| 既有本机 OCR 运行层 | `134dd4276c7d62a830424754696dd6e45856e6e4bf63b5d8a3d244223b1ca390` |
| 初始测试镜像，35 个 Python 文件增量 | `2dbdb4044277bcef69c98608372f8d72a62c3789c3dcbf022216479d98066132` |
| 启动后容器内全量应用 Python 模块 | `59d7924af5616d79582c5085588c0d3fe0abd0abec5c65cccd83d7e9051c4bc0` |
| A7 检索模块 `compound_retrieval.py` | `422c7d96b2f0d13748641ea608d18c7506e7b923e423fc8a3056135e2b89d49c` |
| A7 证据模块 `compound_evidence.py` | `a93713113c8cc77cb2c8181d3f39f48e223bd289ca7613113afa57ae3c98964b` |
| 工作区 UI 源码，不是全量静态产物 | `112c27eb7ab20027dd37a4d822c973ade1cd8779a0aec4552d749b29ae1b6d14` |

选择 `--backend-only`，镜像中仍为缓存的 `admin-CkQ8fOBv.js`、`chat-qF4qBtuj.js`，当前上传组件单独编译，不代表已生成新版双端正式包。新临时卷及独立网络，仅绑定随机回环端口，不转发数据库、Redis 或推理服务端口。启动前连续三次 Windows 可用内存 ≥3 GiB、提交余量 ≥5 GiB，虚拟机可用 ≥3 GiB，容器限额 1904 MiB、1.5 CPU 且不分配额外交换空间。健康、82 条迁移、worker 心跳和本地向量任务正常。四档 OCR 样本实际提交和检索：22/22 正文锚点，4 段、4 个向量、4 个检索均首位命中。小样本不能代替复杂文档准确率评估。

A7 已在本轮相同资料和原判准下复验通过：启用复合检索后，向量和混合两项的目标段落排名均为第 3、2；应用保留两条正确来源，全文进入提示，对应双证据定位第 2、1。只验证召回和证据，不验证生成回答质量，不回写上一轮盲测成绩。

本轮浏览器在旧管理壳内加载新编译的上传子页。完成上传与刷新回读，随后按内存保护主动退出；不能把这次浏览器结果当作段落手工撤改、下载或双端整包验收。另一路 REST 已核对原件字节。独立系统组完成 8/8 无生成请求，本机没有发起生成。文档识别、证据定位、模型回答质量是三个不同指标。

本轮留出测试后，工作区又仅更新比较问题相关的 `knowledge/vector/compound_retrieval.py`（`c8880c08…`）和 `application/chat_pipeline/compound_evidence.py`（`84b39f23…`）。核对运行镜像与其余工作区模块一致，新指纹 `f10b25d6e600cf65e9e79b8dbb36de06788f2fdaaa445da6d4a0a1e6c7bf0f3c`。停机后 15 次资源检查均未达到上述门槛，因此这两项后续修正只有离线回归，未在本轮 HTTP 服务中生效，不计入本轮实测成绩。临时实例退出码 0，未发生 OOM。已移除专属容器、临时身份、数据卷、网络和单一测试镜像标签，既有 OCR 父层及五个原有服务的容器 ID 和端口均未变。

## 本地低内存完整预览（非生产打包）

这个入口保留原管理端、聊天端 HTML、应用源码、Vue 路由与样式。将 25 个重型依赖入口从本地锁定的 `ui/node_modules` 独立打成 ESM，共享 Vue 运行时。Vite 再分别构建两端；不使用旧前端、CDN 或模拟接口。每阶段均有内存保护。若脚本因资源不足退出，等系统空闲后再试，不停其他应用。不将它替代正式 CI、类型检查或商业发布审核。

```powershell
# 从项目根目录执行；默认仅离线校验脚本与源码摘要，不启动应用或容器。
.\.venv\Scripts\python.exe -I -B installer\build_preview.py
# $ocr 必须指向前文已核验的本机 OCR 层。
.\.venv\Scripts\python.exe -I -B installer\build_preview.py --build --ocr-runtime $ocr
```

在 Windows 上并按当前锁定 Node 24 与项目依赖运行。构建器只在专门新建的临时目录写入产物；1 个 Node 阶段完成后才开始下一个。`installer/preview/verify.mjs` 对生成模块进行链接检查而不执行浏览器业务代码，并核验静态、动态引用及 PDF worker 摘要。最后由既有受限构建器校验整个 Python 快照、创建仅本机可用的新镜像，结束后清理本次临时目录。不会自动启动、改写或替换任何运行实例。

此次实际预览对应以下历史输入与结果。分阶段调用和静态链接实测成功，之后将同一组脚本整理成上述单一入口并验证默认离线检查，未为了复测包装器再建第二份运行实例。

| 项目 | 核验值 |
| --- | --- |
| UI 源码 | `a9a156a36eaa3e9f87c53dd0620de658271658ecc283415fb088a3bd5228b8d9` |
| 应用 Python 模块 | `f10b25d6e600cf65e9e79b8dbb36de06788f2fdaaa445da6d4a0a1e6c7bf0f3c` |
| 双端静态文件，580 + 582 项 | `8e1914d34a0c6033ebfcb1eff39011e68f310099709f27b319bae6c8c197658f` |
| 独立预览镜像 | `sha256:c809b5cd6a47897be6aa8c0964b0cb5402564f05a0a9e3c97845449431e28d5d` |
| 管理端 `admin-BgYhq9jR.js` | 403 项 ESM 链接、279 条动态引用；构建 Node 峰值 1338 MiB |
| 对话端 `chat-BcdZlzQD.js` | 404 项 ESM 链接、284 条动态引用；构建 Node 峰值 1398 MiB |

对话端第一轮因系统提交余量不足自动退出，确认无半成品后，在余量恢复时重新构建成功。实际独立后端通过 82 项迁移记录与健康、worker 心跳核对；7 个 HTML 入口和回退路径、18 个关键 JS 与 worker 静态资源核对通过。真实独立浏览器完成登录、四个创建入口、空知识库创建与计数刷新、双页 OCR 预览与撤销。浏览器清理步骤超时后，按精确身份和空库条件通过 API 删除测试库并复查数量为零。随后停用临时合成管理员，清除其登录文件及本机临时构建目录，不替换旧实例。登录交接或后续变更以实际运行状态为准。

尚需独立完成正式基础镜像获取与干净构建、可靠依赖来源和许可审查、目标平台容量及灾备演练。不可将本地产物推送、公开分发或视为商业审批完成。
