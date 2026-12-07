"""External-source pilot: no training, no threshold fitting, no production writes.
Source labels are provisional; this run cannot establish independence from training.
"""
import collections,hashlib,io,json,random,re,sys,tempfile,time,zipfile
from pathlib import Path
import requests
from PIL import Image
import main_v52 as m
import numpy as np
from PIL import ImageOps

SOURCES=[
 ("Banana","wzshm7ky49",1,{"healthy":"Banana___healthy","sigatoka":"Banana___Sigatoka","sigatoka disease":"Banana___Sigatoka"},True),
 ("Corn","3myfctrgk3",1,{"healthy":"Corn___healthy"},False),
]
MAX_ARCHIVE=2*1024**3
MAX_IMAGE=20*1024**2
SUFFIXES={".jpg",".jpeg",".png",".webp"}
URL="https://agrovision-v51-staging.onrender.com"
def norm(s):return re.sub(r"[^a-z0-9]+"," ",s.lower()).strip()
def sha(b):return hashlib.sha256(b).hexdigest()
def hash_image(im):
    a=im.convert("L").resize((9,8),Image.Resampling.LANCZOS)
    v=list(a.getdata())
    return sum((v[y*9+x]>v[y*9+x+1])<< (y*8+x) for y in range(8) for x in range(8))
def fetch(s,folder,ident,version):
    p=folder/(ident+".zip")
    with s.get(f"https://data.mendeley.com/public-api/zip/{ident}/download/{version}",stream=True,timeout=(30,120)) as r:
        r.raise_for_status();n=0
        with p.open("wb") as f:
            for b in r.iter_content(1024**2):
                n+=len(b)
                if n>MAX_ARCHIVE:raise ValueError("Archive size limit")
                f.write(b)
    if not zipfile.is_zipfile(p):raise ValueError("Download is not ZIP")
    return p
def inspect(z,labels,test_only,inventory,groups,depth=0,prefix=""):
    for info in z.infolist():
        p=Path(info.filename)
        if p.is_absolute() or ".." in p.parts or "\\" in info.filename:raise ValueError("Unsafe member")
        if info.is_dir():continue
        if p.suffix.lower()==".zip" and depth==0 and info.file_size<=MAX_ARCHIVE:
            with tempfile.TemporaryFile() as f:
                with z.open(info) as src:
                    import shutil
                    shutil.copyfileobj(src,f,1024**2)
                f.seek(0)
                with zipfile.ZipFile(f) as nested:inspect(nested,labels,test_only,inventory,groups,1,prefix+info.filename+"!")
            continue
        if p.suffix.lower() not in SUFFIXES:continue
        inventory[str(p.parent)]+=1
        parts=[norm(v) for v in p.parts[:-1]]
        if test_only and "test" not in parts:continue
        if any(v in {"augmented","augmentation","augmented images","masks","annotations","visualizations","labels"} for v in parts):continue
        if any(re.search(r"(?:^| )(aug|augmented|rotated|flipped)(?: |$)",norm(v)) for v in p.parts):continue
        mapped={labels[v] for v in parts if v in labels}
        if len(mapped)!=1 or info.file_size>MAX_IMAGE:continue
        label=next(iter(mapped))
        # Retain only a bounded deterministic priority sample, before inference.
        priority=sha((prefix+info.filename).encode())
        bucket=groups[label]
        if len(bucket)>=80 and priority>=max(bucket)[0]:continue
        raw=z.read(info)
        try:
            with Image.open(io.BytesIO(raw)) as im:
                if im.width*im.height>16_000_000:continue
                im.load();h=hash_image(im)
        except (OSError,ValueError):continue
        bucket.append((priority,prefix+info.filename,raw,h))
        bucket.sort(key=lambda r:r[0]);del bucket[80:]
