"""CPU audit of candidate originals. Read existing archives, never train or delete.
Exact duplicates excluded; perceptual hash matches flagged, not silently accepted.
No split is called independent without source capture-group metadata.
"""
import argparse, collections, hashlib, io, json, re
from pathlib import Path
from PIL import Image, ImageOps
from visual_audit import open_inner, EXT, AUG

MAX_BYTES=32*1024**2
Image.MAX_IMAGE_PIXELS=40_000_000

def dhash(im):
    p=list(im.convert("L").resize((9,8),Image.Resampling.LANCZOS).getdata())
    h=0
    for y in range(8):
        for x in range(8):
            h=(h<<1)|int(p[y*9+x]>p[y*9+x+1])
    return h

def main(root):
    rows=[]; errors=[]; rejected=collections.Counter(); seen={}
    hashes=[]; parents=[]
    def find(i):
        while parents[i]!=i:
            parents[i]=parents[parents[i]]
            i=parents[i]
        return i
    def union(i,j):
        a,b=find(i),find(j)
        if a!=b: parents[max(a,b)]=min(a,b)
    for crop in ("Tomato","Potato","Pepper"):
        with open_inner(root,crop) as arc:
            names=[n for n in arc.namelist() if Path(n).suffix.lower() in EXT]
            for k,n in enumerate(names,1):
                p=Path(n)
                if p.is_absolute() or ".." in p.parts or "\\" in n:
                    raise ValueError("Unsafe image member")
                if AUG.search(p.stem) or (crop=="Potato" and not re.fullmatch(r"orig_\d+",p.stem,re.I)):
                    rejected[crop+":augmentation_or_unverified_name"]+=1
                    continue
                try:
                    with arc.open(n) as f: raw=f.read(MAX_BYTES+1)
                    if len(raw)>MAX_BYTES: raise ValueError("Image too large")
                    digest=hashlib.sha256(raw).hexdigest()
                    if digest in seen:
                        rejected[crop+":exact_duplicate"]+=1
                        if rows[seen[digest]]["crop"]!=crop:
                            rows[seen[digest]]["cross_label_conflict"]=True
                            errors.append({"crop":crop,"member":n,"error":"Exact duplicate with conflicting crop label"})
                        continue
                    with Image.open(io.BytesIO(raw)) as im:
                        if im.width*im.height>40_000_000 or min(im.size)<48:
                            raise ValueError("Image dimensions outside audit bounds")
                        im=ImageOps.exif_transpose(im).convert("RGB")
                        h=dhash(im); w,ht=im.size
                    i=len(rows); seen[digest]=i; parents.append(i)
                    row={"crop":crop,"member":n,"sha256":digest,"dhash":f"{h:016x}","width":w,"height":ht,"cross_label_conflict":False}
                    rows.append(row)
                    for j,old in enumerate(hashes):
                        if (h^old).bit_count()<=4:
                            union(i,j)
                    hashes.append(h)
                except Exception as e:
                    rejected[crop+":decode_error"]+=1
                    errors.append({"crop":crop,"member":n,"error":str(e)[:300]})
                if k%200==0: print(crop,k,"/",len(names),flush=True)
    groups=collections.defaultdict(list)
    for i,r in enumerate(rows): groups[find(i)].append(i)
    for g,ids in groups.items():
        conflict=len({rows[i]["crop"] for i in ids})>1 or any(rows[i]["cross_label_conflict"] for i in ids)
        for i in ids:
            rows[i]["near_duplicate_group"]=g
            rows[i]["group_size"]=len(ids)
            rows[i]["cross_label_conflict"]=conflict
    counts=collections.Counter(r["crop"] for r in rows)
    report={"unique_decodable_candidates":dict(counts),"excluded":dict(rejected),
        "near_duplicate_groups":sum(len(v)>1 for v in groups.values()),
        "near_duplicate_images":sum(len(v) for v in groups.values() if len(v)>1),
        "cross_label_conflict_images":sum(r["cross_label_conflict"] for r in rows),
        "errors":errors[:100],"approved_for_training":False,
        "limitations":"dHash is heuristic; may miss crops, rotations or related captures. Previous V5 dataset overlap and true field capture groups not yet checked."}
    (root/"candidate_original_manifest.json").write_text(json.dumps(rows,separators=(",",":")))
    (root/"candidate_quality_report.json").write_text(json.dumps(report,indent=2))
    print(json.dumps(report,indent=2),flush=True)
    print("QUALITY AUDIT COMPLETE",flush=True)

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    main(p.parse_args().root)
