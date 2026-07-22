# 连接 DGX Spark 前后的部署说明

本项目已完成 Spark 连接前的代码、数据边界、模型适配器、部署文件和演示数据。上机后只需验证本地模型端点与性能。

## 1. 先运行无模型基线

```bash
python3 --version
./run.sh
curl http://127.0.0.1:8501/api/health
```

打开 `http://127.0.0.1:8501`，确认总览、监管问答、主题地图、文件总账和证据治理页面可用。

## 2. 导入本地资料

以下文件路径仅为示例，请替换为部署设备上的实际路径：

```bash
python3 scripts/build_index.py \
  --catalog "/path/to/regulatory_catalog.xlsx" \
  --handbook "/path/to/regulatory_handbook.docx"
```

检查：

```bash
python3 scripts/check_data.py
```

检查脚本用于验证数据库结构和索引可用性。

## 3. 启动 Spark 本地模型服务

推荐使用 Ollama 在 Spark 本机运行 `qwen3.6:35b-a3b`。模型下载由部署者在 Spark 上执行，不需要把模型权重提交到 GitHub。

```bash
ollama pull qwen3.6:35b-a3b
./run.sh
```

`run.sh` 检测到模型后，会自动连接 Ollama 的 OpenAI 兼容接口 `http://127.0.0.1:11434/v1`。如果改用其他 OpenAI 兼容服务，请参照 `.env.example` 覆盖 `REGMAP_MODEL_*` 环境变量。不要把私有文档发送到公网 API。

## 4. Spark 演示验收

- 总览右下角从“可复验证据模式”变为“Spark 本地模型已连接”；
- 同一问题的 Requirement、证据卡、状态检查不因模型切换而改变；
- 模型只润色摘要，不补造条款；
- 停止模型服务后，RegMap 自动回退为可复验证据模式；
- 演示期间不显示密钥、终端环境变量或私有文件路径。

## 5. 可选容器方式

```bash
docker build -t regmap:0.1 .
docker compose -f compose.spark.yml up --build
```

`compose.spark.yml` 使用 host 网络以访问本机模型端点，适用于 Linux/DGX Spark。
