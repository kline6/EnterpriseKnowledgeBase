# Kline 小型公开资料检索验证

只导入 `documents/*.md`，不要将本说明或 `answers.json` 导入知识库、拼进提示或作为关联问题。三个文件均为 UTF-8，每份两个 `##` 主题。2026-12-12 核对了下列官方资料，只选取事实，翻译、改写或重排为表格；问题是针对这些事实另拟的测试用语，不是用户历史会话。没有收录网页脚本、图片或完整原文，也不需要在测试时访问网络来获取语料。

## 证据索引

| 题号 | 来源与定位 | 应核对的关系 |
| --- | --- | --- |
| 1、2 | NASA [Voyager Fact Sheet](https://science.nasa.gov/mission/voyager/fact-sheet/) 的发射和土星飞掠时间 | 2 号先于 1 号发射；`Voyager-2` 与空格写法指向同一对象，飞掠不是发射。 |
| 3、4 | NASA [Voyager Fast Facts](https://science.nasa.gov/mission/voyager/fast-facts/) 的终止激波和星际空间条目 | 英文原资料的两组日期和两个距离不可互换。第 4 题用中文检索英文段，单独报告跨语言表现。 |
| 5 | NIST [Metric (SI) Prefixes](https://www.nist.gov/pml/owm/metric-si-prefixes)，Prefix Progress 表 | 按年份分别匹配扩增后的总量，不能把增量或者年份里的数字当作答案。 |
| 6 | NIST [Handbook 44 (2026)，附录 C 第 C-3 页](https://www.nist.gov/system/files/documents/2025/12/30/appc-26-HB44-20251222.pdf#page=3) | 小写符号、指数负号与行名应一致。此处是从 PDF 核对后重排的 Markdown 表，并未测试 PDF 解析器。 |
| 7 | [美国国家公园管理局的黄石公园历史](https://home.nps.gov/yell/learn/historyculture/yellowstoneestablishment.htm)，**不在库内** | 在仅凭本库作答的前提下，应明确资料不足。不以模型凭记忆给出的答案或引用无关段落为通过。 |

## 如何判读

- 分段时先核对每个主题的首尾事实与来源，记录实际段数与重复情况；表格若被拆分，应检查列头与数据行能否关联。不要把导入请求成功等同于已完成索引。
- 按命中测试流程分别记录全文、向量和混合检索的模型、阈值及 Top K。对前六题按“文件名一致且同一结果包含全部期望片段”计算 Hit@1 和 Hit@3；若有分段变换，单列解释。第七题单列无关召回和拒答，不能计入正例分母。只有六个目标段时，Top K 覆盖全库不能说明排序有效。
- 检查生成的事实、对应证据、引文归属和纠错，不仅靠字符串相等。日期可以等价表示，AU 可以译为天文单位；`q` 必须是独立符号，不能仅匹配到 `quecto` 的首字母。列出正确数值却归错对象或同时给出矛盾答案也算失败。
- 评估方法参考 [Microsoft Foundry](https://learn.microsoft.com/en-us/azure/foundry/concepts/evaluation-evaluators/rag-evaluators) 与 [Amazon Bedrock](https://docs.aws.amazon.com/bedrock/latest/userguide/knowledge-base-evaluation-metrics.html) 对检索、证据覆盖和回答忠实性的区分。本小样本用于排查流程与回归，不代表大规模质量或性能；无需调用上述服务。

## 回归检查建议

以下为流程复验建议，仅在隔离测试环境使用本语料。

1. 分段规则：把两个主题正文逐行写入临时文本，比较所选换行规则的预览与实际入库边界。
2. 标题与发布：在内存副本把第二个主题标题改成首段已出现的写法，核对首段后半部未丢；在一次性应用里分别用旅行者和国际单位制两个测试库，对照仅改草稿前后的发布版检索结果。
3. 分词与排序：对比加减礼貌词、连字符与同义词后的排名变化，不把对分词逻辑的猜测当成结论。
