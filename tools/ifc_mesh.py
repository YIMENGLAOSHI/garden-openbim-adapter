# -*- coding: utf-8 -*-
"""Deterministic Geometry Payload IR -> IFC4 IfcTriangulatedFaceSet helpers."""
from __future__ import annotations
import math

UNIT_TO_M = {"m": 1.0, "mm": 0.001, "cm": 0.01, "ft": 0.3048, "in": 0.0254}

class MeshExportError(ValueError):
    pass

def _det3(a):
    return (a[0][0]*(a[1][1]*a[2][2]-a[1][2]*a[2][1])
            - a[0][1]*(a[1][0]*a[2][2]-a[1][2]*a[2][0])
            + a[0][2]*(a[1][0]*a[2][1]-a[1][1]*a[2][0]))

def _closed_manifold(faces):
    edges = {}
    for a,b,c in faces:
        for x,y in ((a,b),(b,c),(c,a)):
            key=(min(x,y),max(x,y))
            edges.setdefault(key,[]).append((x,y))
    if not edges or any(len(v)!=2 for v in edges.values()):
        return False
    return all(v[0] == (v[1][1],v[1][0]) for v in edges.values())

def transform_payload(record):
    """Return metre-space points, 1-based faces, and a conservative closed flag.

    transform_4x4 is row-major and acts on column vectors. The transform is
    applied in the payload's declared unit; the result is then converted to m.
    """
    if not isinstance(record,dict) or record.get("representation")!="triangle_mesh":
        raise MeshExportError("expected triangle_mesh payload")
    unit=record.get("unit")
    if unit not in UNIT_TO_M:
        raise MeshExportError("unknown/unsupported unit; explicit normalization required")
    mesh=record.get("payload") or {}
    points,faces=mesh.get("points"),mesh.get("triangles")
    if not isinstance(points,list) or not points or not isinstance(faces,list) or not faces:
        raise MeshExportError("non-empty points and triangles are required")
    m=record.get("transform_4x4")
    if not isinstance(m,list) or len(m)!=4 or any(not isinstance(r,list) or len(r)!=4 for r in m):
        raise MeshExportError("transform_4x4 must be 4x4")
    if not all(isinstance(x,(int,float)) and not isinstance(x,bool) and math.isfinite(x) for r in m for x in r):
        raise MeshExportError("transform contains non-finite values")
    if any(abs(m[3][i] - v)>1e-12 for i,v in enumerate((0,0,0,1))):
        raise MeshExportError("only affine row-major transforms are supported")
    det=_det3(m)
    if abs(det)<1e-15:
        raise MeshExportError("singular transform")
    out=[]
    scale=UNIT_TO_M[unit]
    for p in points:
        if not isinstance(p,list) or len(p)!=3 or not all(isinstance(x,(int,float)) and not isinstance(x,bool) and math.isfinite(x) for x in p):
            raise MeshExportError("invalid vertex")
        q=[sum(m[i][j]*float(p[j]) for j in range(3))+m[i][3] for i in range(3)]
        out.append([x*scale for x in q])
    checked=[]
    for f in faces:
        if not isinstance(f,list) or len(f)!=3 or any(not isinstance(i,int) or isinstance(i,bool) or i<0 or i>=len(out) for i in f) or len(set(f))!=3:
            raise MeshExportError("invalid triangle indices")
        a,b,c=(out[i] for i in f)
        u=[b[i]-a[i] for i in range(3)]; v=[c[i]-a[i] for i in range(3)]
        cross=[u[1]*v[2]-u[2]*v[1],u[2]*v[0]-u[0]*v[2],u[0]*v[1]-u[1]*v[0]]
        if sum(x*x for x in cross)<=1e-24:
            raise MeshExportError("degenerate triangle; no implicit repair is performed")
        checked.append(list(f[::-1] if det<0 else f))
    return out, [[i+1 for i in f] for f in checked], _closed_manifold(checked)

def emit_triangulated_face_set(step, context, record):
    """Append an IFC4 tessellated Body representation; returns ProductDefinitionShape."""
    points, faces, closed = transform_payload(record)
    # STEP integer literals are not entity references; wrap CoordIndex values
    # so the shared serializer emits 1,2,3 rather than #1,#2,#3.
    from tools.ir_to_ifc import IntVal
    step_faces=[[IntVal(i) for i in face] for face in faces]
    coords=step.emit("IfcCartesianPointList3D", points, None)
    mesh=step.emit("IfcTriangulatedFaceSet", coords, None, closed, step_faces, None)
    rep=step.emit("IfcShapeRepresentation", context, "Body", "Tessellation", [mesh])
    return step.emit("IfcProductDefinitionShape", None, None, [rep])
