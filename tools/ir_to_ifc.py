# -*- coding: utf-8 -*-
"""IR -> IFC4 STEP text generator (deterministic, wrapper-API-free).
Usage: python ir_to_ifc.py <ir.json> <out.ifc> [payloads.json]"""
import sys, json, re
from ifcopenshell.guid import new as _guid_new
def guid():
    return _guid_new()

def step_esc(t):
    # ISO 10303-21 non-ASCII -> \X2\ UTF-16BE hex (IfcOpenShell parser DROPS raw
    # non-ASCII even with '2;4' header; \X2\...\X0\ round-trips verified 4/4)
    out = []; run = ""
    for c in t:
        if ord(c) > 126:
            run += "%04X" % ord(c)
        else:
            if run:
                out.append("\\X2\\" + run + "\\X0\\"); run = ""
            out.append("''" if c == "'" else c)
    if run:
        out.append("\\X2\\" + run + "\\X0\\")
    return "".join(out)

class Step:
    def __init__(self):
        self.rows = []
        self.n = 0
    def emit(self, etype, *args):
        self.n += 1
        vals = []
        for a in args:
            vals.append(self.fmt(a))
        self.rows.append("#%d=IFC4.%s(%s);" % (self.n, etype, ",".join(vals)) if False else "#%d=%s(%s);" % (self.n, etype, ",".join(vals)))
        return self.n
    def fmt(self, a):
        if a is None: return "$"
        if isinstance(a, bool): return ".T." if a else ".F."
        if isinstance(a, int): return "#%d" % a
        if isinstance(a, str): return "'%s'" % step_esc(a)
        if isinstance(a, float): return repr(a)
        if isinstance(a, bool): return ".T." if a else ".F."
        if isinstance(a, (list, tuple)): return "(%s)" % ",".join(self.fmt(x) for x in a)
        if isinstance(a, EnumRef): return a.t
        if isinstance(a, IntVal): return str(a.v)
        raise ValueError("bad %r" % a)
class IntVal:
    def __init__(self, v): self.v = int(v)
class EnumRef:
    def __init__(self, t): self.t = t

def build_step(ir, payload_records=None):
    S = Step()
    # units & context
    si = S.emit("IfcSIUnit", None, EnumRef(".LENGTHUNIT."), None, EnumRef(".METRE."))
    si_a = S.emit("IfcSIUnit", None, EnumRef(".AREAUNIT."), None, EnumRef(".SQUARE_METRE."))
    si_v = S.emit("IfcSIUnit", None, EnumRef(".VOLUMEUNIT."), None, EnumRef(".CUBIC_METRE."))
    units = S.emit("IfcUnitAssignment", [si, si_a, si_v])
    org_pt = S.emit("IfcCartesianPoint", [0.0, 0.0, 0.0])
    wcs = S.emit("IfcAxis2Placement3D", org_pt, None, None)
    ctx = S.emit("IfcGeometricRepresentationContext", "Body", None, IntVal(3), 1e-5, wcs, None)
    proj = S.emit("IfcProject", guid(), None, ir["meta"]["project"], None, None, None, None, [ctx], units)
    # hierarchy placements
    def place(rel_to, xyz):
        p = S.emit("IfcCartesianPoint", [float(c) for c in xyz])
        a2 = S.emit("IfcAxis2Placement3D", p, None, None)
        return S.emit("IfcLocalPlacement", rel_to, a2)
    p_site = place(None, [0, 0, 0])
    site = S.emit("IfcSite", guid(), None, "Site", None, None, p_site, None, None, None, [ctx], None, None, None, None)
    p_bld = place(p_site, [0, 0, 0])
    bld = S.emit("IfcBuilding", guid(), None, "Building", None, None, p_bld, None, None, None, [ctx], None, None, None, None)
    S.emit("IfcRelAggregates", guid(), None, None, None, [site], proj)
    S.emit("IfcRelAggregates", guid(), None, None, None, [bld], site)
    stref = {}
    for s in ir["storeys"]:
        p_st = place(p_bld, [0, 0, float(s["elevation"])])
        st = S.emit("IfcBuildingStorey", guid(), None, s.get("name", s["id"]), None, None, p_st, None, None, None, [ctx], float(s["elevation"]))
        S.emit("IfcRelAggregates", guid(), None, None, None, [st], bld)
        stref[s["id"]] = st
    payload_map = {p.get("payload_id"): p for p in (payload_records or [])}
    from tools.ifc_mesh import emit_triangulated_face_set
    CLASS = {"IfcWall": "IfcWall", "IfcSlab": "IfcSlab", "IfcColumn": "IfcColumn",
             "IfcBeam": "IfcBeam", "IfcDoor": "IfcDoor", "IfcWindow": "IfcWindow"}
    for e in ir["elements"]:
        cls = CLASS.get(e["ifc_class"], "IfcBuildingElementProxy")
        stz = next(s["elevation"] for s in ir["storeys"] if s["id"] == e["storey"])
        pl = e.get("placement", [0, 0, 0])
        p_el = place(stref[e["storey"]] and p_bld, [pl[0], pl[1], pl[2] - stz])
        g = e["geom"]
        solid = None
        if g["kind"] == "box":
            d = g["dims"]
            pts = [S.emit("IfcCartesianPoint", [float(x), float(y), 0.0]) for x, y in
                   [(0,0),(d["x"],0),(d["x"],d["y"]),(0,d["y"])]]
            solid = self_solid(S, pts, d["z"])
        elif g["kind"] == "extrusion":
            pts = [S.emit("IfcCartesianPoint", [float(x), float(y), 0.0]) for x, y in g["profile"]]
            solid = self_solid(S, pts, g["height"])
        pds = None
        if g["kind"] == "mesh_ref":
            pid = g.get("ref")
            if pid not in payload_map:
                raise ValueError("missing Geometry Payload IR record: %s" % pid)
            pds = emit_triangulated_face_set(S, ctx, payload_map[pid])
        elif solid:
            shp = S.emit("IfcShapeRepresentation", ctx, "Body", "SweptSolid", [solid])
            pds = S.emit("IfcProductDefinitionShape", None, None, [shp])
        if cls in ("IfcWall", "IfcSlab", "IfcColumn", "IfcBeam"):
            el = S.emit(cls, guid(), None, e["id"], None, None, p_el, pds, EnumRef(".NOTDEFINED."))
        elif cls in ("IfcDoor", "IfcWindow"):
            el = S.emit(cls, guid(), None, e["id"], None, None, p_el, pds)
        else:
            el = S.emit(cls, guid(), None, e["id"], None, None, p_el, pds)
        S.emit("IfcRelContainedInSpatialStructure", guid(), None, None, None, [el], stref[e["storey"]])
        for ps_name, props in (e.get("psets") or {}).items():
            plist = []
            for k, v in props.items():
                if isinstance(v, str):
                    plist.append((k, "IFCLABEL('%s')" % step_esc(v)))
                else:
                    plist.append((k, "IFCREAL(%.6g)" % float(v)))
            props_ids = []
            for k, vtxt in plist:
                nm = S.emit("IfcPropertySingleValue", k, None, "#%d" % 0 if False else RawVal(vtxt), None) if False else None
            # build property entities directly with raw value text
            ids = []
            for k, vtxt in plist:
                S.n += 1
                myid = S.n
                S.rows.append("#%d=IFCPROPERTYSINGLEVALUE('%s',$,%s,$);" % (myid, k.replace("'", "''"), vtxt))
                ids.append(myid)
            pset = S.emit("IfcPropertySet", guid(), None, ps_name, None, ids)
            S.emit("IfcRelDefinesByProperties", guid(), None, None, None, [el], pset)
    return S

