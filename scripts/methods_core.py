#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""methods_core.py — deterministic core of the scipdf-methods skill.

Design stance: scripts do extraction / alignment / gap detection / verification;
the LLM agent writes the chapter itself. No model calls, no network, no
prepared answers. Four properties enforced:
  写得全  six element classes covered (steps/settings/params/datasets/baselines/repro+limits)
  写得准  every chapter number traceable to material; param values match quoted sources
  做得着  reproducibility checklist (versions/env/seed/commands/data access)
  说得住  gaps explicitly listed as author questions; unconfirmed params never asserted

Subcommands: prepare / verify / selftest
Schema: scipdf-methods/v1
"""

import argparse
import json
import os
import re
import sys
from collections import Counter, defaultdict

SCHEMA = "scipdf-methods/v1"
TOOL_VERSION = "1.0.0"

# ---------------------------------------------------------------- patterns
NUM_RE = re.compile(r"\d+(?:\.\d+)*")
UNIT_RE = re.compile(
    r"(?:epochs?|iterations?|steps?|batch(?:[_ ]size)?|lr|learning[_ ]rate|"
    r"GB|MB|KB|TB|ms|s\b|sec|seconds?|minutes?|hours?|%|percent|"
    r"GB/s|tokens?|samples?|images?|nodes?|edges?|layers?|heads?|dims?|"
    r"GHz|MHz|cores?|GPUs?|workers?|seeds?)", re.I)
KV_RE = re.compile(
    r"""["']?([A-Za-z_][A-Za-z0-9_\-\.]{1,40})["']?\s*[:=]\s*"""
    r"""["']?(-?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?|[A-Za-z][\w\.\-/]{0,40}|true|false)["']?""")
SEED_RE = re.compile(
    r"""["']?(?:random[_ ]?)?seed["']?\s*[:=]?\s*["']?(\d+)"""
    r"""|随机种子\s*[:：为]?\s*(\d+)""", re.I)
VERSION_RE = re.compile(
    r"(?:python|torch|pytorch|tensorflow|cuda|cudnn|numpy|scipy|transformers|"
    r"dgl|pyg|torch_geometric|sklearn|scikit-learn)[\s=_-]*v?(\d+\.\d+(?:\.\d+)?)", re.I)
CMD_RE = re.compile(
    r"^\s*(?:[#\$>]\s*(?:run\s*[:：]\s*)?)?"
    r"(?:python3?|bash|sh|CUDA_VISIBLE_DEVICES\S*)\s+\S.*$", re.M)
# prose-embedded command (chapter text, not line-anchored)
CMD_PROSE_RE = re.compile(r"(?:python3?|bash|sh)\s+[\w\-./\\]+\.(?:py|sh)\b", re.I)
DATASET_RE = re.compile(
    r"\b(Cora|Citeseer|PubMed|Pubmed|ogbn-[a-z]+|ogbl-[a-z]+|ImageNet|MNIST|CIFAR-?10|"
    r"CIFAR-?100|SQuAD|GLUE|SuperGLUE|WikiText-?\d*|Penn Treebank|PTB|Amazon|Yelp|"
    r"DBLP|ACM|IMDB|Reddit|Flickr|PPI|PROTEINS|NCI1|QM9|ZINC|Chameleon|Squirrel|Actor|"
    r"Texas|Cornell|Wisconsin|Photo|Computers|CS|Physics)\b")
SPLIT_RE = re.compile(
    r"(?:train|training|训练)[^\n]{0,40}?(\d{1,3}(?:\.\d+)?)\s*%|"
    r"(\d{1,3})\s*/\s*(\d{1,3})\s*/\s*(\d{1,3})|"
    r"(?:split|划分|比例)[^\n]{0,60}", re.I)
BASELINE_RE = re.compile(
    r"\b(baseline|baselines|基线|对照|compared (?:with|to)|vs\.?|GCN|GAT|GraphSAGE|"
    r"SGC|APPNP|ResNet|BERT|RoBERTa|LSTM|Transformer|SVM|Random Forest|XGBoost)\b", re.I)
TS_RE = re.compile(r"^\[?(\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}|\d{2}:\d{2}:\d{2})\]?")
DEF_RE = re.compile(r"^\s*def\s+([A-Za-z_]\w*)\s*\(", re.M)
PHASE_WORDS = {"train": re.compile(r"train|训练", re.I),
               "val": re.compile(r"\bval(?:idation)?\b|验证", re.I),
               "test": re.compile(r"\btest(?:ing)?\b|评测|测试", re.I)}
GENERIC_LIMIT_RE = re.compile(
    r"(?:存在一定局限|仍有不足|有待进一步研究|还有提升空间|存在局限性|"
    r"some limitations|room for improvement|future work is needed|limitations exist)", re.I)
