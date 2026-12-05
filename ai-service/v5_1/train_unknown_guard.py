"""CPU-only V5.1 cache experiment: protect Unknown and prior crops.
Uses saved V5.1 feature cache, not original image archives. No production changes.
All selection uses validation; previously viewed test suites are regression only.
"""
import argparse,hashlib,json
from pathlib import Path
import numpy as np
from scipy.optimize import minimize
from scipy.special import logsumexp
import tensorflow as tf
from tensorflow import keras
from train_cpu_head import metrics,atomic_json,digest

def load_cache(root,name,nclasses,dim):
    with np.load(root/(name+".npz"),allow_pickle=False) as z:
        x=np.asarray(z["x"],np.float64);y=np.asarray(z["y"]);s=np.asarray(z["source"])
        sig=str(z["signature"].item())
    if x.ndim!=2 or x.shape[1]!=dim or y.shape!=(len(x),) or s.shape!=(len(x),) or not len(x):
        raise ValueError("Invalid cache dimensions: "+name)
    if not np.isfinite(x).all() or y.dtype.kind not in "iu" or not ((y>=0)&(y<nclasses)).all() or not set(s)<= {"old","new"}:
        raise ValueError("Invalid cache contents: "+name)
    if len(sig)!=64:raise ValueError("Missing cache signature")
    return x,y,s

def score(z,y,s,labels):
    return {k:metrics(z[s==k],y[s==k],labels) for k in sorted(set(s))}

def same(a,b):
    if set(a)!=set(b):return False
    for key in a:
        if abs(a[key]["accuracy"]-b[key]["accuracy"])>1e-10 or set(a[key]["by_crop"])!=set(b[key]["by_crop"]):return False
        for label,v in a[key]["by_crop"].items():
            q=b[key]["by_crop"][label]
            if v["n"]!=q["n"] or abs(v["recall"]-q["recall"])>1e-10:return False
    return True

