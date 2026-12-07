"""V5.3 source inventory. No training, no test-set adaptation, no production writes."""
import collections,hashlib,json,shutil,tempfile,zipfile
from pathlib import Path
import requests

SOURCES={
 "Corn":{"id":"vy629dngm8","version":1,"license":"CC BY 4.0","expected_original_classes":{"Healthy":1038,"Common_rust":129,"Gray_leaf_spot":1497},"exclude":["Bacterial Leaf Streak","Maize Chlorotic Mottle Virus","augmented"],"purpose":"candidate adaptation; separate prior MLD pilot source retained as regression only"},
 "Banana":{"id":"58smbhdgx9","version":1,"license":"CC BY 4.0","expected_original_classes":None,"exclude":["Panama wilt","dead leaf","insect spot","augmented"],"purpose":"candidate adaptation; inspect actual folder labels and capture groups first"},
}
LIMIT=2*1024**3
IMAGE_EXT={".jpg",".jpeg",".png",".webp",".bmp"}
def inspect(z,folders,archives,metadata,depth=0,prefix=""):
    total=0
    for i in z.infolist():
        p=Path(i.filename)
        if p.is_absolute() or ".." in p.parts or "\\" in i.filename:raise ValueError("Unsafe archive path")
        if i.is_dir():continue
        total+=i.file_size
        if total>8*1024**3:raise ValueError("Uncompressed archive exceeds 8 GiB")
        key=prefix+i.filename
        if p.suffix.lower() in IMAGE_EXT:
            folders[prefix+str(p.parent)]+=1
        elif p.suffix.lower() in {".zip",".rar",".7z",".tar",".gz"}:
            archives.append({"path":key,"bytes":i.file_size})
            if p.suffix.lower()==".zip" and depth==0 and i.file_size<=LIMIT:
                try:
                    with tempfile.TemporaryFile() as f:
                        with z.open(i) as src:shutil.copyfileobj(src,f,1024**2)
                        f.seek(0)
                        with zipfile.ZipFile(f) as nested:inspect(nested,folders,archives,metadata,depth+1,key+"!")
                except zipfile.BadZipFile:archives[-1]["error"]="invalid_nested_zip"
        elif p.suffix.lower() in {".csv",".xlsx",".json",".txt",".pdf",".md"}:
            metadata.append({"path":key,"bytes":i.file_size})
def main():
    report={}
    for crop,meta in SOURCES.items():
        entry={**meta,"approved_for_training":False}
        report[crop]=entry
        try:
            with tempfile.TemporaryDirectory() as td:
                p=Path(td)/"source.zip"
                url=f"https://data.mendeley.com/public-api/zip/{meta['id']}/download/{meta['version']}"
                with requests.get(url,stream=True,timeout=(30,120),headers={"User-Agent":"AgroVision academic source inventory"}) as r:
                    r.raise_for_status();n=0
                    with p.open("wb") as f:
                        for b in r.iter_content(1024**2):
                            n+=len(b)
                            if n>LIMIT:raise ValueError("Download exceeds 2 GiB pilot limit")
                            f.write(b)
                    entry["content_type"]=r.headers.get("Content-Type")
                if not zipfile.is_zipfile(p):raise ValueError("Download is not a valid ZIP")
                with p.open("rb") as f:entry["archive_sha256"]=hashlib.file_digest(f,"sha256").hexdigest()
                folders=collections.Counter();archives=[];metadata=[]
                with zipfile.ZipFile(p) as z:inspect(z,folders,archives,metadata)
                entry.update(archive_bytes=p.stat().st_size,image_folders=dict(folders),nested_archives=archives,metadata_files=metadata,status="inventory_only")
        except Exception as e:entry.update(status="blocked",error=repr(e))
        print("V53_SOURCE_INVENTORY",json.dumps({crop:entry}),flush=True)
        Path("v53_source_inventory.json").write_text(json.dumps(report,indent=2))
    if not all(v["status"]=="inventory_only" for v in report.values()):
        raise RuntimeError("One or more source inventories blocked; inspect report")
if __name__=="__main__":main()
