"""Research-only V5.2: all seven crops and 34 classes; CPU disease-head adaptation."""
import argparse,json,hashlib,sys
from pathlib import Path
from collections import Counter
import numpy as np
import tensorflow as tf
from tensorflow import keras
from scipy.special import softmax,logsumexp
from scipy.optimize import minimize
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"v5_1"))
from train_cpu_head import digest,atomic_json,read_csv,features,metrics

# Explicit folder mappings only. No generic blight, leaf curl, yellow leaf, or mosaic virus.
MAP={
 ("Tomato","Disease_Free"):"Tomato___healthy",
 ("Tomato","Bacterial_Spot"):"Tomato___Bacterial_spot",
 ("Tomato","Septoria_Leaf_Spot"):"Tomato___Septoria_leaf_spot",
 ("Potato","Fungal Late Blight"):"Potato___Late_blight",
 ("Potato","Healthy"):"Potato___healthy",
 # Chili-to-bell-pepper transfer is provisional, not verified bell-pepper disease evidence.
 ("Pepper","Healthy Leaf"):"Pepper___healthy",
 ("Pepper","Bacterial Spot"):"Pepper___Bacterial_spot",
}
def main(a):
    tf.keras.utils.set_random_seed(552)
    old=a.drive/"AgroVision_V5/candidate"; base=a.drive/"AgroVision_V5_1"; audit=a.work/"v4_audit"
    a.out.mkdir(parents=True,exist_ok=True)
    labels=json.loads((old/"disease_labels.json").read_text())
    assert len(labels)==34 and labels==json.loads((ROOT/"classes_v2.json").read_text())
    known=read_csv(audit/"manifest.csv"); unknown=read_csv(audit/"unknown.csv")
    field=read_csv(audit/"field_test.csv"); extra=read_csv(audit/"new_source_test.csv")
    sig=hashlib.sha256(json.dumps(dict(rows=sorted((r["split"],r["class"],r["sha256"]) for r in known+unknown),classes=labels,batch=32,epochs=20,fine_epochs=15,crop_backbone="large",code=digest(ROOT/"v5/train.py")),sort_keys=True).encode()).hexdigest()
    if sig!=(old/"training_signature.txt").read_text().strip():raise ValueError("Replay signature mismatch")
    new=json.loads((base/"new_source_split_manifest.json").read_text())
    prep=json.loads((base/"replay_preparation_report.json").read_text())
    blocked={r["sha256"] for r in known+unknown+field+extra}
    if not prep["old_training_signature_match"] or len(new)!=prep["new_total"] or any(r["sha256"] in blocked or r["cross_label_conflict"] for r in new):raise ValueError("Source overlap/conflict")
    if len({r["near_duplicate_group"] for r in new})!=len(new) or len({r["sha256"] for r in new})!=len(new):raise ValueError("Duplicate source")
    def oldrows(rows,split=None):
        return [dict(path=r["path"],crop=r["class"],sha256=r["sha256"],source="old") for r in rows if r["class"] in labels and (split is None or r["split"]==split)]
    def newrows(split):
        return [dict(path=r["path"],crop=MAP[(r["crop"],Path(r["member"]).parent.name)],sha256=r["sha256"],source="new") for r in new if r["split"]==split and (r["crop"],Path(r["member"]).parent.name) in MAP]
    sets={k:oldrows(known,k)+newrows(k) for k in ("train","val")}
    counts={k:dict(Counter(r["source"]+":"+r["crop"] for r in rows)) for k,rows in sets.items()}
    atomic_json(a.out/"data_audit.json",dict(counts=counts,mapping=[list(k)+[v] for k,v in MAP.items()],expert_verified=False,production_ready=False))
    print("DATA_COUNTS",counts,flush=True)
    modelpath=old/"disease.keras";mh=digest(modelpath)
    model=keras.models.load_model(modelpath,compile=False);dense=model.layers[-1]
    if not isinstance(dense,keras.layers.Dense) or dense.units!=34:raise ValueError("Invalid head")
    extractor=keras.Model(model.inputs,dense.input);extractor.trainable=False
    data={k:features(k,rows,extractor,a.out,labels,mh,a.batch) for k,rows in sets.items()}
    x,y,s=data["train"];vx,vy,vs=data["val"]
    w0,b0=[v.astype(np.float64) for v in dense.get_weights()]
    x=x.astype(np.float64);vx=vx.astype(np.float64)
    teacher=softmax(x@w0+b0,axis=1)
    def score(probs,y,source):
        return {k:metrics(probs[source==k],y[source==k],labels) for k in sorted(set(source))}
    baseline=score(softmax(vx@w0+b0,axis=1),vy,vs)
    atomic_json(a.out/"baseline.json",baseline)
    initial=np.concatenate([w0.ravel(),b0]);dim=w0.size
    def unpack(t):return t[:dim].reshape(w0.shape),t[dim:]
    om=s=="old";nm=s=="new"
    if not om.any() or not nm.any():raise ValueError("Missing domain")
    history=[];best=None
    for nw in (.25,.5,1.):
        for kd in (1.,4.,8.):
            weights=np.zeros(len(y))
            for mask,mult in ((om,1.),(nm,nw)):
                n=Counter(y[mask].tolist())
                weights[mask]=[mult/(len(n)*n[int(i)]) for i in y[mask]]
            weights/=weights.sum()
            def loss(t):
                w,b=unpack(t);z=x@w+b;lp=z-logsumexp(z,axis=1,keepdims=True);p=np.exp(lp)
                ce=-np.sum(weights*lp[np.arange(len(y)),y])
                g=p.copy();g[np.arange(len(y)),y]-=1;g*=weights[:,None]
                dist=-np.sum(teacher[om]*lp[om])/om.sum()
                g[om]+=kd*(p[om]-teacher[om])/om.sum()
                delta=t-initial
                return ce+kd*dist+.002*np.dot(delta,delta),np.concatenate([(x.T@g).ravel(),g.sum(0)])+.004*delta
            fit=minimize(loss,initial,jac=True,method="L-BFGS-B",options={"maxiter":80})
            if not np.isfinite(fit.x).all() or not np.isfinite(fit.fun):continue
            w,b=unpack(fit.x);v=score(softmax(vx@w+b,axis=1),vy,vs)
            guard=v["old"]["balanced_accuracy"]>=baseline["old"]["balanced_accuracy"]-.015 and all(z["recall"]>=baseline["old"]["by_crop"][c]["recall"]-.05 for c,z in v["old"]["by_crop"].items())
            gain=v["new"]["balanced_accuracy"]-baseline["new"]["balanced_accuracy"]
            eligible=guard and gain>=.02
            rec=dict(new_weight=nw,distill=kd,validation=v,old_guard=bool(guard),eligible=bool(eligible),optimizer_success=bool(fit.success))
            history.append(rec);atomic_json(a.out/"search_history.json",history)
            print("TRIAL",nw,kd,"gain",gain,"eligible",eligible,flush=True)
            if eligible and (best is None or gain>best[0]):
                best=(gain,w.copy(),b.copy(),rec)
    selected=best is not None
    w,b=(best[1],best[2]) if selected else (w0,b0)
    # No test data enters selection.
    tests={}
    for name,rows in {"old_test":oldrows(known,"test"),"new_test":newrows("test"),"plantdoc_regression":oldrows(field),"extra_regression":oldrows(extra)}.items():
        xx,yy,ss=features(name,rows,extractor,a.out,labels,mh,a.batch)
        tests[name]={"baseline":metrics(softmax(xx@w0+b0,axis=1),yy,labels),"candidate":metrics(softmax(xx@w+b,axis=1),yy,labels)}
        print("TEST",name,tests[name]["baseline"]["accuracy"],tests[name]["candidate"]["accuracy"],flush=True)
    if selected:
        dense.set_weights([w.astype(np.float32),b.astype(np.float32)])
        converter=tf.lite.TFLiteConverter.from_keras_model(model);converter.optimizations=[tf.lite.Optimize.DEFAULT]
        tmp=a.out/"disease.tflite.tmp";tmp.write_bytes(converter.convert());tmp.replace(a.out/"disease.tflite")
        atomic_json(a.out/"disease_labels.json",labels)
    atomic_json(a.out/"experiment_report.json",dict(selected=selected,baseline=baseline,selection=best[3] if selected else None,tests=tests,production_ready=False,note="Provisional folder labels; chili transfer unverified. Frozen Keras head scores, not joint TFLite results. Actual TFLite and independent field tests mandatory."))
    print("V5.2 EXPERIMENT COMPLETE",selected,flush=True)
if __name__=="__main__":
    p=argparse.ArgumentParser()
    for n in ("drive","work","out"):p.add_argument(n,type=Path)
    p.add_argument("--batch",type=int,default=16)
    main(p.parse_args())
