# 金融新闻语料 · 检索式接入（受限试点）

2026-10-18 完成。把 Release `finance-corpus-cpt-v1` 的语料以**背景检索**方式接入 OpenViking，
严格按 PR #11 与《外部金融语料库接入》的边界执行：仅作背景线索，不作为事实证据。

## 范围与样本

| 项 | 值 |
|---|---|
| 样本 | train 文件每 665 条取 1 条，共 **1000 条**（时间跨度 2008-06 → 2024-12，202 家媒体） |
| 样本文件 | `data/corpus-kb/eval-finance-cpt-sample-1000.jsonl.gz` |
| 项目命名空间 | `eval-finance-cpt`（eval-* 隔离，非生产） |
| 角色/类别 | development / news_sentiment |
| 语料版本 | finance-corpus-cpt-v1 @ 558891a9acb2b56fa3d85f1820724dc515ad2fd9 |
| KB 目录 | `data/corpus-kb/eval-finance-cpt`（markdown/ + kb_index.jsonl + ingest_manifest.json） |
| 规模 | 1000 篇 → 1595 个索引块 |

## 每条记录的溯源字段（PR#11 要求）

`corpus_source / corpus_category / corpus_role / corpus_language / external_id / record_sha256 / corpus_date / corpus_media / corpus_year / corpus_revision / corpus_imported_at_utc / corpus_chunk_index`。
检索回读的证据只来自本地 `kb_index.jsonl`，不采用服务端生成的摘要或记忆。

## 本次代码改动

1. `pdfparse/src/yjparse/corpus.py`：导入时补充溯源字段（媒体/日期/年份/版本/导入时间/分块序号），
   新增 `corpus_revision` 参数；均为增量字段，不影响既有 KB 契约与下游消费方。
2. `pdfparse/src/yjparse/cli.py`：`import-corpus` 新增 `--corpus-revision` 参数。
3. `pdfparse/src/yjparse/openviking.py`：入库请求改传**空 reason**。原因：OpenViking 0.4.23
   收到非空 reason 会走“资源原因记忆”会话提交，需要已配置的 VLM/LLM（本地未配置且不应外呼），
   否则任务失败（`OpenAIError: api_key ...`）。空 reason 时服务端跳过该步骤，纯本地 embedding 入库。
4. `config/financial_corpus_catalog.json`：`peopletech-financial-cpt-v1` 增加 `retrieval` 字段记录试点。

测试：`pdfparse.tests.test_corpus` + `pdfparse.tests.test_openviking` 共 40 项通过。

## 运行方式（复现）

```powershell
# 前置：OpenViking 与本地 embedding 已在 127.0.0.1:1933 / 1934 运行
# （pdfparse/deploy/start-local-openviking.ps1；本机数据在 data/local-openviking）

$env:PYTHONPATH = 'pdfparse/src'
.venv-openviking\Scripts\python.exe -m yjparse import-corpus `
  --input data\corpus-kb\eval-finance-cpt-sample-1000.jsonl.gz `
  --kb data\corpus-kb\eval-finance-cpt `
  --source-id peopletech-financial-cpt-v1 `
  --category news_sentiment --role development `
  --project eval-finance-cpt --language zh `
  --corpus-revision 'finance-corpus-cpt-v1 @ 558891a9acb2b56fa3d85f1820724dc515ad2fd9' `
  --allow-evaluation

$env:PYTHONPATH = 'factcheck/src;pdfparse/src;.'
.venv-openviking\Scripts\python.exe -m yjcheck kb ingest --directory data\corpus-kb\eval-finance-cpt
.venv-openviking\Scripts\python.exe -m yjcheck kb search --directory data\corpus-kb\eval-finance-cpt --query '上市公司并购重组'
```

## 边界（必须遵守）

- 命中新闻是**候选背景线索**：只能提供术语、脉络与查找方向，不能替代公告/财报原文，
  不能单独升级 `confirmed_error`。
- 该语料只导入 eval-* 命名空间，训练/验证划分未破坏（样本取自 train，val 保持纯净）。
- 全量 70 万篇入库需要单独的容量与长文档覆盖评估；本试点是有界验证。
- OpenViking 工作区曾在试点中重置（旧冒烟数据被清空），`data/local-openviking/smoke-kb*` 下的
  历史 binding 文件已过期，仅作记录。
