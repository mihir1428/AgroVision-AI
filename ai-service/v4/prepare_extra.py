"""Additional source staging for V4. No production writes.
Only explicitly mapped labels and original classification images are accepted.
Extra source split is provisional; near-duplicate filtering is not capture-group proof.
"""
import argparse,csv,json,random,sys,shutil,zipfile,hashlib,time
from pathlib import Path
import requests
from PIL import Image
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'v2'))
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'v3'))
from download_new_crops import unpack,norm
from prepare_field import fingerprint,EXT,UNKNOWN

SOURCES={
 'Banana':('wfzpdmc5vx',1,{'cordana':'Cordana','healthy':'healthy','healthyfresh':'healthy','fresh':'healthy','sigatoka':'Sigatoka','pestalotiopsis':'Pestalotiopsis'}),
 'Mango':('6dvpywm2m2',1,{'anthracnose':'Anthracnose','bacterialcanker':'Bacterial_canker','cuttingweevil':'Cutting_weevil','dieback':'Dieback','gallmidge':'Gall_midge','powderymildew':'Powdery_mildew','sootymould':'Sooty_mould','sootymold':'Sooty_mould','healthy':'healthy'}),
 'Rice':('86s4jzj2m4',2,{'healthy':'healthy','brownspot':'Brown_spot','ricetungro':'Tungro','tungro':'Tungro'}),
}
SKIP=('augment','overlay','visualiz','annotation','boundingbox','mask','labelled','labeled','resized','yolo')
MAX_ARCHIVE_BYTES=12*1024**3

def archive_ok(path):
    return path.is_file() and zipfile.is_zipfile(path)

def stage_archive(cache,manual,crop,dataset,version):
    """Use a pinned complete archive, not a root-level file listing."""
    supplied=manual/(crop+'.zip')
    key=f'{crop}-{dataset}-v{version}'
    if supplied.is_file():
        if not archive_ok(supplied):
            raise ValueError(f'Invalid manual ZIP: {supplied}')
        with supplied.open('rb') as f:
            digest=hashlib.file_digest(f,'sha256').hexdigest()
        root=cache/(key+'-manual-'+digest[:16])
        root.mkdir(parents=True,exist_ok=True)
        target=root/'source.zip'
        if not archive_ok(target):
            tmp=root/'source.zip.part'
            shutil.copyfile(supplied,tmp)
            tmp.replace(target)
        print(crop,'using validated manual archive',flush=True)
        return root
    root=cache/(key+'-archive')
    root.mkdir(parents=True,exist_ok=True)
    target=root/'source.zip'
    if archive_ok(target):
        print(crop,'reusing ZIP archive',flush=True)
        return root
    url=f'https://data.mendeley.com/public-api/zip/{dataset}/download/{version}'
    tmp=root/'source.zip.part'
    for attempt in range(3):
        try:
            print(crop,'downloading complete archive, attempt',attempt+1,flush=True)
            with requests.get(url,stream=True,timeout=(30,180),
                              headers={'User-Agent':'AgroVision research dataset preparation/4.1'}) as res:
                res.raise_for_status()
                total=0
                with tmp.open('wb') as f:
                    for chunk in res.iter_content(1024*1024):
                        total+=len(chunk)
                        if total>MAX_ARCHIVE_BYTES:
                            raise ValueError('Download exceeds safe archive limit')
                        f.write(chunk)
            if not archive_ok(tmp):
                raise ValueError('Server did not return a valid ZIP archive')
            # Avoid stale extraction markers if a broken cached archive is replaced.
            if target.exists():
                extracted=root/'source__extracted'
                if extracted.is_dir():shutil.rmtree(extracted)
                (root/'source.zip.done').unlink(missing_ok=True)
            tmp.replace(target)
            print(crop,'ZIP downloaded:',total,'bytes',flush=True)
            return root
        except (requests.RequestException,OSError,ValueError) as exc:
            tmp.unlink(missing_ok=True)
            if attempt==2:
                raise RuntimeError(f'{crop} archive download failed. Open https://data.mendeley.com/datasets/{dataset}/{version}, use Download All, save as {supplied}, and rerun audit.') from exc
            time.sleep(3*(attempt+1))

def main(a):
    a.out.mkdir(parents=True,exist_ok=True)
    (a.out/'extra_source_audit.json').unlink(missing_ok=True)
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
        root=stage_archive(a.cache,a.manual,crop,dataset,version)
        unpack(root,crop)
        buckets={};ignored=0
        for p in sorted(root.rglob('*')):
            if not p.is_file() or p.suffix.lower() not in EXT:continue
            parts=[norm(x) for x in p.relative_to(root).parts[:-1]]
            if any(any(k in part for k in SKIP if k!='resized' or crop!='Banana') for part in parts):continue
            matched={mapping[x] for x in parts if x in mapping}
            if len(matched)!=1:ignored+=1;continue
            label=crop+'___'+matched.pop()
            if label not in classes:continue
            s=unique(p)
            if s:buckets.setdefault(label,[]).append((p,s))
        required={crop+'___'+x for x in mapping.values()}
        if any(len(buckets.get(k,[]))<20 for k in required):
            raise ValueError(f'{crop}: fewer than 20 unique images for mapped class(es): '+str({k:len(buckets.get(k,[])) for k in required})+'. Review source folders, overlap and label mapping before training. Source cache: '+str(root))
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
