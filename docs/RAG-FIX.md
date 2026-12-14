# 知识库问答（RAG）本地打通记录

`http://127.0.0.1:18080/chat/b01a63deef30535a` 已验证可正常检索并回答。

## 一、验证样例

文档：`01-kline产品与定价政策.md` / `02-kline售后服务SLA.md` / `03-kline差旅报销制度.md`（各 5 段，共 16 条向量）

提问：`企业版年费多少？首年8.5折后多少钱？`

回答：`企业版年费为 68,000 元/年（含 200 个席位）。企业版首年统一 8.5 折，折后金额为：68,000 × 0.85 = 57,800 元/年。`

## 二、踩到的三个坑（均已修复）

### 1. Celery broker 连到本机 5672

现象：消息 200 但回答为空。

根因：`apps/ops/celery/__init__.py` 把 settings 的 `CELERY_BROKER_URL` 原样塞进 conf（celery 5 只认 `broker_url`），回落到默认 `amqp://guest@localhost:5672`，Windows 下报 `WinError 10061`，`extract_long_term_memory` 直接失败。

修复：显式设置 `app.conf.broker_url` / `app.conf.result_backend`，并支持 `KLINE_TASK_EAGER=1` 同步执行。

### 2. 工作流连线格式

边必须是 LogicFlow 结构，锚点 ID 参与判定（`workflow_manage.py` 的 `get_next_node_list`）：

```json
{"id": "edge-1", "type": "app-edge", "properties": {},
 "sourceNodeId": "start-node", "targetNodeId": "<node>",
 "sourceAnchorId": "start-node_right", "targetAnchorId": "<node>_left"}
```

写成 `source/target` 会导致 `next_node_map` 为空、只跑 start-node。

### 3. 检索节点类型过期 + 发布版本

- 仓库自带的 `apps/application/flow/default_workflow.json` 仍写 `search-dataset-node`，代码里已改名 `search-knowledge-node`（`search_knowledge_node/i_search_knowledge_node.py:70`）。未知类型会让 `get_node()` 返回 `None`，抛出 `AttributeError: 'NoneType' object has no attribute 'get'`。
- 节点参数：`knowledge_id_list`、`knowledge_setting{top_n, similarity, search_mode, max_paragraph_char_number}`、`question_reference_address`、`show_knowledge`、`search_scope_type/source/reference`。
- 对话侧（chat SPA）读的是 **发布版本** `application_version.work_flow`；改完草稿必须调 `PUT /admin/api/workspace/{ws}/application/{id}/publish`，否则前台仍跑旧图（表现为只有「开始」节点、回答「没有查找到相关内容」）。

## 三、复现脚本

| 脚本 | 用途 |
| --- | --- |
| `data/fix_edges.py` | 按 LogicFlow 锚点格式重建边 |
| `data/fix_flow2.py` | 把检索节点改为 `search-knowledge-node` 并写正确参数 |
| `data/publish_app.py` | 发布应用版本 |
| `data/admin_chat4.py` | 管理端直发消息（走草稿版本） |
| `data/chat_shot4.py` | 驱动 chat SPA 提问并截图（`data/chat-final.png`） |
