# -*- coding: utf-8 -*-
"""CLI for the GAI ArchitectureIR -> BIM-IR bridge.

Usage:
  python tools/architecture_ir_bridge_cli.py input.architecture-ir.json --out-dir build/gai-bridge
"""
from __future__ import annotations

import argparse
import json
import os
import sys

try:
    from tools.architecture_ir_bridge import architecture_ir_to_bim_ir
except ImportError:  # direct execution from tools/
    from architecture_ir_bridge import architecture_ir_to_bim_ir


def _write(path, value):
    with open(path, "w", encoding="utf-8", newline="\n") as stream:
        json.dump(value, stream, ensure_ascii=False, sort_keys=True, indent=2)
        stream.write("\n")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", help="ArchitectureIR 0.1 JSON document")
    parser.add_argument("--out-dir", required=True, help="Output directory")
    args = parser.parse_args(argv)

    with open(args.input, "r", encoding="utf-8") as stream:
        document = json.load(stream)
    result = architecture_ir_to_bim_ir(document)
    os.makedirs(args.out_dir, exist_ok=True)
    _write(os.path.join(args.out_dir, "model.bim-ir.json"), result["bim_ir"])
    _write(os.path.join(args.out_dir, "audit-manifest.json"), result["audit_manifest"])
    _write(os.path.join(args.out_dir, "bridge-report.json"), result["report"])
    print(json.dumps(result["report"], ensure_ascii=False, indent=2))
    return 0 if result["report"]["status"] == "READY" else 2


if __name__ == "__main__":
    sys.exit(main())
