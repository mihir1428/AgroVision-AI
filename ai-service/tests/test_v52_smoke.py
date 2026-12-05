import io
import unittest
import resource
import numpy as np
from PIL import Image
from fastapi.testclient import TestClient
import main_v52 as m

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
    def test_uniform_images_rejected(self):
        with TestClient(m.app) as c:
            for color in [(0,0,0),(255,255,255),(70,130,50)]:
                for size in [(320,240),(240,320),(224,224)]:
                    b=io.BytesIO()
                    Image.new("RGB",size,color).save(b,"JPEG")
                    r=c.post("/predict",files={"file":("blank.jpg",b.getvalue(),"image/jpeg")})
                    self.assertEqual(r.status_code,200,r.text)
                    d=r.json()
                    self.assertTrue(d["inconclusive"])
                    self.assertEqual(d["reason"],"insufficient_image_detail")
                    self.assertIsNone(d["predicted_class"])
                    self.assertIsNone(d["confidence"])
                    self.assertEqual(d["top_predictions"],[])
    def test_resize_rounding_regression(self):
        for size in [(1300,956),(956,1300),(540,405),(252,162),(224,224),(4000,3000)]:
            with self.subTest(size=size):
                b=io.BytesIO()
                Image.new("RGB",size,(80,140,60)).save(b,"JPEG")
                x=m.preprocess(b.getvalue())
                self.assertEqual(x.shape,(1,224,224,3))
                self.assertTrue(np.isfinite(x).all())
                self.assertGreater(float(x.max()),0)
    def test_all_seven_crops_and_policy(self):
        self.assertEqual(m.POLICY,(.9,.3,.6))
        self.assertEqual(len(m.CLASSES),34)
        self.assertEqual(len(m.CROPS),8)
        for crop in m.CROPS[:-1]:
            c=np.zeros(8);c[m.CROPS.index(crop)]=1
            d=np.zeros(34);d[next(i for i,v in enumerate(m.CLASSES) if v.startswith(crop+"___"))]=1
            result=m.decision(c,d)
            self.assertFalse(result["inconclusive"],crop)
            self.assertTrue(result["predicted_class"].startswith(crop+"___"))
        c=np.zeros(8);c[m.CROPS.index("Mango")]=.8;c[m.CROPS.index("Unknown")]=.2
        d=np.zeros(34);d[next(i for i,v in enumerate(m.CLASSES) if v.startswith("Mango___"))]=1
        self.assertTrue(m.decision(c,d)["inconclusive"])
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
