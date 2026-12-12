# -*- coding: utf-8 -*-
# Dynamo Player script (Revit >=2024, IronPython2-safe: no f-strings)
# Reads demo_3storey.json next to this file, creates Levels/Walls/Floors.
import json, os
import clr
clr.AddReference('RevitAPI')
from Autodesk.Revit.DB import XYZ, Wall, Floor, FloorType, Level, FilteredElementCollector, BuiltInCategory
doc = __revit__.ActiveUIDocument.Document
M_PER_FT = 0.3048
def ft(m): return float(m) / M_PER_FT
ir = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "demo_3storey.json")))
t = __transaction__ if "__transaction__" in dir() else None
if t is None:
    from Autodesk.Revit.DB import Transaction
    t = Transaction(doc, "BimIrImport"); t.Start()
levels = {}
for s in ir["storeys"]:
    lv = Level.Create(doc, ft(s["elevation"])); lv.Name = str(s.get("name", s["id"]))
    levels[s["id"]] = lv
walltypes = FilteredElementCollector(doc).OfCategory(BuiltInCategory.OST_Walls).WhereElementIsElementType()
base_wall = None
for wt in walltypes:
    if wt.get_Name() and "Basic" in wt.get_Name(): base_wall = wt; break
if base_wall is None:
    for wt in walltypes: base_wall = wt; break
floor_type = None
for ft_ in FilteredElementCollector(doc).OfCategory(BuiltInCategory.OST_Floors).WhereElementIsElementType():
    floor_type = ft_; break
made = []
for e in ir["elements"]:
    g = e["geom"]; pl = e.get("placement", [0, 0, 0])
    if e["ifc_class"] == "IfcWall" and g["kind"] == "box":
        d = g["dims"]
        p1 = XYZ(ft(pl[0]), ft(pl[1]), ft(pl[2]))
        p2 = XYZ(ft(pl[0] + d["x"]), ft(pl[1]), ft(pl[2]))
        w = Wall.Create(doc, p1, p2, base_wall.Id, levels[e["storey"]].Id, ft(d["z"]), 0.0, False)
        wid = w[0] if isinstance(w, list) else w.Id
        made.append((e["id"], "wall", wid))
    elif e["ifc_class"] == "IfcSlab" and g["kind"] == "extrusion" and floor_type is not None:
        from Autodesk.Revit.DB import CurveLoop, Line
        loop = CurveLoop()
        pts = g["profile"]; n = len(pts)
        for i in range(n):
            x1, y1 = pts[i]; x2, y2 = pts[(i + 1) % n]
            loop.Append(Line.CreateBound(XYZ(ft(pl[0]+float(x1)), ft(pl[1]+float(y1)), ft(pl[2])),
                                          XYZ(ft(pl[0]+float(x2)), ft(pl[1]+float(y2)), ft(pl[2]))))
        try:
            f = Floor.Create(doc, loop, floor_type.Id, levels[e["storey"]].Id, None, ft(g["height"]), None)
            made.append((e["id"], "floor", f.Id))
        except Exception as ex:
            made.append((e["id"], "floor-FAILED", str(ex)[:80]))
t.Commit()
print("created:", len(made)); [print("  ", m) for m in made]
