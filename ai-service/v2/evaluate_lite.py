"""Evaluate the actual deployed crop-first inference algorithm on held-out images.
Optional OOD directory is for reporting only; it does not establish a calibrated rejection policy.
"""
import argparse
import csv
import json
import resource
import sys
import time
from pathlib import Path
import numpy as np
from PIL import Image
from sklearn.metrics import accuracy_score, classification_report, f1_score, precision_score, recall_score, confusion_matrix
from ai_edge_litert.interpreter import Interpreter

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from crop_pipeline import crop_first_prediction

def evaluate(manifest, candidate, ood):
    classes = json.loads((candidate / 'classes.json').read_text())
    if classes != json.loads((manifest / 'classes.json').read_text()):
        raise ValueError('Class mapping mismatch')
    model = candidate / 'agrovision.tflite'
    engine = Interpreter(model_path=str(model), num_threads=1)
    engine.allocate_tensors()
    inp, out = engine.get_input_details()[0], engine.get_output_details()[0]
    if tuple(inp['shape']) != (1, 224, 224, 3) or out['shape'][-1] != len(classes):
        raise ValueError('Unexpected model dimensions')
    def predict(path):
        with Image.open(path) as image:
            values = np.asarray(image.convert('RGB').resize((224,224)), dtype=np.float32)[None]
        if np.issubdtype(inp['dtype'], np.integer):
            scale, zero = inp['quantization']
            if scale <= 0:
                raise ValueError('Invalid input quantization')
            bounds = np.iinfo(inp['dtype'])
            values = np.clip(np.rint(values / scale + zero), bounds.min, bounds.max)
        start = time.perf_counter()
        engine.set_tensor(inp['index'], values.astype(inp['dtype']))
        engine.invoke()
        scores = engine.get_tensor(out['index']).flatten()
        if np.issubdtype(scores.dtype, np.integer):
            scale, zero = out['quantization']
            scores = (scores.astype(np.float32) - zero) * scale
        result = crop_first_prediction(classes, scores)
        return result, (time.perf_counter() - start) * 1000
    with (manifest / 'manifest.csv').open(newline='', encoding='utf-8') as f:
        rows = [r for r in csv.DictReader(f) if r['split']=='test']
    y, pred, elapsed = [], [], []
    for row in rows:
        result, ms = predict(row['path'])
        y.append(row['class'])
        pred.append(result['predicted_class'])
        elapsed.append(ms)
    crop = lambda c: c.split('___',1)[0]
    metrics = {
        'model_version': 'agrovision-mobilenetv3-tflite-v2-candidate',
        'evaluation_method': 'independent test, TFLite crop-first',
        'test_images': len(y), 'classes': len(classes),
        'accuracy': accuracy_score(y,pred),
        'precision_macro': precision_score(y,pred,labels=classes,average='macro',zero_division=0),
        'recall_macro': recall_score(y,pred,labels=classes,average='macro',zero_division=0),
        'f1_macro': f1_score(y,pred,labels=classes,average='macro',zero_division=0),
        'crop_accuracy': accuracy_score(list(map(crop,y)),list(map(crop,pred))),
        'model_bytes': model.stat().st_size,
        'inference_ms_p50': float(np.percentile(elapsed,50)),
        'inference_ms_p95': float(np.percentile(elapsed,95)),
        'evaluation_process_peak_rss_mib_linux': resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024,
        'benchmark_note': 'Local evaluation process; NOT Render service memory or latency.'
    }
    if ood:
        scores = [predict(p)[0]['confidence'] for p in ood.rglob('*') if p.suffix.lower() in {'.jpg','.jpeg','.png','.bmp'}]
        if scores:
            metrics['ood_sample_count'] = len(scores)
            metrics['ood_above_065_fraction'] = float(np.mean(np.array(scores)>=.65))
            metrics['ood_note'] = 'Illustrative threshold only, not validated unknown detection.'
    (candidate / 'metrics.json').write_text(json.dumps(metrics, indent=2))
    (candidate / 'classification_report.json').write_text(json.dumps(classification_report(y,pred,labels=classes,output_dict=True,zero_division=0),indent=2))
    np.savetxt(candidate / 'confusion_matrix.csv',confusion_matrix(y,pred,labels=classes),fmt='%d',delimiter=',')
    print(json.dumps(metrics,indent=2))

if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('manifest',type=Path)
    p.add_argument('candidate',type=Path)
    p.add_argument('--ood',type=Path)
    a = p.parse_args()
    evaluate(a.manifest,a.candidate,a.ood)
