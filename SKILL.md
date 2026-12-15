---
name: scipdf-methods
description: >-
  Evidence-anchored methods & experiments chapter writing skill. Extracts
  element candidates (steps, settings, params, datasets, baselines, commands,
  seeds, versions) from real config/log/code/data materials with file:line:quote
  anchors, detects cross-source parameter conflicts, generates an explicit
  author-question list for every gap, and mechanically verifies the agent's
  chapter for numeric traceability (no fabricated values), source-quote
  fidelity, six-class element coverage, reproduction checklist completeness
  and limitation specificity. Use when turning scattered experiment records
  into an executable methods chapter where every number must trace back to
  config files, logs or code, and unconfirmed items must be surfaced for the
  author instead of silently filled in.
---

# scipdf-methods — 方法与实验章节写作（要素抽取 · 参数对齐 · 缺口追问 · 数值守恒）

把散落的实验材料（配置、日志、代码、数据说明、论文 PDF）整理成**可执行、可回溯的
方法与实验章节**。确定性脚本负责"抽取要素、对齐数值、检测冲突与缺口、核验"，
LLM Agent 负责"撰写章节"本身；两者分工保证题目要求的四个性质：
**写得全、写得准、做得着、说得住**。

## 何时触发
- 需要把零散实验记录整理成有序、可执行的方法步骤（每步输入/操作/输出/判断条件）。
- 需要分开描述训练/验证/测试流程，写清硬件、软件版本、环境、随机种子与重复次数。
- 需要生成带名称/取值/单位/作用对象/来源的参数表，并把正文数值与表格对齐。
- 需要说明数据集名称、版本、规模、预处理、划分比例与随机方式。
- 需要写清基线对象及版本、对照是否同预算、指标与统计方式。
- 需要复现清单（代码版本/环境/命令/数据获取）与落到具体失效场景的限制条件。
- **不触发**：无材料支撑的凭空写作、纯内容问答——不编造材料外事实。

## 输入
- `/input/case.json`：含 `case_id`、任务说明、`output_contract` 字段、材料引用。
- `/input/` 下实际材料：`.json/.yaml/.ini/.toml` 配置、`.log` 日志、`.py/.sh` 代码、
  `.csv` 数据、`.md/.txt/.tex` 说明、`.pdf` 论文（版面解析）。
- `task.md` 与 `case.json` 不作为科学材料参与抽取（避免题面文字污染数值底稿）。

## 输出（写入 `/app/output/`）
- `result.json`：全部 `output_contract` 字段 + `case_id` + 诚实 `status`/`sources`/
  `uncertainty`/`change_log`。章节未写时相关字段标 `requires_agent`。
- `inventory.json`：确定性要素清单（params/seeds/versions/datasets/steps/commands/baselines，
  每条带 file:line:quote 锚点）+ 冲突列表 + 缺口追问清单。
- `methods_plan.md`：六类要素骨架 + 材料清单 + 参数候选表 + 冲突警示 + 追问清单 + Agent 产出约定。
- `verify_report.json`：数值回溯、引文保真、参数状态、六类覆盖、复现清单、限制具体性核验。
- `chapter.md`：可继续编辑的章节稿（Agent 产出后原样保留）。

## 调用流程（Agent 按此执行）
1. **准备**：`python3 scripts/run_case.py --case /input/case.json --input-dir /input
   --work /app/work --out /app/output`
   生成 `inventory.json` 与 `methods_plan.md`。此时章节字段标 `requires_agent`，`status=partial`。
2. **核实参数**：Agent 逐条核对参数候选的 source quote，写 `/app/work/params.json`：
   `{"params":[{name,value,unit,scope,source:{file,line,quote},status}]}`。
   `status` ∈ `confirmed`（引文真实且含该值）/ `not_reported`（材料未报告）/
   `needs_author`（冲突或存疑，交作者确认）。quote 必须逐字存在于源文件。
   **冲突参数不得自行择一断言**；在正文中显式呈现冲突并列入追问。
