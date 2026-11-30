"""GPU training for audited V2 dataset. Writes candidates only, never production files."""
import argparse
import csv
import json
from pathlib import Path
import tensorflow as tf
from tensorflow import keras
from tensorflow.keras import layers

def train(manifest, out, batch, epochs, fine_epochs):
    tf.keras.utils.set_random_seed(331)
    out.mkdir(parents=True, exist_ok=True)
    classes = json.loads((manifest / 'classes.json').read_text())
    with (manifest / 'manifest.csv').open(newline='', encoding='utf-8') as f:
        rows = list(csv.DictReader(f))
    def dataset(split):
        items = [r for r in rows if r['split'] == split]
        ds = tf.data.Dataset.from_tensor_slices(([r['path'] for r in items], [int(r['index']) for r in items]))
        if split == 'train':
            ds = ds.shuffle(min(4096, len(items)), seed=331)
        def read(path, label):
            image = tf.io.decode_image(tf.io.read_file(path), channels=3, expand_animations=False)
            image.set_shape([None, None, 3])
            image = tf.image.resize(image, [224, 224])
            return image, label
        return ds.map(read, num_parallel_calls=2).batch(batch).prefetch(1)
    train_ds, val_ds = dataset('train'), dataset('val')
    base = keras.applications.MobileNetV3Small(input_shape=(224,224,3), include_top=False, weights='imagenet', include_preprocessing=True)
    base.trainable = False
    inputs = keras.Input((224,224,3))
    x = keras.Sequential([layers.RandomFlip('horizontal'), layers.RandomRotation(.08), layers.RandomZoom(.1), layers.RandomContrast(.1)])(inputs)
    x = base(x, training=False)
    x = layers.GlobalAveragePooling2D()(x)
    x = layers.Dropout(.25)(x)
    model = keras.Model(inputs, layers.Dense(len(classes), activation='softmax')(x))
    counts = [sum(r['split']=='train' and int(r['index'])==i for r in rows) for i in range(len(classes))]
    weights = {i: min(5., sum(counts)/(len(classes)*n)) for i,n in enumerate(counts)}
    def fit(lr, n, name):
        model.compile(optimizer=keras.optimizers.Adam(lr), loss='sparse_categorical_crossentropy', metrics=['accuracy'])
        return model.fit(train_ds, validation_data=val_ds, epochs=n, class_weight=weights, callbacks=[
            keras.callbacks.EarlyStopping(monitor='val_loss', patience=4, restore_best_weights=True),
            keras.callbacks.ModelCheckpoint(str(out / name), monitor='val_loss', save_best_only=True),
            keras.callbacks.ReduceLROnPlateau(patience=2, factor=.3)])
    fit(1e-3, epochs, 'head.keras')
    baseline = model.evaluate(val_ds, verbose=0)[0]
    if fine_epochs:
        base.trainable = True
        for layer in base.layers[:-30]:
            layer.trainable = False
        for layer in base.layers:
            if isinstance(layer, layers.BatchNormalization):
                layer.trainable = False
        fit(1e-5, fine_epochs, 'fine.keras')
        if model.evaluate(val_ds, verbose=0)[0] > baseline:
            model = keras.models.load_model(out / 'head.keras')
    model.save(out / 'agrovision.keras')
    converter = tf.lite.TFLiteConverter.from_keras_model(model)
    converter.optimizations = [tf.lite.Optimize.DEFAULT]
    (out / 'agrovision.tflite').write_bytes(converter.convert())
    (out / 'classes.json').write_text(json.dumps(classes, indent=2))
    print('Candidate artifacts:', out)

if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('manifest', type=Path)
    p.add_argument('out', type=Path)
    p.add_argument('--batch', type=int, default=32)
    p.add_argument('--epochs', type=int, default=20)
    p.add_argument('--fine-epochs', type=int, default=10)
    a = p.parse_args()
    train(a.manifest, a.out, a.batch, a.epochs, a.fine_epochs)
