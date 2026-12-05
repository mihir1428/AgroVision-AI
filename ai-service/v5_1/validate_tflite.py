"""V5.1 CPU TFLite evaluation; no production writes or new training.
Run with the verified replay dataset in the existing CPU runtime.
Benchmark mode imports only LiteRT, numpy and standard library.
"""
import argparse,csv,hashlib,json,os,resource,sys,time
from pathlib import Path
import numpy as np

CROP_SHA="dce155d3100db0dcaf56b30f58d45079c98475de68a8efc2074bb4d3b5dc7b95"
DISEASE_SHA="68910fb31932951fbad43ee3431139b6a8e20c18753c7fedab68ced3400532c4"
SERVICE=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(SERVICE/"v5"))
from evaluate import choose,stats,plant_ok,disease_ok,confusion

def digest(p):
    with p.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()

def write(p,data):
    tmp=p.with_suffix(p.suffix+".tmp")
    tmp.write_text(json.dumps(data,indent=2,allow_nan=False));tmp.replace(p)

def engine(path,n):
    from ai_edge_litert.interpreter import Interpreter
    model=Interpreter(model_path=str(path),num_threads=1);model.allocate_tensors()
    i=model.get_input_details()[0];o=model.get_output_details()[0]
    if tuple(i["shape"])!=(1,224,224,3) or tuple(o["shape"])!=(1,n):
        raise ValueError("Model shape mismatch: "+str(path))
    def infer(x):
        if np.issubdtype(i["dtype"],np.integer):
            s,z=i["quantization"];lim=np.iinfo(i["dtype"])
            if s<=0:raise ValueError("Invalid input quantization")
            x=np.clip(np.rint(x/s+z),lim.min,lim.max)
        model.set_tensor(i["index"],x.astype(i["dtype"]));model.invoke()
        y=model.get_tensor(o["index"]).ravel()
        if np.issubdtype(y.dtype,np.integer):
            s,z=o["quantization"]
            if s<=0:raise ValueError("Invalid output quantization")
            y=(y.astype(float)-z)*s
        if not np.isfinite(y).all() or y.min() < -1e-6 or y.sum()<=0:
            raise ValueError("Invalid model probabilities")
        y=np.maximum(y,0)
        return y/y.sum()
    return infer

def assets(drive):
    old=drive/"AgroVision_V5/candidate";new=drive/"AgroVision_V5_1/unknown_guard"
    report=json.loads((new/"unknown_guard_report.json").read_text())
    crops=json.loads((new/"crop_labels.json").read_text())
    classes=json.loads((old/"disease_labels.json").read_text())
    if not report["selected"] or crops!=json.loads((old/"crop_labels.json").read_text()) or classes!=json.loads((SERVICE/"classes_v2.json").read_text()) or len(crops)!=8 or len(classes)!=34:
        raise ValueError("Unexpected model selection or labels")
    if digest(new/"crop.tflite")!=CROP_SHA or digest(old/"disease.tflite")!=DISEASE_SHA:
        raise ValueError("Model bytes differ from reviewed candidate")
    return old,new,crops,classes

def benchmark(drive,out):
    old,new,crops,classes=assets(drive)
    t=time.perf_counter()
    c=engine(new/"crop.tflite",8);d=engine(old/"disease.tflite",34)
    startup=(time.perf_counter()-t)*1000
    rng=np.random.default_rng(551);lat=[]
    # Artificial inputs are for runtime smoke/latency only, never accuracy.
    x=rng.integers(0,256,size=(1,224,224,3),dtype=np.uint8).astype(np.float32)
    for _ in range(5):choose(c(x),d(x),crops,classes)
    for _ in range(100):
        t=time.perf_counter();choose(c(x),d(x),crops,classes);lat.append((time.perf_counter()-t)*1000)
    report=dict(model_bytes=(new/"crop.tflite").stat().st_size+(old/"disease.tflite").stat().st_size,
        crop_sha256=CROP_SHA,disease_sha256=DISEASE_SHA,input_shape=[1,224,224,3],outputs=[8,34],
        interpreter_threads=1,startup_ms=startup,p50_ms=float(np.percentile(lat,50)),p95_ms=float(np.percentile(lat,95)),
        peak_rss_mib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024,
        note="Linux Colab process only; synthetic inputs; no HTTP or image decoding; not Render free-plan certification.",production_ready=False)
    write(out/"runtime_smoke.json",report);print(json.dumps(report,indent=2),flush=True)
    print("LITERT SMOKE COMPLETE",flush=True)

def crop_stats(rows,p):
    known=[r for r in rows if r["truth"]!="Unknown"]
    acc=[r for r in known if plant_ok(r,p)]
    good=lambda r:r["plant"]==r["truth"].split("___")[0]
    ratio=lambda a,b:a/b if b else None
    unk=[r for r in rows if r["truth"]=="Unknown"]
    return dict(n=len(known),accuracy=ratio(sum(map(good,known)),len(known)),coverage=ratio(len(acc),len(known)),
      accepted_accuracy=ratio(sum(map(good,acc)),len(acc)),unknown_n=len(unk),unknown_false_accept=ratio(sum(plant_ok(r,p) for r in unk),len(unk)))