CONDITION_RE = re.compile(
    r"(?:当|若|如果|在.{0,20}(?:情况|条件|场景)下|超过|低于|小于|大于|仅适用|失效|"
    r"when\b|if\b|for .{0,30}(?:with|larger|smaller|than)|fails? (?:on|when)|"
    r"only (?:when|for)|degrades?|breaks? down)", re.I)

ELEMENT_CLASSES = ["steps", "settings", "params", "datasets", "baselines", "repro", "limitations"]
ELEMENT_KEYWORDS = {
    "steps": [r"方法步骤", r"实验步骤", r"步骤", r"method(?:s)?\b", r"procedure", r"pipeline", r"workflow"],
    "settings": [r"实验设置", r"设置", r"experimental setup", r"setup", r"implementation details", r"环境"],
    "params": [r"参数", r"超参", r"parameter", r"hyper-?parameter", r"configuration"],
    "datasets": [r"数据集", r"数据划分", r"dataset", r"data\b", r"划分", r"split"],
    "baselines": [r"对照", r"基线", r"baseline", r"comparison", r"对比实验"],
    "repro": [r"复现", r"可复现", r"reproduc", r"replicat", r"命令", r"command"],
    "limitations": [r"限制", r"局限", r"边界", r"limitation", r"失效", r"适用范围"],
}
PARAM_STATUS = ["confirmed", "not_reported", "needs_author"]


def norm_ws(s):
    return re.sub(r"\s+", " ", s or "").strip()


def numbers_in(text):
    """Numeric tokens, ignoring markdown heading lines and bracketed citations."""
    cleaned = []
    for line in (text or "").splitlines():
        if re.match(r"^\s*#{1,6}\s", line):
            continue
        line = re.sub(r"\[\d+(?:\s*,\s*\d+)*\]", " ", line)
        cleaned.append(line)
    return Counter(NUM_RE.findall("\n".join(cleaned)))


def quote_exists(quote, file_text):
    return norm_ws(quote) in norm_ws(file_text)


# ---------------------------------------------------------------- extraction
def extract_params(text, origin):
    """Key=value / key: value candidates with file+line+quote anchors."""
    out = []
    for ln, line in enumerate(text.splitlines(), 1):
        if line.lstrip().startswith("#") and "=" not in line and ":" not in line:
            continue
        for m in KV_RE.finditer(line):
            name, value = m.group(1), m.group(2)
            if name.lower() in ("http", "https", "id", "case_id"):
                continue
            tail = line[m.end():m.end() + 12]
            um = UNIT_RE.match(tail.strip())
            out.append({"name": name, "value": value,
                        "unit": um.group(0) if um else None,
                        "scope": None,
                        "source": {"file": origin, "line": ln,
                                   "quote": line.strip()[:300]}})
    return out


def extract_seeds(text, origin):
    out = []
    for ln, line in enumerate(text.splitlines(), 1):
        for m in SEED_RE.finditer(line):
            v = next(g for g in m.groups() if g)
            out.append({"name": "seed", "value": v, "unit": None, "scope": None,
                        "source": {"file": origin, "line": ln, "quote": line.strip()[:300]}})
    return out


def extract_versions(text, origin):
    out = []
    for ln, line in enumerate(text.splitlines(), 1):
        for m in VERSION_RE.finditer(line):
            lib_m = re.match(r"([A-Za-z_][\w\-]*)", m.group(0))
            out.append({"name": (lib_m.group(1) if lib_m else "library"),
                        "value": m.group(1), "unit": "version", "scope": "env",
                        "source": {"file": origin, "line": ln, "quote": line.strip()[:300]}})
    return out


def extract_datasets(text, origin):
    out = []
    for ln, line in enumerate(text.splitlines(), 1):
        for m in DATASET_RE.finditer(line):
            entry = {"name": m.group(1), "version": None, "size": None,
                     "split": None, "source": {"file": origin, "line": ln,
                                               "quote": line.strip()[:300]}}
            vm = re.search(r"v(?:ersion)?\s*[:=]?\s*(\d+(?:\.\d+)*)", line, re.I)
            if vm:
                entry["version"] = vm.group(1)
            sm = re.search(r"(\d{1,3})\s*/\s*(\d{1,3})\s*/\s*(\d{1,3})", line)
            if sm:
                entry["split"] = "/".join(sm.groups())
            out.append(entry)
    return out


