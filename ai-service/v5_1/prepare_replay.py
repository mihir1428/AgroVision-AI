"""Prepare CPU replay audit and provisional new-source splits; no training or production writes."""
import argparse,csv,hashlib,io,json,random,subprocess,sys,tempfile,zipfile
from collections import Counter,defaultdict
from pathlib import Path
from PIL import Image,ImageOps
from visual_audit import open_inner
from quality_audit import dhash,MAX_BYTES
from prepare_sources import fetch,SOURCES

SERVICE=Path(__file__).resolve().parents[1]

def run(*args):
    subprocess.run([sys.executable,"-u",*map(str,args)],check=True)

def reconstruct(drive,work):
    work.mkdir(parents=True,exist_ok=True)
    out=work/"v4_audit"
    if all((out/n).is_file() for n in ("manifest.csv","unknown.csv","field_test.csv","new_source_test.csv","classes.json")):
        return out
    curated=work/"curated"
    if not all((curated/s).is_dir() for s in ("train","val","test")):
        for candidate in sorted(work.glob("replay_*")):
            if all((candidate/s).is_dir() for s in ("train","val","test")):
                curated=candidate
                break
    if not all((curated/s).is_dir() for s in ("train","val","test")):
        archive=drive/"AgroVision_V3/curated_v2.zip"
        if not archive.is_file(): raise FileNotFoundError(archive)
        fresh=Path(tempfile.mkdtemp(prefix="replay_",dir=work))
        with zipfile.ZipFile(archive) as z:
            if any(Path(i.filename).is_absolute() or ".." in Path(i.filename).parts for i in z.infolist()):
                raise ValueError("Unsafe archive")
            z.extractall(fresh)
        curated=fresh
    for crop in ("Banana","Mango","Rice"):
        if not (drive/"AgroVision_V4/sources"/(crop+".zip")).is_file():
            print("Previous source backup unavailable:",crop,"— pinned source recovery to local cache",flush=True)
    run(SERVICE/"v2/prepare.py",curated,work/"audit")
    run(SERVICE/"v3/prepare_field.py",work/"audit",work/"plantdoc",work/"field_audit")
    run(SERVICE/"v4/prepare_extra.py",work/"field_audit",work/"plantdoc",work/"extra_sources",drive/"AgroVision_V4/sources",out)
    return out

def read_csv(p):
    with p.open(newline="") as f: return list(csv.DictReader(f))

