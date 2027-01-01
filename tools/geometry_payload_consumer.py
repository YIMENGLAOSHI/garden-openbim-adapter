# -*- coding: utf-8 -*-
"""GAI-009B payload ingestion gate for the existing BIM-IR/IFC pipeline.

Validates external Geometry Payload IR records and attaches explicit references
to BIM-IR elements. It deliberately blocks IFC export because the current
ir_to_ifc.py writer has no IfcTriangulatedFaceSet backend.
"""
from __future__ import annotations
import hashlib, json, math

class PayloadIngestionError(ValueError):
    pass

def _finite(x):
    return isinstance(x,(int,float)) and not isinstance(x,bool) and math.isfinite(x)

def _digest(points,triangles):
    obj={"representation":"triangle_mesh",
         "points":[[float(x) for x in p] for p in points],
         "triangles":[[int(i) for i in f] for f in triangles]}
    raw=json.dumps(obj,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()

def validate_payload(record):
    if not isinstance(record,dict) or record.get("schema_version")!="0.1.0":
        raise PayloadIngestionError("expected Geometry Payload IR 0.1.0")
    if record.get("representation")!="triangle_mesh" or record.get("encoding")!="inline_json":
        raise PayloadIngestionError("unsupported payload representation/encoding")
    if record.get("unit") not in {"m","mm","cm","ft","in","unknown"}:
        raise PayloadIngestionError("unsupported unit")
    mesh=record.get("payload")
    if not isinstance(mesh,dict): raise PayloadIngestionError("missing payload body")
    points,faces=mesh.get("points"),mesh.get("triangles")
    if not isinstance(points,list) or not points or not isinstance(faces,list) or not faces:
        raise PayloadIngestionError("mesh needs non-empty points and triangles")
    for p in points:
        if not isinstance(p,list) or len(p)!=3 or not all(_finite(x) for x in p):
            raise PayloadIngestionError("invalid/non-finite vertex")
    for f in faces:
        if not isinstance(f,list) or len(f)!=3 or any(not isinstance(i,int) or isinstance(i,bool) or i<0 or i>=len(points) for i in f) or len(set(f))!=3:
            raise PayloadIngestionError("invalid triangle index tuple")
    if record.get("vertex_count")!=len(points) or record.get("face_count")!=len(faces):
        raise PayloadIngestionError("declared mesh counts mismatch")
    if record.get("content_sha256")!=_digest(points,faces):
        raise PayloadIngestionError("payload content digest mismatch")
    return True

def ingest_architecture_ir_v02(document,payload_records):
    if not isinstance(document,dict) or document.get("schema_version")!="0.2.0":
        raise PayloadIngestionError("only ArchitectureIR 0.2.0 is supported")
    if not isinstance(payload_records,list):
        raise PayloadIngestionError("payload_records must be an array")
    payloads={}
    for p in payload_records:
        validate_payload(p)
        pid=p.get("payload_id")
        if not isinstance(pid,str) or not pid or pid in payloads:
            raise PayloadIngestionError("payload IDs must be unique")
        payloads[pid]=p
    facts={x.get("geometry_id"):x for x in document.get("geometry_facts",[])}
    geometry_to_payload={}
    errors=[]
    for gid,fact in facts.items():
        refs=fact.get("geometry_payload_refs",[])
        if not isinstance(refs,list):
            errors.append("geometry %s payload refs malformed"%gid); continue
        resolved=[]
        for ref in refs:
            pid=ref.get("payload_id") if isinstance(ref,dict) else None
            digest=ref.get("content_sha256") if isinstance(ref,dict) else None
            p=payloads.get(pid)
            if p is None: errors.append("geometry %s missing payload %s"%(gid,pid)); continue
            if p["content_sha256"]!=digest: errors.append("geometry %s digest mismatch for %s"%(gid,pid)); continue
            if p["source_asset_id"]!=fact.get("source_asset_id"): errors.append("geometry %s source asset mismatch"%gid); continue
            if p["source_node_path"]!=fact.get("source_node_path"): errors.append("geometry %s source node mismatch"%gid); continue
            if p["unit"]!=fact.get("unit"): errors.append("geometry %s unit mismatch"%gid); continue
            resolved.append(p)
        geometry_to_payload[gid]=resolved
    elements=[]; missing=[]
    for el in document.get("elements",[]):
        refs=el.get("geometry_refs",[])
        attached=[]
        for gid in refs:
            ps=geometry_to_payload.get(gid,[])
            if not ps: missing.append({"element_id":el.get("element_id"),"geometry_id":gid})
            attached.extend([{"payload_id":p["payload_id"],"content_sha256":p["content_sha256"],
                              "unit":p["unit"],"vertex_count":p["vertex_count"],
                              "face_count":p["face_count"]} for p in ps])
        elements.append({"element_id":el.get("element_id"),"payload_refs":attached})
    units=sorted({p["unit"] for p in payloads.values()})
    blockers=[]
    if errors: blockers.append("PAYLOAD_REFERENCE_VALIDATION_FAILED")
    if missing: blockers.append("ELEMENT_GEOMETRY_WITHOUT_PAYLOAD")
    if units!=["m"]: blockers.append("IFC_EXPORT_REQUIRES_EXPLICIT_METRE_NORMALIZATION")
    blockers.append("IFC_TRIANGULATED_FACE_SET_BACKEND_NOT_IMPLEMENTED")
    return {"status":"BLOCKED","element_payload_map":elements,
            "payload_count":len(payloads),"units_seen":units,
            "validation_errors":errors,"missing_element_geometry":missing,
            "export_blockers":sorted(set(blockers)),
            "limitations":["Payloads are validated and referenced, not converted to IFC geometry.",
                           "No unit conversion or coordinate transform is applied.",
                           "Mesh validity does not establish architectural or structural correctness."]}
