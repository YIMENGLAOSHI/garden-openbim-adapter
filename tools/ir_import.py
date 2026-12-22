# -*- coding: utf-8 -*-
"""ir_import.py — 输入层扩展：外部格式 → Canonical IR（零依赖 stdlib）。

补齐输入短板：本仓此前 IR 只有"手写 JSON / Dynamo"两条入口，ir_to_ifc / export_dxf
只出不进；roundtrip.py 做 IFC→IR' 又绑死 ifcopenshell。本模块提供：

  IFC (.ifc)  → IR   解析本仓 ir_to_ifc 吐出的 STEP 子集（拉伸棱柱 + psets +
                     楼层包含），零依赖闭环；非本子集（CSG/B样条/NURBS/曲面）
                     显式 NOT_SUPPORTED，不静默近似。
  STL (.stl)  → IR   ASCII/二进制三角网格 → 单个 mesh_ref 元素（bbox+计数+sha256）。
  OBJ (.obj)  → IR   v/f → mesh_ref。
  3MF (.3mf)  → IR   zip+xml → mesh_ref。
  GLB (.glb)  → IR   glTF2 二进制容器 POSITION accessor 直读 → mesh_ref（材质/动画 NOT_PARSED）。
  PLY (.ply)  → IR   ascii / binary_little_endian → mesh_ref 点集（big_endian NOT_SUPPORTED）。

网格类一律登记为 mesh_ref（is_parametric_brep=False），绝不假装转成 B-rep——
"缺失即声明"纪律。每个 IR 的 meta.provenance 记录源格式与源文件 sha256。

用法::
    python ir_import.py <in.ifc|in.stl|in.obj|in.3mf> <out.ir.json>
    python ir_import.py selftest
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import zipfile
import xml.etree.ElementTree as ET

SUPPORTED = (".ifc", ".stl", ".obj", ".3mf", ".dxf", ".glb", ".ply")


def _sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for blk in iter(lambda: fh.read(65536), b""):
            h.update(blk)
    return h.hexdigest()


# ---------------------------------------------------------------- STEP 解析
def _tokenize_step(text):
    """返回 {id: (TYPE, [arg_nodes])}；arg 节点为元组标签结构。"""
    ents = {}
    # 逐实体：#N=TYPE(...);  允许跨行
    for m in re.finditer(r"#(\d+)\s*=\s*([A-Za-z_][\w]*)\s*\(", text):
        eid = int(m.group(1))
        etype = m.group(2).upper()
        i = m.end() - 1  # 指向 '('
        node, j = _parse_paren_list(text, i)
        ents[eid] = (etype, node[1])
    return ents


def _skip_ws(s, i):
    while i < len(s) and s[i] in " \t\r\n":
        i += 1
    return i


def _parse_paren_list(s, i):
    """s[i]=='(' → ('list',[...])"""
    assert s[i] == "(", (i, s[i:i+10])
    i += 1
    items = []
    i = _skip_ws(s, i)
    if i < len(s) and s[i] == ")":
        return ("list", items), i + 1
    while True:
        val, i = _parse_value(s, i)
        items.append(val)
        i = _skip_ws(s, i)
        if i < len(s) and s[i] == ",":
            i += 1
            continue
        if i < len(s) and s[i] == ")":
            return ("list", items), i + 1
        raise ValueError("unbalanced list at %d: %r" % (i, s[i:i+20]))


def _parse_value(s, i):
    i = _skip_ws(s, i)
    c = s[i]
    if c == "(":
        return _parse_paren_list(s, i)
    if c == "#":
        m = re.match(r"#(\d+)", s[i:])
        return ("ref", int(m.group(1))), i + m.end()
    if c == "'":
        j = i + 1
        buf = []
        while j < len(s):
            if s[j] == "'":
                if j + 1 < len(s) and s[j + 1] == "'":
                    buf.append("'"); j += 2; continue
                j += 1; break
            buf.append(s[j]); j += 1
        return ("str", _unesc_step("".join(buf))), j
    if c == ".":
        m = re.match(r"\.([^.]*)\.", s[i:])
        return ("enum", m.group(1)), i + m.end()
    if c in "$*":
        return ("null", c), i + 1
    m = re.match(r"([+-]?[\d.]+(?:[eE][+-]?\d+)?)", s[i:])
    if m:
        return ("num", _num(m.group(1))), i + m.end()
    m = re.match(r"([A-Za-z_][\w]*)\s*\(", s[i:])
    if m:  # typed value 如 IFCREAL(1.0) / IFCLABEL('x')
        inner, j = _parse_paren_list(s, i + m.end() - 1)
        return ("typed", m.group(1).upper(), inner[1]), j
    raise ValueError("bad value at %d: %r" % (i, s[i:i+20]))


def _num(t):
    return float(t) if ("." in t or "e" in t or "E" in t) else int(t)


def _unesc_step(s):
    # \X2\XXXX...\X0\ → UTF-16BE 字符；'' 已在词法还原
    def repl(mo):
        hexs = mo.group(1)
        try:
            return bytes.fromhex(hexs).decode("utf-16-be")
        except Exception:
            return ""
    s = re.sub(r"\\X2\\([0-9A-Fa-f]+)\\X0\\", repl, s)
    s = re.sub(r"\\X\\([0-9A-Fa-f]{2})", lambda m: chr(int(m.group(1), 16)), s)
    return s


def _coords(listnode):
    return [float(x[1]) for x in listnode[1] if x[0] == "num"]


def ifc_to_ir(path):
    text = open(path, encoding="utf-8", errors="replace").read()
    E = _tokenize_step(text)
    # 反查：point id -> coords；polyline id -> ordered point refs
    def arg(eid, k):
        return E[eid][1][k]

    def ref_id(node):
        return node[1] if node and node[0] == "ref" else None

    # storeys: id -> (name, elevation_z)
    storeys = {}
    for eid, (ty, a) in E.items():
        if ty == "IFCBUILDINGSTOREY":
            name = a[2][1] if a[2][0] == "str" else str(eid)
            elev = a[10][1] if len(a) > 10 and a[10][0] == "num" else 0.0
            storeys[eid] = (name, float(elev))
    # containment: element -> storey
    contain = {}
    for eid, (ty, a) in E.items():
        if ty == "IFCRELCONTAINEDINSPATIALSTRUCTURE":
            st = ref_id(a[5])
            for el in a[4][1]:
                contain[el[1]] = st
    # psets: element -> {pset_name: {prop: val}}
    props_by_el = {}
    pset_of_rel = {}
    for eid, (ty, a) in E.items():
        if ty == "IFCRELDEFINESBYPROPERTIES":
            elids = [r[1] for r in a[4][1]]
            ps = ref_id(a[5])
            for e in elids:
                props_by_el.setdefault(e, []).append(ps)
    pset_cache = {}

    def pset_dict(ps):
        if ps in pset_cache:
            return pset_cache[ps]
        ty, a = E[ps]
        pname = a[2][1]
        d = {}
        for pref in a[4][1]:
            pid = pref[1]
            pty, pa = E[pid]
            if pty == "IFCPROPERTYSINGLEVALUE":
                key = pa[0][1]
                vnode = pa[2]
                val = _prop_value(vnode)
                d[key] = val
        out = {pname: d}
        pset_cache[ps] = out
        return out

    def _prop_value(vnode):
        if not vnode:
            return None
        if vnode[0] == "typed":
            t, items = vnode[1], vnode[2]
            if items and items[0][0] == "num":
                return items[0][1]
            if items and items[0][0] == "str":
                return items[0][1]
        if vnode[0] == "ref":
            rty, ra = E[vnode[1]]
            if ra:
                return _prop_value(ra[0])
        if vnode[0] == "num":
            return vnode[1]
        if vnode[0] == "str":
            return vnode[1]
        return None

    def local_xyz(eid):
        """IfcLocalPlacement -> 绝对 [x,y,z]（仅本仓子集：单链，忽略轴旋转）。"""
        x = y = z = 0.0
        cur = eid
        seen = 0
        while cur and seen < 12:
            ty, a = E[cur]
            if ty != "IFCLOCALPLACEMENT":
                break
            ax = ref_id(a[1])
            if ax:
                aty, aa = E[ax]
                if aty == "IFCAXIS2PLACEMENT3D":
                    pid = ref_id(aa[1])
                    if pid:
                        c = _coords(E[pid][1][0])
                        if len(c) >= 3:
                            x += c[0]; y += c[1]; z += c[2]
            cur = ref_id(a[0])
            seen += 1
        return [x, y, z]

    def geom_of(shape_eid):
        """IfcProductDefinitionShape -> ('extrusion', profile_pts, height) 或 None。"""
        if not shape_eid:
            return None
        sty, sa = E[shape_eid]
        for rep in sa[2][1]:
            rid = rep[1]
            if E[rid][0] != "IFCSHAPEREPRESENTATION":
                continue
            for item in E[rid][1][3][1]:
                iid = item[1]
                ity, ia = E[iid]
                if ity == "IFCEXTRUDEDAREASOLID":
                    prof = ref_id(ia[0])
                    depth = ia[3][1] if ia[3][0] == "num" else None
                    pts = _profile_points(prof)
                    if pts and depth is not None:
                        return ("extrusion", pts, float(depth))
        return None

    def _profile_points(prof):
        if not prof:
            return None
        pty, pa = E[prof]
        if pty != "IFCARBITRARYCLOSEDPROFILEDEF":
            return None
        poly = ref_id(pa[2])
        if not poly or E[poly][0] != "IFCPOLYLINE":
            return None
        pts = []
        for pref in E[poly][1][0][1]:
            c = _coords(E[pref[1]][1][0])
            if len(c) >= 2:
                pts.append([c[0], c[1]])
        if len(pts) >= 2 and pts[0] == pts[-1]:
            pts = pts[:-1]
        return pts

    # 元素
    ELEMENT_TYPES = {"IFCWALL": "IfcWall", "IFCSLAB": "IfcSlab", "IFCCOLUMN": "IfcColumn",
                     "IFCBEAM": "IfcBeam", "IFCDOOR": "IfcDoor", "IFCWINDOW": "IfcWindow",
                     "IFCBUILDINGELEMENTPROXY": "IfcBuildingElementProxy"}
    id_to_storey_name = {}
    elements = []
    unsupported = 0
    for eid, (ty, a) in E.items():
        if ty not in ELEMENT_TYPES:
            continue
        name = a[2][1] if len(a) > 2 and a[2][0] == "str" else "e%d" % eid
        placement = local_xyz(ref_id(a[5])) if len(a) > 5 and a[5][0] == "ref" else [0, 0, 0]
        g = geom_of(ref_id(a[6])) if len(a) > 6 and a[6][0] == "ref" else None
        if g is None:
            unsupported += 1
            continue
        kind, pts, height = g
        st = contain.get(eid)
        st_name, st_elev = storeys.get(st, ("Level_0", 0.0))
        id_to_storey_name[st] = st_name
        # 绝对 z = 局部 z + 楼层标高（ir_to_ifc 存的是 pl_z - stz）
        placement[2] = placement[2] + st_elev
        el = {"id": name, "ifc_class": ELEMENT_TYPES[ty], "storey": "S_%s" % st,
              "geom": {"kind": kind, "profile": pts, "height": height},
              "placement": placement}
        pd = {}
        for ps in props_by_el.get(eid, []):
            pd.update(pset_dict(ps))
        if pd:
            el["psets"] = pd
        elements.append(el)

    storey_list = [{"id": "S_%s" % sid, "elevation": elev, "name": nm}
                   for sid, (nm, elev) in storeys.items()]
    ir = {
        "meta": {"project": "imported-from-ifc", "units": "m",
                 "provenance": "ir_import IFC sha256=%s subset=extruded-prisms" % _sha(path)},
        "storeys": storey_list or [{"id": "S_0", "elevation": 0.0, "name": "Level_0"}],
        "elements": elements,
    }
    if unsupported:
        ir["meta"]["provenance"] += " NOT_SUPPORTED=%d" % unsupported
    return ir


# ---------------------------------------------------------------- 网格登记
def _mesh_element(name, path, nverts, ntris, bbox):
    return {"id": name, "ifc_class": "IfcBuildingElementProxy", "storey": "S_0",
            "geom": {"kind": "mesh_ref", "ref": os.path.basename(path)},
            "psets": {"imported_mesh": {
                "source_sha256": _sha(path), "vertices": nverts, "triangles": ntris,
                "bbox_min": bbox[0], "bbox_max": bbox[1],
                "is_parametric_brep": False}}}


def _wrap_mesh(path, el, units):
    return {"meta": {"project": "imported-mesh", "units": units,
                     "provenance": "ir_import %s sha256=%s (mesh_ref, not converted to B-rep)"
                     % (os.path.splitext(path)[1].lstrip(".").upper(), _sha(path))},
            "storeys": [{"id": "S_0", "elevation": 0.0, "name": "Level_0"}],
            "elements": [el]}


def _bbox_update(bx, p):
    for i in range(3):
        bx[0][i] = min(bx[0][i], p[i])
        bx[1][i] = max(bx[1][i], p[i])


def obj_to_ir(path):
    verts = []
    ntris = 0
    bx = [[1e30] * 3, [-1e30] * 3]
    for line in open(path, encoding="utf-8", errors="replace"):
        t = line.split()
        if not t:
            continue
        if t[0] == "v" and len(t) >= 4:
            p = [float(t[1]), float(t[2]), float(t[3])]
            verts.append(p); _bbox_update(bx, p)
        elif t[0] == "f" and len(t) >= 4:
            ntris += len(t) - 3
    if not verts:
        raise ValueError("empty OBJ")
    name = os.path.splitext(os.path.basename(path))[0]
    return _wrap_mesh(path, _mesh_element(name, path, len(verts), ntris, bx), "m")


def stl_to_ir(path):
    raw = open(path, "rb").read()
    verts = []
    bx = [[1e30] * 3, [-1e30] * 3]
    ntris = 0
    if raw[:5].lower() == b"solid" and b"facet" in raw[:2000]:
        # ASCII
        cur = []
        for line in raw.decode("utf-8", "replace").splitlines():
            t = line.split()
            if t and t[0] == "vertex" and len(t) >= 4:
                p = [float(t[1]), float(t[2]), float(t[3])]
                cur.append(p); verts.append(p); _bbox_update(bx, p)
                if len(cur) == 3:
                    ntris += 1; cur = []
    else:
        import struct
        n = struct.unpack("<I", raw[80:84])[0]
        off = 84
        for _ in range(n):
            if off + 50 > len(raw):
                break
            # normal(12) + 3*vertex(36) + attr(2)
            for k in range(3):
                x, y, z = struct.unpack("<3f", raw[off + 12 + 12 * k: off + 12 + 12 * k + 12])
                p = [x, y, z]; verts.append(p); _bbox_update(bx, p)
            ntris += 1
            off += 50
    if not verts:
        raise ValueError("empty/unknown STL")
    name = os.path.splitext(os.path.basename(path))[0]
    return _wrap_mesh(path, _mesh_element(name, path, len(verts), ntris, bx), "m")


def threemf_to_ir(path):
    with zipfile.ZipFile(path) as z:
        model = None
        for nm in z.namelist():
            if nm.endswith(".model") or "3DModel" in nm:
                model = nm
                break
        if not model:
            raise ValueError("3MF: no model xml found")
        xmlb = z.read(model)
    root = ET.fromstring(xmlb)
    ns = {"m": root.tag.split("}")[0].strip("{")} if "}" in root.tag else {}
    verts = []
    ntris = 0
    bx = [[1e30] * 3, [-1e30] * 3]
    units = "mm"
    for obj in root.iter():
        if obj.tag.split("}")[-1] == "unit" or obj.attrib.get("unit"):
            units = obj.attrib.get("unit", units)
        if obj.tag.split("}")[-1] == "vertex":
            p = [float(obj.attrib.get("x", 0)), float(obj.attrib.get("y", 0)),
                 float(obj.attrib.get("z", 0))]
            verts.append(p); _bbox_update(bx, p)
        if obj.tag.split("}")[-1] == "triangle":
            ntris += 1
    if not verts:
        raise ValueError("empty 3MF")
    name = os.path.splitext(os.path.basename(path))[0]
    return _wrap_mesh(path, _mesh_element(name, path, len(verts), ntris, bx), units)


def dxf_to_ir(path, height=3.0):
    """DXF R12 → IR：闭合 POLYLINE → extrusion（height 为申报的合成参数，
    2D 源不含高度——缺失即声明）。LINE 段按首尾相连串接为折线，串不上的记 issue。
    图层名 → 楼层。CIRCLE/ARC/TEXT 不支持，计入 issues。"""
    toks = [l.strip() for l in open(path, encoding="utf-8", errors="replace")]
    pairs = list(zip(toks[0::2], toks[1::2]))
    layers = set()
    units_map = {"6": "m", "4": "mm"}
    units = "m"
    elements = []
    issues = []
    i = 0
    n = len(pairs)
    while i < n - 1:
        code, val = pairs[i]
        if code == "9" and val == "$INSUNITS":
            units = units_map.get(pairs[i + 1][1], "undeclared")
        if code == "0" and val == "POLYLINE":
            layer = "0"
            closed = False
            pts = []
            j = i + 1
            while j < n and pairs[j][0] != "0":
                if pairs[j][0] == "8":
                    layer = pairs[j][1]
                if pairs[j][0] == "70" and pairs[j][1].startswith("1"):
                    closed = True
                j += 1
            k = j
            while k < n:
                if pairs[k] == ("0", "VERTEX"):
                    x = y = None
                    m = k + 1
                    while m < n and pairs[m][0] != "0":
                        if pairs[m][0] == "10":
                            x = float(pairs[m][1])
                        if pairs[m][0] == "20":
                            y = float(pairs[m][1])
                        m += 1
                    if x is not None and y is not None:
                        pts.append([x, y])
                    k = m
                    continue
                if pairs[k] == ("0", "SEQEND"):
                    break
                if pairs[k][0] == "0":
                    break
                k += 1
            if closed and len(pts) >= 3:
                layers.add(layer)
                elements.append({"id": "dx_%d" % (len(elements) + 1),
                                 "ifc_class": "IfcBuildingElementProxy",
                                 "storey": "S_%s" % layer.replace(" ", "_"),
                                 "geom": {"kind": "extrusion", "profile": pts,
                                          "height": float(height)}})
            elif len(pts) >= 2:
                issues.append("open-polyline skipped (%d pts)" % len(pts))
            i = k + 1
            continue
        if code == "0" and val in ("CIRCLE", "ARC", "TEXT", "SPLINE"):
            issues.append("unsupported-entity %s" % val)
        i += 1
    storeys = [{"id": "S_%s" % ly.replace(" ", "_"), "elevation": 0.0, "name": ly}
               for ly in sorted(layers)] or [{"id": "S_0", "elevation": 0.0, "name": "0"}]
    prov = ("ir_import DXF sha256=%s synthetic-height=%g units=%s"
            % (_sha(path), height, units))
    if issues:
        prov += " ISSUES=%d" % len(issues)
    return {"meta": {"project": "imported-from-dxf", "units": units,
                     "provenance": prov},
            "storeys": storeys, "elements": elements}


_COMP = {5120: "b", 5121: "B", 5122: "h", 5123: "H", 5124: "i", 5125: "I", 5126: "f"}
_TUP = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}


def glb_to_ir(path):
    """glTF 二进制容器 → mesh_ref（stdlib struct 解 POSITION accessor）。
    glTF 单位约定为米；不解析材质/动画，只取几何。"""
    import struct
    raw = open(path, "rb").read()
    if len(raw) < 12 or raw[:4] != b"glTF":
        raise ValueError("not a GLB (magic)")
    ver, total = struct.unpack("<2I", raw[4:12])
    off, gj, binch = 12, None, b""
    while off + 8 <= len(raw):
        clen, ctype = struct.unpack("<2I", raw[off:off + 8])
        off += 8
        chunk = raw[off:off + clen]
        off += clen
        if ctype == 0x4E4F536A:            # 'JSON'
            gj = json.loads(chunk.decode("utf-8"))
        elif ctype == 0x004E4942:          # 'BIN\0'
            binch = chunk
    if not gj or "meshes" not in gj:
        raise ValueError("GLB: no JSON mesh chunk")
    acc = gj.get("accessors", [])
    bviews = gj.get("bufferViews", [])
    elements = []
    for mi, mesh in enumerate(gj["meshes"]):
        verts = []
        ntris = 0
        bx = [[1e30] * 3, [-1e30] * 3]
        for prim in mesh.get("primitives", []):
            pi = prim.get("attributes", {}).get("POSITION")
            if pi is None:
                continue
            a = acc[pi]
            bv = bviews[a["bufferView"]]
            fmt = _COMP[a.get("componentType", 5126)]
            ncomp = _TUP.get(a.get("type", "VEC3"), 3)
            base = bv.get("byteOffset", 0) + a.get("byteOffset", 0)
            stride = bv.get("byteStride") or ncomp * struct.calcsize(fmt)
            for k in range(a["count"]):
                p = struct.unpack_from("<" + fmt * ncomp, binch, base + k * stride)
                pt = [float(p[0]), float(p[1]), float(p[2] if ncomp >= 3 else 0.0)]
                verts.append(pt); _bbox_update(bx, pt)
            ii = prim.get("indices")
            if ii is not None:
                ntris += acc[ii]["count"] // 3
        if not verts:
            continue
        nm = (mesh.get("name") or "mesh_%d" % mi).replace(" ", "_")
        el = _mesh_element(nm, path, len(verts), ntris, bx)
        el["storey"] = "S_0"
        el["geom"]["ref"] = "%s#%s" % (os.path.basename(path), nm)
        elements.append(el)
    if not elements:
        raise ValueError("empty GLB")
    ir = {"meta": {"project": "imported-glb", "units": "m",
                   "provenance": "ir_import GLB sha256=%s (mesh_ref, geometry only; "
                   "materials/animations NOT_PARSED)" % _sha(path)},
          "storeys": [{"id": "S_0", "elevation": 0.0, "name": "Level_0"}],
          "elements": elements}
    return ir


_PLY_T = {"char": "b", "int8": "b", "uchar": "B", "uint8": "B",
          "short": "h", "int16": "h", "ushort": "H", "uint16": "H",
          "int": "i", "int32": "i", "uint": "I", "uint32": "I",
          "float": "f", "float32": "f", "double": "d", "float64": "d"}


def ply_to_ir(path):
    """PLY（ascii / binary_little_endian）→ mesh_ref 点集/网格登记。
    binary_big_endian 显式 NOT_SUPPORTED，不字节序猜测。"""
    import struct
    raw = open(path, "rb").read()
    if not raw.startswith(b"ply"):
        raise ValueError("not a PLY")
    idx = raw.find(b"end_header")
    if idx < 0:
        raise ValueError("PLY: no end_header")
    head = raw[:idx].decode("ascii", "replace")
    body_off = raw.find(b"\n", idx) + 1
    fmt = "ascii"
    elems = []          # (name, count, [(ptype, pname)])
    cur = None
    for line in head.splitlines():
        t = line.split()
        if not t:
            continue
        if t[0] == "format":
            fmt = t[1]
        elif t[0] == "element":
            cur = (t[1], int(t[2]), [])
            elems.append(cur)
        elif t[0] == "property" and cur is not None:
            if t[1] == "list":
                # property list <count_type> <value_type> <name>
                nm = t[4] if len(t) >= 5 else "list"
                cur[2].append(("list", t[2], t[3], nm))
            else:
                cur[2].append(("val", t[1], t[2]))
    if fmt == "binary_big_endian":
        raise ValueError("PLY binary_big_endian NOT_SUPPORTED (declared, not guessed)")
    verts, ntris = [], 0
    bx = [[1e30] * 3, [-1e30] * 3]
    if fmt == "ascii":
        tok = raw[body_off:].decode("ascii", "replace").split()
        p = 0
        for ename, cnt, props in elems:
            for _ in range(cnt):
                vals = {}
                xyzi = {}
                for kind, a, b, *rest in props:
                    if kind == "val":
                        vals[b] = float(tok[p]); p += 1
                        if b in ("x", "y", "z"):
                            xyzi[b] = vals[b]
                    else:  # list: a=count_type b=value_type rest[0]=name
                        n = int(float(tok[p])); p += 1
                        vals[rest[0]] = [tok[p + k] for k in range(n)]
                        p += n
                if ename.lower() == "vertex" and len(xyzi) == 3:
                    pt = [xyzi["x"], xyzi["y"], xyzi["z"]]
                    verts.append(pt); _bbox_update(bx, pt)
                if ename.lower() == "face" and "vertex_indices" in vals:
                    ntris += max(0, len(vals["vertex_indices"]) - 2)
    elif fmt == "binary_little_endian":
        off = body_off
        for ename, cnt, props in elems:
            for _ in range(cnt):
                vals = {}
                xyzi = {}
                for kind, a, b, *rest in props:
                    if kind == "val":
                        f = _PLY_T[a]
                        v = struct.unpack_from("<" + f, raw, off)[0]
                        off += struct.calcsize("<" + f)
                        vals[b] = float(v)
                        if b in ("x", "y", "z"):
                            xyzi[b] = float(v)
                    else:
                        cf = _PLY_T[a]
                        n = struct.unpack_from("<" + cf, raw, off)[0]
                        off += struct.calcsize("<" + cf)
                        vf = _PLY_T[b]
                        vals[rest[0]] = struct.unpack_from("<" + vf * n, raw, off) if n else ()
                        off += n * struct.calcsize("<" + vf)
                if ename.lower() == "vertex" and len(xyzi) == 3:
                    pt = [xyzi["x"], xyzi["y"], xyzi["z"]]
                    verts.append(pt); _bbox_update(bx, pt)
                if ename.lower() == "face":
                    for key in ("vertex_indices", "vertex_indexes", "list"):
                        if key in vals:
                            ntris += max(0, len(vals[key]) - 2)
                            break
    else:
        raise ValueError("PLY format '%s' NOT_SUPPORTED" % fmt)
    if not verts:
        raise ValueError("empty PLY")
    name = os.path.splitext(os.path.basename(path))[0]
    el = _mesh_element(name, path, len(verts), ntris, bx)
    return _wrap_mesh(path, el, "undeclared")   # PLY 头不声明单位——如实写 undeclared


def to_ir(path):
    ext = os.path.splitext(path)[1].lower()
    if ext == ".ifc":
        return ifc_to_ir(path)
    if ext == ".dxf":
        return dxf_to_ir(path)
    if ext == ".glb":
        return glb_to_ir(path)
    if ext == ".ply":
        return ply_to_ir(path)
    if ext == ".obj":
        return obj_to_ir(path)
    if ext == ".stl":
        return stl_to_ir(path)
    if ext == ".3mf":
        return threemf_to_ir(path)
    raise ValueError("unsupported source format: %s (try %s)" % (ext, SUPPORTED))


# ---------------------------------------------------------------- selftest
def selftest():
    import tempfile
    here = os.path.dirname(__file__)
    repo = os.path.normpath(os.path.join(here, ".."))

    # 1) IFC 闭环：用已提交产物 results/demo.ifc，对照源 IR
    src = json.load(open(os.path.join(repo, "ir/examples/demo_3storey.json"), encoding="utf-8"))
    ifcp = os.path.join(repo, "results/demo.ifc")
    ir2 = ifc_to_ir(ifcp)

    def vol(e):
        g = e["geom"]
        if g["kind"] == "box":
            return g["dims"]["x"] * g["dims"]["y"] * g["dims"]["z"]
        if g["kind"] in ("extrusion", "polyline_prism"):
            pts = g["profile"]; a = 0.0
            for i in range(len(pts)):
                x1, y1 = pts[i][:2]; x2, y2 = pts[(i + 1) % len(pts)][:2]
                a += x1 * y2 - x2 * y1
            return abs(a) / 2 * g["height"]
        return None
    v0 = {e["id"]: vol(e) for e in src["elements"] if vol(e)}
    v1 = {e["id"]: vol(e) for e in ir2["elements"] if vol(e)}
    assert v0 and set(v1) == set(v0), ("round-trip lost elements", sorted(v0), sorted(v1))
    for k in v1:
        assert abs(v1[k] - v0[k]) / max(v0[k], 1e-9) < 1e-6, (k, v0[k], v1[k])
    # pset 往返
    w0 = next(e for e in src["elements"] if e.get("psets"))
    w1 = next(e for e in ir2["elements"] if e["id"] == w0["id"])
    assert w1.get("psets"), "psets lost in round-trip"
    # 通过既有校验器
    sys.path.insert(0, here)
    import ir_validate
    assert not ir_validate.validate(ir2), ir_validate.validate(ir2)

    # 2) 网格登记：合成 ASCII STL + OBJ + 3MF
    with tempfile.TemporaryDirectory() as td:
        stl = os.path.join(td, "cube.stl")
        open(stl, "w").write("solid cube\n" + "\n".join(
            "facet normal 0 0 0\nouter loop\nvertex %g %g %g\nendloop\nendfacet" % v
            for v in [(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 0, 0), (1, 1, 0), (0, 1, 0)]
        ) + "\nendsolid cube\n")
        irs = stl_to_ir(stl)
        assert irs["elements"][0]["geom"]["kind"] == "mesh_ref"
        assert irs["elements"][0]["psets"]["imported_mesh"]["triangles"] == 2
        assert not ir_validate.validate(irs), ir_validate.validate(irs)

        obj = os.path.join(td, "t.obj")
        open(obj, "w").write("v 0 0 0\nv 1 0 0\nv 0 1 0\nf 1 2 3\n")
        iro = obj_to_ir(obj)
        assert iro["elements"][0]["psets"]["imported_mesh"]["vertices"] == 3

        # 3MF: zip with model xml
        m3f = os.path.join(td, "m.3mf")
        with zipfile.ZipFile(m3f, "w") as z:
            z.writestr("3D/3DModel/Model.model",
                       '<model unit="millimeter"><object id="1"><mesh>'
                       '<vertices><vertex x="0" y="0" z="0"/><vertex x="2" y="0" z="0"/>'
                       '<vertex x="0" y="2" z="0"/></vertices>'
                       '<triangles><triangle v1="0" v2="1" v3="2"/></triangles>'
                       '</mesh></object></model>')
        irm = threemf_to_ir(m3f)
        assert irm["meta"]["units"] == "millimeter"
        assert irm["elements"][0]["psets"]["imported_mesh"]["bbox_max"][0] == 2.0

        # GLB: 合成单位立方体（8 顶点 POSITION + 36 索引）
        import struct as st
        verts = [(x, y, z) for x in (0, 1) for y in (0, 1) for z in (0, 1)]
        pos = b"".join(st.pack("<3f", *v) for v in verts)
        idx = st.pack("<36H", 0, 1, 2, 0, 2, 3, 4, 5, 6, 4, 6, 7,
                      0, 1, 4, 1, 5, 4, 2, 3, 6, 3, 7, 6,
                      0, 3, 7, 0, 7, 4, 1, 2, 6, 1, 6, 5)
        binch = pos + idx
        gj = {"asset": {"version": "2.0"},
              "accessors": [
                  {"bufferView": 0, "componentType": 5126, "count": 8, "type": "VEC3",
                   "min": [0, 0, 0], "max": [1, 1, 1]},
                  {"bufferView": 1, "componentType": 5123, "count": 36, "type": "SCALAR"}],
              "bufferViews": [
                  {"buffer": 0, "byteOffset": 0, "byteLength": len(pos)},
                  {"buffer": 0, "byteOffset": len(pos), "byteLength": len(idx)}],
              "meshes": [{"name": "cube", "primitives": [
                  {"attributes": {"POSITION": 0}, "indices": 1}]}]}
        gjson = json.dumps(gj).encode("utf-8")
        gjson += b" " * ((4 - len(gjson) % 4) % 4)
        bpad = binch + b"\x00" * ((4 - len(binch) % 4) % 4)
        total = 12 + 8 + len(gjson) + 8 + len(bpad)
        glb = os.path.join(td, "cube.glb")
        open(glb, "wb").write(st.pack("<3I", 0x46546C67, 2, total)
                              + st.pack("<2I", len(gjson), 0x4E4F536A) + gjson
                              + st.pack("<2I", len(bpad), 0x004E4942) + bpad)
        irg = glb_to_ir(glb)
        gm = irg["elements"][0]["psets"]["imported_mesh"]
        assert gm["vertices"] == 8 and gm["triangles"] == 12, gm
        assert gm["bbox_max"] == [1.0, 1.0, 1.0] and irg["meta"]["units"] == "m"
        assert not ir_validate.validate(irg), ir_validate.validate(irg)

        # PLY ascii + binary_little_endian
        pa = os.path.join(td, "t.ply")
        open(pa, "w").write("ply\nformat ascii 1.0\nelement vertex 3\n"
                            "property float x\nproperty float y\nproperty float z\n"
                            "element face 1\nproperty list uchar int vertex_indices\n"
                            "end_header\n0 0 0\n1 0 0\n0 1 0\n3 0 1 2\n")
        irpa = ply_to_ir(pa)
        pm = irpa["elements"][0]["psets"]["imported_mesh"]
        assert pm["vertices"] == 3 and pm["triangles"] == 1, pm
        pb = os.path.join(td, "b.ply")
        hdr = ("ply\nformat binary_little_endian 1.0\nelement vertex 4\n"
               "property float x\nproperty float y\nproperty float z\n"
               "element face 2\nproperty list uchar int vertex_indices\nend_header\n")
        body = b"".join(st.pack("<3f", *v) for v in
                        [(0, 0, 0), (2, 0, 0), (2, 2, 0), (0, 2, 0)])
        body += b"".join(st.pack("<B3i", 3, 0, 1, 2) + st.pack("<B3i", 3, 0, 2, 3)
                        for _ in [0])
        open(pb, "wb").write(hdr.encode() + body)
        irpb = ply_to_ir(pb)
        pmb = irpb["elements"][0]["psets"]["imported_mesh"]
        assert pmb["vertices"] == 4 and pmb["triangles"] == 2, pmb
        assert irpb["meta"]["units"] == "undeclared"     # PLY 头无单位——如实声明

    # 3) provenance 记录源哈希
    assert "sha256=" in ir2["meta"]["provenance"]

    # 4) DXF 闭环：IR→DXF→IR' 足迹面积一致（export_dxf 的逆）
    import export_dxf
    dxf_txt, _iss = export_dxf.build_dxf(src)
    with tempfile.TemporaryDirectory() as td2:
        dp = os.path.join(td2, "rt.dxf")
        open(dp, "w", encoding="ascii").write(dxf_txt)
        ir3 = dxf_to_ir(dp, height=3.0)
    assert len(ir3["elements"]) == len(src["elements"]), len(ir3["elements"])
    assert ir3["meta"]["units"] == "m"          # INSUNITS=6 回读

    def area(pts):
        a = 0.0
        for i in range(len(pts)):
            x1, y1 = pts[i][:2]; x2, y2 = pts[(i + 1) % len(pts)][:2]
            a += x1 * y2 - x2 * y1
        return abs(a) / 2
    a0 = sorted(round(area(e["geom"].get("profile",
          [[0, 0], [e["geom"]["dims"]["x"], 0], [e["geom"]["dims"]["x"], e["geom"]["dims"]["y"]], [0, e["geom"]["dims"]["y"]]]))
          if "dims" in e["geom"] else area(e["geom"]["profile"]), 4)
          for e in src["elements"])
    a1 = sorted(round(area(e["geom"]["profile"]), 4) for e in ir3["elements"])
    assert a0 == a1, (a0, a1)
    assert not ir_validate.validate(ir3), ir_validate.validate(ir3)
    # 5) 回归夹具：proxy 类不得被静默跳过（2026-12-22 交叉核对抓到的真 bug）
    csrc = json.load(open(os.path.join(repo, "ir/packs/chiller_plant_room.json"), encoding="utf-8"))
    cir = ifc_to_ir(os.path.join(repo, "results/packs/chiller_plant_room.ifc"))
    assert {e["id"] for e in csrc["elements"]} == {e["id"] for e in cir["elements"]}, \
        "silent element loss (proxy regression)"
    print("selftest: 22/22 PASS")
    return 0


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "selftest":
        return selftest()
    if len(sys.argv) != 3:
        print(__doc__)
        return 2
    ir = to_ir(sys.argv[1])
    with open(sys.argv[2], "w", encoding="utf-8") as fh:
        json.dump(ir, fh, ensure_ascii=False, indent=1)
    print("wrote %s | elements=%d | provenance=%s"
          % (sys.argv[2], len(ir["elements"]), ir["meta"]["provenance"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
