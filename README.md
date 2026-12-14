# Kline · 企业知识库与智能问答

Kline 将文档检索、模型问答和工作流放在一个可自行部署的平台中。团队可以把操作手册、产品资料或内部制度整理成知识库，在发布聊天应用前先检查检索结果和回答依据。

[安装与部署](docs/DEPLOYMENT.md) · [文档识别](docs/PDF-OCR.md) · [问题反馈](https://github.com/kline6/EnterpriseKnowledgeBase/issues) · [安全报告](SECURITY.md)

## 创建第一个知识库

1. 在模型设置中配置嵌入模型和对话模型。先用不含客户数据的小文档做验证。
2. 新建知识库并上传文档，检查分段结果。用文档中已有答案的问题测试召回，确认相关段落能够被找到。
3. 创建对话应用，关联知识库。比较回答和引用原文，再用文档中没有答案的问题检查模型表现。
4. 按团队分配访问权限，确认不同用户能看到的资料范围，再选择独立聊天页面、嵌入式窗口或 API。

## 从源码构建

准备 Git、支持 Linux 容器的 Docker 和 Buildx。在终端运行以下命令。

```bash
git clone https://github.com/kline6/EnterpriseKnowledgeBase.git
cd EnterpriseKnowledgeBase
docker buildx bake --print
docker buildx bake --load
```

第一条 Bake 命令仅查看构建计划。第二条会下载依赖和模型，构建完成后将镜像加载到本机。接下来按[部署指南](docs/DEPLOYMENT.md)挂载数据目录并启动容器，在本机 8080 端口登录，立即更换初始密码。

## 开发与发布

| 模块 | 位置 |
| --- | --- |
| 知识库、分段与检索 | [apps/knowledge](apps/knowledge/) |
| 应用与工作流 | [apps/application](apps/application/) |
| 模型接入 | [apps/models_provider](apps/models_provider/) |
| 管理和聊天界面 | [ui](ui/) |
| 镜像构建 | [installer](installer/) |

源码检查使用 `node scripts/check_release_compliance.mjs`。分发镜像前请阅读[发布材料要求](docs/DEPLOYMENT.md#镜像分发检查)和[验收记录](docs/RELEASE-ACCEPTANCE.md)。[依赖清单](docs/DEPENDENCY-INVENTORY.csv)可用于排查依赖，不能代替最终镜像的软件物料清单。

## 来源与许可

Kline 基于 [MaxKB Community v2](https://github.com/1Panel-dev/MaxKB) 独立修改，采用 [GNU GPL v3](LICENSE)。原项目版权归飞致云 FIT2CLOUD，当前发行版保留 MoneyTrack 署名。感谢 foyou、MelodyYuuka 和 SILK 相关贡献者。上游版本、修改记录与第三方声明见 [NOTICE](NOTICE)。
