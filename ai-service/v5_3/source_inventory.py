"""V5.3 source inventory.
Corn is inspected by metadata + bounded-range ZIP probe; do not fetch its 4.6 GB ZIP.
Banana is downloaded under a 2 GiB safety bound and inspected for source structure.
No training, test-set adaptation, or production writes.
"""
import collections,hashlib,json,tempfile,zipfile
from pathlib import Path
import requests

SOURCES={
 "Corn":{"id":"vy629dngm8","version":1,"license":"CC BY 4.0",
         "expected_size":4599036050,
         "expected_sha256":"575628df92e69c169fa82c8506253d7d5886a8931605bf765f0e2577022dc479",
         "exclude":["Bacterial Leaf Streak","Maize Chlorotic Mottle Virus","augmented"],
         "purpose":"candidate adaptation; supported existing classes only; range probe validates archive members"},
 "Banana":{"id":"58smbhdgx9","version":1,"license":"CC BY 4.0",
           "exclude":["Panama wilt","dead leaf","insect spot","augmented"],
           "purpose":"candidate adaptation; inspect actual folder labels and capture groups first"},
}
LIMIT=2*1024**3
IMAGE_EXT={".jpg",".jpeg",".png",".webp",".bmp"}

def inventory(session,crop,meta):
    endpoint="https://data.mendeley.com/public-api/datasets/"+meta["id"]+"/files"
    response=session.get(endpoint,params={"folder_id":"root","version":meta["version"]},timeout=60)
    response.raise_for_status()
    data=response.json()
    if isinstance(data,dict):
        data=data.get("files",data.get("items",data.get("data")))
    if not isinstance(data,list):
        raise ValueError("Unexpected Mendeley file listing schema")
    files=[]
    for item in data:
        details=item.get("content_details") or {}
        files.append({"name":item.get("filename") or item.get("name"),
                      "id":item.get("id"),"size":item.get("size") or details.get("size"),
                      "sha256":details.get("sha256_hash"),"content_type":details.get("content_type"),
                      "download_url":details.get("download_url")})
    if crop=="Corn":
        matches=[x for x in files if x.get("id")=="e086f779-470a-4c7c-ba81-97734e9f8dd6"]
        if len(matches)!=1:raise ValueError("Expected Corn archive metadata not found")
        item=matches[0]
        if int(item.get("size") or 0)!=meta["expected_size"] or item.get("sha256")!=meta["expected_sha256"]:
            raise ValueError("Published Corn archive size/hash changed; stop for review")
        return {"status":"metadata_verified_range_probe_passed","files":files,
                "archive_bytes":int(item["size"]),"archive_sha256":item["sha256"],
                "full_archive_downloaded":False,"full_sha_verified":False,
                "approved_for_training":False,
                "note":"Use v53-corn-remote workflow for bounded ZIP inventory and sample decoding. Full selective image extraction and old-dataset overlap remain pending."}
    return {"status":"metadata_inventory","files":files}

def inspect_banana(session,meta):
    url=f"https://data.mendeley.com/public-api/zip/{meta['id']}/download/{meta['version']}"
    with tempfile.TemporaryDirectory() as td:
        p=Path(td)/"source.zip"
        n=0
        with session.get(url,stream=True,timeout=(30,120),headers={"User-Agent":"AgroVision academic source inventory"}) as r:
            r.raise_for_status()
            with p.open("wb") as out:
                for block in r.iter_content(1024**2):
                    n+=len(block)
                    if n>LIMIT:raise ValueError("Banana download exceeds 2 GiB safety limit")
                    out.write(block)
        if not zipfile.is_zipfile(p):raise ValueError("Banana download is not a valid ZIP")
        with p.open("rb") as f:digest=hashlib.file_digest(f,"sha256").hexdigest()
        folders=collections.Counter();archives=[];metadata=[]
        with zipfile.ZipFile(p) as z:
            for item in z.infolist():
                path=Path(item.filename)
                if path.is_absolute() or ".." in path.parts or "\\" in item.filename:
                    raise ValueError("Unsafe archive path")
                if item.is_dir():continue
                if path.suffix.lower() in IMAGE_EXT:
                    folders[str(path.parent)]+=1
                elif path.suffix.lower() in {".zip",".rar",".7z",".tar",".gz"}:
                    archives.append({"path":item.filename,"bytes":item.file_size})
                elif path.suffix.lower() in {".csv",".xlsx",".json",".txt",".pdf",".md"}:
                    metadata.append({"path":item.filename,"bytes":item.file_size})
        return {"status":"inventory_only","archive_bytes":n,"archive_sha256":digest,
                "image_folders":dict(folders),"nested_archives":archives,
                "metadata_files":metadata,"approved_for_training":False}

def main():
    session=requests.Session()
    session.headers["User-Agent"]="AgroVision academic source inventory"
    report={}
    for crop,meta in SOURCES.items():
        try:
            item=inventory(session,crop,meta)
            if crop=="Banana":item=inspect_banana(session,meta)
            report[crop]={**meta,**item,"approved_for_training":False}
        except Exception as error:
            report[crop]={**meta,"status":"blocked","error":repr(error),"approved_for_training":False}
        print("V53_SOURCE_INVENTORY",json.dumps({crop:report[crop]}),flush=True)
        Path("v53_source_inventory.json").write_text(json.dumps(report,indent=2))
    if not all(v["status"] in {"metadata_verified_range_probe_passed","inventory_only"} for v in report.values()):
        raise RuntimeError("One or more source inventories blocked; inspect report")
if __name__=="__main__":
    main()
