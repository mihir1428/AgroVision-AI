"""Run the research candidate pipeline on an active Colab GPU.
Only writes local data and candidate outputs. Never deploys a model.
"""
import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

HERE=Path(__file__).resolve().parent

def main(data, work, drive_out, stage_only):
    work.mkdir(parents=True,exist_ok=True)
    def run(script,*args):
        print('RUN',script,flush=True)
        subprocess.run([sys.executable,'-u',str(HERE/script),*map(str,args)],check=True)
    # Banana's public listing currently returns an unsupported response.
    # Use the official Download All ZIP from mounted My Drive, without exposing it.
    banana_cache=work/'sources'/'Banana'
    manual=banana_cache/'manual.zip'
    source=drive_out.parent/'banana_ld_dataset.zip'
    if not (banana_cache/'.download_complete').exists() and not manual.is_file():
        if not source.is_file():
            raise SystemExit('Banana source required: download the official archive at https://data.mendeley.com/datasets/wzshm7ky49/1, name it banana_ld_dataset.zip, upload to My Drive root, then rerun this cell. Rice and Mango caches are preserved.')
        banana_cache.mkdir(parents=True,exist_ok=True)
        temporary=banana_cache/'manual.zip.part'
        shutil.copy2(source,temporary)
        temporary.replace(manual)
        print('Using official Banana archive from My Drive:',source,flush=True)
    run('download_new_crops.py',data,work/'sources')
    run('prepare.py',data,work/'audit')
    classes=json.loads((work/'audit/classes.json').read_text())
    expected={'Rice','Mango','Banana'}
    assert len(classes)==33 and expected.issubset({c.split('___')[0] for c in classes}), 'Unexpected class mapping'
    print('Verified 33 class folders across all splits.',flush=True)
    if stage_only:
        print('Dataset ready for research candidate training; no training performed.',flush=True)
        return
    candidate=work/'candidate'
    run('train.py',work/'audit',candidate)
    run('evaluate_lite.py',work/'audit',candidate)
    shutil.copyfile(work/'sources/new_crop_report.json',candidate/'new_crop_report.json')
    shutil.copyfile(work/'audit/dataset_counts.json',candidate/'dataset_counts.json')
    archive=Path(shutil.make_archive(str(work/'agrovision-v2-candidate'),'zip',candidate))
    drive_out.mkdir(parents=True,exist_ok=True)
    shutil.copy2(archive,drive_out/archive.name)
    print('Candidate bundle saved:',drive_out/archive.name,flush=True)
    print('Research candidate only. Field independence, OOD rejection and Render RAM still require validation.',flush=True)

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('data',type=Path)
    p.add_argument('work',type=Path)
    p.add_argument('drive_out',type=Path)
    p.add_argument('--stage-only',action='store_true')
    a=p.parse_args()
    main(a.data,a.work,a.drive_out,a.stage_only)
