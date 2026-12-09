"""Experimental V5.2 API. Explicit opt-in entrypoint; V2 remains production default."""
import hashlib,io,threading,os
from pathlib import Path
import json
import numpy as np
from PIL import Image,UnidentifiedImageError
from fastapi import FastAPI,File,HTTPException,UploadFile
from ai_edge_litert.interpreter import Interpreter

BASE=Path(__file__).resolve().parent
MODELS=BASE/"models/v51"
MANGO_ONLY=False
VERSION="agrovision-mobilenetv3-tflite-v5.2"
CROP_SHA="dce155d3100db0dcaf56b30f58d45079c98475de68a8efc2074bb4d3b5dc7b95"
DISEASE_SHA="abee85a6e8a14b183c5f4590a9a6d51fdc1620027dab0f1bbe8e3cac0401bd21"
CLASSES=json.loads((BASE/"classes_v2.json").read_text())
CROPS=sorted({x.split("___")[0] for x in CLASSES})+["Unknown"]
# Demonstration scope: only these four crops may receive disease predictions.
SUPPORTED_CROPS=frozenset({"Corn","Mango","Pepper","Tomato"})
EXCLUDED_CROPS=tuple(sorted(set(CROPS[:-1])-SUPPORTED_CROPS))
SUPPORTED_CLASSES=tuple(x for x in CLASSES if x.split("___",1)[0] in SUPPORTED_CROPS)
POLICY=(.9,.3,.6)
app=FastAPI(title="AgroVision V5.2 experimental screening")
_lock=threading.Lock()
_models=None

def engine(raw,sha,n):
    if hashlib.sha256(raw).hexdigest()!=sha:raise RuntimeError("Model checksum mismatch")
    e=Interpreter(model_content=raw,num_threads=1);e.allocate_tensors()
    i=e.get_input_details()[0];o=e.get_output_details()[0]
    if tuple(i["shape"])!=(1,224,224,3) or tuple(o["shape"])!=(1,n):raise RuntimeError("Model shape mismatch")
    def infer(x):
        if np.issubdtype(i["dtype"],np.integer):
            s,z=i["quantization"];lim=np.iinfo(i["dtype"])
            if s<=0:raise RuntimeError("Invalid quantization")
            x=np.clip(np.rint(x/s+z),lim.min,lim.max)
        e.set_tensor(i["index"],x.astype(i["dtype"]));e.invoke()
        y=e.get_tensor(o["index"]).ravel()
        if np.issubdtype(y.dtype,np.integer):
            s,z=o["quantization"]
            if s<=0:raise RuntimeError("Invalid quantization")
            y=(y.astype(float)-z)*s
        return probabilities(y,n)
    return infer

def probabilities(x,n):
    x=np.asarray(x,dtype=np.float64)
    if x.shape!=(n,) or not np.isfinite(x).all() or x.min() < -1e-6 or x.sum()<=0:raise RuntimeError("Invalid probabilities")
    x=np.maximum(x,0)
    return x/x.sum()

def load():
    global _models
    if _models is None:
        if len(CROPS)!=8 or len(CLASSES)!=34 or len(set(CLASSES))!=34:raise RuntimeError("Invalid labels")
        crop=b"".join((MODELS/f"crop.part{i}").read_bytes() for i in range(1,6))
        disease=b"".join((BASE/"models/v52"/f"disease.part{i}").read_bytes() for i in (1,2))
        _models=(engine(crop,CROP_SHA,8),engine(disease,DISEASE_SHA,34))
    return _models

class UniformImage(Exception):
    pass