def evaluate(drive,work,out):
    import tensorflow as tf
    old,new,crops,classes=assets(drive)
    audit=work/"v4_audit";base=drive/"AgroVision_V5_1"
    def read(n):
        with (audit/n).open(newline="") as f:return list(csv.DictReader(f))
    known,unknown=read("manifest.csv"),read("unknown.csv")
    sig=hashlib.sha256(json.dumps(dict(rows=sorted((r["split"],r["class"],r["sha256"]) for r in known+unknown),
      classes=classes,batch=32,epochs=20,fine_epochs=15,crop_backbone="large",code=digest(SERVICE/"v5/train.py")),sort_keys=True).encode()).hexdigest()
    if sig!=(old/"training_signature.txt").read_text().strip():raise ValueError("Replay signature mismatch")
    prep=json.loads((base/"replay_preparation_report.json").read_text())
    nr=json.loads((base/"new_source_split_manifest.json").read_text())
    if not prep["old_training_signature_match"] or len(nr)!=prep["new_total"] or len({r["sha256"] for r in nr})!=len(nr):
        raise ValueError("New manifest mismatch")
    if any(r["cross_label_conflict"] or r["crop"] not in ("Tomato","Potato","Pepper") for r in nr):raise ValueError("Invalid source label")
    field,extra=read("field_test.csv"),read("new_source_test.csv")
    blocked={r["sha256"] for r in known+unknown+field+extra}
    if any(r["sha256"] in blocked for r in nr) or len({r["near_duplicate_group"] for r in nr})!=len(nr):raise ValueError("Replay overlap")
    def newrows(split):
        return [dict(r,class_=r["crop"]) for r in nr if r["split"]==split]
    suites={"validation_old":[r for r in known+unknown if r["split"]=="val"],
        "validation_new":newrows("val"),"original_test":[r for r in known if r["split"]=="test"],
        "plantdoc_regression":field,"old_extra_test":extra,"new_crop_test":newrows("test")}
    # Fail early if Colab local storage vanished; never silently change the dataset.
    for rows in suites.values():
        for r in rows:
            if not Path(r["path"]).is_file():raise FileNotFoundError("Missing local replay image: "+r["path"])
    original=engine(old/"crop.tflite",8);updated=engine(new/"crop.tflite",8);disease=engine(old/"disease.tflite",34)
    oldpolicy=json.loads((old/"metrics_v5.json").read_text())["policy"]
    p0=tuple(oldpolicy[k] for k in ("crop_threshold","crop_margin","disease_threshold"))
    def collect(name,rows):
        records=[[],[]]
        for j,r in enumerate(rows,1):
            path=Path(r["path"]);raw=path.read_bytes()
            if "class_" not in r and hashlib.sha256(raw).hexdigest()!=r["sha256"]:raise ValueError("Old image hash mismatch")
            x=tf.image.resize_with_pad(tf.io.decode_image(raw,channels=3,expand_animations=False),224,224,method="bilinear").numpy()[None]
            d=disease(x)
            for result,c in zip(records,(original,updated)):
                rec=choose(c(x),d,crops,classes);rec.update(truth=r.get("class_",r.get("class")),sha256=r["sha256"]);result.append(rec)
            if j%250==0:print(name,j,"/",len(rows),flush=True)
        return records
    val0,val1=collect("validation_old",suites["validation_old"])
    nv0,nv1=collect("validation_new",suites["validation_new"])
    # Calibrate only on validation. New labels identify crop, not disease.
    eligible=[]
    for ct in (.5,.6,.7,.8,.85,.9,.95,.98):
        for margin in (.05,.1,.2,.3):
            for dt in (.4,.5,.6,.7,.8,.9,.95):
                p=(ct,margin,dt);s=stats(val1,p);n=crop_stats(nv1,p)
                if ((s["accepted_plant_accuracy"] or 0)>=.98 and (s["accepted_disease_accuracy"] or 0)>=.95
                    and s["unknown_plant_false_accept"] is not None and s["unknown_plant_false_accept"]<=.02
                    and (s["disease_coverage"] or 0)>=.5 and (n["accepted_accuracy"] or 0)>=.98
                    and (n["coverage"] or 0)>=.5):
                    eligible.append((s["disease_coverage"],n["coverage"],p))
    selected=bool(eligible);p1=max(eligible)[2] if selected else (1.01,1.01,1.01)
    def summarize(rows,p,crop_only=False):
        out={"crop":crop_stats(rows,p),"by_crop":{c:crop_stats([r for r in rows if r["truth"].split("___")[0]==c],p) for c in crops},
             "confusion":confusion(rows,crops)}
        if not crop_only:out["joint"]=stats(rows,p)
        return out
    report={"thresholds_met":selected,"baseline_policy":p0,"candidate_policy":p1,"production_ready":False,"suites":{},
      "validation":{"old_baseline":summarize(val0,p0),"old_candidate":summarize(val1,p1),"new_baseline":summarize(nv0,p0,True),"new_candidate":summarize(nv1,p1,True)},
      "note":"Regression only; prior test sets have been viewed. New-source images have provisional crop labels and no independent capture-group metadata. New images are evaluated for crop only. Local resized new file content provenance not independently revalidated. No production approval."}
    for name in ("original_test","plantdoc_regression","old_extra_test","new_crop_test"):
        a,b=collect(name,suites[name]);only=name=="new_crop_test"
        report["suites"][name]={"baseline":summarize(a,p0,only),"candidate":summarize(b,p1,only)}
        write(out/(name+"_predictions.json"),{"baseline":a,"candidate":b})
        write(out/"tflite_validation_partial.json",report)
        print(name,json.dumps({"baseline":report["suites"][name]["baseline"]["crop"],"candidate":report["suites"][name]["candidate"]["crop"]}),flush=True)
    write(out/"tflite_validation_report.json",report)
    print(json.dumps({k:v for k,v in report.items() if k!="suites"},indent=2),flush=True)
    print("V5.1 TFLITE VALIDATION COMPLETE",flush=True)

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("mode",choices=["benchmark","evaluate"])
    for n in ("drive","work","out"):p.add_argument(n,type=Path)
    a=p.parse_args();a.out.mkdir(parents=True,exist_ok=True)
    if a.mode=="benchmark":benchmark(a.drive,a.out)
    else:evaluate(a.drive,a.work,a.out)
