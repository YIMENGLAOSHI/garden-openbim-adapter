# -*- coding: utf-8 -*-
"""Read-back audit for IFC4 IfcTriangulatedFaceSet payload exports."""
from __future__ import annotations
import json, math
import ifcopenshell
from tools.ifc_mesh import transform_payload

def audit_mesh_ifc(bim_ir, payload_records, ifc_path, tolerance_m=1e-9):
    payloads={p["payload_id"]:p for p in payload_records}
    f=ifcopenshell.open(ifc_path)
    by_name={}
    for el in f.by_type("IfcProduct"):
        if el.is_a("IfcBuildingElement") and el.Name:
            by_name.setdefault(el.Name,[]).append(el)
    rows=[]; failures=[]
    for el in bim_ir.get("elements",[]):
        geom=el.get("geom") or {}
        if geom.get("kind")!="mesh_ref":
            continue
        eid=el.get("id"); pid=geom.get("ref")
        if pid not in payloads:
            failures.append({"element_id":eid,"code":"SOURCE_PAYLOAD_MISSING","payload_id":pid}); continue
        matches=by_name.get(eid,[])
        if len(matches)!=1:
            failures.append({"element_id":eid,"code":"IFC_ELEMENT_ID_MISSING_OR_DUPLICATE","count":len(matches)}); continue
        product=matches[0]
        reps=product.Representation.Representations if product.Representation else []
        meshes=[]
        for rep in reps:
            if rep.RepresentationIdentifier=="Body":
                meshes.extend([x for x in rep.Items if x.is_a("IfcTriangulatedFaceSet")])
        if len(meshes)!=1:
            failures.append({"element_id":eid,"code":"IFC_TESSELLATION_MISSING_OR_DUPLICATE","count":len(meshes)}); continue
        mesh=meshes[0]
        expected_points,expected_faces,expected_closed=transform_payload(payloads[pid])
        actual_points=[[float(v) for v in p] for p in mesh.Coordinates.CoordList]
        actual_faces=[[int(i) for i in face] for face in mesh.CoordIndex]
        if len(actual_points)!=len(expected_points) or len(actual_faces)!=len(expected_faces):
            failures.append({"element_id":eid,"code":"MESH_COUNT_MISMATCH",
                             "expected_vertices":len(expected_points),"actual_vertices":len(actual_points),
                             "expected_faces":len(expected_faces),"actual_faces":len(actual_faces)})
            continue
        max_delta=max((abs(actual_points[i][j]-expected_points[i][j])
                       for i in range(len(expected_points)) for j in range(3)),default=0.0)
        faces_equal=actual_faces==expected_faces
        closed_equal=bool(mesh.Closed)==bool(expected_closed)
        row={"element_id":eid,"payload_id":pid,"vertex_count":len(actual_points),
             "face_count":len(actual_faces),"max_coordinate_error_m":max_delta,
             "face_indices_exact":faces_equal,"closed_flag_exact":closed_equal,
             "ifc_global_id":product.GlobalId}
        rows.append(row)
        if max_delta>tolerance_m:
            failures.append({"element_id":eid,"code":"COORDINATE_TOLERANCE_EXCEEDED","max_error_m":max_delta})
        if not faces_equal:
            failures.append({"element_id":eid,"code":"FACE_INDEX_MISMATCH"})
        if not closed_equal:
            failures.append({"element_id":eid,"code":"CLOSED_FLAG_MISMATCH"})
    return {"status":"PASS" if rows and not failures else ("BLOCKED" if not rows else "FAIL"),
            "checked_mesh_elements":len(rows),"failures":failures,"rows":rows,
            "tolerances":{"coordinate_absolute_m":tolerance_m,
                          "face_indices":"exact","closed_flag":"exact","element_identity":"exact"},
            "scope":["Checks persisted local tessellation coordinates and topology after IFC reopen.",
                     "Does not independently validate world-placement composition, structural meaning or IFC application interoperability."]}

def main(ir_path,payload_path,ifc_path,out_path):
    ir=json.load(open(ir_path,encoding="utf-8"))
    payloads=json.load(open(payload_path,encoding="utf-8"))
    result=audit_mesh_ifc(ir,payloads,ifc_path)
    with open(out_path,"w",encoding="utf-8") as fh:
        json.dump(result,fh,ensure_ascii=False,indent=2)
    print(json.dumps(result,ensure_ascii=False,indent=2))
    return result

if __name__=="__main__":
    import sys
    main(sys.argv[1],sys.argv[2],sys.argv[3],sys.argv[4])
