#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""run_case.py — execute the scipdf-methods skill on one official case.

Pipeline (deterministic parts here; chapter writing is agent work):
  1. prepare: read config/log/code/data materials -> element inventory,
     param candidates with file:line:quote anchors, conflict detection,
     author-question list, methods_plan.md
  2. map every output_contract field; chapter/params fields -> requires_agent
  3. if work/chapter.md + work/params.json exist (agent produced), run verify,
     attach report + fact/source map + version/boundary records

Honesty: no invented numbers; unconfirmed params never asserted; gaps go to
the author-question list. Missing material -> status failed with uncertainty.

Usage:
  python3 scripts/run_case.py [--case /input/case.json] [--input-dir /input]
                              [--work /app/work] [--out /app/output]
"""

import argparse
import json
import os
import shutil
import sys
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import caseio  # noqa: E402
import methods_core as mc  # noqa: E402


def fact_source_map(params, inv):
    """事实与来源映射: every asserted fact traceable to file:line:quote."""
    rows = []
    for p in params or []:
        rows.append({"kind": "param", "name": p.get("name"),
                     "value": p.get("value"), "unit": p.get("unit"),
                     "scope": p.get("scope"), "status": p.get("status"),
                     "source": p.get("source")})
    for d in inv.get("datasets", []):
        rows.append({"kind": "dataset", "name": d["name"],
                     "version": d.get("version"), "split": d.get("split"),
                     "status": "confirmed" if d.get("version") else "needs_author",
                     "source": d["source"]})
    for s in inv.get("steps", []):
        rows.append({"kind": "step", "text": s["text"], "order": s["order"],
                     "status": "candidate", "source": s["source"]})
    for b in inv.get("baselines", []):
        rows.append({"kind": "baseline", "name": b["name"],
                     "status": "candidate", "source": b["source"]})
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", default="/input/case.json")
    ap.add_argument("--input-dir", default="/input")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--out", default="/app/output")
    args = ap.parse_args()
    os.makedirs(args.work, exist_ok=True)
    os.makedirs(args.out, exist_ok=True)
    log = caseio.Logger()
    case, case_id, fields, notes = caseio.load_case(args.case, args.input_dir)
    for n in notes:
        log(n)
    result = caseio.base_result(case_id, "scipdf-methods", mc.TOOL_VERSION)

    # ---- prepare
    class A:
        pass
    pa = A()
    pa.case, pa.input_dir, pa.work = args.case, args.input_dir, args.work
    try:
        mc.cmd_prepare(pa)
    except Exception as e:
        log("prepare crashed: %s" % e)
        log(traceback.format_exc())
        result["reasons"].append("prepare exception: %s" % e)
        result["uncertainty"].append({"issue": "prepare_exception", "detail": str(e)})
        caseio.fill_unmapped(result, fields, {})
        caseio.write_result(args.out, result, log.lines)
        return 1
    inv_path = os.path.join(args.work, "inventory.json")
    if not os.path.exists(inv_path):
        result["reasons"].append("no inventory produced; material missing or unreadable")
        result["uncertainty"].append({"issue": "material_missing"})
        caseio.fill_unmapped(result, fields, {})
        caseio.write_result(args.out, result, log.lines)
        return 1
    inv_data = caseio.read_json(inv_path)
    inv = inv_data["inventory"]
    questions = inv_data.get("missing_questions", [])
    conflicts = inv_data.get("conflicts", [])
    log("inventory: %d params, %d datasets, %d steps, %d conflicts, %d questions" % (
        len(inv["params"]), len(inv["datasets"]), len(inv["steps"]),
        len(conflicts), len(questions)))
    result["sources"] = [{"file": o, "kind": m["kind"], "chars": m["chars"],
                          **({"error": m["error"]} if m.get("error") else {})}
                         for o, m in inv_data.get("materials", {}).items()]
    result["status"] = "partial"
    result["reasons"] = ["deterministic extraction complete; chapter writing requires agent"]
    for q in questions:
        result["uncertainty"].append(dict(q, origin="prepare"))
    for c in conflicts:
        result["uncertainty"].append({"issue": "param_conflict", "param": c["name"],
                                      "values": c["values"], "origin": "prepare"})

    # ---- verify if agent chapter already present
    chap_path = os.path.join(args.work, "chapter.md")
    par_path = os.path.join(args.work, "params.json")
    elem_path = os.path.join(args.work, "elements.json")
    verify_report = None
    chapter = params = elements = None
    if os.path.exists(chap_path):
        chapter = caseio.read_text(chap_path)
        params = caseio.read_json(par_path) if os.path.exists(par_path) else []
        if isinstance(params, dict):
            params = params.get("params", [])
        elements = caseio.read_json(elem_path) if os.path.exists(elem_path) else None
        files = caseio.find_files(case, args.input_dir,
                                  (".json", ".yaml", ".yml", ".ini", ".toml", ".cfg",
                                   ".conf", ".py", ".sh", ".log", ".csv", ".md",
                                   ".txt", ".tex", ".pdf"))
        files = [f for f in files
                 if os.path.basename(f) not in ("case.json", "task.md")]
        mats, _ = mc.load_materials(files, workdir=args.work)
        verify_report = mc.verify(chapter, params, mats, elements=elements,
                                  questions=questions)
        verify_report["case_id"] = case_id
        with open(os.path.join(args.out, "verify_report.json"), "w", encoding="utf-8") as f:
            json.dump(verify_report, f, ensure_ascii=False, indent=1)
        with open(os.path.join(args.out, "chapter.md"), "w", encoding="utf-8") as f:
            f.write(chapter)
        log("verify: %s" % json.dumps(verify_report["summary"], ensure_ascii=False))
        result["status"] = "success" if verify_report["summary"]["pass"] else "partial"
        result["change_log"].append("agent chapter verified; %d issue(s), %d review item(s)" % (
            verify_report["summary"]["issue_count"], len(verify_report["needs_review"])))
        for i in verify_report["issues"]:
            result["uncertainty"].append(dict(i, origin="verify"))
        for i in verify_report["needs_review"]:
            result["uncertainty"].append(dict(i, origin="verify"))
    else:
        log("chapter.md not present; writing fields marked requires_agent")

    # ---- map contract fields
    plan_md = caseio.read_text(os.path.join(args.work, "methods_plan.md"))
    fmap = fact_source_map(params, inv)
    mapped = {}
    for f in fields:
        n = f.lower()
        if n in ("case_id", "caseid", "id"):
            mapped[f] = case_id
        elif "chapter" in n or "章节" in f or "manuscript" in n or "稿件" in f \
                or "产物" in f or "draft" in n or "成稿" in f or "text" in n:
            if verify_report is not None:
                mapped[f] = {"chapter_markdown": chapter,
                             "verify_summary": verify_report["summary"]}
            else:
                mapped[f] = {"status": "requires_agent",
                             "instruction": "Write work/chapter.md covering all six element classes "
                                            "(steps/settings/params/datasets/baselines/repro+limitations); "
                                            "every number must come from materials; write work/params.json "
                                            "with source anchors; then re-run run_case."}
        elif "param" in n or "参数" in f:
            if params is not None:
                mapped[f] = {"params": params,
                             "candidates": inv["params"],
                             "conflicts": conflicts}
            else:
                mapped[f] = {"status": "requires_agent",
                             "candidates": inv["params"],
                             "instruction": "Confirm each candidate against its source quote; "
                                            "fill work/params.json with status "
                                            "confirmed/not_reported/needs_author."}
        elif "element" in n or "要素" in f or "coverage" in n or "覆盖" in f:
            mapped[f] = {"inventory_counts": {k: len(v) for k, v in inv.items()},
                         "coverage": verify_report["summary"]["coverage"] if verify_report else None,
                         "elements": elements}
        elif "question" in n or "追问" in f or "confirm" in n or "确认" in f or "gap" in n or "缺口" in f:
            mapped[f] = questions
        elif "repro" in n or "复现" in f:
            mapped[f] = {"commands": inv["commands"], "versions": inv["versions"],
                         "seeds": inv["seeds"],
                         "checklist": verify_report["summary"]["repro_items"] if verify_report else None}
        elif "fact" in n or "source" in n or "evidence" in n or "来源" in f \
                or "证据" in f or "映射" in f or "anchor" in n:
            mapped[f] = fmap
        elif "version" in n or "boundary" in n or "边界" in f or "版本" in f \
                or "diff" in n or "change" in n or "差异" in f:
            mapped[f] = {"change_log": result["change_log"],
                         "needs_author": [q for q in questions],
                         "material_gaps": [u for u in result["uncertainty"]
                                           if u.get("origin") == "prepare"],
                         "versions_found": inv["versions"]}
        elif "verif" in n or "check" in n or "核验" in f or "自检" in f or "audit" in n:
            mapped[f] = verify_report or {"status": "requires_agent",
                                          "instruction": "Run verify after writing the chapter."}
        elif "uncertaint" in n or "limitation" in n or "不确定" in f or "限制" in f:
            mapped[f] = result["uncertainty"]
        elif "status" in n:
            mapped[f] = result["status"]
        elif "plan" in n or "workflow" in n or "流程" in f:
            mapped[f] = {"format": "markdown", "text": plan_md}
        elif "summary" in n or "概览" in f:
            mapped[f] = {"materials": len(inv_data.get("materials", {})),
                         "inventory_counts": {k: len(v) for k, v in inv.items()},
                         "conflicts": len(conflicts), "questions": len(questions)}
    caseio.fill_unmapped(result, fields, mapped)
    if not fields:
        result["inventory"] = inv
        result["missing_questions"] = questions
        result["note"] = "case declared no output_contract; default structure provided"
    for name in ("inventory.json", "methods_plan.md", "chapter.md", "params.json",
                 "elements.json"):
        src = os.path.join(args.work, name)
        if os.path.exists(src):
            shutil.copyfile(src, os.path.join(args.out, name))
    caseio.write_result(args.out, result, log.lines)
    return 0


if __name__ == "__main__":
    sys.exit(main())