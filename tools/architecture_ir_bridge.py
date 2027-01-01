# -*- coding: utf-8 -*-
"""GAI ArchitectureIR -> garden-openbim-adapter BIM-IR bridge.

Loss-aware mapping only. This module does not reconstruct B-rep geometry from
bounding boxes, infer storey elevations, or promote semantic candidates.
"""
from __future__ import annotations

import hashlib
import json

SUPPORTED_UNITS = {"m", "mm", "cm", "ft", "in", "unknown"}
CONFIRMED = {"human_confirmed", "verified"}
IFC_CLASS = {
    "wall": "IfcWall", "structural_wall": "IfcWall",
    "slab": "IfcSlab", "floor_slab": "IfcSlab",
    "column": "IfcColumn", "structural_column": "IfcColumn",
    "beam": "IfcBeam", "structural_beam": "IfcBeam",
    "door": "IfcDoor", "window": "IfcWindow",
    "roof": "IfcRoof", "stair": "IfcStair",
    "railing": "IfcRailing", "member": "IfcMember",
    "plate": "IfcPlate", "building_element_proxy": "IfcBuildingElementProxy",
}


class BridgeError(ValueError):
    """Invalid ArchitectureIR input or unsupported mapping state."""


def _sha256_json(value):
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True,
                     separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _confirmed_classes(element):
    return sorted({
        item.get("class") for item in element.get("class_candidates", [])
        if item.get("status") in CONFIRMED and isinstance(item.get("class"), str)
    })


def _validate_minimal_architecture_ir(document):
    if not isinstance(document, dict):
        raise BridgeError("ArchitectureIR must be an object")
    for key in ("schema_version", "project", "source_assets",
                "geometry_facts", "elements", "relations", "evidence"):
        if key not in document:
            raise BridgeError("ArchitectureIR missing %s" % key)
    if document["schema_version"] != "0.1.0":
        raise BridgeError("only ArchitectureIR 0.1.0 is supported")
    for key in ("source_assets", "geometry_facts", "elements", "relations", "evidence"):
        if not isinstance(document[key], list):
            raise BridgeError("%s must be an array" % key)

    assets = {x.get("source_asset_id") for x in document["source_assets"]}
    geometry = {x.get("geometry_id"): x for x in document["geometry_facts"]}
    evidence = {x.get("evidence_id") for x in document["evidence"]}
    element_ids = set()
    for item in document["geometry_facts"]:
        if item.get("source_asset_id") not in assets:
            raise BridgeError("geometry references unknown source asset")
        if item.get("unit") not in SUPPORTED_UNITS:
            raise BridgeError("unsupported geometry unit")
    for element in document["elements"]:
        eid = element.get("element_id")
        if not isinstance(eid, str) or not eid or eid in element_ids:
            raise BridgeError("elements require unique element_id")
        element_ids.add(eid)
        refs = element.get("geometry_refs")
        if not isinstance(refs, list) or not refs:
            raise BridgeError("%s requires geometry_refs" % eid)
        if any(ref not in geometry for ref in refs):
            raise BridgeError("%s references unknown geometry" % eid)
        for candidate in element.get("class_candidates", []):
            for ref in candidate.get("evidence_refs", []):
                if ref not in evidence:
                    raise BridgeError("%s candidate has unknown evidence" % eid)
    for relation in document["relations"]:
        if relation.get("source_element") not in element_ids or relation.get("target_element") not in element_ids:
            raise BridgeError("relation references unknown element")
        refs = relation.get("evidence_refs")
        if not isinstance(refs, list) or not refs:
            raise BridgeError("relation requires evidence references")
        if any(ref not in evidence for ref in refs):
            raise BridgeError("relation references unknown evidence")
    return geometry


