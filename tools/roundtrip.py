# -*- coding: utf-8 -*-
"""IFC -> IR' + diff vs original IR (analytic volumes; no kernel needed).
Usage: python roundtrip.py <ir.json> <in.ifc>  -> prints verdict, writes diff json"""
import sys, json
import ifcopenshell


def shoelace(poly):
    a = 0.0
    n = len(poly)
    for i in range(n):
        x1, y1 = poly[i]; x2, y2 = poly[(i + 1) % n]
        a += x1 * y2 - x2 * y1
    return abs(a) / 2.0


def ir_volume(e):
    g = e["geom"]
    if g["kind"] == "box":
        return g["dims"]["x"] * g["dims"]["y"] * g["dims"]["z"]
    if g["kind"] == "extrusion":
        return shoelace([tuple(map(float, p)) for p in g["profile"]]) * g["height"]
    return None


def ir_bbox(e):
    g = e["geom"]; px, py = e.get("placement", [0, 0, 0])[0], e.get("placement", [0, 0, 0])[1]
    if g["kind"] == "box":
        return [px, py, px + g["dims"]["x"], py + g["dims"]["y"], g["dims"]["z"]]
    if g["kind"] == "extrusion":
        xs = [p[0] for p in g["profile"]]; ys = [p[1] for p in g["profile"]]
        return [px + min(xs), py + min(ys), px + max(xs), py + max(ys), g["height"]]
    return None


def read_back(path):
    f = ifcopenshell.open(path)
    # containment map: element id -> storey name (S2 lesson: must be checked)
    contain = {}
    for rel in f.by_type("IfcRelContainedInSpatialStructure"):
        st = rel.RelatingStructure
        members = getattr(rel, "RelatedElements", None) or getattr(rel, "RelatedObjects", None) or []
        for el in members:
            contain[el.Name] = st.Name
    out = {}
    for el in f.by_type("IfcWall") + f.by_type("IfcSlab") + f.by_type("IfcColumn") + f.by_type("IfcBuildingElementProxy"):
        name = el.Name
        vol = None; hmax = None
        for rep in (el.Representation.Representations if el.Representation else []):
            if rep.RepresentationIdentifier != "Body":
                continue
            for item in rep.Items:
                if item.is_a("IfcExtrudedAreaSolid"):
                    prof = item.SweptArea.OuterCurve.Points
                    pts = [(p.Coordinates[0], p.Coordinates[1]) for p in prof]
                    area = shoelace(pts)
                    xs = [p[0] for p in pts]; ys = [p[1] for p in pts]
                    vol = area * item.Depth
                    hmax = item.Depth
                    out[name] = {"vol": vol, "depth": item.Depth,
                                 "extent": (min(xs), min(ys), max(xs), max(ys))}
        # psets
        ps = {}
        for rel in getattr(el, "IsDefinedBy", []):
            if rel.is_a("IfcRelDefinesByProperties"):
                d = rel.RelatingPropertyDefinition
                if d.is_a("IfcPropertySet"):
                    pvals = {}
                    for p in d.HasProperties:
                        nv = p.NominalValue
                        pvals[p.Name] = (nv[0] if hasattr(nv, "__getitem__") else getattr(nv, "Name_", None) or getattr(nv, "NominalValue", None))
                    ps[d.Name] = pvals
        if name in out:
            out[name]["psets"] = ps
            out[name]["class"] = el.is_a()
            out[name]["storey"] = contain.get(name)
    return out


def main(ir_path, ifc_path):
    ir = json.load(open(ir_path, encoding="utf-8"))
    st_name = {s["id"]: s.get("name", s["id"]) for s in ir["storeys"]}
    back = read_back(ifc_path)
    rows = []; fails = []
    for e in ir["elements"]:
        b = back.get(e["id"])
        if not b:
            fails.append("missing in IFC: " + e["id"]); continue
        v0 = ir_volume(e)
        dv = abs(b["vol"] - v0) / max(v0, 1e-9)
        bb = ir_bbox(e)
        dbx = abs(b["extent"][2] - b["extent"][0] - (bb[2] - bb[0])) / max(bb[2] - bb[0], 1e-9)
        dby = abs(b["extent"][3] - b["extent"][1] - (bb[3] - bb[1])) / max(bb[3] - bb[1], 1e-9)
        rows.append({"id": e["id"], "vol_rel_err": round(dv, 6), "bbox_err": round(max(dbx, dby), 6),
                     "class_ok": b["class"] == e["ifc_class"]})
        if dv > 0.01 or max(dbx, dby) > 0.005:
            fails.append("tolerance exceeded: " + e["id"])
        if e["ifc_class"] != b["class"]:
            fails.append("class mismatch: " + e["id"])
        if b.get("storey") != st_name.get(e["storey"]):
            fails.append("containment mismatch: %s (%s != %s)" % (e["id"], b.get("storey"), st_name.get(e["storey"])))
        for ps, props in (e.get("psets") or {}).items():
            got = (b.get("psets") or {}).get(ps, {})
            for k, v in props.items():
                if str(got.get(k)) != str(v):
                    fails.append("pset mismatch %s/%s.%s" % (e["id"], ps, k))
    n = len(ir["elements"])
    verdict = "通过" if (n >= 3 and not fails) else ("证据不足" if n < 3 else "未通过")
    res = {"n_elements": n, "checked": len(rows), "fails": fails, "verdict": verdict, "rows": rows,
           "tolerances": {"volume_rel": 0.01, "bbox_rel": 0.005, "pset": "exact", "class": "exact"}}
    print(json.dumps(res, ensure_ascii=False, indent=1))
    return res


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
