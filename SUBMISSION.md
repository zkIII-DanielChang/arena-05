# SUBMISSION — 写作09｜方法与实验章节写作（scipdf-methods）

## 好任务：解决什么真实问题
方法与实验章节的高频失败不是"写不通顺"，而是**写不可信**：为了段落顺畅补出材料里
没有的数值；参数在 config 与日志之间取值冲突却被悄悄择一；训练/验证/测试条件串台；
数据集版本与划分含混导致复现失败；随机种子、环境版本、命令缺失让读者无法复做；
限制条件写成"存在一定局限、有待进一步研究"的套话，不指向任何具体失效场景；
材料缺口被静默跳过而不是交作者确认。本题值得做，是因为它把"章节质量"从主观可读性，
拉回到**可机械核验的不变量**：写得全、写得准、做得着、说得住。

## 好作品：方案怎么用
`scipdf-methods` 把章节写作拆成"确定性脚手架 + Agent 撰写"两层：
- **确定性层**（`methods_core.py` + `scipdf_core.py` + `caseio.py`）：
  读取 config/log/code/csv/md/pdf 材料 → 抽取七类要素候选（params/seeds/versions/
  datasets/steps/commands/baselines，每条带 file:line:quote 锚点）→ 跨源参数冲突检测 →
  逐项缺口追问清单 → 六类要素骨架与参数候选表（methods_plan.md）→
  章节核验（数值存在性回溯、引文逐字保真、取值保真、参数三态、未确认不断言、
  六类覆盖、复现清单四项、限制具体性）。
- **Agent 层**：核实参数写 params.json（confirmed/not_reported/needs_author），
  按骨架撰写六节章节，每个数值来自材料，冲突显式呈现交作者确认，限制落到具体失效场景。
- **入口**：`scripts/run_case.py` 读 `/input/case.json`，映射全部 `output_contract` 字段，
  写 `/app/output/result.json` + `verify_report.json` + `chapter.md` + `inventory.json`。
  未写章节诚实标 `requires_agent`；读不出标 `unreadable`；缺口进追问清单。

输入输出、调用步骤、参数表格式、锚点约定、三态标注规则、限制与自查见 `SKILL.md` 与
`references/method.md`；最小调用示例见 `examples/minimal.md`（标明为示例）。

关键流程：prepare（抽取+冲突+追问+骨架）→ 核实参数 → 撰写章节 → verify（自检）→ 交付。
适用条件：有真实 config/log/code/数据说明材料、需数值可回溯且缺口须交作者确认的方法章节写作。

## 好效果：有无对比，效果如何
- **本地自测**：`methods_core.py selftest` 21/21 通过（要素抽取、冲突检测、追问生成、
  忠实章节通过、编造数值/引文不符/取值不符/未确认断言/覆盖缺口/复现缺口/套话限制检出）。
- **端到端实测**（合成 config+log+code+data 材料，标明为示例）：抽取 params=9、
  datasets=2、steps=5、commands=1、baselines=2；检出 learning_rate 跨源冲突（0.001 vs 0.01）
  并生成追问；忠实章节核验 `summary.pass=true`（六类覆盖全真、复现四项全真、0 缺陷）；
  人为篡改后准确报出 `fabricated_number`（95.2→97.8）、`unconfirmed_param_asserted`
  （dropout 未确认却断言）、`limitation_generic`（套话限制）；残章报出
  `coverage_gap`+`reproducibility_gap`+`limitations_missing`。
  这证明 Skill 提供了基础 Agent 不具备的**机械自检能力**：能定位编造数值、未确认断言与缺口。
- **与基础 Agent 的公平对照**：由平台在 3 个固定案例上以相同材料、模型与预算运行
  基础 Agent 与 Skill Agent 对照生成；本作品不预填、不伪造评测分数。
  正式案例得分以平台对照记录与复核为准。

## 诚实与边界
- 数值核验为存在性比对，不判断语义角色（训练/测试规模互换需 Agent/人工把关），以 scope 提示兜底。
- 要素抽取为模式匹配，非常规格式可能漏抽，以追问清单兜底。
- 语义级条件串台、隐喻性套话可能漏检，以 `needs_review` 提示人工复核。
- 材料缺失、不可读、参数冲突、版本不明等，均在 `status`/`uncertainty`/追问清单中如实说明，
  不猜测补齐、不补造数值、不伪造版本。

## 资源清单
- `SKILL.md`（用途/触发/输入输出/流程/异常/限制/自查）
- `scripts/methods_core.py`、`scripts/run_case.py`、`scripts/caseio.py`、`scripts/scipdf_core.py`
- `references/method.md`（方法与数据协议）
- `examples/minimal.md`（最小调用示例，标明为示例）
- 依赖：Python3 标准库 + pymupdf（PDF）+ 可选 tesseract（OCR）；无网络、无模型调用。