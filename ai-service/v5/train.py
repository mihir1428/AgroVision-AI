"""V5 experimental crop-first training. Persistent, epoch-level checkpoints.
Run on a GPU; output must be a durable directory (e.g. mounted Google Drive).
No production deployment. Same seven crops and 34 diseases.
"""
import argparse
import csv
import hashlib
import json
from collections import Counter
from pathlib import Path

import numpy as np
import tensorflow as tf
from tensorflow import keras
from tensorflow.keras import layers


def atomic_text(path, value):
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(value)
    tmp.replace(path)


def atomic_model(model, path):
    tmp = path.with_name(path.stem + ".tmp.keras")
    model.save(tmp)
    tmp.replace(path)


def stage_run(model, folder, train, val, weights, epochs, lr, patience=4):
    """Retain the last complete epoch and best validation-balanced epoch.
    Checkpoint names carry the epoch and metric; incomplete temp files are ignored.
    The compiled model includes optimizer state. Shuffle/RNG state is not replayed.
    """
    folder.mkdir(parents=True, exist_ok=True)

    def records():
        rr = []
        for path in folder.glob("epoch-*-*.keras"):
            if path.name.endswith(".tmp.keras"):
                continue
            _, epoch, score = path.stem.split("-")
            rr.append((int(epoch), float(score), path))
        return sorted(rr)

    rr = records()
    initial = rr[-1][0] if rr else 0
    if rr:
        model = keras.models.load_model(rr[-1][2])
        print("RESUME", folder.name, "after epoch", initial, flush=True)
    else:
        model.compile(
            optimizer=keras.optimizers.Adam(lr),
            loss="sparse_categorical_crossentropy",
            metrics=["accuracy"],
            weighted_metrics=[keras.metrics.SparseCategoricalAccuracy(name="balanced_accuracy")],
        )

    class SaveEpoch(keras.callbacks.Callback):
        def on_epoch_end(self, epoch, logs=None):
            score = float(logs["val_balanced_accuracy"])
            if not np.isfinite(score):
                raise ValueError("Non-finite validation score")
            path = folder / f"epoch-{epoch+1:04d}-{score:.8f}.keras"
            atomic_model(self.model, path)
            rr = records()
            best = max(rr, key=lambda x: (x[1], -x[0]))
            keep = {rr[-1][2], best[2]}
            for _, _, p in rr:
                if p not in keep:
                    p.unlink()
            print("DRIVE CHECKPOINT SAVED", path.name, flush=True)
            if epoch+1-best[0] >= patience:
                self.model.stop_training = True

    if not (folder / "DONE").exists():
        best_epoch = max(rr, key=lambda x: (x[1], -x[0]))[0] if rr else 0
        if initial < epochs and (not rr or initial-best_epoch < patience):
            model.fit(train, validation_data=val, initial_epoch=initial, epochs=epochs,
                      class_weight=weights, callbacks=[SaveEpoch()])
        rr = records()
        if not rr:
            raise RuntimeError("No complete checkpoint")
        atomic_text(folder / "DONE", "complete")
    best = max(records(), key=lambda x: (x[1], -x[0]))
    return keras.models.load_model(best[2]), best[1]


