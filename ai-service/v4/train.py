"""Train V4 crop classifier with internal Unknown output and 34-class disease classifier."""
import argparse,csv,json
from pathlib import Path
import tensorflow as tf
from tensorflow import keras
from tensorflow.keras import layers

def main(a):
    tf.keras.utils.set_random_seed(331)
    classes=json.loads((a.audit/'classes.json').read_text())
    crops=sorted({c.split('___')[0] for c in classes})+['Unknown']
    assert len(classes)==34 and len(crops)==8
    rows=list(csv.DictReader((a.audit/'manifest.csv').open()))
    a.out.mkdir(parents=True,exist_ok=True)
    known=rows
    unknown=list(csv.DictReader((a.audit/'unknown.csv').open()))
    for task,labels in [('crop',crops),('disease',classes)]:
        rows=known+unknown if task=='crop' else known
        print('TRAIN',task,'classes',len(labels),flush=True)
        def index(r):
            return labels.index(r['class'].split('___')[0] if task=='crop' else r['class'])
        def dataset(split):
            rr=[r for r in rows if r['split']==split]
            ds=tf.data.Dataset.from_tensor_slices(([r['path'] for r in rr],[index(r) for r in rr]))
            if split=='train': ds=ds.shuffle(len(rr),seed=331)
            def decode(p,y):
                x=tf.io.decode_image(tf.io.read_file(p),channels=3,expand_animations=False)
                x.set_shape([None,None,3])
                return tf.image.resize_with_pad(x,224,224,method='bilinear'),y
            return ds.map(decode,num_parallel_calls=2).batch(a.batch).prefetch(1)
        tr,va=dataset('train'),dataset('val')
        counts=[sum(r['split']=='train' and index(r)==i for r in rows) for i in range(len(labels))]
        weights={i:min(5.,sum(counts)/(len(labels)*n)) for i,n in enumerate(counts)}
        if task=='disease':
            for label in ('Tomato___Early_blight','Rice___Tungro','Tomato___Septoria_leaf_spot'):
                i=labels.index(label);weights[i]=min(5.,weights[i]*1.35)
        base=keras.applications.MobileNetV3Small(input_shape=(224,224,3),include_top=False,weights='imagenet',include_preprocessing=True)
        base.trainable=False
        x=keras.Input((224,224,3))
        z=keras.Sequential([layers.RandomFlip('horizontal'),layers.RandomRotation(.10),layers.RandomZoom(.12),layers.RandomContrast(.2),layers.RandomBrightness(.15,value_range=(0,255)),layers.RandomTranslation(.08,.08)])(x)
        z=base(z,training=False)
        z=layers.Dropout(.3)(layers.GlobalAveragePooling2D()(z))
        m=keras.Model(x,layers.Dense(len(labels),activation='softmax')(z))
        def fit(lr,n,stage):
            m.compile(optimizer=keras.optimizers.Adam(lr),loss='sparse_categorical_crossentropy',metrics=['accuracy'])
            m.fit(tr,validation_data=va,epochs=n,class_weight=weights,callbacks=[keras.callbacks.EarlyStopping(monitor='val_loss',patience=4,restore_best_weights=True),keras.callbacks.CSVLogger(str(a.out/f'{task}-{stage}.csv')),keras.callbacks.ModelCheckpoint(str(a.out/f'{task}-{stage}-best.keras'),monitor='val_loss',save_best_only=True),keras.callbacks.ReduceLROnPlateau(patience=2,factor=.3)])
        fit(.001,a.epochs,'head')
        head=m.get_weights();loss=m.evaluate(va,verbose=0)[0]
        base.trainable=True
        for layer in base.layers[:-40]: layer.trainable=False
        for layer in base.layers:
            if isinstance(layer,layers.BatchNormalization): layer.trainable=False
        fit(.00001,a.fine_epochs,'fine')
        if m.evaluate(va,verbose=0)[0]>loss:m.set_weights(head)
        m.save(a.out/f'{task}.keras')
        conv=tf.lite.TFLiteConverter.from_keras_model(m)
        conv.optimizations=[tf.lite.Optimize.DEFAULT]
        (a.out/f'{task}.tflite').write_bytes(conv.convert())
        (a.out/f'{task}_labels.json').write_text(json.dumps(labels,indent=2))
        keras.backend.clear_session()
if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('audit',type=Path);p.add_argument('out',type=Path)
    p.add_argument('--batch',type=int,default=32);p.add_argument('--epochs',type=int,default=20);p.add_argument('--fine-epochs',type=int,default=15)
    main(p.parse_args())