def extract_steps(text, origin):
    """Timeline events from logs; function order from code."""
    steps = []
    for ln, line in enumerate(text.splitlines(), 1):
        if TS_RE.match(line.strip()):
            steps.append({"kind": "log_event", "order": len(steps) + 1,
                          "text": line.strip()[:300],
                          "source": {"file": origin, "line": ln, "quote": line.strip()[:300]}})
    for m in DEF_RE.finditer(text):
        ln = text[:m.start()].count("\n") + 1
        steps.append({"kind": "code_function", "order": len(steps) + 1,
                      "text": "def %s(...)" % m.group(1),
                      "source": {"file": origin, "line": ln,
                                 "quote": text.splitlines()[ln - 1].strip()[:300]}})
    return steps


def extract_commands(text, origin):
    out = []
    for ln, line in enumerate(text.splitlines(), 1):
        if CMD_RE.match(line) and not TS_RE.match(line.strip()):
            out.append({"text": line.strip()[:300],
                        "source": {"file": origin, "line": ln, "quote": line.strip()[:300]}})
    return out


def extract_baselines(text, origin):
    out = []
    for ln, line in enumerate(text.splitlines(), 1):
        for m in BASELINE_RE.finditer(line):
            out.append({"name": m.group(1),
                        "source": {"file": origin, "line": ln, "quote": line.strip()[:300]}})
    return out


def classify_file(path):
    ext = os.path.splitext(path)[1].lower()
    if ext in (".json", ".yaml", ".yml", ".ini", ".toml", ".cfg", ".conf"):
        return "config"
    if ext in (".py", ".sh", ".ipynb", ".r", ".jl"):
        return "code"
    if ext == ".log":
        return "log"
    if ext == ".csv":
        return "data"
    if ext == ".pdf":
        return "pdf"
    return "text"


def load_materials(files, workdir=None):
    """Read every material; return {origin: {kind, text}} and parsed pdf blocks.

    workdir: where PDF parse artifacts go (never write into a read-only input dir).
    """
    import tempfile
    mats, pdf_blocks = {}, []
    for p in files:
        origin = os.path.basename(p)
        kind = classify_file(p)
        if kind == "pdf":
            try:
                import caseio
                pwork = os.path.join(workdir or tempfile.mkdtemp(prefix="methods_"),
                                     "parse_" + re.sub(r"\W+", "_", origin))
                summary, parsed, md, _ = caseio.parse_pdf(p, pwork)
                mats[origin] = {"kind": "pdf", "text": md, "path": p}
                for b in parsed.get("blocks", []):
                    pdf_blocks.append({"page": b["page"], "bbox": b["bbox"],
                                       "text": b["text"], "origin": origin})
            except Exception as e:
                mats[origin] = {"kind": "pdf", "text": "", "path": p,
                                "error": "unreadable: %s" % e}
        else:
            try:
                with open(p, "r", encoding="utf-8", errors="replace") as f:
                    mats[origin] = {"kind": kind, "text": f.read(), "path": p}
            except Exception as e:
                mats[origin] = {"kind": kind, "text": "", "path": p,
                                "error": "unreadable: %s" % e}
    return mats, pdf_blocks


def build_inventory(mats):
    """Deterministic element inventory across all materials."""
    inv = {"params": [], "seeds": [], "versions": [], "datasets": [],
           "steps": [], "commands": [], "baselines": []}
    for origin, m in mats.items():
        t = m["text"]
        if not t:
            continue
        inv["params"] += extract_params(t, origin)
        inv["seeds"] += extract_seeds(t, origin)
        inv["versions"] += extract_versions(t, origin)
        inv["datasets"] += extract_datasets(t, origin)
        inv["steps"] += extract_steps(t, origin)
        inv["commands"] += extract_commands(t, origin)
        inv["baselines"] += extract_baselines(t, origin)
    # dedupe params by (name, value, file, line)
    seen, uniq = set(), []
    for p in inv["params"]:
        k = (p["name"], p["value"], p["source"]["file"], p["source"]["line"])
        if k not in seen:
            seen.add(k)
            uniq.append(p)
    inv["params"] = uniq
    return inv


def detect_conflicts(inv):
    """Same parameter name with differing values across sources -> author question."""
    by_name = defaultdict(list)
    for p in inv["params"] + inv["seeds"]:
        by_name[p["name"].lower()].append(p)
    conflicts = []
    for name, entries in sorted(by_name.items()):
        vals = {str(e["value"]) for e in entries}
        if len(vals) > 1:
            conflicts.append({"name": name, "values": sorted(vals),
                              "sources": [e["source"] for e in entries]})
    return conflicts