def main(a):
    tf.keras.utils.set_random_seed(551)
    if not tf.config.list_physical_devices("GPU") and not a.allow_cpu:
        raise RuntimeError("GPU not allocated; select a GPU runtime")
    classes = json.loads((a.audit / "classes.json").read_text())
    crops = sorted({c.split("___")[0] for c in classes}) + ["Unknown"]
    assert len(classes) == 34 and len(crops) == 8
    known = list(csv.DictReader((a.audit / "manifest.csv").open()))
    unknown = list(csv.DictReader((a.audit / "unknown.csv").open()))
    a.out.mkdir(parents=True, exist_ok=True)
    # Prevent accidental reuse of checkpoints after a changed dataset or settings.
    signature = hashlib.sha256(json.dumps({
        "rows": sorted((r["split"], r["class"], r["sha256"]) for r in known+unknown),
        "classes": classes, "batch": a.batch, "epochs": a.epochs,
        "fine_epochs": a.fine_epochs, "crop_backbone": a.crop_backbone,
        "code": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
    }, sort_keys=True).encode()).hexdigest()
    sig = a.out / "training_signature.txt"
    if sig.exists() and sig.read_text() != signature:
        raise RuntimeError("Dataset/settings changed: choose a new output directory; do not reuse checkpoints")
    atomic_text(sig, signature)
    for task, labels in [("crop", crops), ("disease", classes)]:
        if all((a.out / p).is_file() for p in
               (f"{task}.keras", f"{task}.tflite", f"{task}_labels.json", f"{task}.done")):
            print("ALREADY EXPORTED", task, flush=True)
            continue
        rows = known+unknown if task == "crop" else known
        def label(r):
            return r["class"].split("___")[0] if task == "crop" else r["class"]
        def dataset(split):
            rr = [r for r in rows if r["split"] == split]
            yy = [labels.index(label(r)) for r in rr]
            counts = Counter(yy)
            if len(counts) != len(labels):
                raise ValueError(f"{task}/{split}: missing label")
            if split == "val":
                ww = [len(rr)/(len(labels)*counts[i]) for i in yy]
                ds = tf.data.Dataset.from_tensor_slices(([r["path"] for r in rr], yy, np.asarray(ww, np.float32)))
            else:
                ds = tf.data.Dataset.from_tensor_slices(([r["path"] for r in rr], yy))
                ds = ds.shuffle(len(rr), seed=551)
            def decode(p, y, *w):
                x = tf.io.decode_image(tf.io.read_file(p), channels=3, expand_animations=False)
                x.set_shape([None, None, 3])
                x = tf.image.resize_with_pad(x, 224, 224, method="bilinear")
                return (x, y, w[0]) if w else (x, y)
            return ds.map(decode, num_parallel_calls=2).batch(a.batch).prefetch(1)
        tr, va = dataset("train"), dataset("val")
        counts = Counter(label(r) for r in rows if r["split"] == "train")
        total = sum(counts.values())
        weights = {i: min(8., total/(len(labels)*counts[c])) for i,c in enumerate(labels)}
        print("TRAIN", task, "counts", dict(counts), "weights", weights, flush=True)
        factory = (keras.applications.MobileNetV3Large if task == "crop" and a.crop_backbone == "large"
                   else keras.applications.MobileNetV3Small)
        base = factory(input_shape=(224,224,3), include_top=False, weights="imagenet", include_preprocessing=True)
        base.trainable = False
        x = keras.Input((224,224,3))
        z = keras.Sequential([
            layers.RandomFlip("horizontal"), layers.RandomRotation(.12),
            layers.RandomZoom(.12), layers.RandomContrast(.2),
            layers.RandomBrightness(.15, value_range=(0,255)), layers.RandomTranslation(.08,.08),
        ])(x)
        z = base(z, training=False)
        z = layers.Dropout(.3)(layers.GlobalAveragePooling2D()(z))
        model = keras.Model(x, layers.Dense(len(labels), activation="softmax")(z))
        head, head_score = stage_run(model, a.out/task/"head", tr, va, weights, a.epochs, .001)
        backbone = next(l for l in head.layers if isinstance(l, keras.Model) and "mobilenet" in l.name.lower())
        backbone.trainable = True
        for layer in backbone.layers[:-60 if task=="crop" else -40]:
            layer.trainable = False
        for layer in backbone.layers:
            if isinstance(layer, layers.BatchNormalization):
                layer.trainable = False
        fine, fine_score = stage_run(head, a.out/task/"fine", tr, va, weights, a.fine_epochs, .00001)
        # Load unmodified best head checkpoint if fine tuning regressed.
        if fine_score < head_score:
            best_head = max((p for p in (a.out/task/"head").glob("epoch-*-*.keras")
                             if not p.name.endswith(".tmp.keras")),
                            key=lambda p: (float(p.stem.split("-")[2]), -int(p.stem.split("-")[1])))
            fine = keras.models.load_model(best_head)
        atomic_model(fine, a.out/f"{task}.keras")
        converter = tf.lite.TFLiteConverter.from_keras_model(fine)
        converter.optimizations = [tf.lite.Optimize.DEFAULT]
        tmp = a.out/f"{task}.tflite.tmp"
        tmp.write_bytes(converter.convert())
        tmp.replace(a.out/f"{task}.tflite")
        atomic_text(a.out/f"{task}_labels.json", json.dumps(labels, indent=2))
        atomic_text(a.out/f"{task}.done", "complete")
        print("EXPORTED", task, "validation balanced accuracy", max(head_score, fine_score), flush=True)
        keras.backend.clear_session()


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("audit", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--batch", type=int, default=32)
    p.add_argument("--epochs", type=int, default=20)
    p.add_argument("--fine-epochs", type=int, default=15)
    p.add_argument("--crop-backbone", choices=["small","large"], default="large")
    p.add_argument("--allow-cpu", action="store_true")
    main(p.parse_args())