def main(drive,out):
    tf.keras.utils.set_random_seed(551)
    old=drive/"AgroVision_V5/candidate"
    cache=drive/"AgroVision_V5_1/cpu_head"
    out.mkdir(parents=True,exist_ok=True)
    prior=json.loads((cache/"head_experiment_report.json").read_text())
    labels=json.loads((old/"crop_labels.json").read_text())
    if len(labels)!=8 or len(set(labels))!=8 or "Unknown" not in labels:raise ValueError("Unexpected labels")
    model=keras.models.load_model(old/"crop.keras",compile=False)
    dense=model.layers[-1]
    if not isinstance(dense,keras.layers.Dense) or dense.units!=len(labels):raise ValueError("Unexpected crop head")
    w0,b0=dense.get_weights()
    dim,k=w0.shape
    # Append bias column, retain the original feature representation.
    def augment(x):return np.column_stack([x,np.ones(len(x))])
    init=np.vstack([w0,b0]).astype(np.float64)
    x,y,s=load_cache(cache,"train",k,dim)
    vx,vy,vs=load_cache(cache,"val",k,dim)
    x,vx=augment(x),augment(vx)
    before=score(vx@init,vy,vs,labels)
    if not same(before,prior["validation_baseline"]):
        raise RuntimeError("Cached validation baseline differs from recorded V5; stop")
    unknown=labels.index("Unknown")
    if set(y)!=set(range(k)) or set(vy[vs=="old"])!=set(range(k)) or not (s=="old").any():
        raise ValueError("Missing replay class")
    t=x@init
    teacher=np.exp(t-logsumexp(t,axis=1,keepdims=True))
    target=np.eye(k)[y]
    is_old=(s=="old").astype(np.float64)
    counts=np.bincount(y,minlength=k)
    balanced=len(y)/(k*counts[y])
    # Separate unknown guard from balanced accuracy; never relax it to select a model.
    floor=max(.98,before["old"]["by_crop"]["Unknown"]["recall"]-.015)
    history=[];best=None
    for factor in (2.,4.,8.,16.):
        for anchor in (.25,1.,4.):
            weight=balanced*np.where(y==unknown,factor,1.)
            weight/=weight.sum()
            softweight=anchor*is_old/is_old.sum()
            def objective(flat):
                w=flat.reshape(dim+1,k);z=x@w
                logp=z-logsumexp(z,axis=1,keepdims=True);p=np.exp(logp)
                diff=w-init;reg=.002
                value=-np.sum(weight[:,None]*target*logp)-np.sum(softweight[:,None]*teacher*logp)+reg*np.sum(diff*diff)
                grad=x.T@(weight[:,None]*(p-target)+softweight[:,None]*(p-teacher))+2*reg*diff
                return float(value),grad.ravel()
            fit=minimize(objective,init.ravel(),jac=True,method="L-BFGS-B",options={"maxiter":70,"ftol":1e-8})
            if not np.isfinite(fit.x).all() or not np.isfinite(fit.fun):raise ValueError("Nonfinite optimization")
            w=fit.x.reshape(dim+1,k)
            val=score(vx@w,vy,vs,labels)
            oldok=all(r["recall"]>=before["old"]["by_crop"][c]["recall"]-.03 for c,r in val["old"]["by_crop"].items())
            u=val["old"]["by_crop"]["Unknown"]["recall"]
            improvement=val["new"]["balanced_accuracy"]-before["new"]["balanced_accuracy"]
            eligible=oldok and u>=floor and improvement>.01
            item=dict(unknown_weight=factor,distillation_weight=anchor,validation=val,eligible=eligible,optimizer_converged=bool(fit.success))
            history.append(item)
            atomic_json(out/"search_history.json",history)
            print("TRIAL",len(history),"of 12","unknown weight",factor,"anchor",anchor,"new balanced",round(val["new"]["balanced_accuracy"],4),"unknown recall",round(u,4),"eligible",eligible,flush=True)
            rank=(val["new"]["balanced_accuracy"],u,val["old"]["balanced_accuracy"])
            if eligible and (best is None or rank>best[0]):
                best=(rank,w.copy(),item)
    selected=best is not None
    chosen=best[1] if selected else init
    # Evaluate float32 exported head weights, matching Keras.
    chosen=chosen.astype(np.float32).astype(np.float64)
    val=score(vx@chosen,vy,vs,labels)
    if selected and (val["old"]["by_crop"]["Unknown"]["recall"]<floor or
        any(r["recall"]<before["old"]["by_crop"][c]["recall"]-.03 for c,r in val["old"]["by_crop"].items()) or
        val["new"]["balanced_accuracy"]<=before["new"]["balanced_accuracy"]+.01):
        selected=False;chosen=init;val=before
    tests={}
    for name in ("old_test","new_test","plantdoc_regression","old_extra_test"):
        tx,ty,ts=load_cache(cache,name,k,dim);tx=augment(tx)
        baseline=score(tx@init,ty,ts,labels)
        if not same(baseline,prior["tests"][name]["baseline"]):raise RuntimeError("Cached test baseline mismatch: "+name)
        tests[name]=dict(baseline=baseline,experiment=score(tx@chosen,ty,ts,labels))
    if selected:
        dense.set_weights([chosen[:-1].astype(np.float32),chosen[-1].astype(np.float32)])
        converter=tf.lite.TFLiteConverter.from_keras_model(model)
        converter.optimizations=[tf.lite.Optimize.DEFAULT]
        tmp=out/"crop.tflite.tmp";tmp.write_bytes(converter.convert());tmp.replace(out/"crop.tflite")
        atomic_json(out/"crop_labels.json",labels)
    report=dict(selected=selected,unknown_recall_floor=floor,validation_baseline=before,validation_selected=val,
        selected_trial=best[2] if selected else None,tests=tests,production_ready=False,
        cache_sha256={n:digest(cache/(n+".npz")) for n in ("train","val","old_test","new_test","plantdoc_regression","old_extra_test")},
        original_crop_sha256=digest(old/"crop.keras"),
        note="Cache-only experiment; prior baseline consistency checked, raw-image provenance not re-audited. Test suites are reused regression data, not independent field validation. Keras feature scores only; TFLite and joint disease policy still require evaluation. Unknown recall guard is not a calibrated false-accept guarantee.")
    atomic_json(out/"unknown_guard_report.json",report)
    print(json.dumps(report,indent=2),flush=True)
    print("V5.1 UNKNOWN GUARD EXPERIMENT COMPLETE",flush=True)

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("drive",type=Path);p.add_argument("out",type=Path)
    a=p.parse_args();main(a.drive,a.out)