def build_missing_questions(inv, conflicts, mats):
    """说得住: explicit author-confirmation questions for every detected gap."""
    qs = []
    if not inv["seeds"]:
        qs.append({"gap": "random_seed", "question": "材料中未见随机种子。请作者确认训练/划分所用 seed，或明确声明未固定种子。"})
    if not inv["versions"]:
        qs.append({"gap": "env_versions", "question": "材料中未见软件/库版本。请作者提供 Python 与关键依赖版本及硬件环境。"})
    if not inv["commands"]:
        qs.append({"gap": "commands", "question": "材料中未见可执行命令。请作者提供训练/评测的完整命令与入口脚本。"})
    if not inv["datasets"]:
        qs.append({"gap": "datasets", "question": "材料中未识别到数据集名称。请作者确认数据集名称、版本、规模与获取方式。"})
    else:
        for d in inv["datasets"]:
            if not d.get("version"):
                qs.append({"gap": "dataset_version", "dataset": d["name"],
                           "question": "数据集 %s 未标注版本。请作者确认版本与划分随机方式。" % d["name"]})
            if not d.get("split"):
                qs.append({"gap": "dataset_split", "dataset": d["name"],
                           "question": "数据集 %s 未给出划分比例。请作者确认 train/val/test 划分。" % d["name"]})
    if not inv["baselines"]:
        qs.append({"gap": "baselines", "question": "材料中未见基线/对照。请作者确认对照对象、版本与是否同预算。"})
    for c in conflicts:
        qs.append({"gap": "param_conflict", "param": c["name"],
                   "question": "参数 %s 在不同材料中取值不一致（%s）。请作者确认以哪个为准。" % (
                       c["name"], ", ".join(c["values"]))})
    for origin, m in mats.items():
        if m.get("error"):
            qs.append({"gap": "unreadable_material", "file": origin,
                       "question": "材料 %s 无法读取（%s）。请作者提供可读版本。" % (origin, m["error"])})
    return qs


def build_plan(inv, conflicts, questions, mats):
    lines = ["# Methods chapter plan (scipdf-methods/v1)", "",
             "## 六类要素骨架（Agent 逐节撰写，每条事实带来源）",
             "1. 方法步骤 steps：有序步骤，每步输入/操作/输出/判断条件。",
             "2. 实验设置 settings：训练/验证/测试分开；硬件、软件版本、环境、seed、重复次数。",
             "3. 参数与来源 params：名称/取值/单位/作用对象/来源；正文数值与参数表对齐。",
             "4. 数据集与划分 datasets：名称/版本/规模/预处理/划分比例/随机方式/各子集用途。",
             "5. 对照实验 baselines：基线对象及版本、是否同预算、指标与统计方式。",
             "6. 复现与限制 repro+limitations：代码版本/环境/命令/数据获取；限制落到具体失效场景。", "",
             "## 材料清单"]
    for origin, m in mats.items():
        lines.append("- %s (%s, %d chars%s)" % (
            origin, m["kind"], len(m["text"]),
            ", ERROR: " + m["error"] if m.get("error") else ""))
    lines += ["", "## 参数候选（确定性抽取，Agent 核实后填 params.json）", "",
              "| name | value | unit | source file:line |", "|---|---|---|---|"]
    for p in inv["params"][:120]:
        lines.append("| %s | %s | %s | %s:%d |" % (
            p["name"], p["value"], p["unit"] or "-",
            p["source"]["file"], p["source"]["line"]))
    if inv["seeds"]:
        lines += ["", "## 随机种子候选"]
        for s in inv["seeds"]:
            lines.append("- seed=%s (%s:%d)" % (s["value"], s["source"]["file"], s["source"]["line"]))
    if inv["versions"]:
        lines += ["", "## 版本候选"]
        for v in inv["versions"][:40]:
            lines.append("- %s %s (%s:%d)" % (v["name"], v["value"], v["source"]["file"], v["source"]["line"]))
    if inv["datasets"]:
        lines += ["", "## 数据集候选"]
        for d in inv["datasets"][:40]:
            lines.append("- %s version=%s split=%s (%s:%d)" % (
                d["name"], d.get("version") or "?", d.get("split") or "?",
                d["source"]["file"], d["source"]["line"]))
    if inv["steps"]:
        lines += ["", "## 步骤候选（日志时间线/代码函数序）"]
        for s in inv["steps"][:60]:
            lines.append("- [%s] %s (%s:%d)" % (s["kind"], s["text"][:120],
                                                s["source"]["file"], s["source"]["line"]))
    if inv["commands"]:
        lines += ["", "## 命令候选"]
        for c in inv["commands"][:30]:
            lines.append("- `%s` (%s:%d)" % (c["text"], c["source"]["file"], c["source"]["line"]))
    if conflicts:
        lines += ["", "## ⚠️ 参数冲突（须作者确认，不得自行择一）"]
        for c in conflicts:
            lines.append("- %s: %s" % (c["name"], ", ".join(c["values"])))
    lines += ["", "## 缺口追问清单（说得住：交作者确认，不猜测补齐）"]
    if questions:
        for q in questions:
            lines.append("- [%s] %s" % (q["gap"], q["question"]))
    else:
        lines.append("- （未检测到结构性缺口；仍需 Agent 核对语义级缺口）")
    lines += ["", "## Agent 产出约定",
              "- work/chapter.md：完整章节稿（六节齐全，数值全部来自材料）。",
              "- work/params.json：[{name,value,unit,scope,source:{file,line,quote},status}]，",
              "  status ∈ confirmed / not_reported / needs_author；quote 必须真实存在于源文件。",
              "- work/elements.json（可选）：{steps/settings/params/datasets/baselines/repro/limitations:",
              "  [{text, source}]}；不提供时按章节标题检测覆盖。",
              "- 未确认参数不得在正文断言为事实；缺口写入追问清单。"]
    return "\n".join(lines)


