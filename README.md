# RegMap | 非银支付监管要求地图

RegMap 是 PayScope 的监管证据检索与整理工具。系统将监管文件整理为结构化 Requirement，并记录适用范围、落实措施、证据位置、文件状态和待核验事项。

本项目用于监管研究和合规工作辅助，不构成法律意见。样例资料的基准日期为 2024-07-29，相关记录统一标记为 `PENDING_VERIFICATION`，需通过官方来源复核现行状态。

## 五分钟体验

项目只依赖 Python 3.11+ 标准库。

Windows：

```powershell
./run.ps1
```

Linux / DGX Spark：

```bash
chmod +x run.sh
./run.sh
```

浏览器访问 `http://127.0.0.1:8501`。

首次运行自动加载脱敏样例：18 个监管主题、10 项特约商户管理候选要求和 14 条文件元数据。

## 导入本地资料

以下命令展示本地文件导入方式。请将示例路径替换为实际文件路径：

```powershell
python scripts/build_index.py `
  --catalog "D:/your-data/regulatory_catalog.xlsx" `
  --handbook "D:/your-data/regulatory_handbook.docx"
```

脚本读取目录与正文内容，并生成本地索引 `var/regmap.db`。该文件已被 `.gitignore` 排除。

## 核心演示任务

输入：

> 支付机构对特约商户需要开展哪些持续管理？

系统依次运行：

```text
Planner
  -> Requirement Retriever
-> Qualifier / Scope qualification
  -> Evidence Retriever
-> Verifier / Evidence verification
  -> Deliverer
```

输出包括：

- 回答截至日期和知识快照；
- 候选 Requirement 与结构化落实措施；
- 文件、章节、段落、证据等级和状态；
- 未核验证据数量与过度结论抑制结果；
- 可下载的 Markdown 监管研究报告。

## 连接 DGX Spark 本地模型

RegMap 内置基于结构化 Requirement 和证据卡的摘要功能。DGX Spark 可通过 Ollama 运行 `qwen3.6:35b-a3b`：

```bash
ollama pull qwen3.6:35b-a3b
./run.sh
```

`run.sh` 会在检测到该模型后自动连接 `http://127.0.0.1:11434/v1`。如需改接 vLLM、SGLang、NIM 或其他 OpenAI 兼容服务，可通过 `.env.example` 中的三个 `REGMAP_MODEL_*` 环境变量覆盖默认配置。

模型用于生成结论摘要。Requirement、证据卡、状态检查和人工复核要求由规则引擎生成。详见 [Spark 部署说明](docs/SPARK_DEPLOYMENT.md)。

## API

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/health` | 健康检查 |
| GET | `/api/summary` | 数据和运行模式摘要 |
| GET | `/api/topics` | 监管主题地图 |
| GET | `/api/requirements?topic=MERCHANT` | 结构化监管要求 |
| GET | `/api/documents?query=收单` | 文件总账检索 |
| POST | `/api/query` | 运行证据流水线 |
| POST | `/api/report` | 导出 Markdown 报告 |

`POST /api/query` 示例请求：

```json
{"question":"支付机构对特约商户需要开展哪些持续管理？"}
```

## 数据模型

V0.1 实现了项目最小链路：

```text
Document -> Paragraph Evidence
Topic -> Requirement -> Control
Question -> Requirement -> Evidence -> Verifier Checks
```

后续数据模型：

```text
Source Asset
  -> Document -> Document Version
  -> Clause -> Clause Version
-> Requirement -> Qualification -> Control
  -> Review Log
```

数据模型见 [技术架构](docs/ARCHITECTURE.md)。

## 项目结构

```text
RegMap/
├─ app.py                     # 入口
├─ regmap/                    # API、索引、检索、智能体与模型适配
├─ web/                       # 零依赖前端工作台
├─ data/sample/               # 可公开的脱敏样板
├─ scripts/build_index.py     # 本地资料导入
├─ scripts/check_data.py      # 数据与安全闸门检查
├─ tests/                     # 单元与端到端测试
├─ docs/                      # 架构与 Spark 部署说明
└─ var/                       # 运行时数据库，不进入 Git
```

## 验证

```bash
python -m unittest discover -s tests -v
python scripts/check_data.py
```

## NVIDIA / DGX Spark 适配

- OpenAI 兼容接口可接入 Spark 本地推理服务；
- 导入文件和 SQLite 索引保存在部署设备；
- 模型仅处理综合表达，事实与状态由结构化引擎约束；
- 后续可替换为 NVIDIA NIM / NeMo Retriever / TensorRT-LLM，而不改变前端与数据治理层；
- `Dockerfile` 和 `compose.spark.yml` 提供可复现入口。

## 当前限制

- 未联网核验 2024-07-29 后的新增、修订与废止关系；
- 示例证据当前定位到段落；
- 模型连接需在 DGX Spark 上配置后验证。

## License

Apache-2.0。监管文件和第三方资料保留其原始权利与使用限制。
