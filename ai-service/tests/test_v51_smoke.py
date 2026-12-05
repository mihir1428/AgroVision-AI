import io
import unittest
import resource
import numpy as np
from PIL import Image
from fastapi.testclient import TestClient
import main_v51 as m

class StagingSmoke(unittest.TestCase):
    def test_real_models(self):
        with TestClient(m.app) as c:
            self.assertEqual(c.get("/health").status_code,200)
            b=io.BytesIO()
            Image.new("RGB",(320,240),(70,130,50)).save(b,"JPEG")
            r=c.post("/predict",files={"file":("leaf.jpg",b.getvalue(),"image/jpeg")})
            self.assertEqual(r.status_code,200,r.text)
            d=r.json()
            self.assertFalse(d["is_demo"])
            self.assertTrue(d["experimental"])
            if d["inconclusive"]:
                self.assertIsNone(d["predicted_class"])
                self.assertIsNone(d["confidence"])
                self.assertEqual(d["top_predictions"],[])
            else:
                self.assertIn(d["predicted_class"],m.CLASSES)
            self.assertEqual(c.post("/predict",files={"file":("bad.jpg",b"bad","image/jpeg")}).status_code,422)
            self.assertLess(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024,400)
    def test_unknown_rejected(self):
        c=np.zeros(8);c[m.CROPS.index("Unknown")]=1
        d=np.zeros(34);d[0]=1
        self.assertTrue(m.decision(c,d)["inconclusive"])
    def test_disagreement_rejected(self):
        c=np.zeros(8);c[m.CROPS.index("Tomato")]=1
        d=np.zeros(34);d[next(i for i,v in enumerate(m.CLASSES) if v.startswith("Potato___"))]=1
        self.assertTrue(m.decision(c,d)["inconclusive"])

if __name__=="__main__":
    unittest.main()
