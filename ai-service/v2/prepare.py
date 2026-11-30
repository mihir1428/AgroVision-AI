"""Build an audited dataset manifest from explicitly labelled train/val/test folders.
Source layout: ROOT/{train,val,test}/Crop___condition/image.jpg.
Split original captures by farm/plant/session BEFORE augmentation.
"""
import argparse
import csv
import hashlib
import json
import re
from pathlib import Path
from PIL import Image

BASE = Path(__file__).resolve().parents[1]
EXT = {'.jpg', '.jpeg', '.png', '.bmp'}
SPLITS = ('train', 'val', 'test')

def prepare(root, out):
    root = root.resolve()
    out.mkdir(parents=True, exist_ok=True)
    legacy = json.loads((BASE / 'classes.json').read_text())
    labels = set(p.name for p in (root / 'train').iterdir() if p.is_dir())
    if not set(legacy).issubset(labels):
        raise ValueError('Missing legacy classes: ' + ', '.join(sorted(set(legacy) - labels)))
    if any(not re.fullmatch(r'[A-Za-z0-9_]+___[A-Za-z0-9_]+', x) or x.count('___') != 1 for x in labels):
        raise ValueError('Every class must follow Crop___condition')
    classes = legacy + sorted(labels - set(legacy))
    if len(classes) <= len(legacy):
        raise ValueError('No new classes present')
    rows, seen, counts = [], {}, {}
    for split in SPLITS:
        actual = {p.name for p in (root / split).iterdir() if p.is_dir()}
        if actual != labels:
            raise ValueError(f'{split} class mismatch: {actual ^ labels}')
        counts[split] = {}
        for idx, label in enumerate(classes):
            count = 0
            for image in sorted((root / split / label).rglob('*')):
                if not image.is_file() or image.suffix.lower() not in EXT:
                    continue
                digest = hashlib.sha256(image.read_bytes()).hexdigest()
                if digest in seen:
                    previous = seen[digest]
                    if previous != (split, label):
                        raise ValueError(f'Duplicate across splits or labels: {image} vs {previous}')
                    continue
                with Image.open(image) as im:
                    im.verify()
                seen[digest] = (split, label)
                rows.append((split, idx, label, str(image.resolve()), digest))
                count += 1
            if count < (20 if split == 'train' else 10):
                raise ValueError(f'Insufficient unique images: {split}/{label}: {count}')
            counts[split][label] = count
    with (out / 'manifest.csv').open('w', newline='', encoding='utf-8') as f:
        writer = csv.writer(f)
        writer.writerow(['split','index','class','path','sha256'])
        writer.writerows(rows)
    (out / 'classes.json').write_text(json.dumps(classes, indent=2))
    (out / 'dataset_counts.json').write_text(json.dumps(counts, indent=2))
    print(f'Validated {len(rows)} unique images, {len(classes)} classes')
    print('Exact duplicates checked; manually audit near-duplicates and capture groups.')

if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('root', type=Path)
    p.add_argument('out', type=Path)
    a = p.parse_args()
    prepare(a.root, a.out)