3. **撰写章节**：Agent 按 `methods_plan.md` 写 `/app/work/chapter.md`，六节齐全
   （方法步骤/实验设置/参数/数据集与划分/对照实验/复现与限制）。
   **每个数值必须来自材料**（脚本按"数值存在性"回扫，材料中不存在的数字判为编造）；
   未确认参数不得断言为事实；限制条件落到具体失效场景（条件/阈值/范围），不写套话。
   可选 `/app/work/elements.json`：六类要素逐条 `{text, source}`，供更精确的覆盖核验。
4. **核验**：再次运行 `run_case.py`（检测到 chapter.md 即自动核验），或
   `python3 scripts/methods_core.py verify --chapter /app/work/chapter.md
   --params /app/work/params.json --inventory /app/work/inventory.json
   --input-dir /input --out /app/output/verify_report.json`。
   `summary.pass` 为真表示无缺失级缺陷；否则按 `issues` 修订后重核。
5. **交付**：`result.json` 汇总章节、参数表、事实与来源映射、追问清单、复现清单、
   版本与边界、核验报告与不确定性。

## 关键方法
- **要素抽取**：`extract_params()` 键值对（JSON/YAML/INI 风格）带 file:line:quote；
  `extract_seeds/versions/datasets/steps/commands/baselines()` 分别覆盖种子、库版本、
  数据集名/版本/划分、日志时间线与代码函数序、可执行命令、基线对象。
- **冲突检测**：`detect_conflicts()` 同名参数跨材料取值不一致 → 冲突列表 + 追问，
  不自行择一（写得准）。
- **缺口追问**：`build_missing_questions()` 对缺 seed/版本/命令/数据集/版本/划分/基线、
  参数冲突、不可读材料逐项生成作者确认问题（说得住）。
- **数值守恒**：`numbers_in()` 提取正文数值（忽略标题行与方括号引用），
  与全部材料数值做**存在性**比对；材料中不存在的数字报 `fabricated_number`。
  同一事实多处提及合法（存在性而非次数），防止误伤。
- **引文保真**：confirmed 参数的 quote 必须逐字存在于源文件且含该值，
  否则报 `source_quote_mismatch` / `param_value_not_in_quote`。
- **未确认不断言**：`not_reported/needs_author` 参数的值若在正文以"name 为/=: value"
  形式断言，报 `unconfirmed_param_asserted`。
- **覆盖与复现**：六类要素按 elements.json 或章节标题检测；复现清单查
  seed/版本/命令/数据获取四项，缺项报 `reproducibility_gap`。
- **限制具体性**：套话（"存在一定局限/有待进一步研究"等）且无具体条件 →
  `limitation_generic` 提示；无具体条件/数字 → `limitation_unspecific` 提示。

## 异常与诚实处理
- 无材料/解析失败：`status=failed`，`uncertainty` 记 `material_missing`。
- 材料不可读：逐文件记 `unreadable` 并生成追问，不猜测内容。
- PDF 扫描件无文字层：走 OCR（scipdf_core）；仍读不出如实标注。
- 未写章节：相关字段标 `requires_agent` 给确切指令，不预填答案。
- 参数冲突/版本不明/缺口：全部进追问清单与 `uncertainty`，交作者确认。
- 核验为启发式：语义级条件串台、隐喻性套话可能漏检，以 `needs_review` 提示人工复核。

## 依赖与限制
- Python 3 标准库；PDF 解析需 `pymupdf`（可选 `tesseract` OCR）。无网络、无模型调用。
- 数值存在性核验不判断数值的语义角色（如把训练集规模误写为测试集规模需人工/Agent 把关）；
  scope 缺失以 `param_scope_missing` 提示。
- 要素抽取为模式匹配，非穷尽；非常规格式材料可能漏抽，以追问清单兜底。
- 章节语义质量最终由 Agent 与人工把关；脚本只保证可机械核验的不变量。

## 自查
`python3 scripts/methods_core.py selftest`（21 项断言：要素抽取、冲突检测、追问生成、
忠实章节通过、编造数值/引文不符/取值不符/未确认断言/覆盖缺口/复现缺口/套话限制检出）。