"""Import user's original dataset_medium ZIP without changing the held-out test split.
Capture group IDs are not present; validation split is deterministic by exact unique image.
"""
import argparse, hashlib, io, json, random, zipfile
from collections import Counter, defaultdict
from pathlib import Path, PurePosixPath
from PIL import Image

BASE = Path(__file__).resolve().parents[1]

def stage(archive, root):
    classes = json.loads((BASE/'classes.json').read_text())
    root.mkdir(parents=True, exist_ok=True)
    rows = defaultdict(list)
    seen = {}
    with zipfile.ZipFile(archive) as z:
        for info in z.infolist():
            if info.is_dir():
                continue
            parts = PurePosixPath(info.filename).parts
            if len(parts) != 4 or parts[0] != 'dataset_medium' or parts[1] not in ('train','test') or parts[2] not in classes or Path(parts[3]).suffix.lower() not in ('.jpg','.jpeg','.png'):
                raise ValueError('Unexpected archive member: '+info.filename)
            split, label = parts[1:3]
            raw = z.read(info)
            digest = hashlib.sha256(raw).hexdigest()
            if digest in seen:
                if seen[digest] != (split,label):
                    raise ValueError('Duplicate across split or class: '+info.filename)
                continue
            with Image.open(io.BytesIO(raw)) as image:
                image.verify()
            seen[digest] = (split,label)
            rows[split,label].append((digest,info.filename))
        counts = Counter()
        for label in classes:
            train = sorted(rows['train',label])
            test = sorted(rows['test',label])
            if len(train)<30 or len(test)<10:
                raise ValueError('Insufficient data: '+label)
            random.Random(331).shuffle(train)
            val_n = max(10,round(len(train)*.2))
            for split, items in [('train',train[val_n:]),('val',train[:val_n]),('test',test)]:
                dest = root/split/label
                if dest.exists() and any(dest.iterdir()):
                    raise ValueError('Legacy output already exists: '+str(dest))
                dest.mkdir(parents=True,exist_ok=True)
                for digest, member in items:
                    (dest/(digest+Path(member).suffix.lower())).write_bytes(z.read(member))
                counts[split] += len(items)
    print('Unique images by split:',dict(counts))
    print('Original test split preserved. No original capture-group metadata; near-duplicate leakage remains unverified.')

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('archive',type=Path)
    p.add_argument('root',type=Path)
    a=p.parse_args()
    stage(a.archive,a.root)
