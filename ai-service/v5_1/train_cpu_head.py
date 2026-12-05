"""V5.1 CPU frozen-feature crop-head experiment.
No disease retraining, no production policy changes, no deployment.
Local replay dataset required. Compact feature cache and head checkpoints on Drive.
"""
import argparse,csv,hashlib,json,random,sys
from collections import Counter,defaultdict
from pathlib import Path
import numpy as np
import tensorflow as tf
from tensorflow import keras

SEED=551

def digest(p):
    with Path(p).open("rb") as f: return hashlib.file_digest(f,"sha256").hexdigest()

def atomic_json(p,x):
    t=p.with_suffix(p.suffix+".tmp"); t.write_text(json.dumps(x,indent=2)); t.replace(p)

def read_csv(p):
    with p.open(newline="") as f:return list(csv.DictReader(f))

def oldrows(rows,split,labels,cap=None):
    groups=defaultdict(list)
    for r in rows:
        if r["split"]==split:
            groups[r["class"].split("___")[0]].append(r)
    out=[]
    for label in labels:
        rr=sorted(groups[label],key=lambda r:r["sha256"])
        if not rr:raise ValueError("Missing old "+split+" class "+label)
        random.Random(SEED).shuffle(rr)
        for r in rr[:cap]:
            out.append(dict(path=r["path"],crop=label,sha256=r["sha256"],source="old"))
    return out

def dataset(rows,batch):
    def decode(p):
        x=tf.io.decode_image(tf.io.read_file(p),channels=3,expand_animations=False)
        x.set_shape([None,None,3])
        return tf.image.resize_with_pad(x,224,224,method="bilinear")
    return tf.data.Dataset.from_tensor_slices([r["path"] for r in rows]).map(decode,num_parallel_calls=2).batch(batch).prefetch(1)

def features(name,rows,extractor,folder,labels,modelhash,batch):
    # Content hashes also cover the resized new files, not just original archive hashes.
    identity=[(r["crop"],r["source"],r["sha256"],digest(r["path"])) for r in rows]
    if any(r["source"]=="old" and a[2]!=a[3] for r,a in zip(rows,identity)):
        raise ValueError("Old image bytes changed")
    sig=hashlib.sha256(json.dumps([modelhash,identity],separators=(",",":")).encode()).hexdigest()
    path=folder/(name+".npz")
    if path.exists():
        with np.load(path,allow_pickle=False) as z:
            if str(z["signature"].item())==sig:
                print("REUSING FEATURES",name,flush=True)
                return z["x"],z["y"],z["source"]
    print("EXTRACTING FEATURES",name,len(rows),flush=True)
    chunks=[]
    for i,x in enumerate(dataset(rows,batch),1):
        chunks.append(np.asarray(extractor(x,training=False),np.float32))
        if i%20==0:print(name,"batch",i,flush=True)
    x=np.concatenate(chunks); y=np.array([labels.index(r["crop"]) for r in rows]); source=np.array([r["source"] for r in rows])
    if x.ndim!=2 or not np.isfinite(x).all():raise ValueError("Invalid features")
    tmp=path.with_suffix(".tmp.npz")
    np.savez_compressed(tmp,x=x,y=y,source=source,signature=sig);tmp.replace(path)
    return x,y,source

def metrics(probs,y,labels):
    pred=probs.argmax(1); by={}
    for i,label in enumerate(labels):
        mask=y==i
        if mask.any():by[label]={"n":int(mask.sum()),"recall":float((pred[mask]==i).mean())}
    return dict(accuracy=float((pred==y).mean()),balanced_accuracy=float(np.mean([v["recall"] for v in by.values()])),by_crop=by)

def evaluate_head(head,data,labels):
    x,y,s=data;p=head.predict(x,batch_size=256,verbose=0)
    return {k:metrics(p[s==k],y[s==k],labels) for k in sorted(set(s))}

