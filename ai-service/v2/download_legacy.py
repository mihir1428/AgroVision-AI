"""Stage the 18 legacy PlantVillage color classes from a grouped public mirror.
Preserves upstream test split; hashes leaf IDs to create validation from train.
Source images remain subject to upstream PlantVillage attribution/license.
"""
import argparse, hashlib, json, re
from collections import Counter
from pathlib import Path
from datasets import load_dataset

BASE = Path(__file__).resolve().parents[1]
def normalize(s):
    return re.sub(r'[^a-z0-9]', '', s.lower())
def main(root):
    classes = json.loads((BASE/'classes.json').read_text())
    aliases = {normalize(c):c for c in classes}
    aliases.update({normalize(k):v for k,v in {
        'Corn_(maize)___healthy':'Corn___healthy',
        'Corn_(maize)___Common_rust_':'Corn___Common_rust',
        'Corn_(maize)___Cercospora_leaf_spot Gray_leaf_spot':'Corn___Gray_leaf_spot',
        'Corn_(maize)___Northern_Leaf_Blight':'Corn___Northern_Leaf_Blight',
        'Pepper,_bell___healthy':'Pepper___healthy',
        'Pepper,_bell___Bacterial_spot':'Pepper___Bacterial_spot',
        'Tomato___Spider_mites Two-spotted_spider_mite':'Tomato___Spider_mites',
    }.items()})
    ds = load_dataset('geraldmc/plantvillage-full', split='train', streaming=True)
    counts = Counter()
    groups = {}
    for idx,row in enumerate(ds):
        target = aliases.get(normalize(row['class_label']))
        if not target:
            continue
        leaf = str(row['leaf_id'])
        if row['split'] not in ('train','test') or not leaf:
            raise ValueError('Invalid upstream split or leaf ID')
        upstream = row['split']
        if leaf in groups and groups[leaf] != upstream:
            raise ValueError('Upstream leaf group crosses test boundary: '+leaf)
        groups[leaf] = upstream
        split = 'test' if upstream == 'test' else ('val' if int(hashlib.sha256(leaf.encode()).hexdigest()[:8],16)%5==0 else 'train')
        folder = root/split/target
        folder.mkdir(parents=True,exist_ok=True)
        row['image'].convert('RGB').save(folder/f'pv_{idx:06d}.png')
        counts[(split,target)] += 1
    for split in ('train','val','test'):
        for target in classes:
            n = counts[split,target]
            print(split,target,n)
            if n < (20 if split=='train' else 10):
                raise ValueError(f'Insufficient images for {split}/{target}: {n}')
    print('Legacy images staged:',sum(counts.values()))
    print('Source: Mohanty et al., 2016; https://huggingface.co/datasets/mohanty/PlantVillage ; mirror: geraldmc/plantvillage-full. Review upstream license before redistribution.')
    print('Next: add audited new-crop folders before running prepare.py.')

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('root',type=Path)
    main(p.parse_args().root)
