import os,sys,unittest
sys.path.insert(0,os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tools.ir_to_ifc import Step, serialize
from tools.ifc_mesh import transform_payload, emit_triangulated_face_set, MeshExportError

def payload(unit="m", transform=None, faces=None):
    return {"representation":"triangle_mesh","unit":unit,
            "transform_4x4":transform or [[1,0,0,0],[0,1,0,0],[0,0,1,0],[0,0,0,1]],
            "payload":{"points":[[0,0,0],[1,0,0],[0,1,0]],"triangles":faces or [[0,1,2]]}}

class IfcMeshTests(unittest.TestCase):
    def test_unit_conversion(self):
        pts,faces,_=transform_payload(payload("mm"))
        self.assertAlmostEqual(pts[1][0],0.001)
        self.assertEqual(faces,[[1,2,3]])
    def test_affine_translation(self):
        t=[[1,0,0,2],[0,1,0,0],[0,0,1,0],[0,0,0,1]]
        pts,_,_=transform_payload(payload(transform=t))
        self.assertEqual(pts[0],[2,0,0])
    def test_reflection_reverses_winding(self):
        t=[[-1,0,0,0],[0,1,0,0],[0,0,1,0],[0,0,0,1]]
        _,faces,_=transform_payload(payload(transform=t))
        self.assertEqual(faces,[[3,2,1]])
    def test_unknown_unit_blocked(self):
        with self.assertRaises(MeshExportError): transform_payload(payload("unknown"))
    def test_singular_transform_blocked(self):
        t=[[0,0,0,0],[0,1,0,0],[0,0,1,0],[0,0,0,1]]
        with self.assertRaises(MeshExportError): transform_payload(payload(transform=t))
    def test_degenerate_face_blocked(self):
        p=payload();p["payload"]["points"][2]=[2,0,0]
        with self.assertRaises(MeshExportError): transform_payload(p)
    def test_ifc_entities_emitted(self):
        s=Step();ctx=s.emit("IfcGeometricRepresentationContext","Body",None,3,1e-5,None,None)
        pds=emit_triangulated_face_set(s,ctx,payload())
        txt=serialize(s)
        self.assertIn("IfcCartesianPointList3D",txt)
        self.assertIn("IfcTriangulatedFaceSet",txt)
        self.assertIn("#%d" % pds,txt)
if __name__=="__main__": unittest.main()
