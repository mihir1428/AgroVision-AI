"""Colab candidate runner. Never changes production."""
import argparse, subprocess, sys, shutil
from pathlib import Path
HERE=Path(__file__).resolve().parent
def main(a):
    a.work.mkdir(parents=True,exist_ok=True)
    def run(script,*args):
        subprocess.run([sys.executable,'-u',str(script),*map(str,args)],check=True)
    run(HERE.parent/'v2'/'prepare.py',a.data,a.work/'audit')
    run(HERE/'prepare_field.py',a.work/'audit',a.work/'plantdoc',a.work/'field_audit')
    run(HERE/'train.py',a.work/'field_audit',a.work/'candidate')
    run(HERE/'evaluate.py',a.work/'field_audit',a.work/'candidate')
    run(HERE/'compare_field.py',a.work/'field_audit',a.work/'candidate')
    shutil.copy2(a.work/'field_audit'/'field_audit.json',a.work/'candidate'/'field_audit.json')
    shutil.copy2(a.work/'audit'/'dataset_counts.json',a.work/'candidate'/'dataset_counts.json')
    archive=shutil.make_archive(str(a.work/'agrovision-v3-candidate'),'zip',a.work/'candidate')
    a.drive.mkdir(parents=True,exist_ok=True)
    shutil.copy2(archive,a.drive)
    print('Candidate only:',a.drive/Path(archive).name,flush=True)
if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('data',type=Path);p.add_argument('work',type=Path);p.add_argument('drive',type=Path)
    main(p.parse_args())
