"""V4 threshold selection and test report; no promotion or deployment."""
import argparse,csv,json,sys,time,resource
from pathlib import Path
import numpy as np
import tensorflow as tf
from PIL import Image
from sklearn.metrics import classification_report,confusion_matrix
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'v3'))
from compare_field import engine
from crop_pipeline import crop_first_prediction
BASE=Path(__file__).resolve().parents[1]
def main(a):
    crops=json.loads((a.out/'crop_labels.json').read_text())
    classes=json.loads((a.out/'disease_labels.json').read_text())
    assert len(crops)==8 and 'Unknown' in crops and classes==json.loads((BASE/'classes_v2.json').read_text())
    crop=engine(a.out/'crop.tflite',len(crops));disease=engine(a.out/'disease.tflite',len(classes))
    old=engine(BASE/'models/agrovision-v2.tflite',len(classes))
    rows=list(csv.DictReader((a.audit/'manifest.csv').open()))
    unknown=list(csv.DictReader((a.audit/'unknown.csv').open()))
    def collect(rr,compare=False):
        result=[]
        for r in rr:
            with Image.open(r['path']) as im:
                if compare:x2=np.asarray(im.convert('RGB').resize((224,224)),dtype=np.float32)[None]
            x=tf.image.resize_with_pad(tf.io.decode_image(tf.io.read_file(r['path']),channels=3,expand_animations=False),224,224,method='bilinear').numpy()[None]
            start=time.perf_counter();c,d=crop(x),disease(x);ms=(time.perf_counter()-start)*1000
            ci,di=int(c.argmax()),int(d.argmax());pc,dc=crops[ci],classes[di]
            rec={'truth':r['class'],'crop':pc,'disease':dc,'crop_score':float(c[ci]),'disease_score':float(d[di]),'crop_margin':float(np.sort(c)[-1]-np.sort(c)[-2]),'ms':ms}
            if compare:
                v2=crop_first_prediction(classes,old(x2));rec.update(v2=v2['predicted_class'],v2_accepted=v2['confidence']>=.65)
            result.append(rec)
        return result
    def accepted(x,policy):
        ct,dt,margin=policy
        return x['crop']!='Unknown' and x['crop']==x['disease'].split('___')[0] and x['crop_score']>=ct and x['disease_score']>=dt and x['crop_margin']>=margin
    def stats(rr,policy,old=False):
        k=[x for x in rr if x['truth']!='Unknown'];u=[x for x in rr if x['truth']=='Unknown']
        pred='v2' if old else 'disease'
        accept=(lambda x:x['v2_accepted']) if old else (lambda x:accepted(x,policy))
        ok=[x for x in k if accept(x)]
        return {'known_n':len(k),'accuracy_all':sum(x[pred]==x['truth'] for x in k)/len(k) if k else None,'coverage':len(ok)/len(k) if k else None,'accepted_accuracy':sum(x[pred]==x['truth'] for x in ok)/len(ok) if ok else None,'unknown_n':len(u),'unknown_false_accept_rate':sum(accept(x) for x in u)/len(u) if u else None,'correct_and_accepted':sum(x[pred]==x['truth'] for x in ok)/len(k) if k else None}
    val=collect([r for r in rows+unknown if r['split']=='val'])
    options=[]
    for ct in (.5,.6,.7,.8,.9,.95):
        for dt in (.5,.6,.7,.8,.9,.95):
            for margin in (0,.1,.2):
                p=(ct,dt,margin);m=stats(val,p)
                if m['accepted_accuracy'] is not None and m['accepted_accuracy']>=.95 and m['coverage']>=.5 and m['unknown_false_accept_rate'] is not None and m['unknown_false_accept_rate']<=.1:
                    options.append((m['coverage'],m['accepted_accuracy'],-m['unknown_false_accept_rate'],p))
    chosen=max(options)[3] if options else (1.01,1.01,1.01)
    suites={'original_test':[r for r in rows if r['split']=='test'],'plantdoc_regression':list(csv.DictReader((a.audit/'field_test.csv').open())),'new_source_holdout':list(csv.DictReader((a.audit/'new_source_test.csv').open()))}
    report={'thresholds_met':bool(options),'policy':dict(zip(('crop_threshold','disease_threshold','crop_margin'),chosen)),'validation':stats(val,chosen),'suites':{},'production_ready':False,'note':'Original and PlantDoc tests already informed development; new source holdout is provisional image-level, not independently verified farm groups. Thresholds not calibrated probabilities.'}
    for name,rr in suites.items():
        test=collect(rr,True)
        report['suites'][name]={'v2':stats(test,chosen,True),'v4':stats(test,chosen),'by_crop':{c:stats([x for x in test if x['truth'].split('___')[0]==c],chosen) for c in crops if any(x['truth'].split('___')[0]==c for x in test)},'p95_ms':float(np.percentile([x['ms'] for x in test],95))}
        (a.out/f'{name}_predictions.json').write_text(json.dumps(test,indent=2))
        known=[x for x in test if x['truth']!='Unknown']
        (a.out/f'{name}_per_class.json').write_text(json.dumps(classification_report([x['truth'] for x in known],[x['disease'] for x in known],labels=classes,output_dict=True,zero_division=0),indent=2))
    report['model_bytes']=sum((a.out/f'{t}.tflite').stat().st_size for t in ('crop','disease'))
    (a.out/'metrics_v4.json').write_text(json.dumps(report,indent=2))
    print(json.dumps(report,indent=2),flush=True)
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('audit',type=Path);p.add_argument('out',type=Path);main(p.parse_args())