def main(a):
    tf.keras.utils.set_random_seed(SEED)
    old=a.drive/"AgroVision_V5/candidate";base=a.drive/"AgroVision_V5_1"
    audit=a.work/"v4_audit"
    report=json.loads((base/"replay_preparation_report.json").read_text())
    if not report["old_training_signature_match"]:raise ValueError("Old replay not verified")
    labels=json.loads((old/"crop_labels.json").read_text())
    if len(labels)!=8 or "Unknown" not in labels:raise ValueError("Unexpected crop labels")
    known=read_csv(audit/"manifest.csv");unknown=read_csv(audit/"unknown.csv")
    classes=json.loads((audit/"classes.json").read_text())
    oldcode=Path(__file__).resolve().parents[1]/"v5/train.py"
    sig=hashlib.sha256(json.dumps(dict(rows=sorted((r["split"],r["class"],r["sha256"]) for r in known+unknown),classes=classes,batch=32,epochs=20,fine_epochs=15,crop_backbone="large",code=digest(oldcode)),sort_keys=True).encode()).hexdigest()
    if sig!=(old/"training_signature.txt").read_text().strip():raise ValueError("Old dataset signature differs")
    new=json.loads((base/"new_source_split_manifest.json").read_text())
    if len(new)!=report["new_total"] or len({r["sha256"] for r in new})!=len(new):raise ValueError("New manifest mismatch")
    if any(r["cross_label_conflict"] or r["crop"] not in ("Tomato","Potato","Pepper") for r in new):raise ValueError("Unexpected new source label")
    old_hashes={r["sha256"] for r in known+unknown+read_csv(audit/"field_test.csv")+read_csv(audit/"new_source_test.csv")}
    if any(r["sha256"] in old_hashes for r in new):raise ValueError("Old/new exact overlap")
    if len({r["near_duplicate_group"] for r in new})!=len(new):raise ValueError("Near duplicate group repeated")
    def newrows(split):
        return [dict(path=r["path"],crop=r["crop"],sha256=r["sha256"],source="new") for r in new if r["split"]==split]
    sets={"train":oldrows(known+unknown,"train",labels,300)+newrows("train"),
          "val":oldrows(known+unknown,"val",labels,150)+newrows("val")}
    a.out.mkdir(parents=True,exist_ok=True)
    modelpath=old/"crop.keras";mh=digest(modelpath)
    model=keras.models.load_model(modelpath,compile=False)
    dense=model.layers[-1]
    if not isinstance(dense,keras.layers.Dense) or dense.units!=len(labels):raise ValueError("Unexpected final layer")
    extractor=keras.Model(model.inputs,dense.input);extractor.trainable=False
    data={k:features(k,v,extractor,a.out,labels,mh,a.batch) for k,v in sets.items()}
    x,y,s=data["train"]; vx,vy,vs=data["val"]
    head=keras.Sequential([keras.Input((x.shape[1],)),keras.layers.Dense(len(labels),activation="softmax")])
    head.layers[-1].set_weights(dense.get_weights())
    baseline=evaluate_head(head,data["val"],labels)
    initial=head.get_weights()
    head.compile(optimizer=keras.optimizers.Adam(0.0001),loss="sparse_categorical_crossentropy")
    counts=Counter(y.tolist())
    w=np.array([len(y)/(len(labels)*counts[int(i)]) for i in y],np.float32)
    best=None;history=[]
    # Fixed eight-epoch search on validation only, not the held-out images.
    for epoch in range(1,9):
        head.fit(x,y,sample_weight=w,batch_size=64,epochs=1,verbose=0)
        val=evaluate_head(head,data["val"],labels)
        old_ok=all(v["recall"]>=baseline["old"]["by_crop"][k]["recall"]-.03 for k,v in val["old"]["by_crop"].items())
        new_score=val["new"]["balanced_accuracy"]
        accepted=old_ok and new_score>baseline["new"]["balanced_accuracy"]
        history.append(dict(epoch=epoch,validation=val,old_guard=old_ok,eligible=accepted))
        print("HEAD EPOCH",epoch,"old balanced",val["old"]["balanced_accuracy"],"new balanced",new_score,"eligible",accepted,flush=True)
        if accepted and (best is None or new_score>best[0]):
            best=(new_score,epoch,head.get_weights())
            tmp=a.out/"best_head.tmp.npz";np.savez_compressed(tmp,*best[2]);tmp.replace(a.out/"best_head.npz")
        atomic_json(a.out/"head_history.json",history)
    selected=best is not None
    head.set_weights(best[2] if selected else initial)
    dense.set_weights(head.get_weights())
    # Test after the selection is fixed; old field regression is never used for selection.
    sets={"old_test":oldrows(known,"test",[c for c in labels if c!="Unknown"]),
          "new_test":newrows("test"),
          "plantdoc_regression":[dict(path=r["path"],crop=r["class"].split("___")[0],sha256=r["sha256"],source="old") for r in read_csv(audit/"field_test.csv")],
          "old_extra_test":[dict(path=r["path"],crop=r["class"].split("___")[0],sha256=r["sha256"],source="old") for r in read_csv(audit/"new_source_test.csv")]}
    # Baseline and selected head see exactly the same frozen features.
    tests={}
    for k,rows in sets.items():
        dd=features(k,rows,extractor,a.out,labels,mh,a.batch)
        head.set_weights(initial);before=evaluate_head(head,dd,labels)
        head.set_weights(best[2] if selected else initial);after=evaluate_head(head,dd,labels)
        tests[k]=dict(baseline=before,experiment=after)
    if selected:
        converter=tf.lite.TFLiteConverter.from_keras_model(model)
        converter.optimizations=[tf.lite.Optimize.DEFAULT]
        tmp=a.out/"crop.tflite.tmp";tmp.write_bytes(converter.convert());tmp.replace(a.out/"crop.tflite")
        atomic_json(a.out/"crop_labels.json",labels)
    result=dict(validation_baseline=baseline,validation_selected=history[best[1]-1]["validation"] if selected else baseline,selected_epoch=best[1] if selected else None,selected=selected,tests=tests,production_ready=False,
        note="Experimental frozen Keras feature scores, not TFLite end-to-end results. New source labels and capture groups not fully verified; no independent field claims. Disease model unchanged; thresholds must be recalibrated and TFLite tested before deployment.")
    atomic_json(a.out/"head_experiment_report.json",result)
    print(json.dumps(result,indent=2),flush=True)
    print("V5.1 CPU HEAD EXPERIMENT COMPLETE",flush=True)

if __name__=="__main__":
    p=argparse.ArgumentParser()
    for n in ("drive","work","out"):p.add_argument(n,type=Path)
    p.add_argument("--batch",type=int,default=16)
    main(p.parse_args())
