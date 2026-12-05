"""Compare actual V5.1 and V5.2 TFLite binaries. No retraining or deployment."""
import argparse,csv,hashlib,json,sys,time
from pathlib import Path
import numpy as np
import tensorflow as tf
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"v5_1"))
from validate_tflite import assets,engine,digest,write,choose,stats,crop_stats
from train_disease_head import MAP

def main(a):
    old,guard,crops,classes=assets(a.drive)
    base=a.drive/"AgroVision_V5_1";candidate=a.drive/"AgroVision_V5_2/disease_head"
    audit=a.work/"v4_audit";a.out.mkdir(parents=True,exist_ok=True)
    if not json.loads((candidate/"experiment_report.json").read_text())["selected"]:raise ValueError("No selected disease candidate")
    if json.loads((candidate/"disease_labels.json").read_text())!=classes:raise ValueError("Disease labels mismatch")
    def read(n):
        with (audit/n).open(newline="") as f:return list(csv.DictReader(f))
    known,unknown=read("manifest.csv"),read("unknown.csv")
    field,extra=read("field_test.csv"),read("new_source_test.csv")
    sig=hashlib.sha256(json.dumps(dict(rows=sorted((r["split"],r["class"],r["sha256"]) for r in known+unknown),classes=classes,batch=32,epochs=20,fine_epochs=15,crop_backbone="large",code=digest(ROOT/"v5/train.py")),sort_keys=True).encode()).hexdigest()
    if sig!=(old/"training_signature.txt").read_text().strip():raise ValueError("Replay signature mismatch")
    nr=json.loads((base/"new_source_split_manifest.json").read_text())
    prep=json.loads((base/"replay_preparation_report.json").read_text())
    blocked={r["sha256"] for r in known+unknown+field+extra}
    if not prep["old_training_signature_match"] or len(nr)!=prep["new_total"] or any(r["sha256"] in blocked or r["cross_label_conflict"] for r in nr):raise ValueError("Replay overlap")
    if len({r["sha256"] for r in nr})!=len(nr) or len({r["near_duplicate_group"] for r in nr})!=len(nr):raise ValueError("Duplicate source")
    def newrows(split):
        return [dict(r,class_=MAP[(r["crop"],Path(r["member"]).parent.name)]) for r in nr if r["split"]==split and (r["crop"],Path(r["member"]).parent.name) in MAP]
    suites={"validation_old":[r for r in known+unknown if r["split"]=="val"],"validation_new":newrows("val"),
            "original_test":[r for r in known if r["split"]=="test"],"plantdoc_regression":field,
            "extra_regression":extra,"new_disease_test":newrows("test")}
    for rows in suites.values():
        for r in rows:
            if not Path(r["path"]).is_file():raise FileNotFoundError(r["path"])
    c=engine(guard/"crop.tflite",8)
    d0=engine(old/"disease.tflite",34);d1=engine(candidate/"disease.tflite",34)
    p0=(.5,.05,.7)
    hashes={"crop":digest(guard/"crop.tflite"),"old_disease":digest(old/"disease.tflite"),"new_disease":digest(candidate/"disease.tflite")}
    print("MODEL_SHA256",hashes,flush=True)
    def collect(name,rows):
        aa,bb=[],[]
        for i,r in enumerate(rows,1):
            raw=Path(r["path"]).read_bytes()
            if "class_" not in r and hashlib.sha256(raw).hexdigest()!=r["sha256"]:raise ValueError("Old image hash mismatch")
            x=tf.image.resize_with_pad(tf.io.decode_image(raw,channels=3,expand_animations=False),224,224,method="bilinear").numpy()[None]
            cp=c(x)
            for out,d in ((aa,d0),(bb,d1)):
                z=choose(cp,d(x),crops,classes);z.update(truth=r.get("class_",r.get("class")),sha256=r["sha256"]);out.append(z)
            if i%200==0 or i==len(rows):print(name,i,"/",len(rows),flush=True)
        write(a.out/(name+"_predictions.json"),{"baseline":aa,"candidate":bb})
        return aa,bb
    va,vb=collect("validation_old",suites["validation_old"])
    na,nb=collect("validation_new",suites["validation_new"])
    # Select thresholds on validation only. Never consult the regression/test suites.
    eligible=[]
    for ct in (.5,.6,.7,.8,.85,.9,.95,.98):
        for margin in (.05,.1,.2,.3):
            for dt in (.4,.5,.6,.7,.8,.9,.95):
                p=(ct,margin,dt);s=stats(vb,p);n=stats(nb,p)
                if ((s["accepted_plant_accuracy"] or 0)>=.98 and (s["accepted_disease_accuracy"] or 0)>=.95
                    and s["unknown_plant_false_accept"] is not None and s["unknown_plant_false_accept"]<=.02
                    and (s["disease_coverage"] or 0)>=.5 and (n["accepted_plant_accuracy"] or 0)>=.98
                    and (n["accepted_disease_accuracy"] or 0)>=.95 and (n["disease_coverage"] or 0)>=.3):
                    eligible.append((min(s["disease_coverage"],n["disease_coverage"]),s["disease_coverage"]+n["disease_coverage"],p))
    p1=max(eligible)[2] if eligible else (1.01,1.01,1.01)
    def summary(rows,p):
        return {"joint":stats(rows,p),"by_crop":{k:stats([r for r in rows if r["truth"].split("___")[0]==k],p) for k in crops}}
    def compare(aa,bb):
        return {"baseline":summary(aa,p0),"candidate_fixed":summary(bb,p0),"candidate_calibrated":summary(bb,p1)}
    report={"model_sha256":hashes,"baseline_policy":p0,"candidate_policy":p1,"thresholds_met":bool(eligible),"production_ready":False,
            "model_bytes":(guard/"crop.tflite").stat().st_size+(candidate/"disease.tflite").stat().st_size,
            "validation":{"old":compare(va,vb),"new":compare(na,nb)},"suites":{},
            "note":"Previously viewed test/regression data; no independent farm evidence. New folder labels provisional, chili transfer unverified, resized source provenance not independently rechecked. Calibrated policy rejects all if no eligible threshold. Fixed-policy metrics remain descriptive; no production approval."}
    print("VALIDATION",json.dumps({"thresholds_met":bool(eligible),"policy":p1,"old":stats(vb,p1),"new":stats(nb,p1)}),flush=True)
    write(a.out/"partial_report.json",report)
    for name in ("original_test","plantdoc_regression","extra_regression","new_disease_test"):
        aa,bb=collect(name,suites[name]);report["suites"][name]=compare(aa,bb)
        write(a.out/"partial_report.json",report)
        print("TEST",name,json.dumps({k:v["joint"] for k,v in report["suites"][name].items()}),flush=True)
    write(a.out/"tflite_validation_report.json",report)
    print("V5.2 TFLITE VALIDATION COMPLETE",flush=True)
if __name__=="__main__":
    p=argparse.ArgumentParser()
    for n in ("drive","work","out"):p.add_argument(n,type=Path)
    main(p.parse_args())
