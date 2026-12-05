"""CPU-only source acquisition for V5.1. Does not approve labels or train.
Keep archives on Drive; review original leaf-only folders before manifest creation.
"""
import argparse,csv,json,hashlib,time,zipfile
from pathlib import Path
import requests

SOURCES = {
    "Tomato": {"id":"74zvtzx9pr","version":1,"reported_originals":1007,
               "note":"Raw cropped tomato leaves; inspect for non-leaves."},
    "Potato": {"id":"d5b3fzpw3g","version":1,"reported_originals":804,
               "note":"804 original, 2400 after augmentation. Use originals only; exclude synthetic copies."},
    "Pepper": {"id":"w9mr3vf56s","version":1,"reported_originals":1856,
               "note":"Original chili leaf disease folder only; exclude augmentation and growth-stage fruit/flower images. Pepper crop recognition only."}
}
LIMIT=18*1024**3

def fetch(root,crop,meta):
    target=root/(crop+".zip")
    if target.is_file() and zipfile.is_zipfile(target):
        return target
    tmp=target.with_suffix(".zip.part")
    url=f"https://data.mendeley.com/public-api/zip/{meta['id']}/download/{meta['version']}"
    for n in range(3):
        try:
            with requests.get(url,stream=True,timeout=(30,180),headers={"User-Agent":"AgroVision academic dataset audit"}) as r:
                r.raise_for_status()
                total=0
                with tmp.open("wb") as f:
                    for chunk in r.iter_content(1024*1024):
                        total+=len(chunk)
                        if total>LIMIT: raise ValueError("Archive exceeds configured byte limit")
                        f.write(chunk)
            if not zipfile.is_zipfile(tmp): raise ValueError("Not a ZIP archive")
            tmp.replace(target)
            return target
        except (OSError,ValueError,requests.RequestException) as e:
            tmp.unlink(missing_ok=True)
            if n==2: raise RuntimeError(f"{crop}: download manually from https://data.mendeley.com/datasets/{meta['id']}/{meta['version']} and save as {target}") from e
            time.sleep(3*(n+1))

def main(root,selected):
    root.mkdir(parents=True,exist_ok=True)
    report={}
    for crop in selected:
        meta=SOURCES[crop]
        z=fetch(root,crop,meta)
        counts={}
        nested=[]
        with zipfile.ZipFile(z) as archive:
            for item in archive.infolist():
                p=Path(item.filename)
                if p.is_absolute() or ".." in p.parts or "\\" in item.filename:
                    raise ValueError("Unsafe archive member")
                if p.suffix.lower()==".zip": nested.append(str(p))
                if p.suffix.lower() in (".jpg",".jpeg",".png",".webp",".bmp"):
                    parent=str(p.parent)
                    counts[parent]=counts.get(parent,0)+1
        with z.open("rb") as f: digest=hashlib.file_digest(f,"sha256").hexdigest()
        report[crop]={**meta,"doi":f"10.17632/{meta['id']}.{meta['version']}",
                      "license":"CC BY 4.0 (source landing page)",
                      "archive_sha256":digest,"archive_bytes":z.stat().st_size,
                      "image_folder_counts":counts,"nested_archives":nested,
                      "approved_for_training":False}
        dest=root/(crop+"_inventory.json")
        dest.write_text(json.dumps(report[crop],indent=2))
        print(crop, "ARCHIVE SAVED",z,flush=True)
        print(json.dumps(report[crop],indent=2),flush=True)
    print("CPU SOURCE INVENTORY COMPLETE — review before training",flush=True)

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    p.add_argument("--crops",nargs="+",choices=list(SOURCES),default=list(SOURCES))
    a=p.parse_args()
    main(a.root,a.crops)
