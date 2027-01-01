# GAI-009B — Geometry Payload ingestion gate

This adapter-side module consumes ArchitectureIR 0.2.0 plus external Geometry Payload IR 0.1 records. It validates payload hashes, vertex/face structure, unit, source asset and node-path correspondence, then builds an element-to-payload reference map.

The current `tools/ir_to_ifc.py` writer supports only parametric `box` and `extrusion` bodies. It does not implement `IfcTriangulatedFaceSet`; therefore this module deliberately returns `BLOCKED` even when payload references validate. It does not fabricate geometry, convert units, or apply transforms.

Tests cover successful reference ingestion, digest mismatch, tampered payload rejection and missing payload reporting. Tests are authored but not run in this environment.