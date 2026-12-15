# 最小调用示例 — scipdf-methods（示意，非正式案例结果）

> 本示例为**合成演示**，用于说明接口与完整流程，不冒充平台固定案例的输出。

## 输入材料（合成）
`config.json`：
```json
{"learning_rate": 0.001, "epochs": 50, "batch_size": 32, "seed": 42, "hidden_dim": 64}
```
`other.yaml`（故意冲突）：`learning_rate: 0.01`
`train.log`：
```
[2026-01-01 10:00:00] start training on Cora v2
[2026-01-01 10:05:00] epoch 50 done, test acc 95.2 %
[2026-01-01 10:06:00] memory peak 1.5 GB
```
`model.py`：`import torch  # torch 2.1.0, python 3.10.12` + `def train/evaluate` + `# run: python train.py --config config.json`
`data.md`：`Cora v2: 2708 nodes, split 60/20/20 (train/val/test), random split with seed 42. Baseline: GCN, same budget.`

## 调用
```bash
# 1) 准备（章节字段 requires_agent，status=partial）
python3 scripts/run_case.py --case /input/case.json --input-dir /input \
  --work /app/work --out /app/output

# 2) Agent 核实参数写 work/params.json，撰写六节章节写 work/chapter.md

# 3) 再次运行自动核验（或单独 verify）
python3 scripts/run_case.py --case /input/case.json --input-dir /input \
  --work /app/work --out /app/output
```

## 准备输出（inventory.json 摘要，示意）
```
params=9 seeds=2 versions=2 datasets=2 steps=5 commands=1 baselines=2
conflicts=1 (learning_rate: 0.001 vs 0.01)
missing_questions=2 (param_conflict + dataset_version 等)
```

## Agent 参数表（work/params.json，示意）
```json
{"params":[
 {"name":"learning_rate","value":0.001,"scope":"train",
  "source":{"file":"config.json","line":1,"quote":"{\"learning_rate\": 0.001, ...}"},
  "status":"confirmed"},
 {"name":"dropout","value":null,"scope":"train",
  "source":{"file":"config.json","line":1,"quote":""},"status":"not_reported"}
]}
```
冲突的 learning_rate 在正文显式呈现两值并标注"待作者确认"，不自行择一。

## 核验输出（verify_report.json summary，示意）
```json
{"issue_count":0,"missing":0,"needs_review":0,"params_confirmed":5,"params_total":6,
 "coverage":{"steps":true,"settings":true,"params":true,"datasets":true,
             "baselines":true,"repro":true,"limitations":true},
 "repro_items":{"seed":true,"versions":true,"commands":true,"data_access":true},
 "pass":true}
```

## 缺陷检出演示（人为篡改后）
- 把正文 95.2 改为 97.8 → `fabricated_number`（材料中无 97.8）。
- 把 not_reported 的 dropout 在正文断言"dropout 为 0.5" → `unconfirmed_param_asserted`。
- 限制节改成"存在一定局限，有待进一步研究" → `limitation_generic`（needs_review）。
- 章节只留"训练 50 epochs" → `coverage_gap`×多类 + `reproducibility_gap` + `limitations_missing`。

## 本地实测
`python3 tests/test_arena05_e2e.py`（仓库根目录）复现上述流程：
要素抽取齐全、冲突与追问生成、忠实章节核验全绿、四类注入缺陷全部捕获，E2E_RESULT: PASS。