import os,sys,tempfile,unittest,json
sys.path.insert(0,os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tools.ir_to_ifc import build_step,serialize
from tools.ifc_mesh_roundtrip import audit_mesh_ifc
import ifcopenshell

def payload():
 return {"payload_id":"P1","representation":"triangle_mesh","unit":"m",
 "transform_4x4":[[1,0,0,0],[0,1,0,0],[0,0,1,0],[0,0,0,1]],
 "payload":{"points":[[0,0,0],[1,0,0],[0,1,0]],"triangles":[[0,1,2]]}}

class MeshReadbackTests(unittest.TestCase):
 def test_ifc_reopen_exact_mesh(self):
  ir={"meta":{"project":"mesh audit"},"storeys":[{"id":"S1","elevation":0}],
      "elements":[{"id":"E1","ifc_class":"IfcBuildingElementProxy","storey":"S1",
                   "placement":[0,0,0],"geom":{"kind":"mesh_ref","ref":"P1"}}]}
  p=[payload()]
  with tempfile.TemporaryDirectory() as d:
   path=os.path.join(d,"mesh.ifc")
   with open(path,"w",encoding="utf-8") as fh: fh.write(serialize(build_step(ir,p)))
   # Parser acceptance is part of the test, not just STEP string inspection.
   ifcopenshell.open(path)
   result=audit_mesh_ifc(ir,p,path)
   self.assertEqual(result["status"],"PASS",result)
   self.assertEqual(result["rows"][0]["face_indices_exact"],True)
if __name__=="__main__":unittest.main()