# ---------------------------------------------------------------- verify
def detect_coverage(chapter, elements):
    """Six-class coverage from elements.json or chapter headings."""
    covered = {}
    if elements:
        for cls in ELEMENT_CLASSES:
            items = elements.get(cls) or []
            covered[cls] = bool(items)
    else:
        heads = [l for l in chapter.splitlines() if re.match(r"^\s*#{1,6}\s", l)]
        head_text = "\n".join(heads) if heads else chapter
        for cls, kws in ELEMENT_KEYWORDS.items():
            covered[cls] = any(re.search(k, head_text, re.I) for k in kws)
    return covered


def verify(chapter, params, mats, elements=None, questions=None):
    issues, review = [], []
    mat_text = {o: m["text"] for o, m in mats.items()}
    all_mat_nums = Counter()
    for t in mat_text.values():
        all_mat_nums += numbers_in(t)
    chap_nums = numbers_in(chapter)

    # 1) numeric alignment: every distinct chapter number must EXIST in materials.
    # Existence, not multiplicity: repeating a sourced fact across sections is
    # legitimate; only numbers absent from all materials count as fabricated.
    fabricated = []
    for num in chap_nums:
        if num not in all_mat_nums:
            fabricated.append(num)
    def _numkey(n):
        try:
            return (0, float(n), n)
        except ValueError:
            return (1, 0.0, n)  # version-like strings sort after plain numbers
    for num in sorted(fabricated, key=_numkey):
        issues.append({"type": "fabricated_number", "severity": "missing",
                       "detail": "number %s in chapter not found in any material" % num})

    # 2) param table checks
    confirmed = 0
    for p in params or []:
        name = p.get("name")
        status = p.get("status")
        src = p.get("source") or {}
        if status not in PARAM_STATUS:
            issues.append({"type": "param_status_invalid", "severity": "missing",
                           "param": name, "detail": "status must be one of %s" % PARAM_STATUS})
            continue
        if status == "confirmed":
            confirmed += 1
            f, quote = src.get("file"), src.get("quote")
            if not f or f not in mat_text:
                issues.append({"type": "param_source_unknown", "severity": "missing",
                               "param": name, "detail": "source file %r not among materials" % f})
            elif not quote or not quote_exists(quote, mat_text[f]):
                issues.append({"type": "source_quote_mismatch", "severity": "missing",
                               "param": name, "detail": "quote not found verbatim in %s" % f})
            elif str(p.get("value")) not in norm_ws(quote):
                issues.append({"type": "param_value_not_in_quote", "severity": "missing",
                               "param": name,
                               "detail": "value %r does not appear in its source quote" % p.get("value")})
            if not p.get("scope"):
                review.append({"type": "param_scope_missing", "severity": "needs_review",
                               "param": name,
                               "detail": "no train/val/test/env scope; confirm conditions are not mixed"})
        else:
            # unconfirmed params must not be asserted as fact in chapter
            v = str(p.get("value")) if p.get("value") is not None else None
            if v and v not in ("None", "") and re.search(
                    r"%s\s*[:=为是]\s*%s" % (re.escape(str(name)), re.escape(v)), chapter):
                issues.append({"type": "unconfirmed_param_asserted", "severity": "missing",
                               "param": name,
                               "detail": "status=%s but chapter asserts %s=%s as fact" % (status, name, v)})

    # 3) coverage of six element classes
    covered = detect_coverage(chapter, elements)
    for cls in ELEMENT_CLASSES:
        if not covered.get(cls):
            issues.append({"type": "coverage_gap", "severity": "missing",
                           "element": cls, "detail": "element class %s not covered in chapter" % cls})

    # 4) reproducibility checklist
    repro_items = {"seed": bool(SEED_RE.search(chapter)),
                   "versions": bool(VERSION_RE.search(chapter)),
                   "commands": bool(CMD_RE.search(chapter) or CMD_PROSE_RE.search(chapter)),
                   "data_access": bool(re.search(r"数据获取|下载|download|http|获取方式|available at", chapter, re.I))}
    if elements and elements.get("repro"):
        rt = " ".join(norm_ws(e.get("text", "")) for e in elements["repro"])
        repro_items["seed"] = repro_items["seed"] or bool(SEED_RE.search(rt))
        repro_items["versions"] = repro_items["versions"] or bool(VERSION_RE.search(rt))
        repro_items["commands"] = repro_items["commands"] or bool(
            CMD_RE.search(rt) or CMD_PROSE_RE.search(rt))
        repro_items["data_access"] = repro_items["data_access"] or bool(
            re.search(r"数据获取|下载|download|http|获取方式", rt, re.I))
    for item, ok in repro_items.items():
        if not ok:
            issues.append({"type": "reproducibility_gap", "severity": "missing",
                           "item": item, "detail": "reproduction checklist missing: %s" % item})

    # 5) limitation specificity
    lim_text = ""
    if elements and elements.get("limitations"):
        lim_text = " ".join(norm_ws(e.get("text", "")) for e in elements["limitations"])
    else:
        m = re.search(r"#{1,6}[^\n]*(?:限制|局限|limitation)[^\n]*\n(.*?)(?=\n#{1,6}\s|\Z)",
                      chapter, re.I | re.S)
        lim_text = m.group(1) if m else ""
    if lim_text:
        if GENERIC_LIMIT_RE.search(lim_text) and not CONDITION_RE.search(lim_text):
            review.append({"type": "limitation_generic", "severity": "needs_review",
                           "detail": "limitation text uses generic clichés without a concrete failure condition"})
        if not CONDITION_RE.search(lim_text) and not NUM_RE.search(lim_text):
            review.append({"type": "limitation_unspecific", "severity": "needs_review",
                           "detail": "no concrete condition/number found in limitations; point to a failure scenario"})
    else:
        issues.append({"type": "limitations_missing", "severity": "missing",
                       "detail": "no limitations section content found"})

    # 6) author questions must be surfaced, not silently dropped
    if questions:
        for q in questions:
            gap = q.get("gap")
            if gap == "param_conflict":
                pname = q.get("param", "")
                if pname and not re.search(re.escape(pname), chapter):
                    review.append({"type": "conflict_not_surfaced", "severity": "needs_review",
                                   "param": pname,
                                   "detail": "conflicting param not mentioned in chapter; surface for author"})

    n_missing = sum(1 for i in issues if i["severity"] == "missing")
    summary = {"issue_count": len(issues), "missing": n_missing,
               "needs_review": len(review), "params_confirmed": confirmed,
               "params_total": len(params or []),
               "coverage": covered, "repro_items": repro_items,
               "pass": n_missing == 0 and not any(
                   i["type"] in ("fabricated_number", "source_quote_mismatch") for i in issues)}
    return {"schema": SCHEMA, "tool_version": TOOL_VERSION,
            "issues": issues, "needs_review": review, "summary": summary}


