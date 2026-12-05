"""V5 plant-first candidate scoring. Evaluation only; never deploys a model."""
import argparse
import csv
import json
import sys
import time
from pathlib import Path

import numpy as np

def choose(c, d, crops, classes):
    c, d = np.asarray(c, dtype=float), np.asarray(d, dtype=float)
    if c.shape != (len(crops),) or d.shape != (len(classes),):
        raise ValueError("Unexpected model output shape")
    if not np.isfinite(c).all() or not np.isfinite(d).all() or min(c.min(), d.min()) < 0:
        raise ValueError("Invalid probabilities")
    if c.sum() <= 0 or d.sum() <= 0:
        raise ValueError("Empty probabilities")
    c, d = c/c.sum(), d/d.sum()
    ci = int(c.argmax())
    plant = crops[ci]
    global_label = classes[int(d.argmax())]
    indices = [i for i, label in enumerate(classes) if label.split("___")[0] == plant]
    local = max(indices, key=lambda i: d[i]) if indices else None
    return dict(plant=plant, crop_score=float(c[ci]),
                crop_margin=float(np.sort(c)[-1]-np.sort(c)[-2]),
                disease=classes[local] if local is not None else None,
                disease_score=float(d[local]) if local is not None else 0.,
                global_disease=global_label,
                agrees=global_label.split("___")[0] == plant)

def plant_ok(x, p):
    return x["plant"] != "Unknown" and x["crop_score"] >= p[0] and x["crop_margin"] >= p[1]

def disease_ok(x, p):
    return plant_ok(x, p) and x["agrees"] and x["disease_score"] >= p[2]

def ratio(a, b):
    return a/b if b else None

def stats(rows, p):
    known = [r for r in rows if r["truth"] != "Unknown"]
    unknown = [r for r in rows if r["truth"] == "Unknown"]
    plant = [r for r in known if plant_ok(r,p)]
    disease = [r for r in known if disease_ok(r,p)]
    def correct(r): return r["plant"] == r["truth"].split("___")[0]
    return dict(known_n=len(known), unknown_n=len(unknown),
        plant_accuracy=ratio(sum(map(correct,known)),len(known)),
        plant_coverage=ratio(len(plant),len(known)),
        accepted_plant_accuracy=ratio(sum(map(correct,plant)),len(plant)),
        disease_accuracy_all=ratio(sum(r["disease"]==r["truth"] for r in known),len(known)),
        global_disease_accuracy=ratio(sum(r["global_disease"]==r["truth"] for r in known),len(known)),
        disease_coverage=ratio(len(disease),len(known)),
        accepted_disease_accuracy=ratio(sum(r["disease"]==r["truth"] for r in disease),len(disease)),
        correct_and_accepted=ratio(sum(r["disease"]==r["truth"] for r in disease),len(known)),
        unknown_plant_false_accept=ratio(sum(plant_ok(r,p) for r in unknown),len(unknown)),
        unknown_disease_false_accept=ratio(sum(disease_ok(r,p) for r in unknown),len(unknown)))

def select_policy(val):
    options=[]
    for ct in (.5,.6,.7,.8,.85,.9,.95,.98):
        for margin in (.05,.1,.2,.3):
            for dt in (.4,.5,.6,.7,.8,.9,.95):
                p=(ct,margin,dt)
                s=stats(val,p)
                if ((s["accepted_plant_accuracy"] or 0)>=.98 and
                    (s["accepted_disease_accuracy"] or 0)>=.95 and
                    s["unknown_plant_false_accept"] is not None and
                    s["unknown_plant_false_accept"]<=.02 and
                    (s["disease_coverage"] or 0)>=.5):
                    options.append((s["disease_coverage"],s["plant_coverage"],p))
    return max(options)[2] if options else None

def confusion(rows, crops):
    matrix={c:{d:0 for d in crops} for c in crops}
    for r in rows:
        matrix[r["truth"].split("___")[0]][r["plant"]]+=1
    return matrix

def main(a):
    import tensorflow as tf
    from PIL import Image
    root=Path(__file__).resolve().parents[1]
    sys.path.insert(0,str(root/"v3"))
    from compare_field import engine
    from crop_pipeline import crop_first_prediction
    crops=json.loads((a.out/"crop_labels.json").read_text())
    classes=json.loads((a.out/"disease_labels.json").read_text())
    assert len(crops)==8 and "Unknown" in crops and classes==json.loads((root/"classes_v2.json").read_text())
    crop=engine(a.out/"crop.tflite",len(crops))
    disease=engine(a.out/"disease.tflite",len(classes))
    v2=engine(root/"models/agrovision-v2.tflite",len(classes))
    def read(name): return list(csv.DictReader((a.audit/name).open()))
    known,unknown=read("manifest.csv"),read("unknown.csv")
    def collect(rows):
        rr=[]
        for r in rows:
            with Image.open(r["path"]) as im:
                old_x=np.asarray(im.convert("RGB").resize((224,224)),dtype=np.float32)[None]
            x=tf.image.resize_with_pad(tf.io.decode_image(tf.io.read_file(r["path"]),channels=3,expand_animations=False),224,224).numpy()[None]
            t=time.perf_counter()
            rec=choose(crop(x),disease(x),crops,classes)
            rec.update(truth=r["class"],sha256=r["sha256"],ms=(time.perf_counter()-t)*1000)
            old=crop_first_prediction(classes,v2(old_x))
            rec["v2"]=old["predicted_class"]
            rr.append(rec)
        return rr
    val=collect([r for r in known+unknown if r["split"]=="val"])
    selected=select_policy(val)
    policy=selected or (1.01,1.01,1.01)
    report=dict(policy=dict(zip(("crop_threshold","crop_margin","disease_threshold"),policy)),
                thresholds_met=selected is not None,validation=stats(val,policy),suites={},
                production_ready=False,
                note="Existing splits are research/regression only; no independent farm-group verification. Scores are not calibrated probabilities.")
    suites={"original_test":[r for r in known if r["split"]=="test"],
            "plantdoc_regression":read("field_test.csv"),"new_source_holdout":read("new_source_test.csv")}
    for name,rows in suites.items():
        test=collect(rows)
        k=[r for r in test if r["truth"]!="Unknown"]
        report["suites"][name]=dict(v5=stats(test,policy),
            v2_plant_accuracy=ratio(sum(r["v2"].split("___")[0]==r["truth"].split("___")[0] for r in k),len(k)),
            v2_disease_accuracy=ratio(sum(r["v2"]==r["truth"] for r in k),len(k)),
            plant_confusion=confusion(test,crops),
            by_crop={c:stats([r for r in test if r["truth"].split("___")[0]==c],policy) for c in crops},
            p95_ms=float(np.percentile([r["ms"] for r in test],95)) if test else None)
        (a.out/f"{name}_predictions_v5.json").write_text(json.dumps(test,indent=2))
    report["model_bytes"]=sum((a.out/f"{t}.tflite").stat().st_size for t in ("crop","disease"))
    (a.out/"metrics_v5.json").write_text(json.dumps(report,indent=2))
    print(json.dumps(report,indent=2),flush=True)

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("audit",type=Path)
    p.add_argument("out",type=Path)
    main(p.parse_args())
