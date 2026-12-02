"""Add explicitly mapped PlantDoc train images, reserve its test split.
PlantDoc is web imagery, not independent farm validation.
Exact and 64-bit difference-hash similarity checks reduce leakage but do not prove independence.
"""
import argparse,csv,json,hashlib,subprocess
from pathlib import Path
from PIL import Image,ImageOps
MAP={
 'Bell_pepper leaf spot':'Pepper___Bacterial_spot','Bell_pepper leaf':'Pepper___healthy',
 'Corn Gray leaf spot':'Corn___Gray_leaf_spot','Corn rust leaf':'Corn___Common_rust',
 'Potato leaf early blight':'Potato___Early_blight','Potato leaf late blight':'Potato___Late_blight',
 'Tomato Early blight leaf':'Tomato___Early_blight','Tomato Septoria leaf spot':'Tomato___Septoria_leaf_spot',
 'Tomato leaf bacterial spot':'Tomato___Bacterial_spot','Tomato leaf late blight':'Tomato___Late_blight',
 'Tomato leaf mosaic virus':'Tomato___Tomato_mosaic_virus','Tomato leaf':'Tomato___healthy',
 'Tomato mold leaf':'Tomato___Leaf_Mold','Tomato two spotted spider mites leaf':'Tomato___Spider_mites'
}
# Ambiguous corn leaf blight and tomato yellow virus labels are not mapped.
UNKNOWN=('apple','blueberry','cherry','peach','raspberry','soyabean','squash','strawberry','grape')
EXT={'.jpg','.jpeg','.png','.bmp','.webp'}
def fingerprint(p):
    sha=hashlib.sha256(p.read_bytes()).hexdigest()
    with Image.open(p) as im:
        im=ImageOps.exif_transpose(im).convert('L').resize((9,8))
        v=list(im.getdata())
    h=0
    for y in range(8):
        for x in range(8): h=(h<<1)|int(v[y*9+x]>v[y*9+x+1])
    return sha,h
def main(a):
    if not (a.source/'.git').exists():
        subprocess.run(['git','clone','--depth','1','https://github.com/pratikkayal/PlantDoc-Dataset.git',str(a.source)],check=True)
    commit=subprocess.check_output(['git','-C',str(a.source),'rev-parse','HEAD'],text=True).strip()
    classes=json.loads((a.audit/'classes.json').read_text())
    rows=list(csv.DictReader((a.audit/'manifest.csv').open()))
    fingerprints=[]
    for r in rows: fingerprints.append(fingerprint(Path(r['path'])))
    seen={s for s,h in fingerprints}; hashes=[h for s,h in fingerprints]
    field=[]; added=[]; skipped=[]; counts={}
    for split in ('test','train'):
        for folder in sorted((a.source/split).iterdir()):
            if not folder.is_dir():continue
            label=MAP.get(folder.name)
            unknown=folder.name.lower().startswith(UNKNOWN)
            if label not in classes and not (split=='test' and unknown):continue
            for p in sorted(folder.rglob('*')):
                if not p.is_file() or p.suffix.lower() not in EXT:continue
                try:s,h=fingerprint(p)
                except (OSError,ValueError) as e:
                    skipped.append({'path':str(p),'reason':'unreadable'});continue
                if s in seen or any((h^old).bit_count()<=4 for old in hashes):
                    skipped.append({'path':str(p),'reason':'exact/near duplicate'});continue
                seen.add(s);hashes.append(h)
                if split=='test':
                    field.append({'class':label if label in classes else 'Unknown','path':str(p.resolve()),'source':'PlantDoc','sha256':s})
                else:
                    added.append({'split':'train','index':str(classes.index(label)),'class':label,'path':str(p.resolve()),'sha256':s})
                key=split+'/'+(label if label in classes else 'Unknown');counts[key]=counts.get(key,0)+1
    if not added or not field:raise RuntimeError('No usable PlantDoc images; inspect source layout')
    a.out.mkdir(parents=True,exist_ok=True)
    (a.out/'classes.json').write_text(json.dumps(classes,indent=2))
    for name,rr,fields in [('manifest.csv',rows+added,['split','index','class','path','sha256']),('field_test.csv',field,['class','path','source','sha256'])]:
        with (a.out/name).open('w',newline='') as f:
            w=csv.DictWriter(f,fieldnames=fields);w.writeheader();w.writerows(rr)
    report={'source':'https://github.com/pratikkayal/PlantDoc-Dataset','commit':commit,'license':'Repository CC BY 4.0; individual web image rights and labels require review','added_train':len(added),'reserved_test':len(field),'counts':counts,'excluded':skipped,'note':'Provisional mapping; no farm/capture group IDs. Test not used for training or threshold tuning.'}
    (a.out/'field_audit.json').write_text(json.dumps(report,indent=2))
    print('PlantDoc train added:',len(added),'reserved test:',len(field),'excluded:',len(skipped),flush=True)
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('audit',type=Path);p.add_argument('source',type=Path);p.add_argument('out',type=Path);main(p.parse_args())
