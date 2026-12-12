# -*- coding: utf-8 -*-
"""bim-ir v0 validator (stdlib-only). selftest: examples must pass; mutations must fail."""
import json,os,sys
REQ_E=("id","ifc_class","storey","geom")
GEOM_OK={"box","extrusion","polyline_prism","mesh_ref"}
def validate(ir):
    errs=[]
    for k in ("meta","storeys","elements"):
        if k not in ir: errs.append("missing "+k)
    if errs: return errs
    sids={s["id"] for s in ir["storeys"]}
    for e in ir["elements"]:
        for k in REQ_E:
            if k not in e: errs.append("element %s missing %s"%(e.get("id","?"),k))
        if e.get("geom",{}).get("kind") not in GEOM_OK: errs.append("bad geom kind: "+e.get("id","?"))
        if e.get("storey") not in sids: errs.append("orphan storey: "+e.get("id","?"))
    ids=[e["id"] for e in ir["elements"]]
    if len(ids)!=len(set(ids)): errs.append("duplicate element ids")
    return errs
def selftest():
    here=os.path.dirname(__file__)
    p=os.path.join(here,"..","ir","examples","demo_3storey.json")
    ir=json.load(open(p,encoding="utf-8"))
    assert not validate(ir), validate(ir)
    bad=json.loads(json.dumps(ir)); bad["elements"][0]["geom"]["kind"]="sphere"
    assert validate(bad), "mutation not caught"
    print("selftest OK: example passes, mutation caught")
if __name__=="__main__":
    if len(sys.argv)>1 and sys.argv[1]=="--selftest": selftest()
