# 方法与数据协议 — scipdf-methods

## 设计立场
确定性脚本做"要素抽取、参数对齐、冲突/缺口检测、核验"，LLM Agent 做"章节撰写"本身。
脚本不调用模型、不联网、不预置答案；所有正式案例内容由平台在运行时提供。

## 数据流
```
/input/case.json + 材料(config/log/code/csv/md/tex/pdf)
  → prepare: inventory.json (params/seeds/versions/datasets/steps/commands/baselines,
             每条 file:line:quote 锚点; conflicts; missing_questions)
             methods_plan.md (六类骨架+候选表+冲突警示+追问清单+产出约定)
  → Agent: 核实参数 → work/params.json (status: confirmed/not_reported/needs_author)
           撰写章节 → work/chapter.md (+可选 work/elements.json)
  → verify: verify_report.json (数值回溯/引文保真/覆盖/复现/限制具体性)
  → /app/output/result.json (全部 output_contract 字段+诚实状态)
```

## 要素数据结构（inventory.json）
```json
{"schema":"scipdf-methods/v1","case_id":"...",
 "inventory":{
   "params":[{"name":"learning_rate","value":"0.001","unit":null,"scope":null,
              "source":{"file":"config.json","line":1,"quote":"..."}}],
   "seeds":[...],"versions":[...],
   "datasets":[{"name":"Cora","version":"2","split":"60/20/20","source":{...}}],
   "steps":[{"kind":"log_event|code_function","order":1,"text":"...","source":{...}}],
   "commands":[{"text":"python train.py ...","source":{...}}],
   "baselines":[{"name":"GCN","source":{...}}]},
 "conflicts":[{"name":"learning_rate","values":["0.001","0.01"],"sources":[...]}],
 "missing_questions":[{"gap":"param_conflict","param":"...","question":"..."}]}
```

## 参数表结构（work/params.json）
```json
{"params":[{"name":"learning_rate","value":0.001,"unit":null,"scope":"train",
  "source":{"file":"config.json","line":1,"quote":"\"learning_rate\": 0.001, ..."},
  "status":"confirmed"}]}
```
- `status` 三态：`confirmed`（引文真实且含该值）/ `not_reported`（材料未报告）/
  `needs_author`（冲突或存疑）。非法状态报 `param_status_invalid`。
- `scope`：train/val/test/env 等作用对象；缺失以 `param_scope_missing` 提示确认条件不串台。
- quote 必须逐字（空白归一后）存在于源文件，否则 `source_quote_mismatch`。

## 核验不变量（verify）
| 检查 | 触发条件 | issue 类型 |
|---|---|---|
| 数值回溯 | 正文数值在全部材料中不存在 | fabricated_number |
| 引文保真 | confirmed 参数 quote 不在源文件 | source_quote_mismatch |
| 取值保真 | value 不在其 quote 中 | param_value_not_in_quote |
| 来源合法 | source.file 不在材料清单 | param_source_unknown |
| 状态合法 | status 不在三态词表 | param_status_invalid |
| 未确认不断言 | not_reported/needs_author 的值被正文断言 | unconfirmed_param_asserted |
| 六类覆盖 | steps/settings/params/datasets/baselines/repro/limitations 缺类 | coverage_gap |
| 复现清单 | seed/versions/commands/data_access 缺项 | reproducibility_gap |
| 限制存在 | 无限制节内容 | limitations_missing |
| 限制具体 | 套话且无具体条件 | limitation_generic (needs_review) |
| 限制具体 | 无条件/数字 | limitation_unspecific (needs_review) |
| 作用对象 | confirmed 参数缺 scope | param_scope_missing (needs_review) |
| 冲突呈现 | 冲突参数未在正文提及 | conflict_not_surfaced (needs_review) |

`summary.pass = 无 missing 且无 fabricated_number/source_quote_mismatch`。

## 数值守恒口径
- `numbers_in()` 提取 `\d+(?:\.\d+)*`（完整版本号如 3.10.12 不被拆散），
  忽略 markdown 标题行与方括号引用 `[12]`。
- **存在性**比对：正文每个不同数值须在材料数值集合中出现；同一事实多处提及合法。
  材料中不存在的数字（如把 95.2 改成 97.8）判为编造。
- 不判断数值语义角色（训练/测试规模互换需 Agent/人工把关），以 scope 提示兜底。

## 缺口追问（说得住）
`build_missing_questions()` 逐项生成作者确认问题：缺 seed/版本/命令/数据集/
数据集版本/划分/基线、参数冲突、不可读材料。追问清单进入 `methods_plan.md`、
`result.json` 的 `missing_questions` 字段与 `uncertainty`，不静默丢弃。

## 诚实契约
- 不发明内容；未映射契约字段 → `{"status":"requires_agent","instruction":...}`。
- 每个抽取值带 file:line:quote 锚点；PDF 材料另带 page/bbox（scipdf_core）。
- 解析失败/读不出在 status+uncertainty 如实说明；不伪造版本、不补造数值。
- 示例输出标明为示例，不冒充正式案例结果；不预填评测分数。