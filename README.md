# scipdf-methods — 方法与实验章节写作 Skill（要素抽取 · 参数对齐 · 缺口追问 · 数值守恒）

把散落的实验材料（配置、日志、代码、数据说明、论文 PDF）整理成**可执行、可回溯的
方法与实验章节**：确定性脚本负责要素抽取、参数对齐、冲突与缺口检测、核验，
LLM Agent 负责章节撰写本身，共同保证 **写得全、写得准、做得着、说得住**。

Agentic Science Playground 题目「写作09｜方法与实验章节写作」（product-arena-05-64faa4a2）参赛作品。

## 仓库内容

| 文件 | 说明 |
|---|---|
| `SKILL.md` | Skill 本体：触发条件、调用流程、输入输出契约、异常处理 |
| `scripts/methods_core.py` | 确定性核心：`prepare` / `verify` / `selftest`（21 项断言） |
| `scripts/run_case.py` | 案例入口：装载材料 → 映射 output_contract → 核验 → 写 result.json |
| `scripts/caseio.py` | 九题共用案例 I/O 底座 |
| `scripts/scipdf_core.py` | PDF 版面解析核心（可选依赖 pymupdf） |
| `references/method.md` | 方法与数据协议、核验不变量清单 |
| `examples/minimal.md` | 最小调用示例（合成演示，已标明为示例） |
| `SUBMISSION.md` | 提交说明与文件清单 |

## 快速开始

```bash
python scripts/methods_core.py selftest   # 21 项合成断言自检
```

完整调用步骤（prepare → 核实参数 → Agent 撰写章节 → verify → result.json）见 `SKILL.md`。

## 依赖

Python 3.10+ 标准库即可运行文本/配置/日志/代码材料；PDF 材料解析另需 `pymupdf`
（OCR 可选 Tesseract）。无网络调用、无模型调用、无预制答案。