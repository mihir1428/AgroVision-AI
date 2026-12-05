"""Inspect source archive structures without extracting datasets to Google Drive.
Never approves training data. Nested archives are streamed into temporary local storage.
"""
import argparse,collections,json,shutil,tempfile,zipfile
from pathlib import Path,PurePosixPath

IMAGE={".jpg",".jpeg",".png",".webp",".bmp",".tif",".tiff",".heic",".jfif"}
MAX_NESTED=4*1024**3

def inventory(z):
    folders=collections.Counter(); suffix=collections.Counter()
    samples=[]; archives=[]
    for i in z.infolist():
        if i.is_dir(): continue
        p=PurePosixPath(i.filename)
        if p.is_absolute() or ".." in p.parts or "\\" in i.filename:
            raise ValueError("Unsafe archive member")
        s=p.suffix.lower(); suffix[s or "(none)"]+=1
        if s in IMAGE:
            folders[str(p.parent)]+=1
            if len(samples)<15: samples.append(str(p))
        elif s in {".zip",".rar",".7z",".gz",".tar"}:
            archives.append({"path":str(p),"bytes":i.file_size})
    return dict(image_count=sum(folders.values()),image_folder_counts=dict(folders),
        extension_counts=dict(suffix),example_image_paths=samples,
        archive_members=archives,example_members=[i.filename for i in z.infolist() if not i.is_dir()][:25])

def inspect(root,crop):
    path=root/(crop+".zip")
    with zipfile.ZipFile(path) as z:
        report=inventory(z)
        report["nested"]={}
        for a in report["archive_members"]:
            name=a["path"]
            if crop=="Pepper" and not name.endswith("Chili Leaf Disease Original Dataset.zip"):
                continue
            if not name.lower().endswith(".zip"):
                report["nested"][name]={"status":"requires separate archive-format inspection"}
                continue
            if a["bytes"]>MAX_NESTED: raise ValueError("Nested archive exceeds local size limit")
            with tempfile.TemporaryDirectory(dir="/content" if Path("/content").is_dir() else None) as t:
                local=Path(t)/"nested.zip"
                if shutil.disk_usage(t).free<a["bytes"]+512*1024**2:
                    raise OSError("Insufficient local scratch space")
                with z.open(name) as src,local.open("wb") as dst:
                    shutil.copyfileobj(src,dst,1024*1024)
                with zipfile.ZipFile(local) as inner:
                    report["nested"][name]=inventory(inner)
    report["approved_for_training"]=False
    output=root/(crop+"_deep_inventory.json")
    output.write_text(json.dumps(report,indent=2))
    print(crop,json.dumps(report,indent=2),flush=True)
    return report

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    a=p.parse_args()
    for crop in ("Tomato","Potato","Pepper"):
        inspect(a.root,crop)
    print("DEEP INVENTORY COMPLETE — no training performed",flush=True)