def main():
    s=requests.Session();s.headers["User-Agent"]="AgroVision academic field evaluation"
    h=s.get(URL+"/v52/health",timeout=120);h.raise_for_status()
    assert h.json()["model_version"]==m.VERSION and h.json()["supported_classes"]==34
    rows=[];failures=[];seen=[]
    ce,de=m.load()
    with tempfile.TemporaryDirectory() as tmp:
        for crop,ident,version,labels,test_only in SOURCES:
            try:
                p=fetch(s,Path(tmp),ident,version)
                with p.open("rb") as f:archive_hash=hashlib.file_digest(f,"sha256").hexdigest()
                inventory=collections.Counter();groups=collections.defaultdict(list)
                with zipfile.ZipFile(p) as z:inspect(z,labels,test_only,inventory,groups)
                p.unlink()
                print("INVENTORY",json.dumps({"crop":crop,"doi":f"10.17632/{ident}.{version}","archive_sha256":archive_hash,"folders":dict(inventory),"candidate_counts":{k:len(v) for k,v in groups.items()}}),flush=True)
                for label,bucket in sorted(groups.items()):
                    selected=0
                    for _,path,raw,dh in bucket:
                        digest=sha(raw)
                        if any(digest==d or (dh^v).bit_count()<=4 for d,v in seen):continue
                        seen.append((digest,dh));selected+=1
                        rec={"source":ident,"path":path,"truth":label,"sha256":digest,"dhash":f"{dh:016x}"}
                        def heads(b):
                            x=m.preprocess(b);c,d=ce(x),de(x)
                            ci=int(np.argmax(c));di=int(np.argmax(d))
                            ix=[i for i,k in enumerate(m.CLASSES) if k.startswith(label.split("___")[0]+"___")]
                            best=max(ix,key=lambda i:d[i])
                            return {"crop":m.CROPS[ci],"crop_score":float(c[ci]),"disease":m.CLASSES[di],"disease_score":float(d[di]),"truth_crop_best":m.CLASSES[best],"truth_crop_best_score":float(d[best]),"truth_score":float(d[m.CLASSES.index(label)])}
                        rec["raw_heads"]=heads(raw)
                        with Image.open(io.BytesIO(raw)) as im:
                            rec["dimensions"]=list(im.size);rec["orientation"]=im.getexif().get(274,1)
                            oriented=ImageOps.exif_transpose(im).convert("RGB")
                            for key,view in (("oriented",oriented),("center_crop",ImageOps.fit(oriented,(224,224)))):
                                buf=io.BytesIO();view.save(buf,"PNG")
                                rec[key]=heads(buf.getvalue())
                        for name,root in (("v51",URL),("v52",URL+"/v52")):
                            t=time.monotonic()
                            resp=s.post(root+"/predict",files={"file":("leaf"+Path(path).suffix.lower(),raw,Image.MIME.get(Image.open(io.BytesIO(raw)).format,"application/octet-stream"))},timeout=60)
                            resp.raise_for_status();j=resp.json()
                            rec[name]={"class":j["predicted_class"],"reason":j["reason"],"seconds":round(time.monotonic()-t,3)}
                        rows.append(rec);print("EXTERNAL_RESULT",json.dumps(rec),flush=True)
                        if selected>=15:break
            except Exception as e:
                failures.append({"crop":crop,"error":str(e)});print("SOURCE_ERROR",crop,repr(e),flush=True)
    def summarize(name,subset):
        return {"n":len(subset),"correct":sum(r[name]["class"]==r["truth"] for r in subset),"accepted":sum(r[name]["class"] is not None for r in subset),"wrong":sum(r[name]["class"] not in (None,r["truth"]) for r in subset)}
    report={"source_failures":failures,"by_crop":{crop:{name:summarize(name,[r for r in rows if r["truth"].startswith(crop+"___")]) for name in ("v51","v52")} for crop,*_ in SOURCES},"rows":rows,"production_ready":False,"limitations":"Pilot only. Source labels not independently verified; duplicate screening within sampled images only, no comparison with prior training archive or capture groups. Corn only healthy; no blight or gray spot assumed. Banana Panama excluded. Raw images may exceed API limits."}
    Path("external_pilot_report.json").write_text(json.dumps(report,indent=2))
    print("EXTERNAL_SUMMARY",json.dumps({k:v for k,v in report.items() if k!="rows"}),flush=True)
    if not rows:raise RuntimeError("No eligible evaluated images")
if __name__=="__main__":main()
