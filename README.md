# Alloy Paper Tracker

检索合金设计、机器学习和增材制造方向的论文元数据，把人工筛选后的条目去重并追加到本地 Markdown 周报。需要 Python 3.10 或更新版本，使用标准库。Crossref 检索无需 API 密钥。

## 快速开始

1. 检索候选。可以重复指定 `--query`，日期边界均包含在内，`--limit` 是每个检索式的候选上限。

   ```console
   python paper_tracker.py search --query "titanium alloy machine learning additive manufacturing" --since 2025-01-01 --until 2025-01-31 --limit 20 --output candidates.jsonl
   ```

2. 在 `candidates.jsonl` 中保留经你复核的记录，另存为 `reviewed.jsonl`。每行是一个 JSON 对象。可以根据原文在 `note` 字段记录局限、验证方式或纳入理由。程序只依赖 `title` 与 `doi` 或 `first_author`，其余字段可省略。

3. 先加 `--dry-run` 预览，再去掉该参数写入本地周报。目标文件可以是现有的 UTF-8 Markdown，也可以是新文件。

   ```console
   python paper_tracker.py append --input reviewed.jsonl --report weekly.md --week 2025-02-03 --dry-run
   python paper_tracker.py append --input reviewed.jsonl --report weekly.md --week 2025-02-03
   ```

   对人工筛选后无合格论文的一期，使用空的 `reviewed.jsonl` 并加上 `--empty-reason "本期候选与研究范围不匹配"`。同一日期的零篇记录只追加一次。

## 去重与复核范围

- 优先使用 DOI。搜索阶段合并不同检索式返回的同一 DOI。写入阶段也读取周报现有的 DOI 引用。
- 任一记录缺少 DOI 时，使用规范化的论文标题和第一作者匹配。这一规则覆盖本次输入及工具曾写入的条目。对于旧周报里既没有 DOI、又没有标准标识的条目，请人工比对一次。
- Crossref 提供出版方提交的元数据。筛选相关性、分区和模型验证结果需要人工复核。程序只获取元数据，报告写入本地指定路径。
- 仓库只分发软件和说明。自己的候选文件及周报可保存到本地 `reports/` 目录，`.gitignore` 已忽略该目录和 JSONL 文件。

## 测试与许可证

```console
python -m unittest discover -v
```

MIT。许可范围见 [LICENSE](LICENSE)。元数据接口见 [Crossref REST API](https://www.crossref.org/documentation/retrieve-metadata/rest-api/)。

## English summary

Alloy Paper Tracker is a Python CLI for querying Crossref, reviewing candidate papers locally, and appending deduplicated entries to a Markdown literature report. Use `search` to produce JSONL and `append --dry-run` to preview changes. The repository contains the CLI, documentation, and tests.
