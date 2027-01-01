import os,sys,unittest
sys.path.insert(0,os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tools.geometry_payload_consumer import ingest_architecture_ir_v02,PayloadIngestionError
from test_architecture_ir_bridge import sample

def payload():
 p=[[0.,0.,0.],[1.,0.,0.],[0.,1.,0.]]
 f=[[0,1,2]]
 import hashlib,json
 raw=json.dumps({"representation":"triangle_mesh","points":p,"triangles":f},sort_keys=True,separators=(",",":")).encode()
 return {"payload_id":"P1","schema_version":"0.1.0","representation":"triangle_mesh",
 "encoding":"inline_json","source_asset_id":"SRC1","source_node_path":"/G1","unit":"m",
 "coordinate_frame":"local","transform_4x4":[[1.,0.,0.,0.],[0.,1.,0.,0.],[0.,0.,1.,0.],[0.,0.,0.,1.]],
 "content_sha256":hashlib.sha256(raw).hexdigest(),"vertex_count":3,"face_count":1,
 "payload":{"points":p,"triangles":f}}

class ConsumerTests(unittest.TestCase):
 def doc(self):
  d=sample();d["schema_version"]="0.2.0"
  for g in d["geometry_facts"]:
   g["source_node_path"]="/G1" if g["geometry_id"]=="G1" else "/G2"
   g["geometry_payload_refs"]=[]
  p=payload();d["geometry_facts"][0]["geometry_payload_refs"]=[{"payload_id":"P1","content_sha256":p["content_sha256"]}]
  return d,p
 def test_ingests_and_still_blocks_ifc(self):
  d,p=self.doc();r=ingest_architecture_ir_v02(d,[p])
  self.assertEqual(r["status"],"BLOCKED")
  self.assertIn("IFC_TRIANGULATED_FACE_SET_BACKEND_NOT_IMPLEMENTED",r["export_blockers"])
  self.assertEqual(r["element_payload_map"][0]["payload_refs"][0]["payload_id"],"P1")
 def test_digest_mismatch_reported(self):
  d,p=self.doc();d["geometry_facts"][0]["geometry_payload_refs"][0]["content_sha256"]="0"*64
  r=ingest_architecture_ir_v02(d,[p]);self.assertTrue(r["validation_errors"])
 def test_bad_payload_hash_rejected(self):
  d,p=self.doc();p["payload"]["points"][0][0]=2
  with self.assertRaises(PayloadIngestionError):ingest_architecture_ir_v02(d,[p])
 def test_missing_payload_reported(self):
  d,p=self.doc();r=ingest_architecture_ir_v02(d,[])
  self.assertTrue(r["missing_element_geometry"])
if __name__=="__main__":unittest.main()
