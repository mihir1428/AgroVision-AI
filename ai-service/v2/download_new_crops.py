"""Download pinned public sources and stage a research candidate, never production.
All new crop splits are provisional image-level (capture groups not verified). Exact duplicates checked again by prepare.py.
"""
import argparse, collections, hashlib, json, random, re, shutil, zipfile
from pathlib import Path
import requests
from PIL import Image

SOURCES = {
    'Rice': ('kx9rx8p2mz', {'healthy':('healthy',252),'bacterialleafblight':('Bacterial_leaf_blight',417),'brownspot':('Brown_spot',356),'tungrovirus':('Tungro',530)}),
    'Mango': ('7ghdbftp54', {'anthracnose':('Anthracnose',326),'bacterialcanker':('Bacterial_canker',343),'cuttingweevil':('Cutting_weevil',307),'dieback':('Dieback',320),'gallmidge':('Gall_midge',319),'powderymildew':('Powdery_mildew',206),'sootymould':('Sooty_mould',265),'healthy':('healthy',250)}),
    'Banana': ('9tb7k297ff', {'healthy':('healthy',129),'cordana':('Cordana',162),'pestalotiopsis':('Pestalotiopsis',173),'sigatoka':('Sigatoka',473)}),
}
ALIASES = {'panamadisease':'panama','sigatokadisease':'sigatoka','tungro':'tungrovirus','healthyleaf':'healthy','healthyrice':'healthy','sootymold':'sootymould'}
EXT = {'.jpg','.jpeg','.png','.bmp'}
SPLITS = {'train','val','test'}

def norm(s):
    return re.sub('[^a-z0-9]','',s.lower())

def source_dir(cache,crop):
    return cache/('BananaLSD_raw' if crop=='Banana' else crop)

def download_banana(target):
    from datasets import load_dataset, Image as HFImage
    ds=load_dataset('Project-AgML/BananaLSD_leaf_disease_classification','raw',split='train')
    if len(ds)!=937 or set(ds.features['label'].names)!={'healthy','cordana','pestalotiopsis','sigatoka'}:
        raise ValueError('Unexpected BananaLSD raw dataset schema')
    ds=ds.cast_column('image',HFImage(decode=False))
    for i,row in enumerate(ds):
        label=ds.features['label'].int2str(row['label'])
        folder=target/label
        folder.mkdir(parents=True,exist_ok=True)
        image=row['image']
        raw=image['bytes'] if image['bytes'] is not None else Path(image['path']).read_bytes()
        (folder/f'{i:05d}.jpg').write_bytes(raw)
    print('BananaLSD raw download complete: 937 rows',flush=True)

def download(session, dataset, target, crop):
    target.mkdir(parents=True,exist_ok=True)
    endpoint = f'https://data.mendeley.com/public-api/datasets/{dataset}/files'
    def walk(folder, dest):
        rows=[]
        seen_ids=set()
        offset=0
        for page in range(100):
            response=session.get(endpoint,params={'folder_id':folder,'version':1,'$limit':100,'$start':offset},timeout=90)
            response.raise_for_status()
            payload=response.json()
            if isinstance(payload,dict):
                batch=next((payload[k] for k in ('results','files','items','data') if isinstance(payload.get(k),list)),None)
            else:
                batch=payload
            if not isinstance(batch,list) or any(not isinstance(x,dict) for x in batch):
                raise ValueError(f'{crop}: unexpected listing schema ({type(payload).__name__}); use official Download All archive as manual.zip.')
            if not batch:
                break
            ids=[str(x.get('id') or x.get('filename') or x.get('name')) for x in batch]
            if len(set(ids))!=len(ids) or seen_ids.intersection(ids):
                raise ValueError(f'{crop}: API returned repeated file entries; use official Download All archive as manual.zip.')
            seen_ids.update(ids)
            rows.extend(batch)
            offset+=len(batch)
            if len(batch)<100:
                break
        else:
            raise ValueError(f'{crop}: file listing exceeds safe pagination limit; use official archive.')
        print(crop,'source listing:',len(rows),'entries',flush=True)
        for row in rows:
            name = row.get('filename') or row.get('name')
            if not name or Path(name).name!=name or name in ('.','..'):
                raise ValueError('Invalid source name')
            if crop=='Mango' and 'augment' in norm(name):
                continue
            details=row.get('content_details') or {}
            url=details.get('download_url')
            if url:
                path=dest/name
                dest.mkdir(parents=True,exist_ok=True)
                if not path.exists():
                    tmp=path.with_suffix(path.suffix+'.part')
                    print('Downloading',crop,name,flush=True)
                    with session.get(url,stream=True,timeout=(30,180)) as res:
                        res.raise_for_status()
                        with tmp.open('wb') as f:
                            for chunk in res.iter_content(1024*1024):
                                f.write(chunk)
                    tmp.replace(path)
            elif row.get('id') and (row.get('type')=='folder' or row.get('is_folder')):
                walk(row['id'],dest/name)
            else:
                raise ValueError(f'Unknown file listing entry: {name}; use official Download All archive.')
    walk('root',target)

