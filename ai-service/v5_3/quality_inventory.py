"""Discover file-level Corn downloads and audit Banana original-image quality.
No train approval, no claim of cross-source independence.
"""
import collections,hashlib,io,json,random,re,tempfile,zipfile
from pathlib import Path
import requests
from PIL import Image,ImageOps

def write(path,obj):Path(path).write_text(json.dumps(obj,indent=2))
def corn_listing(session):
    # Mendeley public file browser. Never download the all-files archive here.
    endpoint="https://data.mendeley.com/public-api/datasets/vy629dngm8/files"
    result=[];pending=[("root","")];visited=set()
    while pending and len(visited)<500:
        folder,prefix=pending.pop(0)
        if folder in visited:continue
        visited.add(folder)
        r=session.get(endpoint,params={"folder_id":folder,"version":1},timeout=60)
        r.raise_for_status()
        data=r.json()
        if isinstance(data,dict):data=data.get("files",data.get("items",data.get("data")))
        if not isinstance(data,list):raise ValueError("Unexpected file listing schema")
        for item in data:
            name=item.get("filename") or item.get("name")
            if not name:continue
            full=prefix+name
            if item.get("type")=="folder" or item.get("is_folder") is True:
                pending.append((item["id"],full+"/"));continue
            result.append({"path":full,"id":item.get("id"),"size":item.get("size"),"content_details":item.get("content_details"),"type":item.get("type")})
    write("corn_file_inventory.json",{"files":result,"visited_folders":len(visited),"unvisited":len(pending),"approved_for_training":False})
    print("CORN_FILE_LIST",json.dumps({"count":len(result),"examples":result[:20],"unvisited":len(pending)}),flush=True)
def dhash(im):
    p=list(im.convert("L").resize((9,8),Image.Resampling.LANCZOS).getdata())
    return sum((p[y*9+x]>p[y*9+x+1])<<(y*8+x) for y in range(8) for x in range(8))
def banana_audit(session):
    labels={"Banana healthy leaf":"healthy","Banana Black Sigatoka Disease":"Black Sigatoka","Banana Yellow Sigatoka Disease":"Yellow Sigatoka"}
    url="https://data.mendeley.com/public-api/zip/58smbhdgx9/download/1"
    rows=[];bad=[];seen={};conflicts=set()
    with tempfile.TemporaryDirectory() as t:
        p=Path(t)/"banana.zip";total=0
        with session.get(url,stream=True,timeout=(30,120)) as r:
            r.raise_for_status()
            with p.open("wb") as f:
                for b in r.iter_content(1024**2):
                    total+=len(b)
                    if total>150*1024**2:raise ValueError("Banana archive exceeded reviewed bound")
                    f.write(b)
        with p.open("rb") as f:digest=hashlib.file_digest(f,"sha256").hexdigest()
        if digest!="087ab21fcc163a8506674f71d4f6b0c6f575714b37ed69f5b106ce843712f3b6":raise ValueError("Banana archive differs from inventoried bytes")
        with zipfile.ZipFile(p) as outer:
            matches=[i for i in outer.infolist() if Path(i.filename).name=="banana original 6k.zip"]
            if len(matches)!=1 or matches[0].file_size>150*1024**2:raise ValueError("Unexpected nested archive")
            with zipfile.ZipFile(io.BytesIO(outer.read(matches[0]))) as z:
                for i in z.infolist():
                    path=Path(i.filename)
                    if path.is_absolute() or ".." in path.parts:raise ValueError("Unsafe archive path")
                    label=labels.get(path.parent.name)
                    if not label or path.suffix.lower() not in {".jpg",".jpeg",".png",".webp"}:continue
                    if i.file_size>20*1024**2:bad.append({"path":i.filename,"reason":"oversize"});continue
                    raw=z.read(i);sha=hashlib.sha256(raw).hexdigest()
                    if sha in seen and seen[sha]!=label:conflicts.add(sha)
                    seen.setdefault(sha,label)
                    try:
                        with Image.open(io.BytesIO(raw)) as im:
                            if im.width*im.height>16_000_000:raise ValueError("oversize dimensions")
                            im=ImageOps.exif_transpose(im).convert("RGB")
                            im.load();h=dhash(im)
                            rows.append({"path":i.filename,"label":label,"sha256":sha,"dhash":f"{h:016x}","width":im.width,"height":im.height})
                    except (OSError,ValueError) as e:bad.append({"path":i.filename,"reason":str(e)})
    # Exact and near-duplicate screening across candidate labels; retain clusters for review.
    parent=list(range(len(rows)))
    def root(i):
        while parent[i]!=i:
            parent[i]=parent[parent[i]];i=parent[i]
        return i
    hashes=[int(r["dhash"],16) for r in rows]
    for i in range(len(rows)):
        for j in range(i):
            if rows[i]["sha256"]==rows[j]["sha256"] or (hashes[i]^hashes[j]).bit_count()<=4:
                parent[root(i)]=root(j)
    groups=collections.defaultdict(list)
    for i,r in enumerate(rows):groups[root(i)].append(r)
    cross=0;retained=[]
    for key,group in groups.items():
        ls={r["label"] for r in group}
        # Black and yellow retained separately for taxonomy review; exclude conflicting clusters.
        conflict=len(ls)>1 or any(r["sha256"] in conflicts for r in group)
        cross+=int(conflict)
        for r in group:r.update(group=key,cross_label_conflict=conflict)
        if not conflict:retained.append(max(group,key=lambda r:(r["width"]*r["height"],r["sha256"])))
    report={"archive_sha256":digest,"decoded":len(rows),"bad":len(bad),"exact_unique":len(seen),"near_duplicate_groups":len(groups),"cross_label_groups":cross,"retained_by_label":dict(collections.Counter(r["label"] for r in retained)),"approved_for_training":False,"limitations":"No old replay comparison; no expert label review or capture-group split. Black/yellow Sigatoka not merged."}
    write("banana_quality_report.json",report);write("banana_candidate_manifest.json",{"rows":rows,"bad":bad})
    print("BANANA_QUALITY",json.dumps(report),flush=True)
def main():
    session=requests.Session();session.headers["User-Agent"]="AgroVision academic dataset audit"
    errors={}
    for name,fn in [("corn",corn_listing),("banana",banana_audit)]:
        try:fn(session)
        except Exception as e:errors[name]=repr(e);print("SOURCE_ERROR",name,repr(e),flush=True)
    write("audit_errors.json",errors)
    if errors:raise RuntimeError("Partial audit; review source errors")
if __name__=="__main__":main()
