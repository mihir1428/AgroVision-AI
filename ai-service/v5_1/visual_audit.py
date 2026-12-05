"""CPU visual/provenance audit. Creates a small review sheet and filename inventory.
Never labels unverified originals or approves the sources for training.
"""
import argparse, collections, contextlib, io, json, random, re, shutil, tempfile, zipfile
from pathlib import Path
import rarfile
from PIL import Image, ImageDraw, ImageOps

EXT={".jpg",".jpeg",".png",".webp",".bmp",".tif",".tiff"}
AUG=re.compile(r"(^|[^a-z])(aug(?:mented|mentation)?\d*|flip|rotated|rotation|zoom|shear|synthetic)([^a-z]|$)",re.I)

@contextlib.contextmanager
def open_inner(root,crop):
    with tempfile.TemporaryDirectory(dir="/content" if Path("/content").is_dir() else None) as tmp:
        with zipfile.ZipFile(root/(crop+".zip")) as outer:
            files=[i for i in outer.infolist() if not i.is_dir()]
            if crop=="Tomato":
                matches=[i for i in files if i.filename.lower().endswith(".rar")]
            elif crop=="Pepper":
                matches=[i for i in files if i.filename.endswith("Chili Leaf Disease Original Dataset.zip")]
            else:
                matches=[i for i in files if i.filename.lower().endswith(".zip")]
            if len(matches)!=1: raise ValueError(f"{crop}: ambiguous archive: {len(matches)}")
            member=matches[0]
            if member.file_size>4*1024**3 or shutil.disk_usage(tmp).free<member.file_size+256*1024**2:
                raise OSError("Nested archive too large for local scratch")
            local=Path(tmp)/("source.rar" if crop=="Tomato" else "source.zip")
            with outer.open(member) as src, local.open("wb") as dst:
                shutil.copyfileobj(src,dst,1024*1024)
        opener=rarfile.RarFile if crop=="Tomato" else zipfile.ZipFile
        with opener(local) as inner:
            yield inner

def audit(root,crop):
    with open_inner(root,crop) as arc:
        names=[n for n in arc.namelist() if Path(n).suffix.lower() in EXT]
        marked=[n for n in names if AUG.search(Path(n).stem)]
        marked_set=set(marked)
        remaining=[n for n in names if n not in marked_set]
        folders=collections.defaultdict(list)
        for n in remaining: folders[str(Path(n).parent)].append(n)
        rng=random.Random(51)
        chosen=[]
        for folder,items in sorted(folders.items()):
            chosen.extend(rng.sample(sorted(items),min(2,len(items))))
        if len(chosen)>12: chosen=rng.sample(chosen,12)
        if not chosen: chosen=rng.sample(sorted(names),min(8,len(names)))
        pics=[]; errors=[]
        for n in chosen:
            try:
                with arc.open(n) as f:
                    with Image.open(f) as im:
                        im=ImageOps.exif_transpose(im).convert("RGB")
                        im.thumbnail((174,145))
                        pics.append((n,im.copy()))
            except Exception as e:
                errors.append({"file":n,"error":str(e)[:300]})
        report={"image_count":len(names),"augmentation_marked":len(marked),
            "not_marked_original_status_unverified":len(remaining),
            "unmarked_folder_counts":{k:len(v) for k,v in sorted(folders.items())},
            "unmarked_examples":remaining[:20],"marked_examples":marked[:8],
            "preview_errors":errors,"preview_count":len(pics),"approved_for_training":False}
        return report,pics

def main(root):
    report={}; all_pics={}
    for crop in ("Tomato","Potato","Pepper"):
        report[crop],all_pics[crop]=audit(root,crop)
        print(crop,json.dumps(report[crop],indent=2),flush=True)
    width=6*190; height=0
    for pics in all_pics.values():
        height+=36+max(1,(len(pics)+5)//6)*182
    sheet=Image.new("RGB",(width,height),"white")
    d=ImageDraw.Draw(sheet); y=0
    for crop,pics in all_pics.items():
        d.text((8,y+6),crop,fill="black"); y+=36
        for i,(n,im) in enumerate(pics):
            x=(i%6)*190; yy=y+(i//6)*182
            sheet.paste(im,(x+(190-im.width)//2,yy))
            d.text((x+4,yy+147),Path(n).name[:23],fill="black")
        y+=max(1,(len(pics)+5)//6)*182
    out=root/"source_visual_review.jpg"
    sheet.save(out,quality=85)
    (root/"source_visual_audit.json").write_text(json.dumps(report,indent=2))
    print("VISUAL AUDIT COMPLETE — original status and labels require review",flush=True)
    print(out,flush=True)

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    main(p.parse_args().root)
