"""Compare deployed V2 vs V3 on reserved PlantDoc and unknown crops.
Not a real-farm validation; not used for tuning thresholds.
"""
import argparse,csv,json,sys,time,resource
from pathlib import Path
import numpy as np
import tensorflow as tf
from PIL import Image
from ai_edge_litert.interpreter import Interpreter
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from crop_pipeline import crop_first_prediction
BASE=Path(__file__).resolve().parents[1]
def engine(path,n):
    e=Interpreter(model_path=str(path),num_threads=1);e.allocate_tensors()
    assert tuple(e.get_input_details()[0]['shape'])==(1,224,224,3) and e.get_output_details()[0]['shape'][-1]==n
    def infer(x):
        i,o=e.get_input_details()[0],e.get_output_details()[0]
        if np.issubdtype(i['dtype'],np.integer):
            s,z=i['quantization'];lim=np.iinfo(i['dtype']);x=np.clip(np.rint(x/s+z),lim.min,lim.max)
        e.set_tensor(i['index'],x.astype(i['dtype']));e.invoke()
        y=e.get_tensor(o['index']).flatten()
        if np.issubdtype(y.dtype,np.integer):
            s,z=o['quantization'];y=(y.astype(float)-z)*s
        y=np.maximum(y,0)
        if not np.isfinite(y).all() or y.sum()<=0:raise ValueError('invalid probabilities')
        return y/y.sum()
    return infer
def main(a):
    classes=json.loads((a.out/'disease_labels.json').read_text());crops=json.loads((a.out/'crop_labels.json').read_text())
    v2labels=json.loads((BASE/'classes_v2.json').read_text());assert classes==v2labels
    old=engine(BASE/'models/agrovision-v2.tflite',34)
    crop=engine(a.out/'crop.tflite',7);disease=engine(a.out/'disease.tflite',34)
    policy=json.loads((a.out/'metrics_v3.json').read_text());ct,dt=policy['crop_threshold'],policy['disease_threshold']
    results=[];lat=[]
    for r in csv.DictReader((a.audit/'field_test.csv').open()):
        p=r['path'];truth=r['class']
        with Image.open(p) as im: x=np.asarray(im.convert('RGB').resize((224,224)),dtype=np.float32)[None]
        v2=crop_first_prediction(v2labels,old(x));a2=v2['confidence']>=.65
        x=tf.image.resize_with_pad(tf.io.decode_image(tf.io.read_file(p),channels=3,expand_animations=False),224,224,method='bilinear').numpy()[None]
        start=time.perf_counter();c,d=crop(x),disease(x);lat.append((time.perf_counter()-start)*1000)
        pc,dc=crops[int(c.argmax())],classes[int(d.argmax())]
        a3=pc==dc.split('___')[0] and float(c.max())>=ct and float(d.max())>=dt
        results.append({'truth':truth,'v2':v2['predicted_class'],'v2_accepted':a2,'v3':dc,'v3_crop':pc,'v3_accepted':a3})
    def summarize(which):
        known=[x for x in results if x['truth']!='Unknown'];unknown=[x for x in results if x['truth']=='Unknown'];acc=[x for x in known if x[which+'_accepted']]
        return {'known_n':len(known),'accuracy_all':sum(x[which]==x['truth'] for x in known)/len(known) if known else None,'coverage':len(acc)/len(known) if known else None,'accepted_accuracy':sum(x[which]==x['truth'] for x in acc)/len(acc) if acc else None,'unknown_n':len(unknown),'unknown_false_accept_rate':sum(x[which+'_accepted'] for x in unknown)/len(unknown) if unknown else None}
    report={'v2':summarize('v2'),'v3':summarize('v3'),'model_bytes':sum((a.out/f'{n}.tflite').stat().st_size for n in ('crop','disease')),'v3_inference_ms_p95':float(np.percentile(lat,95)),'note':'PlantDoc web imagery; unknown sample is limited. V2 acceptance baseline uses joint score >=.65, not full web UI. TensorFlow process RSS is not Render memory. No production approval.'}
    (a.out/'field_comparison.json').write_text(json.dumps(report,indent=2));(a.out/'field_predictions.json').write_text(json.dumps(results,indent=2));print(json.dumps(report,indent=2),flush=True)
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('audit',type=Path);p.add_argument('out',type=Path);main(p.parse_args())
