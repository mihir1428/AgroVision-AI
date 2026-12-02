"""Evaluate V3 using the same preprocessing for both candidate models.
Validation selects rejection thresholds; test is never used to tune them.
"""
import argparse,csv,json,hashlib
from pathlib import Path
import numpy as np
import tensorflow as tf
from ai_edge_litert.interpreter import Interpreter
from sklearn.metrics import classification_report,confusion_matrix

def main(a):
    rows=list(csv.DictReader((a.audit/'manifest.csv').open()))
    labels=[json.loads((a.out/f'{t}_labels.json').read_text()) for t in ('crop','disease')]
    engines=[]
    for t in ('crop','disease'):
        e=Interpreter(model_path=str(a.out/f'{t}.tflite'),num_threads=1);e.allocate_tensors();engines.append(e)
    def infer(path):
        x=tf.io.decode_image(tf.io.read_file(path),channels=3,expand_animations=False)
        x=tf.image.resize_with_pad(x,224,224,method='bilinear').numpy()[None]
        scores=[]
        for e in engines:
            i,o=e.get_input_details()[0],e.get_output_details()[0]
            z=x
            if np.issubdtype(i['dtype'],np.integer):
                scale,zero=i['quantization']; lim=np.iinfo(i['dtype']);z=np.clip(np.rint(z/scale+zero),lim.min,lim.max)
            e.set_tensor(i['index'],z.astype(i['dtype']));e.invoke()
            s=e.get_tensor(o['index']).flatten()
            if np.issubdtype(s.dtype,np.integer):
                scale,zero=o['quantization'];s=(s.astype(float)-zero)*scale
            s=np.maximum(s,0);scores.append(s/s.sum())
        c,d=scores; ci=int(c.argmax());di=int(d.argmax())
        crop=labels[0][ci]; disease=labels[1][di]
        return crop,disease,float(c[ci]),float(d[di]),crop==disease.split('___')[0]
    def collect(rr):
        return [(r['class'],*infer(r['path'])) for r in rr]
    def stats(rr,ct,dt):
        accepted=[x for x in rr if x[5] and x[3]>=ct and x[4]>=dt]
        return {'n':len(rr),'accepted':len(accepted),'coverage':len(accepted)/len(rr),'accepted_accuracy':sum(x[0]==x[2] for x in accepted)/len(accepted) if accepted else None,'unconditional_accuracy':sum(x[0]==x[2] for x in rr)/len(rr),'crop_accuracy':sum(x[0].split('___')[0]==x[1] for x in rr)/len(rr)}
    val=collect([r for r in rows if r['split']=='val'])
    options=[]
    for ct in (.5,.6,.7,.8,.9,.95):
        for dt in (.5,.6,.7,.8,.9,.95):
            m=stats(val,ct,dt)
            if m['accepted_accuracy'] is not None and m['accepted_accuracy']>=.95 and m['coverage']>=.5:options.append((m['coverage'],m['accepted_accuracy'],ct,dt))
    chosen=max(options) if options else None
    ct,dt=chosen[2:] if chosen else (1.01,1.01)
    test=collect([r for r in rows if r['split']=='test'])
    result={'validation_thresholds_met':bool(chosen),'crop_threshold':ct,'disease_threshold':dt,'validation':stats(val,ct,dt),'test':stats(test,ct,dt),'field_test_verified':False,'ood_verified':False,'production_ready':False,'note':'Image-level split. Thresholds are selective classification, not calibrated probabilities or proven unknown detection.'}
    (a.out/'metrics_v3.json').write_text(json.dumps(result,indent=2))
    (a.out/'classification_report.json').write_text(json.dumps(classification_report([x[0] for x in test],[x[2] for x in test],labels=labels[1],output_dict=True,zero_division=0),indent=2))
    np.savetxt(a.out/'confusion_matrix.csv',confusion_matrix([x[0] for x in test],[x[2] for x in test],labels=labels[1]),fmt='%d',delimiter=',')
    print(json.dumps(result,indent=2))
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('audit',type=Path);p.add_argument('out',type=Path);main(p.parse_args())
