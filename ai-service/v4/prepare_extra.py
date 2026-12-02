"""Additional source staging for V4. No production writes.
Only explicitly mapped labels and original classification images are accepted.
Extra source split is provisional; near-duplicate filtering is not capture-group proof.
"""
import argparse,csv,json,random,sys,shutil
from pathlib import Path
import requests
from PIL import Image
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'v2'))
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'v3'))
from download_new_crops import download,unpack,norm
from prepare_field import fingerprint,EXT,UNKNOWN

SOURCES={
 'Banana':('wfzpdmc5vx',1,{'cordana':'Cordana','healthy':'healthy','healthyfresh':'healthy','fresh':'healthy','sigatoka':'Sigatoka','pestalotiopsis':'Pestalotiopsis'}),
 'Mango':('6dvpywm2m2',1,{'anthracnose':'Anthracnose','bacterialcanker':'Bacterial_canker','cuttingweevil':'Cutting_weevil','dieback':'Dieback','gallmidge':'Gall_midge','powderymildew':'Powdery_mildew','sootymould':'Sooty_mould','sootymold':'Sooty_mould','healthy':'healthy'}),
 'Rice':('86s4jzj2m4',2,{'healthy':'healthy','brownspot':'Brown_spot','ricetungro':'Tungro','tungro':'Tungro'}),
}
SKIP=('augment','overlay','visualiz','annotation','boundingbox','mask','labelled','labeled','resized','yolo')
class VersionSession(requests.Session):
    def __init__(self,version):
        super().__init__();self.version=version
    def get(self,url,**kwargs):
        if '/public-api/datasets/' in url:
            kwargs['params']=dict(kwargs.get('params',{}),version=self.version)
        return super().get(url,**kwargs)

def main(a):
    a.out.mkdir(parents=True,exist_ok=True)
    classes=json.loads((a.base/'classes.json').read_text())
    rows=list(csv.DictReader((a.base/'manifest.csv').open()))
    field=list(csv.DictReader((a.base/'field_test.csv').open()))
    hashes=[];seen=set()
    for row in rows+field:
        s,h=fingerprint(Path(row['path']));seen.add(s);hashes.append(h)
    report={}; extra=[]; unknown=[]
    def unique(p):
        try:
            s,h=fingerprint(p)
            # Match TensorFlow's supported decoders.
            with Image.open(p) as im:
                if im.format not in ('JPEG','PNG','BMP','GIF'):return None
        except (OSError,ValueError):return None
        if s in seen or any((h^old).bit_count()<=5 for old in hashes):return None
        seen.add(s);hashes.append(h);return s
    for crop,(dataset,version,mapping) in SOURCES.items():
        root=a.cache/crop;root.mkdir(parents=True,exist_ok=True)
        manual=a.manual/(crop+'.zip')
        if manual.is_file() and not (root/'manual.zip').exists():shutil.copy2(manual,root/'manual.zip')
        if not (root/'.download_complete').exists():
            if not (root/'manual.zip').exists():
                try:download(VersionSession(version),dataset,root,crop)
                except Exception as e:
                    raise RuntimeError(f'{crop} download failed. Official archive: https://data.mendeley.com/datasets/{dataset}/{version}. Save Download All as {manual} and rerun.') from e
            (root/'.download_complete').touch()
        unpack(root,crop)
        buckets={};ignored=0
        for p in sorted(root.rglob('*')):
            if not p.is_file() or p.suffix.lower() not in EXT:continue
            parts=[norm(x) for x in p.relative_to(root).parts[:-1]]
            if any(any(k in part for k in SKIP) for part in parts):continue
            matched={mapping[x] for x in parts if x in mapping}
            if len(matched)!=1:ignored+=1;continue
            label=crop+'___'+matched.pop()
            if label not in classes:continue
            s=unique(p)
            if s:buckets.setdefault(label,[]).append((p,s))
        required={crop+'___'+x for x in mapping.values()}
        if any(len(buckets.get(k,[]))<20 for k in required):
            raise ValueError(f'{crop}: fewer than 20 unique images for mapped class(es): '+str({k:len(buckets.get(k,[])) for k in required})+'. Review source folders, overlap and label mapping before training.')
        report[crop]={'doi':f'10.17632/{dataset}.{version}','license':'CC BY 4.0','ignored_unmapped':ignored,'unique_by_class':{k:len(v) for k,v in buckets.items()}}
        for label,items in sorted(buckets.items()):
            random.Random(331).shuffle(items)
            n=min(600,len(items));items=items[:n]
            hold=max(5,round(n*.15))
            for i,(p,s) in enumerate(items):
                split='test' if i<hold else 'val' if i<2*hold else 'train'
                entry={'class':label,'path':str(p.resolve()),'sha256':s}
                if split=='test':
                    extra.append(dict(entry,source=crop+' extra source'))
                else:rows.append(dict(entry,split=split,index=str(classes.index(label))))
        print(crop,'new source unique counts',report[crop]['unique_by_class'],flush=True)
    # Unsupported crop examples from PlantDoc TRAIN only. Its existing TEST is untouched.
    for folder in sorted((a.plantdoc/'train').iterdir()):
        if not folder.is_dir() or not folder.name.lower().startswith(UNKNOWN):continue
        for p in sorted(folder.rglob('*')):
            if not p.is_file() or p.suffix.lower() not in EXT:continue
            s=unique(p)
            if s:unknown.append({'class':'Unknown','path':str(p.resolve()),'sha256':s})
    if len(unknown)<50:raise ValueError('Too few unique unsupported crop training examples')
    random.Random(331).shuffle(unknown)
    for i,row in enumerate(unknown):row['split']='val' if i%5==0 else 'train'
    def write(name,items,fields):
        with (a.out/name).open('w',newline='') as f:
            w=csv.DictWriter(f,fieldnames=fields);w.writeheader();w.writerows(items)
    write('manifest.csv',rows,['split','index','class','path','sha256'])
    write('field_test.csv',field,['class','path','source','sha256'])
    write('new_source_test.csv',extra,['class','path','source','sha256'])
    write('unknown.csv',unknown,['split','class','path','sha256'])
    (a.out/'classes.json').write_text(json.dumps(classes,indent=2))
    (a.out/'extra_source_audit.json').write_text(json.dumps(report,indent=2))
    print('Training/val/original test:',len(rows),'new source test:',len(extra),'unknown train/val:',len(unknown),flush=True)
if __name__=='__main__':
    p=argparse.ArgumentParser()
    for arg in ('base','plantdoc','cache','manual','out'):p.add_argument(arg,type=Path)
    main(p.parse_args())
