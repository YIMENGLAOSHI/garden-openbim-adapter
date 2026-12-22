# -*- coding: utf-8 -*-
"""receipt.py — evidence-schema 风格 JSON 回执生成器（P0，零依赖）。

补齐审计文档核心缺口：「0/7 业务仓已按 evidence-schema 出具回执」。
本仓已有 ledger.csv（sha256+verdict 纪律），本模块在其上补机器可校验的
JSON 回执：每个批次一份，产物逐文件 sha256，级别天花板 machine_checked，
r4_disclaimer 逐字常量，并同步追加 ledger 行。

用法::
    python receipt.py make --ir <ir.json> --batch S4-EXP --artifact <a.dxf> [...]
    python receipt.py check <receipt.json>          # 重哈希验证，exit 0=全对
    python receipt.py selftest
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time

R4 = "flag is a triage request, not a verdict of misconduct"
CEILING = "machine_checked"
LEVELS = ["generated", "executed", "machine_checked",
          "numerically_reproduced", "externally_validated"]


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for blk in iter(lambda: fh.read(65536), b""):
            h.update(blk)
    return h.hexdigest()


def make_receipt(repo_root: str, ir_path: str, batch: str, artifacts: list[str],
                 verdict: str, notes: str = "", level: str = CEILING,
                 operator: str = "QwenWork(author-directed)") -> dict:
    if level not in LEVELS:
        raise ValueError("unknown level: %s" % level)
    if LEVELS.index(level) > LEVELS.index(CEILING):
        raise ValueError("level %s exceeds ceiling %s (SID: no self-certification)"
                         % (level, CEILING))
    files = []
    for p in [ir_path] + list(artifacts):
        ap = p if os.path.isabs(p) else os.path.join(repo_root, p)
        rel = os.path.relpath(ap, repo_root).replace("\\", "/")
        files.append({"path": rel, "sha256": sha256_file(ap),
                      "bytes": os.path.getsize(ap)})
    ir_doc = json.load(open(ir_path, encoding="utf-8"))
    return {
        "schema": "garden-receipt/v0",
        "record_id": batch,
        "date": time.strftime("%Y-%m-%d"),
        "project": os.path.basename(os.path.normpath(repo_root)),
        "batch": batch,
        "operator": operator,
        "ir_meta": ir_doc.get("meta", {}),
        "files": files,
        "verdict": verdict,
        "evidence_level": level,
        "r4_disclaimer": R4,
        "notes": notes,
    }


def append_ledger(repo_root: str, receipt: dict) -> str:
    """向 ledger.csv 追加一行（复用既有 12 列纪律）。"""
    lp = os.path.join(repo_root, "ledger", "ledger.csv")
    head = open(lp, encoding="utf-8-sig").readline().strip()
    assert head == ("record_id,date,project,batch,source_partner,research_phase,"
                    "operator,prereg_commit,raw_file,raw_sha256,verdict,notes"), head
    first = receipt["files"][0]
    row = ",".join([receipt["record_id"], receipt["date"], receipt["project"],
                    receipt["batch"], "-", "P0-adapter", receipt["operator"],
                    "-", first["path"], first["sha256"], receipt["verdict"],
                    receipt["notes"].replace(",", ";")])
    with open(lp, "a", encoding="utf-8", newline="\n") as fh:
        fh.write(row + "\n")
    return row


def save(repo_root: str, receipt: dict) -> str:
    d = os.path.join(repo_root, "results", "receipts")
    os.makedirs(d, exist_ok=True)
    rp = os.path.join(d, "%s.json" % receipt["batch"])
    with open(rp, "w", encoding="utf-8") as fh:
        json.dump(receipt, fh, ensure_ascii=False, indent=1)
    return rp


def check_receipt(repo_root: str, receipt_path: str) -> list[str]:
    """重哈希所有登记文件，返回不一致清单（空=全对）。"""
    r = json.load(open(receipt_path, encoding="utf-8"))
    bad = []
    for f in r["files"]:
        ap = f["path"] if os.path.isabs(f["path"]) else os.path.join(repo_root, f["path"])
        if not os.path.exists(ap):
            bad.append("missing %s" % f["path"])
        elif sha256_file(ap) != f["sha256"]:
            bad.append("hash-mismatch %s" % f["path"])
        elif os.path.getsize(ap) != f["bytes"]:
            bad.append("size-mismatch %s" % f["path"])
    if r.get("r4_disclaimer") != R4:
        bad.append("r4-constant-drift")
    if LEVELS.index(r.get("evidence_level", "generated")) > LEVELS.index(CEILING):
        bad.append("level-exceeds-ceiling")
    return bad


def selftest() -> int:
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        os.makedirs(os.path.join(td, "ledger"))
        os.makedirs(os.path.join(td, "results"))
        open(os.path.join(td, "ledger", "ledger.csv"), "w", encoding="utf-8").write(
            "record_id,date,project,batch,source_partner,research_phase,operator,"
            "prereg_commit,raw_file,raw_sha256,verdict,notes\n")
        irp = os.path.join(td, "ir.json")
        json.dump({"meta": {"project": "t", "units": "mm", "provenance": "x"},
                   "storeys": [], "elements": []}, open(irp, "w", encoding="utf-8"))
        art = os.path.join(td, "a.dxf")
        open(art, "wb").write(b"0\nEOF\n")
        r = make_receipt(td, irp, "T-1", [art], "通过", "selftest")
        assert r["evidence_level"] == CEILING and r["r4_disclaimer"] == R4
        assert len(r["files"]) == 2 and all(len(f["sha256"]) == 64 for f in r["files"])
        rp = save(td, r)
        assert check_receipt(td, rp) == []
        # 篡改检测
        open(art, "wb").write(b"tampered")
        assert any("hash-mismatch" in x for x in check_receipt(td, rp))
        # 天花板强制
        try:
            make_receipt(td, irp, "T-2", [art], "x", level="externally_validated")
            raise AssertionError("ceiling must reject")
        except ValueError as e:
            assert "ceiling" in str(e)
        # ledger 追加
        open(art, "wb").write(b"0\nEOF\n")
        row = append_ledger(td, r)
        assert row.count(",") == 11
    print("selftest: 6/6 PASS")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(prog="receipt.py")
    sub = ap.add_subparsers(dest="cmd", required=True)
    m = sub.add_parser("make")
    m.add_argument("--repo", default=os.path.join(os.path.dirname(__file__), ".."))
    m.add_argument("--ir", required=True)
    m.add_argument("--batch", required=True)
    m.add_argument("--artifact", action="append", default=[])
    m.add_argument("--verdict", default="通过")
    m.add_argument("--notes", default="")
    m.add_argument("--no-ledger", action="store_true")
    c = sub.add_parser("check")
    c.add_argument("receipt")
    c.add_argument("--repo", default=os.path.join(os.path.dirname(__file__), ".."))
    sub.add_parser("selftest")
    a = ap.parse_args()
    if a.cmd == "selftest":
        return selftest()
    repo = os.path.normpath(a.repo)
    if a.cmd == "make":
        r = make_receipt(repo, a.ir, a.batch, a.artifact, a.verdict, a.notes)
        rp = save(repo, r)
        if not a.no_ledger:
            append_ledger(repo, r)
        print("receipt:", rp)
        return 0
    bad = check_receipt(os.path.normpath(a.repo), a.receipt)
    for b in bad:
        print("FAIL", b)
    print("OK" if not bad else "BROKEN (%d)" % len(bad))
    return 0 if not bad else 1


if __name__ == "__main__":
    sys.exit(main())