def unpack(root, crop):
    # Extract regular members only; reject path traversal and skip augmented mango archives.
    for _ in range(4):
        archives=[p for p in root.rglob('*.zip') if not p.with_name(p.name+'.done').exists()]
        if not archives:
            return
        for archive in archives:
            marker=archive.with_name(archive.name+'.done')
            if crop=='Mango' and 'augment' in norm(str(archive.relative_to(root))):
                marker.touch()
                continue
            out=archive.parent/(archive.stem+'__extracted')
            out.mkdir(exist_ok=True)
            with zipfile.ZipFile(archive) as z:
                if sum(i.file_size for i in z.infolist())>12*1024**3:
                    raise ValueError('Archive too large; review manually')
                for info in z.infolist():
                    if info.is_dir():
                        continue
                    rel=Path(info.filename.replace(chr(92),'/'))
                    if rel.is_absolute() or '..' in rel.parts:
                        raise ValueError('Unsafe archive path')
                    if crop=='Mango' and any('augment' in norm(x) for x in rel.parts):
                        continue
                    dest=out/rel
                    dest.parent.mkdir(parents=True,exist_ok=True)
                    with z.open(info) as src,dest.open('wb') as dst:
                        shutil.copyfileobj(src,dst)
            marker.touch()
    if any(not p.with_name(p.name+'.done').exists() for p in root.rglob('*.zip')):
        raise ValueError('Archive nesting exceeds limit')

