"""Evaluate a trained V5 candidate on separately collected, labeled field photos.
CPU is sufficient. Never changes model weights, thresholds, or production services.
CSV columns: path,class,group_id. Paths are relative to the CSV directory.
Use Unknown only for verified unsupported plants/non-leaf images.
"""
import argparse,csv,hashlib,json,sys,time
from pathlib import Path
import numpy as np
import tensorflow as tf
from PIL import Image
from evaluate import choose,stats,confusion

def main(a):
    root=Path(__file__).resolve().parents[1]
    sys.path.insert(0,str(root/"v3"))
    from compare_field import engine
    crops=json.loads((a.candidate/"crop_labels.json").read_text())
    classes=json.loads((a.candidate/"disease_labels.json").read_text())
    expected=json.loads((root/"classes_v2.json").read_text())
    if classes!=expected or crops!=sorted({c.split("___")[0] for c in classes})+["Unknown"]:
        raise ValueError("Unexpected candidate labels")
    report=json.loads((a.candidate/"metrics_v5.json").read_text())
    p=tuple(report["policy"][k] for k in ("crop_threshold","crop_margin","disease_threshold"))
    if not report["thresholds_met"]:
        raise ValueError("Candidate did not meet validation threshold selection")
    blocked=set()
    for name in ("original_test","plantdoc_regression","new_source_holdout"):
        for r in json.loads((a.candidate/f"{name}_predictions_v5.json").read_text()):
            blocked.add(r["sha256"])
    if a.training_audit:
        for name in ("manifest.csv","unknown.csv"):
            with (a.training_audit/name).open() as f:
                blocked.update(r["sha256"] for r in csv.DictReader(f))
    crop=engine(a.candidate/"crop.tflite",len(crops))
    disease=engine(a.candidate/"disease.tflite",len(classes))
    results=[];seen=set();groups=set()
    with a.manifest.open() as f:
        rows=list(csv.DictReader(f))
    for row in rows:
        label=row["class"];group=row["group_id"].strip()
        if label not in classes+["Unknown"] or not group:
            raise ValueError("Invalid label or missing capture group")
        path=(a.manifest.parent/row["path"]).resolve()
        raw=path.read_bytes()
        digest=hashlib.sha256(raw).hexdigest()
        if digest in seen or digest in blocked:
            raise ValueError(f"Duplicate or previously tested image: {path}")
        seen.add(digest);groups.add(group)
        with Image.open(path) as im:
            if im.width*im.height>16_000_000:
                raise ValueError(f"Image exceeds supported pixel limit: {path}")
        x=tf.io.decode_image(raw,channels=3,expand_animations=False)
        x=tf.image.resize_with_pad(x,224,224,method="bilinear").numpy()[None]
        t=time.perf_counter();rec=choose(crop(x),disease(x),crops,classes)
        rec.update(truth=label,sha256=digest,group_id=group,ms=(time.perf_counter()-t)*1000)
        results.append(rec)
    if not results:
        raise ValueError("No test images")
    output=dict(policy=report["policy"],metrics=stats(results,p),
        by_crop={c:stats([r for r in results if r["truth"].split("___")[0]==c],p) for c in crops},
        plant_confusion=confusion(results,crops),capture_groups=len(groups),
        exact_training_overlap_checked=bool(a.training_audit),
        p95_ms=float(np.percentile([r["ms"] for r in results],95)),
        production_ready=False,
        note="Operator must verify labels, acquisition provenance, group independence and near-duplicate exclusion. Timing is local CPU, not Render.",
        predictions=results)
    a.out.write_text(json.dumps(output,indent=2))
    print(json.dumps({k:v for k,v in output.items() if k!="predictions"},indent=2))

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("candidate",type=Path)
    p.add_argument("manifest",type=Path)
    p.add_argument("out",type=Path)
    p.add_argument("--training-audit",type=Path)
    main(p.parse_args())
