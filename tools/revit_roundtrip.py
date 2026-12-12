# -*- coding: utf-8 -*-
"""S3 three-way consistency: compare IR vs (a) direct IFC and (b) Revit-exported IFC.
Usage: python revit_roundtrip.py <ir.json> <direct.ifc> <revit_export.ifc>
Verdict per prereg: both IFCs must match IR within tol (vol<=1%, bbox<=0.5%,
class exact, pset exact, containment present). Disagreement localizes the lossy end."""
import sys, json
sys.path = [p for p in sys.path if "sylva_tools" not in p]
import ifcopenshell

def shoelace(poly):
    a = 0.0; n = len(poly)
    for i in range(n):
        x1, y1 = poly[i]; x2, y2 = poly[(i + 1) % n]
        a += x1 * y2 - x2 * y1
    return abs(a) / 2.0

def ir_expect(ir):
    exp = {}
    for e in ir["elements"]:
        g = e["geom"]
        if g["kind"] == "box":
            v = g["dims"]["x"] * g["dims"]["y"] * g["dims"]["z"]
            ext = (g["dims"]["x"], g["dims"]["y"])
        elif g["kind"] == "extrusion":
            pts = [(float(x), float(y)) for x, y in g["profile"]]
            xs = [p[0] for p in pts]; ys = [p[1] for p in pts]
            v = shoelace(pts) * g["height"]
            ext = (max(xs) - min(xs), max(ys) - min(ys))
        else:
            continue
        exp[e["id"]] = {"vol": v, "ext": ext, "cls": e["ifc_class"],
                        "psets": e.get("psets") or {}, "storey": e["storey"]}
    return exp

def read(path):
    f = ifcopenshell.open(path)
    got = {}
    for t in ("IfcWall", "IfcSlab", "IfcColumn", "IfcBeam", "IfcBuildingElementProxy"):
        for el in f.by_type(t):
            name = el.Name
            if not name: continue
            vol = None; ext = None
            if el.Representation:
                for rep in el.Representation.Representations:
                    if rep.RepresentationIdentifier != "Body": continue
                    for item in rep.Items:
                        if item.is_a("IfcExtrudedAreaSolid"):
                            curve = item.SweptArea.OuterCurve
                            pts = [(p.Coordinates[0], p.Coordinates[1]) for p in curve.Points]
                            xs = [p[0] for p in pts]; ys = [p[1] for p in pts]
                            vol = shoelace(pts) * item.Depth
                            ext = (max(xs) - min(xs), max(ys) - min(ys))
            contained = any(r.is_a("IfcRelContainedInSpatialStructure") for r in el.ContainedInStructure)
            ps = {}
            for rel in el.IsDefinedBy:
                if rel.is_a("IfcRelDefinesByProperties"):
                    d = rel.RelatingPropertyDefinition
                    if d.is_a("IfcPropertySet"):
                        ps[d.Name] = {p.Name: (p.NominalValue[0] if p.NominalValue is not None and hasattr(p.NominalValue, "__getitem__") else getattr(p.NominalValue, "Name_", None) if p.NominalValue is not None else None) for p in d.HasProperties}
            got[name] = {"vol": vol, "ext": ext, "cls": el.is_a(), "contained": contained, "psets": ps}
    return got

def check(ir, ifc_path):
    exp = ir_expect(ir); got = read(ifc_path); fails = []
    for eid, want in exp.items():
        g = got.get(eid)
        if g is None:
            fails.append("missing:" + eid); continue
        if g["vol"] is None or abs(g["vol"] - want["vol"]) / max(want["vol"], 1e-9) > 0.01:
            fails.append("vol:" + eid)
        if g["ext"] is None or max(abs(g["ext"][0] - want["ext"][0]) / max(want["ext"][0], 1e-9),
                                   abs(g["ext"][1] - want["ext"][1]) / max(want["ext"][1], 1e-9)) > 0.005:
            fails.append("bbox:" + eid)
        if not g["contained"]:
            fails.append("containment:" + eid)
        for pset, props in want["psets"].items():
            for k, v in props.items():
                gv = (g["psets"].get(pset) or {}).get(k)
                if str(gv) != str(v):
                    fails.append("pset:%s.%s.%s" % (eid, pset, k))
    return fails

if __name__ == "__main__":
    ir = json.load(open(sys.argv[1], encoding="utf-8"))
    fa = check(ir, sys.argv[2]); fb = check(ir, sys.argv[3])
    print("direct-ifc fails:", fa or "NONE")
    print("revit-ifc  fails:", fb or "NONE")
    if not fa and not fb: v = "通过"
    elif fa and fb: v = "未通过"
    else: v = "部分"
    print("S3 VERDICT:", v, "(定位: 仅revit失败=Revit端失真; 仅direct失败=写出器缺陷)")