def plan(crop, raw):
    _, labels=SOURCES[crop]
    buckets=collections.defaultdict(list)
    seen=collections.defaultdict(list)
    for p in sorted(raw.rglob('*')):
        if not p.is_file() or p.suffix.lower() not in EXT:
            continue
        parts=p.relative_to(raw).parts[:-1]
        if any(x.startswith('.') or x=='__MACOSX' for x in parts):
            continue
        if crop=='Mango' and any('augment' in norm(x) for x in parts):
            continue
        keys={ALIASES.get(norm(x),norm(x)) for x in parts}
        matches=keys.intersection(labels)
        if len(matches)!=1:
            raise ValueError(f'Unmapped or ambiguous {crop} label: {p.relative_to(raw)}')
        key=matches.pop()
        split='pool'
        with Image.open(p) as im:
            im.verify()
        digest=hashlib.sha256(p.read_bytes()).hexdigest()
        seen[digest].append((key,split,p))
        buckets[key,split].append((digest,p))
    conflicts={digest:entries for digest,entries in seen.items() if len({(key,split) for key,split,_ in entries})>1}
    audit=[{'sha256':digest,'reason':'conflicting labels or published splits','files':[{'label':key,'split':split,'path':str(p.relative_to(raw))} for key,split,p in entries]} for digest,entries in sorted(conflicts.items())]
    (raw/'quarantine_report.json').write_text(json.dumps(audit,indent=2))
    print(crop,'quarantined',len(conflicts),'conflicting image hashes;',sum(len(x) for x in conflicts.values()),'files excluded',flush=True)
    rows=[]
    count_audit={}
    for key,(label,expected) in labels.items():
        actual=sum(len(items) for (k,s),items in buckets.items() if k==key)
        count_audit[key]={'reported':expected,'archive_files':actual,'difference':actual-expected}
        if actual!=expected:
            print(f'COUNT AUDIT {crop}/{key}: reported {expected}, found {actual}',flush=True)
        if abs(actual-expected)>max(10,round(expected*.10)):
            raise ValueError(f'{crop}/{key}: large count discrepancy ({expected} vs {actual}); review archive layout before training.')
        items=list({d:p for d,p in buckets[key,'pool'] if d not in conflicts}.items())
        items.sort()
        random.Random(331).shuffle(items)
        n=max(10,round(.15*len(items)))
        sets={'val':items[:n],'test':items[n:2*n],'train':items[2*n:]}
        count_audit[key]['retained_by_split']={split:len(dict(items)) for split,items in sets.items()}
        for split,items in sets.items():
            unique=dict(items)
            if len(unique)<(20 if split=='train' else 10):
                raise ValueError(f'Insufficient unique images: {crop}/{key}/{split}')
            for digest,p in unique.items():
                rows.append((split,crop+'___'+label,digest,p))
    (raw/'count_audit.json').write_text(json.dumps(count_audit,indent=2))
    return rows

def main(data,cache):
    cache.mkdir(parents=True,exist_ok=True)
    session=requests.Session()
    session.headers.update({'User-Agent':'AgroVision research dataset preparation/2.0'})
    all_rows=[]
    for crop,(dataset,_) in SOURCES.items():
        raw=source_dir(cache,crop)
        # Optional manual Download All ZIP: place at cache/<Crop>/ before running.
        marker=raw/'.download_complete'
        if not marker.exists():
            if crop=='Banana':
                download_banana(raw)
            elif (raw/'manual.zip').is_file():
                print('Using manually supplied official archive:',crop,flush=True)
            else:
                download(session,dataset,raw,crop)
            marker.touch()
        unpack(raw,crop)
        rows=plan(crop,raw)
        all_rows.extend(rows)
        print(crop,'validated',len(rows),'unique images',flush=True)
    for split,label,digest,p in all_rows:
        folder=data/split/label
        folder.mkdir(parents=True,exist_ok=True)
        dest=folder/(digest+p.suffix.lower())
        if not dest.exists():
            shutil.copyfile(p,dest)
    report={'sources':{c:'https://doi.org/10.17632/'+d+'.1' for c,(d,_) in SOURCES.items()},
            'banana_mirror':'https://huggingface.co/datasets/Project-AgML/BananaLSD_leaf_disease_classification',
            'license':'CC BY 4.0; retain source attribution',
            'split_limitations':'All new crops use provisional image-level splits; capture groups and independent field generalization unverified.',
            'quarantine':{c:json.loads((source_dir(cache,c)/'quarantine_report.json').read_text()) for c in SOURCES},
            'count_audit':{c:json.loads((source_dir(cache,c)/'count_audit.json').read_text()) for c in SOURCES},
            'counts':dict(collections.Counter(s+'/'+label for s,label,_,_ in all_rows))}
    (cache/'new_crop_report.json').write_text(json.dumps(report,indent=2))
    print(json.dumps(report,indent=2),flush=True)
    print('Stage 2 done. Run prepare.py before candidate training.',flush=True)

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('data',type=Path)
    p.add_argument('cache',type=Path)
    a=p.parse_args()
    main(a.data,a.cache)
