# GAI-010B — IFC tessellation read-back audit

The read-back auditor reopens the exported IFC and checks each BIM-IR `mesh_ref` element by its exact element `Name` and payload reference.

Checks:
- Exactly one matching IFC building element and one Body IfcTriangulatedFaceSet.
- Vertex and face counts.
- Local tessellation coordinates against the source payload after the same explicit transform and unit normalization (absolute tolerance in metres).
- CoordIndex equality (exact, not tolerance-based).
- IFC Closed flag equality.
- Records the IFC GlobalId for downstream traceability.

The audit deliberately distinguishes exact identity/topology checks from floating-point coordinate tolerance. It checks persisted local tessellation data; it does not yet independently validate composed world placements, downstream application interoperability, structural meaning or fabrication readiness.

CLI:
`python tools/ifc_mesh_roundtrip.py bim-ir.json payloads.json output.ifc audit.json`
