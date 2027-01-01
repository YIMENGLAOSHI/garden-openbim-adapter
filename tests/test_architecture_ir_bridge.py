# -*- coding: utf-8 -*-
"""Tests for the loss-aware GAI ArchitectureIR -> BIM-IR bridge."""
import copy
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tools.architecture_ir_bridge import (
    BridgeError, architecture_ir_to_bim_ir, verify_manifest_against_architecture_ir
)


def sample():
    return {
        "schema_version": "0.1.0",
        "project": {"project_id": "GAI-T1", "name": "Synthetic frame",
                    "coordinate_frame": "local:+Z"},
        "source_assets": [{"source_asset_id": "SRC1", "sha256": "a" * 64}],
        "geometry_facts": [
            {"geometry_id": "G1", "source_asset_id": "SRC1",
             "geometry_sha256": "b" * 64, "unit": "m",
             "bbox": {"min": [0, 0, 0], "max": [0.2, 0.2, 3]}},
            {"geometry_id": "G2", "source_asset_id": "SRC1",
             "geometry_sha256": "c" * 64, "unit": "m",
             "bbox": {"min": [0, 0, 3], "max": [3, 0.2, 3.2]}}
        ],
        "elements": [
            {"element_id": "COL-1", "geometry_refs": ["G1"],
             "class_candidates": [{"class": "structural_column",
                                   "status": "human_confirmed",
                                   "evidence_refs": ["EV1"]}],
             "storey_ref": "LEVEL-1", "review_state": "accepted"},
            {"element_id": "BEAM-1", "geometry_refs": ["G2"],
             "class_candidates": [{"class": "structural_beam",
                                   "status": "candidate",
                                   "evidence_refs": ["EV1"]}],
             "storey_ref": "LEVEL-1", "review_state": "pending"}
        ],
        "relations": [{"relation_id": "R1", "source_element": "COL-1",
                       "target_element": "BEAM-1", "relation_type": "touches",
                       "status": "derived", "evidence_refs": ["EV1"]}],
        "evidence": [{"evidence_id": "EV1", "evidence_type": "geometric_measurement",
                      "source_ref": "G1", "method": "fixture", "status": "derived"}]
    }


class ArchitectureIRBridgeTest(unittest.TestCase):
    def test_confirmed_class_maps_candidate_does_not(self):
        out = architecture_ir_to_bim_ir(sample())
        rows = {x["id"]: x for x in out["bim_ir"]["elements"]}
        self.assertEqual(rows["COL-1"]["ifc_class"], "IfcColumn")
        self.assertEqual(rows["BEAM-1"]["ifc_class"], "IfcBuildingElementProxy")

    def test_geometry_is_not_falsely_promoted_to_brep(self):
        out = architecture_ir_to_bim_ir(sample())
        for element in out["bim_ir"]["elements"]:
            self.assertEqual(element["geom"]["kind"], "mesh_ref")
        self.assertIn("GEOMETRY_PAYLOAD_NOT_PRESENT_IN_ARCHITECTUREIR_FACTS",
                      out["report"]["export_blockers"])

    def test_storey_placeholder_is_explicit(self):
        out = architecture_ir_to_bim_ir(sample())
        self.assertEqual(out["bim_ir"]["storeys"][0]["id"], "GAI_UNASSIGNED")
        self.assertEqual(out["bim_ir"]["elements"][0]["storey"], "GAI_UNASSIGNED")
        self.assertIn("OriginalStoreyRef",
                      out["bim_ir"]["elements"][0]["psets"]["Pset_GAI_Identity"])

    def test_relations_and_evidence_preserved_in_manifest(self):
        doc = sample()
        out = architecture_ir_to_bim_ir(doc)
        check = verify_manifest_against_architecture_ir(doc, out["audit_manifest"])
        self.assertTrue(check["passed"])
        self.assertTrue(check["relation_records_exact"])
        self.assertTrue(check["evidence_records_exact"])

    def test_manifest_detects_mutation(self):
        doc = sample()
        out = architecture_ir_to_bim_ir(doc)
        manifest = copy.deepcopy(out["audit_manifest"])
        manifest["relations"] = []
        self.assertFalse(verify_manifest_against_architecture_ir(
            doc, manifest)["passed"])

    def test_mixed_units_block_export(self):
        doc = sample()
        doc["geometry_facts"][1]["unit"] = "mm"
        out = architecture_ir_to_bim_ir(doc)
        self.assertIn("IFC_EXPORT_UNIT_NOT_METRES_OR_MIXED",
                      out["report"]["export_blockers"])

    def test_unknown_geometry_reference_rejected(self):
        doc = sample()
        doc["elements"][0]["geometry_refs"] = ["NO_SUCH_GEOMETRY"]
        with self.assertRaises(BridgeError):
            architecture_ir_to_bim_ir(doc)

    def test_multiple_confirmed_classes_fall_back_to_proxy(self):
        doc = sample()
        doc["elements"][0]["class_candidates"].append({
            "class": "wall", "status": "verified", "evidence_refs": ["EV1"]})
        out = architecture_ir_to_bim_ir(doc)
        row = next(x for x in out["bim_ir"]["elements"] if x["id"] == "COL-1")
        self.assertEqual(row["ifc_class"], "IfcBuildingElementProxy")


if __name__ == "__main__":
    unittest.main()
