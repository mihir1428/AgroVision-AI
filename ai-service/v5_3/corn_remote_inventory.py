"""Inspect the published 4.6 GB Corn ZIP using bounded HTTP byte ranges.
No extraction to disk, no production writes, no training approval.
"""
import collections,io,json,re,zipfile
from pathlib import Path
import requests

URL="https://data.mendeley.com/public-files/datasets/vy629dngm8/files/e086f779-470a-4c7c-ba81-97734e9f8dd6/file_downloaded"
SIZE=4599036050
PUBLISHED_SHA="575628df92e69c169fa82c8506253d7d5886a8931605bf765f0e2577022dc479"
BLOCK=1024*1024
BUDGET=128*BLOCK

class RangeReader(io.RawIOBase):
    def __init__(self,session):
        super().__init__()
        self.session=session;self.pos=0;self.transferred=0;self.cache=collections.OrderedDict();self.etag=None
    def readable(self):return True
    def seekable(self):return True
    def tell(self):return self.pos
    def seek(self,offset,whence=0):
        new=offset if whence==0 else self.pos+offset if whence==1 else SIZE+offset if whence==2 else -1
        if new<0:raise ValueError("Invalid seek")
        self.pos=new;return self.pos
    def block(self,i):
        if i in self.cache:
            self.cache.move_to_end(i);return self.cache[i]
        start=i*BLOCK;end=min(SIZE-1,start+BLOCK-1);length=end-start+1
        if length<=0:return b""
        if self.transferred+length>BUDGET:raise RuntimeError("Range transfer budget exceeded")
        headers={"Range":f"bytes={start}-{end}","Accept-Encoding":"identity"}
        if self.etag:headers["If-Range"]=self.etag
        with self.session.get(URL,headers=headers,stream=True,timeout=(30,90)) as r:
            expected=f"bytes {start}-{end}/{SIZE}"
            if r.status_code!=206 or r.headers.get("Content-Range")!=expected:
                raise RuntimeError(f"Server does not provide required byte ranges: HTTP {r.status_code}, Content-Range {r.headers.get('Content-Range')}")
            tag=r.headers.get("ETag")
            if self.etag and tag!=self.etag:raise RuntimeError("Remote object changed")
            if tag and not tag.startswith("W/"):self.etag=tag
            data=r.raw.read(length+1)
            if len(data)!=length:raise RuntimeError("Incomplete or oversized response")
        self.transferred+=len(data);self.cache[i]=data
        if len(self.cache)>16:self.cache.popitem(last=False)
        return data
    def read(self,n=-1):
        n=max(0,min(SIZE-self.pos,n if n>=0 else SIZE-self.pos))
        if n>BUDGET:raise RuntimeError("Unbounded read refused")
        parts=[]
        while n:
            offset=self.pos%BLOCK;chunk=self.block(self.pos//BLOCK)[offset:offset+n]
            if not chunk:raise EOFError("Unexpected remote EOF")
            parts.append(chunk);self.pos+=len(chunk);n-=len(chunk)
        return b"".join(parts)

def main():
    session=requests.Session();session.headers["User-Agent"]="AgroVision academic archive inventory"
    reader=RangeReader(session)
    report={"published_size":SIZE,"published_sha256":PUBLISHED_SHA,"full_sha_verified":False,"approved_for_training":False}
    try:
        folders=collections.Counter();archives=[];metadata=[];members=[]
        with zipfile.ZipFile(reader) as z:
            for item in z.infolist():
                path=Path(item.filename)
                if path.is_absolute() or ".." in path.parts or "\\" in item.filename:raise ValueError("Unsafe ZIP path")
                if item.is_dir():continue
                suffix=path.suffix.lower()
                if suffix in {".jpg",".jpeg",".png",".webp",".bmp"}:
                    folders[str(path.parent)]+=1
                    members.append({"name":item.filename,"bytes":item.file_size,"compressed":item.compress_size,"crc32":f"{item.CRC:08x}"})
                elif suffix in {".zip",".rar",".7z",".tar",".gz"}:
                    archives.append({"name":item.filename,"bytes":item.file_size,"compressed":item.compress_size})
                elif suffix in {".txt",".csv",".json",".xlsx",".pdf",".md"}:
                    metadata.append({"name":item.filename,"bytes":item.file_size})
                    if suffix in {".txt",".md"} and item.file_size<=65536:
                        metadata[-1]["preview"]=z.read(item).decode("utf-8",errors="replace")[:4000]
        report.update(status="inventory_only",image_folders=dict(folders),nested_archives=archives,metadata=metadata,images=len(members))
        Path("corn_remote_members.json").write_text(json.dumps(members,indent=2))
    except Exception as e:report.update(status="blocked",error=repr(e))
    report["transferred_bytes"]=reader.transferred
    Path("corn_remote_report.json").write_text(json.dumps(report,indent=2))
    print("CORN_REMOTE_INVENTORY",json.dumps(report),flush=True)
    if report["status"]!="inventory_only":raise RuntimeError("Remote inventory blocked; full archive not downloaded")
if __name__=="__main__":main()