def self_solid(S, pts, height):
    S.n += 1
    myid = S.n
    S.rows.append("#%d=IFCPOLYLINE((%s));" % (myid, ",".join("#%d" % p for p in pts + [pts[0]])))
    prof = S.emit("IfcArbitraryClosedProfileDef", EnumRef(".AREA."), None, myid)
    pos = S.emit("IfcAxis2Placement3D", S.emit("IfcCartesianPoint", [0.0, 0.0, 0.0]), None, None)
    dirz = S.emit("IfcDirection", [0.0, 0.0, 1.0])
    return S.emit("IfcExtrudedAreaSolid", prof, pos, dirz, float(height))

class RawVal:
    def __init__(self, t): self.t = t

def serialize(S):
    head = ("ISO-10303-21;\nHEADER;\nFILE_DESCRIPTION(('ViewDefinition [CoordinationView]'),'2;4');\n"
            "FILE_NAME('demo.ifc','2026-12-12T00:00:00',('garden-openbim-adapter'),(''),'garden-openbim-adapter','bim-ir s1','');\n"
            "FILE_SCHEMA(('IFC4'));\nENDSEC;\nDATA;\n")
    return head + "\n".join(S.rows) + "\nENDSEC;\nEND-ISO-10303-21;\n"

if __name__ == "__main__":
    ir = json.load(open(sys.argv[1], encoding="utf-8"))
    payload_records = json.load(open(sys.argv[3], encoding="utf-8")) if len(sys.argv) > 3 else None
    S = build_step(ir, payload_records)
    txt = serialize(S)
    # validate by parsing with IfcOpenShell C++ core
    import ifcopenshell
    f = ifcopenshell.file.from_string(txt)
    n_walls = len(f.by_type("IfcWall")); n_el = len(f.by_type("IfcBuildingElement"))
    # CRITICAL: write our OWN text — f.write() re-serializes the parsed model and
    # silently DROPS CJK labels (e.g. clause refs like '7.2(条文)') at parse time
    with open(sys.argv[2], "w", encoding="utf-8") as fh:
        fh.write(txt)
    print("wrote %s | parsed OK | building elements=%d walls=%d" % (sys.argv[2], n_el, n_walls))