def main(drive,work):
    base=drive/"AgroVision_V5_1"
    root=base/"sources"
    old=drive/"AgroVision_V5/candidate"
    audit=reconstruct(drive,work)
    known=read_csv(audit/"manifest.csv"); unknown=read_csv(audit/"unknown.csv")
    classes=json.loads((audit/"classes.json").read_text())
    signature=hashlib.sha256(json.dumps({
        "rows":sorted((r["split"],r["class"],r["sha256"]) for r in known+unknown),
        "classes":classes,"batch":32,"epochs":20,"fine_epochs":15,"crop_backbone":"large",
        "code":hashlib.sha256((SERVICE/"v5/train.py").read_bytes()).hexdigest()
    },sort_keys=True).encode()).hexdigest()
    if signature!=(old/"training_signature.txt").read_text().strip():
        raise RuntimeError("Reconstructed V5 dataset signature differs. Stop; inspect old data before training.")
    print("V5 TRAINING SIGNATURE MATCH",flush=True)
    all_old=known+unknown+read_csv(audit/"field_test.csv")+read_csv(audit/"new_source_test.csv")
    blocked={r["sha256"] for r in all_old}
    for name in ("original_test","plantdoc_regression","new_source_holdout"):
        rr=json.loads((old/(name+"_predictions_v5.json")).read_text())
        blocked.update(r["sha256"] for r in rr)
    hashes=[]
    for i,r in enumerate(all_old):
        p=Path(r["path"])
        if hashlib.sha256(p.read_bytes()).hexdigest()!=r["sha256"]:
            raise ValueError("Old dataset file hash mismatch: "+str(p))
        with Image.open(p) as im:
            hashes.append(dhash(ImageOps.exif_transpose(im).convert("RGB")))
        if (i+1)%2000==0: print("Old images audited",i+1,flush=True)
    candidates=json.loads((root/"candidate_original_manifest.json").read_text())
    rejected=Counter(); groups=defaultdict(list)
    for r in candidates:
        c=r["crop"]
        if r["cross_label_conflict"]: rejected[c+":conflict"]+=1;continue
        if r["sha256"] in blocked: rejected[c+":old_exact"]+=1;continue
        h=int(r["dhash"],16)
        if any((h^v).bit_count()<=4 for v in hashes):rejected[c+":old_near"]+=1;continue
        groups[r["near_duplicate_group"]].append(r)
    # Retain one representative per heuristic near-duplicate group.
    selected=[]
    for rs in groups.values():
        rs.sort(key=lambda r:(-r["width"]*r["height"],r["sha256"]))
        selected.append(rs[0])
        rejected[rs[0]["crop"]+":within_new_near"]+=len(rs)-1
    output=work/"new_originals"
    output.mkdir(exist_ok=True)
    rows=[]
    for crop in ("Tomato","Potato","Pepper"):
        rr=sorted((r for r in selected if r["crop"]==crop),key=lambda r:r["sha256"])
        if len(rr)<15: raise RuntimeError("Insufficient unique candidates for "+crop)
        random.Random(551).shuffle(rr)
        n=max(3,round(len(rr)*.15))
        source_root=root
        if not (root/(crop+".zip")).is_file():
            source_root=work/"recovered_source_archives"
            source_root.mkdir(parents=True,exist_ok=True)
            print(crop,"archive missing on Drive; recovering to local disk",flush=True)
            archive=fetch(source_root,crop,SOURCES[crop])
            expected=json.loads((root/(crop+"_inventory.json")).read_text())["archive_sha256"]
            with archive.open("rb") as f:
                actual=hashlib.file_digest(f,"sha256").hexdigest()
            if actual!=expected:
                print("Archive packaging hash differs; every selected image must match its audited SHA256",flush=True)
            else:
                print(crop,"archive SHA256 MATCH",flush=True)
        with open_inner(source_root,crop) as arc:
            for i,r in enumerate(rr):
                with arc.open(r["member"]) as f: raw=f.read(MAX_BYTES+1)
                if len(raw)>MAX_BYTES or hashlib.sha256(raw).hexdigest()!=r["sha256"]:
                    raise ValueError("Source content changed")
                p=output/(r["sha256"]+".jpg")
                with Image.open(io.BytesIO(raw)) as im:
                    im=ImageOps.exif_transpose(im).convert("RGB")
                    im.thumbnail((640,640))
                    im.save(p,quality=92)
                rows.append(dict(r,split="test" if i<n else "val" if i<2*n else "train",path=str(p)))
        print(crop,len(rr),"retained",flush=True)
    report={"old_training_signature_match":True,
            "counts":dict(Counter(r["crop"]+":"+r["split"] for r in rows)),
            "excluded":dict(rejected),"new_total":len(rows),
            "approved_for_training":False,
            "limitations":"Provisional image-level splits after heuristic duplicate filtering. Capture-group metadata absent; not independent field validation. Crop label only; not disease label."}
    (base/"replay_preparation_report.json").write_text(json.dumps(report,indent=2))
    (base/"new_source_split_manifest.json").write_text(json.dumps(rows,separators=(",",":")))
    print(json.dumps(report,indent=2),flush=True)
    print("REPLAY PREPARATION COMPLETE",flush=True)

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("drive",type=Path)
    p.add_argument("work",type=Path)
    a=p.parse_args()
    main(a.drive,a.work)