def architecture_ir_to_bim_ir(document):
    """Return {bim_ir, audit_manifest, report}; never fabricates solid geometry.

    BIM-IR v0 has one project unit and requires a storey. Because ArchitectureIR
    v0.1 does not provide storey elevations, the bridge creates one explicitly
    synthetic placeholder storey and preserves original storey refs in psets.
    Geometry is carried as mesh_ref provenance only; no B-rep is claimed.
    """
    geometry = _validate_minimal_architecture_ir(document)
    units = sorted({item["unit"] for item in geometry.values()})
    unit = units[0] if len(units) == 1 else "mixed"
    project = document["project"]
    elements = []
    manifest_elements = []
    diagnostics = []

    for element in sorted(document["elements"], key=lambda x: x["element_id"]):
        eid = element["element_id"]
        confirmed = _confirmed_classes(element)
        if len(confirmed) > 1:
            ifc_class = "IfcBuildingElementProxy"
            diagnostics.append({
                "code": "SEMANTIC_CLASS_CONFLICT",
                "element_id": eid,
                "message": "multiple confirmed classes; exported as proxy"
            })
        elif len(confirmed) == 1:
            ifc_class = IFC_CLASS.get(confirmed[0], "IfcBuildingElementProxy")
            if ifc_class == "IfcBuildingElementProxy" and confirmed[0] not in IFC_CLASS:
                diagnostics.append({
                    "code": "IFC_CLASS_UNMAPPED",
                    "element_id": eid,
                    "class": confirmed[0],
                    "message": "confirmed class has no explicit IFC mapping"
                })
        else:
            ifc_class = "IfcBuildingElementProxy"
            diagnostics.append({
                "code": "SEMANTIC_NOT_CONFIRMED",
                "element_id": eid,
                "message": "unconfirmed candidates remain candidates; IFC proxy used"
            })

        refs = sorted(element["geometry_refs"])
        geometry_records = [geometry[ref] for ref in refs]
        geom_digest = _sha256_json([
            {"geometry_id": item["geometry_id"],
             "geometry_sha256": item["geometry_sha256"]}
            for item in geometry_records
        ])
        psets = {
            "Pset_GAI_Identity": {
                "ArchitectureElementId": eid,
                "GeometryRefs": json.dumps(refs, ensure_ascii=False),
                "GeometryDigest": geom_digest,
                "SourceAssetRefs": json.dumps(
                    sorted({item["source_asset_id"] for item in geometry_records}),
                    ensure_ascii=False
                ),
                "OriginalStoreyRef": str(element.get("storey_ref") or "UNDECLARED"),
                "ReviewState": str(element.get("review_state", "pending")),
                "ClassCandidates": json.dumps(
                    element.get("class_candidates", []), ensure_ascii=False,
                    sort_keys=True
                )
            }
        }
        elements.append({
            "id": eid,
            "ifc_class": ifc_class,
            "storey": "GAI_UNASSIGNED",
            "geom": {"kind": "mesh_ref", "ref": geom_digest},
            "placement": [0.0, 0.0, 0.0],
            "psets": psets
        })
        manifest_elements.append({
            "element_id": eid,
            "geometry_refs": refs,
            "geometry_hashes": {
                item["geometry_id"]: item["geometry_sha256"]
                for item in geometry_records
            },
            "confirmed_classes": confirmed,
            "ifc_class": ifc_class,
            "storey_ref": element.get("storey_ref"),
            "review_state": element.get("review_state", "pending")
        })

    blockers = []
    if unit != "m":
        blockers.append("IFC_EXPORT_UNIT_NOT_METRES_OR_MIXED")
    if not elements:
        blockers.append("NO_ELEMENTS")
    blockers.append("GEOMETRY_PAYLOAD_NOT_PRESENT_IN_ARCHITECTUREIR_FACTS")
    blockers.append("STOREY_ELEVATIONS_NOT_PRESENT_IN_ARCHITECTUREIR_V0_1")
    blockers.append("RELATION_GRAPH_NOT_MAPPED_TO_IFC_RELATION_ENTITIES")

    bim_ir = {
        "meta": {
            "project": str(project.get("name", project.get("project_id", "GAI project"))),
            "units": unit,
            "provenance": "GAI ArchitectureIR 0.1.0 bridge; manifest_sha256="
                          + _sha256_json(document)
        },
        "storeys": [{
            "id": "GAI_UNASSIGNED",
            "elevation": 0.0,
            "name": "GAI_UNASSIGNED"
        }],
        "elements": elements
    }
    manifest = {
        "manifest_version": "0.1.0",
        "source_schema": "ArchitectureIR/0.1.0",
        "source_document_sha256": _sha256_json(document),
        "project_id": project.get("project_id"),
        "units_seen": units,
        "elements": manifest_elements,
        "relations": document["relations"],
        "evidence": document["evidence"],
        "source_assets": document["source_assets"],
        "geometry_facts": document["geometry_facts"],
        "limitations": [
            "mesh_ref is a provenance handle, not exported solid geometry.",
            "The synthetic storey is a placeholder, not an inferred building level.",
            "Only human_confirmed or verified semantic classes are mapped to IFC classes.",
            "Relations and evidence are preserved in the sidecar manifest, not emitted as IFC relationships.",
            "IFC export must be blocked until all blockers are explicitly resolved."
        ]
    }
    report = {
        "status": "BLOCKED" if blockers else "READY",
        "element_count": len(elements),
        "relation_count": len(document["relations"]),
        "diagnostics": diagnostics,
        "export_blockers": blockers,
        "geometry_loss_count": len(elements),
        "semantic_promotion_count": 0,
        "relation_exported_count": 0,
        "source_document_sha256": _sha256_json(document)
    }
    return {"bim_ir": bim_ir, "audit_manifest": manifest, "report": report}


def verify_manifest_against_architecture_ir(document, manifest):
    """Check exact identity/evidence/relationship preservation in the sidecar."""
    expected = _sha256_json(document)
    errors = []
    if manifest.get("source_document_sha256") != expected:
        errors.append("source document digest mismatch")
    if manifest.get("relations") != document.get("relations"):
        errors.append("relation graph mismatch")
    if manifest.get("evidence") != document.get("evidence"):
        errors.append("evidence records mismatch")
    source_ids = sorted(x.get("element_id") for x in document.get("elements", []))
    manifest_ids = sorted(x.get("element_id") for x in manifest.get("elements", []))
    if source_ids != manifest_ids:
        errors.append("element identity mismatch")
    return {"passed": not errors, "errors": errors,
            "element_identity_exact": source_ids == manifest_ids,
            "relation_records_exact": manifest.get("relations") == document.get("relations"),
            "evidence_records_exact": manifest.get("evidence") == document.get("evidence")}
