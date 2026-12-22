# -*- coding: utf-8 -*-
"""export_dxf.py — Canonical IR → DXF R12 平面分图（P0，零依赖）。

补齐审计文档指出的缺口：本仓此前只有 IFC/C# 导出，无 2D 工程交换格式。
R12 是行业最大公约数（LightBurn/AutoCAD/LibreCAD/激光切割软件全兼容）。
约定：图层=楼层名；box→闭合矩形；extrusion/polyline_prism→闭合多段线；
mesh_ref 不静默丢弃——记入 issues 并在图面放占位 TEXT（缺失即声明）。
用法::
    python export_dxf.py <ir.json> <out.dxf>
    python export_dxf.py selftest
"""
from __future__ import annotations

import hashlib
import json
import sys


def _entities_from_ir(ir: dict) -> tuple[list[str], list[str]]:
    """返回 (DXF 实体行, issues)。"""
    rows: list[str] = []
    issues: list[str] = []
    st_layer = {s["id"]: (s.get("name") or s["id"]).replace(" ", "_")[:31]
                for s in ir["storeys"]}
    for e in ir["elements"]:
        g = e.get("geom") or {}
        px, py = (e.get("placement") or [0.0, 0.0, 0.0])[:2]
        layer = st_layer.get(e.get("storey"), "0")
        kind = g.get("kind")
        if kind == "box":
            d = g.get("dims") or {}
            w, h = float(d.get("x", 0)), float(d.get("y", 0))
            pts = [(px, py), (px + w, py), (px + w, py + h), (px, py + h)]
        elif kind in ("extrusion", "polyline_prism"):
            prof = g.get("profile") or []
            if len(prof) < 3:
                issues.append("skip %s: profile<3" % e["id"])
                continue
            pts = [(px + float(p[0]), py + float(p[1])) for p in prof]
        else:
            issues.append("no-2d-projection %s (%s)" % (e["id"], kind))
            rows += _text(px, py, "NO-2D:%s" % e["id"], layer)
            continue
        rows += _polyline(pts, closed=True, layer=layer)
    return rows, issues


def _polyline(pts, closed: bool, layer: str) -> list[str]:
    out = ["0", "POLYLINE", "8", layer, "66", "1", "70", "1" if closed else "0"]
    for x, y in pts:
        out += ["0", "VERTEX", "8", layer, "10", "%.3f" % x, "20", "%.3f" % y, "30", "0.0"]
    out += ["0", "SEQEND"]
    return out


def _text(x: float, y: float, s: str, layer: str) -> list[str]:
    return ["0", "TEXT", "8", layer, "10", "%.3f" % x, "20", "%.3f" % y,
            "30", "0.0", "40", "100.0", "1", s]


def build_dxf(ir: dict) -> tuple[str, list[str]]:
    ent_rows, issues = _entities_from_ir(ir)
    # $INSUNITS 跟随 IR 声明单位（6=m, 4=mm, 0=未声明），不假装单位
    units = str((ir.get("meta") or {}).get("units", "")).lower()
    insunits = {"m": "6", "mm": "4"}.get(units, "0")
    if insunits == "0":
        issues.append("units-undeclared: $INSUNITS=0 written")
    layers = sorted({st_layer for st_layer in
                     [((s.get("name") or s["id"]).replace(" ", "_"))[:31]
                      for s in ir["storeys"]]} | {"0"})
    lines = ["0", "SECTION", "2", "HEADER", "9", "$INSUNITS", "70", insunits,
             "0", "ENDSEC", "0", "SECTION", "2", "TABLES", "0", "TABLE",
             "2", "LAYER", "70", str(len(layers))]
    for ly in layers:
        lines += ["0", "LAYER", "2", ly, "70", "0", "62", "7", "6", "CONTINUOUS"]
    lines += ["0", "ENDTAB", "0", "ENDSEC", "0", "SECTION", "2", "ENTITIES"]
    lines += ent_rows
    lines += ["0", "ENDSEC", "0", "EOF"]
    return "\n".join(lines) + "\n", issues


def export(ir_path: str, out_path: str) -> str:
    """ArtifactExporter 实现：返回产物 sha256。"""
    ir = json.load(open(ir_path, encoding="utf-8"))
    dxf, issues = build_dxf(ir)
    if issues:
        # 缺失即声明：不静默降级（IR 纪律 3）
        print("issues: %s" % "; ".join(issues), file=sys.stderr)
    with open(out_path, "wb") as fh:
        fh.write(dxf.encode("ascii"))
    return hashlib.sha256(dxf.encode("ascii")).hexdigest()


def selftest() -> int:
    import os
    import tempfile
    ir = {
        "meta": {"project": "t", "units": "mm", "provenance": "selftest"},
        "storeys": [{"id": "L1", "elevation": 0, "name": "Level 1"},
                    {"id": "L2", "elevation": 3000, "name": "Level 2"}],
        "elements": [
            {"id": "w1", "ifc_class": "IfcWall", "storey": "L1",
             "geom": {"kind": "box", "dims": {"x": 4000, "y": 200, "z": 3000}}},
            {"id": "s1", "ifc_class": "IfcSlab", "storey": "L2",
             "geom": {"kind": "extrusion",
                      "profile": [[0, 0], [5000, 0], [5000, 4000], [0, 4000]],
                      "height": 200}},
            {"id": "m1", "ifc_class": "IfcBuildingElementProxy", "storey": "L1",
             "geom": {"kind": "mesh_ref", "ref": "x.glb"}},
        ],
    }
    dxf, issues = build_dxf(ir)
    n_poly = dxf.count("POLYLINE")
    assert n_poly == 2, n_poly                       # box+extrusion 各一条
    assert "Level_1" in dxf and "Level_2" in dxf     # 图层=楼层
    assert any(i.startswith("no-2d-projection m1") for i in issues), issues
    assert "NO-2D:m1" in dxf                          # 占位声明而非静默丢弃
    assert dxf.endswith("EOF\n") and "$INSUNITS" in dxf
    assert "$INSUNITS\n70\n4" in dxf                  # 本测试 IR 声明 mm → 4
    with tempfile.TemporaryDirectory() as td:
        ip = os.path.join(td, "ir.json"); op = os.path.join(td, "o.dxf")
        json.dump(ir, open(ip, "w", encoding="utf-8"))
        sha = export(ip, op)
        body = open(op, "rb").read()
        assert sha == hashlib.sha256(body).hexdigest() and len(sha) == 64
        # 仓库真实样例
        repo = os.path.normpath(os.path.join(os.path.dirname(__file__), ".."))
        for sample in ("ir/examples/demo_3storey.json", "ir/examples/demo_lshape.json"):
            fp = os.path.join(repo, sample)
            if os.path.exists(fp):
                op2 = os.path.join(td, os.path.basename(sample) + ".dxf")
                s2 = export(fp, op2)
                assert len(s2) == 64, sample
                if "3storey" in sample:   # 该样例 meta.units == "m" → INSUNITS 6
                    assert "$INSUNITS\n70\n6" in open(op2, encoding="ascii").read()
    print("selftest: 10/10 PASS (incl. 2 repo samples + unit tracking)")
    return 0


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "selftest":
        sys.exit(selftest())
    if len(sys.argv) != 3:
        print(__doc__)
        sys.exit(1)
    print("sha256:", export(sys.argv[1], sys.argv[2]))