# ---------------------------------------------------------------- CLI
def cmd_prepare(args):
    import caseio
    case, case_id, fields, notes = caseio.load_case(args.case, args.input_dir)
    files = caseio.find_files(case, args.input_dir,
                              (".json", ".yaml", ".yml", ".ini", ".toml", ".cfg", ".conf",
                               ".py", ".sh", ".log", ".csv", ".md", ".txt", ".tex", ".pdf"))
    files = [f for f in files
             if os.path.basename(f) not in ("case.json", "task.md")]
    os.makedirs(args.work, exist_ok=True)
    mats, pdf_blocks = load_materials(files, workdir=args.work)
    inv = build_inventory(mats)
    conflicts = detect_conflicts(inv)
    questions = build_missing_questions(inv, conflicts, mats)
    plan = build_plan(inv, conflicts, questions, mats)
    with open(os.path.join(args.work, "inventory.json"), "w", encoding="utf-8") as f:
        json.dump({"schema": SCHEMA, "case_id": case_id, "inventory": inv,
                   "conflicts": conflicts, "missing_questions": questions,
                   "materials": {o: {"kind": m["kind"], "chars": len(m["text"]),
                                     "error": m.get("error")} for o, m in mats.items()}},
                  f, ensure_ascii=False, indent=1)
    with open(os.path.join(args.work, "methods_plan.md"), "w", encoding="utf-8") as f:
        f.write(plan)
    print(json.dumps({"case_id": case_id, "materials": len(mats),
                      "params": len(inv["params"]), "datasets": len(inv["datasets"]),
                      "steps": len(inv["steps"]), "conflicts": len(conflicts),
                      "questions": len(questions)}, ensure_ascii=False))
    return 0


