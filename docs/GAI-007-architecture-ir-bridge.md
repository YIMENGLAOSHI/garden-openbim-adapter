# GAI-007 — ArchitectureIR to BIM-IR bridge (v0.1)

## Repository boundary

This implementation lives in `garden-openbim-adapter`, not in `garden-asset-mill`.
The mill owns geometry understanding and ArchitectureIR production. This repository
owns BIM-IR mapping and downstream IFC/Revit interoperability.

## Existing BIM-IR contract

The repository's `ir/schema.json` requires:
- `meta.project`, `meta.units`, `meta.provenance`;
- `storeys[]` with `id` and `elevation`;
- `elements[]` with `id`, `ifc_class`, `storey`, and `geom.kind`.

The current IFC writer supports a limited set of parametric forms (box and
extrusion) and writes IFC4. The current IFC roundtrip reader checks only a
subset of IFC element classes and extruded profile geometry. It is not a
general arbitrary-mesh or full IFC roundtrip engine.

## Mapping policy

- Element IDs are preserved as BIM-IR element IDs.
- Only `human_confirmed` and `verified` class candidates are eligible for
  IFC class mapping.
- Unconfirmed candidates are retained as candidate metadata and mapped to
  `IfcBuildingElementProxy`; they are never silently promoted.
- Multiple conflicting confirmed classes also fall back to proxy and emit a
  diagnostic.
- Geometry facts in ArchitectureIR v0.1 contain hashes and measurements, not
  reconstructable mesh/B-rep payloads. Therefore the bridge uses `mesh_ref`
  as a provenance handle and explicitly blocks IFC export. It does not rebuild
  a solid from a bounding box.
- ArchitectureIR v0.1 does not supply storey elevations. A synthetic
  `GAI_UNASSIGNED` storey at zero is used only to satisfy the BIM-IR shape;
  original `storey_ref` values are retained in a property set and are not
  interpreted as physical elevations.
- Relation and evidence records are preserved in an audit sidecar, not emitted
  as IFC relationships in this first bridge.

## Output bundle

`architecture_ir_to_bim_ir()` returns:
1. `bim_ir`: the existing BIM-IR v0 envelope;
2. `audit_manifest`: exact source identity, geometry references/hashes,
   semantic review states, complete relation/evidence/source records;
3. `report`: blockers and diagnostics.

The initial report is expected to be `BLOCKED` for IFC export. This is a
deliberate truthful result, not a failure of the bridge: it identifies the
missing data contracts that must be added before IFC can represent the source
model faithfully.

## Export blockers

- IFC writer uses metre units; non-metre, mixed, or unknown units must not be
  passed through without a tested conversion path.
- No mesh payload or parametric profile is available from Geometry Facts alone.
- Storey elevations are absent.
- Relations/evidence are not mapped to IFC relationship entities or property
  sets yet.

## Verification

The sidecar verifier checks source digest, exact element IDs, relation records
and evidence records. It does not claim IFC roundtrip equivalence. IFC roundtrip
verification must be a separate test using actual geometry payloads and a
supported IFC entity subset.

## Test coverage

Confirmed versus candidate class mapping, explicit proxy fallback, geometry
non-promotion, storey placeholder, exact sidecar preservation, mutation
detection, mixed-unit blocking and unknown-reference rejection.