def preprocess(raw, *, reject_uniform=False):
    # Match training's zero-padded aspect-ratio-preserving resize, no EXIF rotation.
    # PIL JPEG decoding and NumPy interpolation need real-photo parity testing.
    try:
        with Image.open(io.BytesIO(raw)) as im:
            w,h=im.size
            if im.format not in ("JPEG","PNG","WEBP") or w*h>16_000_000 or min(w,h)<1:
                raise ValueError("Unsupported image dimensions or format")
            ratio=np.float32(max(w/224,h/224))
            rhf=min(224.0,float(np.float32(h)/ratio));rwf=min(224.0,float(np.float32(w)/ratio))
            rh,rw=int(rhf),int(rwf)
            if min(rh,rw)<1:raise ValueError("Extreme aspect ratio")
            py,px=max(0,int(np.floor((224-rhf)/2))),max(0,int(np.floor((224-rwf)/2)))
            a=np.asarray(im.convert("RGB"))
            if reject_uniform:
                # Detect near-constant source images before zero padding. A narrow
                # conservative screen, not a general leaf or OOD detector.
                sample=a[::max(1,h//128),::max(1,w//128),:]
                if np.all(np.ptp(sample,axis=(0,1))<=2):
                    raise UniformImage()
            yy=np.clip((np.arange(rh,dtype=np.float32)+.5)*(h/rh)-.5,0,h-1)
            xx=np.clip((np.arange(rw,dtype=np.float32)+.5)*(w/rw)-.5,0,w-1)
            y0=yy.astype(int);x0=xx.astype(int);y1=np.minimum(y0+1,h-1);x1=np.minimum(x0+1,w-1)
            wy=(yy-y0)[:,None,None];wx=(xx-x0)[None,:,None]
            v0=a[y0[:,None],x0[None,:]]*(1-wx)+a[y0[:,None],x1[None,:]]*wx
            v1=a[y1[:,None],x0[None,:]]*(1-wx)+a[y1[:,None],x1[None,:]]*wx
            out=np.zeros((1,224,224,3),np.float32)
            out[0,py:py+rh,px:px+rw]=v0*(1-wy)+v1*wy
            return out
    except (UnidentifiedImageError,OSError,ValueError,Image.DecompressionBombError) as e:
        raise HTTPException(422,"Invalid or unreadable leaf image") from e

def decision(c,d):
    c,d=probabilities(c,8),probabilities(d,34)
    order=np.argsort(-c,kind="stable");ci=int(order[0]);plant=CROPS[ci]
    cs=float(c[ci]);margin=float(c[ci]-c[order[1]])
    global_i=int(d.argmax())
    indices=[i for i,label in enumerate(CLASSES) if label.split("___")[0]==plant]
    ranked=sorted(indices,key=lambda i:-d[i])
    reason=None
    if plant=="Unknown":reason="unsupported_or_unknown"
    elif plant not in SUPPORTED_CROPS:reason="disabled_crop"
    elif cs<POLICY[0] or margin<POLICY[1]:reason="uncertain_crop"
    elif CLASSES[global_i].split("___")[0]!=plant:reason="model_disagreement"
    elif not ranked or d[ranked[0]]<POLICY[2]:reason="uncertain_disease"
    base={"model_version":VERSION,"is_demo":False,"experimental":True,
          "inconclusive":reason is not None,"reason":reason}
    if reason:
        return {**base,"predicted_class":None,"confidence":None,"top_predictions":[],"crop_pipeline":None}
    top=[{"class":CLASSES[i],"confidence":float(d[i])} for i in ranked[:3]]
    return {**base,"predicted_class":top[0]["class"],"confidence":top[0]["confidence"],"top_predictions":top,
            "crop_pipeline":{"method":"independent_crop_disease_agreement","plant_class":plant,
            "plant_confidence":cs,"plant_margin":margin,"disease_confidence":top[0]["confidence"],
            "crop_predictions":[{"crop":CROPS[i],"confidence":float(c[i])} for i in order],
            "independent_plant_model":True}}

@app.get("/health")
def health():
    try:
        with _lock:load()
    except Exception as e:raise HTTPException(503,"Experimental model unavailable") from e
    return {"status":"ok","model_version":VERSION,"classes":len(CLASSES),"crop_classes":len(CROPS),"experimental":True,"supported_crops":sorted(SUPPORTED_CROPS),"supported_classes":len(SUPPORTED_CLASSES),"excluded_crops":list(EXCLUDED_CROPS)}

@app.get("/")
def home():return {"model_version":VERSION,"experimental":True,"health":"/health"}

def predict_bytes(raw):
    try:
        x=preprocess(raw,reject_uniform=True)
    except UniformImage:
        return {"model_version":VERSION,"is_demo":False,"experimental":True,
                "inconclusive":True,"reason":"insufficient_image_detail",
                "predicted_class":None,"confidence":None,"top_predictions":[],"crop_pipeline":None}
    try:
        with _lock:
            c,d=load()
            return decision(c(x),d(x))
    except Exception as e:raise HTTPException(503,"Experimental inference unavailable") from e

@app.post("/predict")
async def predict(file:UploadFile=File(...)):
    if file.content_type not in {"image/jpeg","image/png","image/webp"}:raise HTTPException(415,"Unsupported image type")
    raw=await file.read(8*1024*1024+1)
    if len(raw)>8*1024*1024:raise HTTPException(413,"Image exceeds 8 MB")
    return predict_bytes(raw)