def cmd_verify(args):
    import caseio
    chapter = caseio.read_text(args.chapter)
    params = caseio.read_json(args.params) if args.params and os.path.exists(args.params) else []
    if isinstance(params, dict):
        params = params.get("params", [])
    elements = None
    if args.elements and os.path.exists(args.elements):
        elements = caseio.read_json(args.elements)
    inv_path = args.inventory
    mats = {}
    questions = None
    if inv_path and os.path.exists(inv_path):
        inv_data = caseio.read_json(inv_path)
        questions = inv_data.get("missing_questions")
    # materials are re-read from input dir (source of truth for quote checks)
    if args.input_dir and os.path.isdir(args.input_dir):
        files = [os.path.join(args.input_dir, f) for f in os.listdir(args.input_dir)
                 if os.path.isfile(os.path.join(args.input_dir, f))
                 and f not in ("case.json", "task.md")]
        vwork = os.path.dirname(os.path.abspath(args.out or "verify_report.json"))
        mats, _ = load_materials(files, workdir=vwork)
    report = verify(chapter, params, mats, elements=elements, questions=questions)
    out = args.out or "verify_report.json"
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=1)
    print(json.dumps(report["summary"], ensure_ascii=False))
    return 0 if report["summary"]["pass"] else 2


# ---------------------------------------------------------------- selftest
def selftest():
    results = []

    def check(name, cond, detail=""):
        results.append({"name": name, "pass": bool(cond), "detail": detail})

    config = ('{"learning_rate": 0.001, "epochs": 50, "batch_size": 32, '
              '"seed": 42, "hidden_dim": 64}\n')
    log = ("[2026-01-01 10:00:00] start training on Cora v2\n"
           "[2026-01-01 10:05:00] epoch 50 done, test acc 95.2 %\n"
           "[2026-01-01 10:06:00] memory peak 1.5 GB\n")
    code = ("import torch  # torch 2.1.0, python 3.10.12\n"
            "def train(model, data):\n    pass\n"
            "def evaluate(model, data):\n    pass\n"
            "# run: python train.py --config config.json\n")
    data_md = ("Cora v2: 2708 nodes, split 60/20/20 (train/val/test), "
               "random split with seed 42. Baseline: GCN, same budget.\n")
    mats = {"config.json": {"kind": "config", "text": config},
            "train.log": {"kind": "log", "text": log},
            "model.py": {"kind": "code", "text": code},
            "data.md": {"kind": "text", "text": data_md}}
    inv = build_inventory(mats)
    check("params_extracted", len(inv["params"]) >= 5, str(len(inv["params"])))
    check("seed_extracted", any(s["value"] == "42" for s in inv["seeds"]))
    check("version_extracted", any(v["value"] == "2.1.0" for v in inv["versions"]))
    check("dataset_extracted", any(d["name"] == "Cora" and d.get("version") == "2"
                                   for d in inv["datasets"]))
    check("split_extracted", any(d.get("split") == "60/20/20" for d in inv["datasets"]))
    check("steps_extracted", len(inv["steps"]) >= 5, str(len(inv["steps"])))
    check("command_extracted", len(inv["commands"]) >= 1)
    check("baseline_extracted", any(b["name"] == "GCN" for b in inv["baselines"]))

    conflicts = detect_conflicts(inv)
    check("no_false_conflict", len(conflicts) == 0, str(conflicts))
    mats2 = dict(mats)
    mats2["other.yaml"] = {"kind": "config", "text": "learning_rate: 0.01\n"}
    inv2 = build_inventory(mats2)
    conf2 = detect_conflicts(inv2)
    check("conflict_detected", any(c["name"] == "learning_rate" for c in conf2))
    qs = build_missing_questions(inv2, conf2, mats2)
    check("conflict_question", any(q["gap"] == "param_conflict" for q in qs))

    chapter = (
        "# 方法步骤\n按 train→evaluate 顺序执行：先加载 Cora v2（2708 节点），"
        "再训练 50 epochs，最后评测。\n"
        "# 实验设置\n训练/验证/测试分开；python 3.10.12，torch 2.1.0，seed 42，"
        "内存峰值 1.5 GB。\n"
        "# 参数\nlearning_rate 0.001，batch_size 32，hidden_dim 64，epochs 50。\n"
        "# 数据集与划分\nCora v2，2708 节点，划分 60/20/20，随机划分 seed 42。\n"
        "# 对照实验\n基线 GCN，同预算，指标 test acc 95.2 %。\n"
        "# 复现\n命令 python train.py --config config.json；数据获取见 data.md；"
        "环境 python 3.10.12 / torch 2.1.0；seed 42。\n"
        "# 限制\n当图规模超过 2708 节点数倍时内存可能超过 1.5 GB，训练失效；"
        "仅适用于同分布节点分类。\n")
    params = [
        {"name": "learning_rate", "value": 0.001, "unit": None, "scope": "train",
         "source": {"file": "config.json", "line": 1, "quote": config.strip()},
         "status": "confirmed"},
        {"name": "epochs", "value": 50, "unit": "epochs", "scope": "train",
         "source": {"file": "config.json", "line": 1, "quote": config.strip()},
         "status": "confirmed"},
        {"name": "seed", "value": 42, "unit": None, "scope": "train",
         "source": {"file": "config.json", "line": 1, "quote": config.strip()},
         "status": "confirmed"},
        {"name": "dropout", "value": None, "unit": None, "scope": "train",
         "source": {"file": "config.json", "line": 1, "quote": ""},
         "status": "not_reported"},
    ]
    rep = verify(chapter, params, mats)
    check("faithful_pass", rep["summary"]["pass"], json.dumps(rep["issues"])[:400])
    check("coverage_full", all(rep["summary"]["coverage"].values()))
    check("repro_full", all(rep["summary"]["repro_items"].values()))

    bad_chapter = chapter.replace("95.2", "97.8")
    rep_b = verify(bad_chapter, params, mats)
    check("fabricated_number_caught",
          any(i["type"] == "fabricated_number" for i in rep_b["issues"]))

    bad_params = [dict(p, source=dict(p["source"])) for p in params]
    bad_params[0]["source"]["quote"] = '"learning_rate": 0.999'
    rep_q = verify(chapter, bad_params, mats)
    check("quote_mismatch_caught",
          any(i["type"] == "source_quote_mismatch" for i in rep_q["issues"]))
    bad_params2 = [dict(p, source=dict(p["source"])) for p in params]
    bad_params2[0]["value"] = 0.5
    rep_v = verify(chapter, bad_params2, mats)
    check("value_not_in_quote_caught",
          any(i["type"] == "param_value_not_in_quote" for i in rep_v["issues"]))

    unconf = [dict(p, source=dict(p["source"])) for p in params]
    unconf[3].update({"value": 0.5, "status": "needs_author"})
    chap_u = chapter + "\n补充：dropout 为 0.5。\n"
    rep_u = verify(chap_u, unconf, mats)
    check("unconfirmed_assertion_caught",
          any(i["type"] == "unconfirmed_param_asserted" for i in rep_u["issues"]))

    short_chapter = "# 方法步骤\n训练 50 epochs。\n"
    rep_c = verify(short_chapter, params, mats)
    check("coverage_gap_caught",
          sum(1 for i in rep_c["issues"] if i["type"] == "coverage_gap") >= 4)
    check("repro_gap_caught",
          any(i["type"] == "reproducibility_gap" for i in rep_c["issues"]))

    generic = chapter.replace(
        "当图规模超过 2708 节点数倍时内存可能超过 1.5 GB，训练失效；仅适用于同分布节点分类。",
        "本方法存在一定局限，仍有不足，有待进一步研究。")
    rep_g = verify(generic, params, mats)
    check("generic_limitation_flagged",
          any(i["type"] == "limitation_generic" for i in rep_g["needs_review"]))

    n_pass = sum(1 for r in results if r["pass"])
    out = {"schema": SCHEMA, "tool_version": TOOL_VERSION,
           "selftest": "%d/%d" % (n_pass, len(results)), "results": results}
    print(json.dumps(out, ensure_ascii=False, indent=1))
    return 0 if n_pass == len(results) else 1


def main():
    ap = argparse.ArgumentParser(description="scipdf-methods deterministic core")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("prepare")
    p.add_argument("--case", default="/input/case.json")
    p.add_argument("--input-dir", default="/input")
    p.add_argument("--work", default="/app/work")
    v = sub.add_parser("verify")
    v.add_argument("--chapter", required=True)
    v.add_argument("--params", default=None)
    v.add_argument("--elements", default=None)
    v.add_argument("--inventory", default=None)
    v.add_argument("--input-dir", default=None)
    v.add_argument("--out", default=None)
    sub.add_parser("selftest")
    args = ap.parse_args()
    if args.cmd == "prepare":
        return cmd_prepare(args)
    if args.cmd == "verify":
        return cmd_verify(args)
    return selftest()


if __name__ == "__main__":
    sys.exit(main())