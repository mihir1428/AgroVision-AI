
from __future__ import annotations

import io
import json
import os
from pathlib import Path

import numpy as np
from PIL import Image, UnidentifiedImageError
from fastapi import FastAPI, File, HTTPException, UploadFile
from ai_edge_litert.interpreter import Interpreter

BASE = Path(__file__).resolve().parent
CLASSES = json.loads((BASE / "classes.json").read_text())
MODEL_PATH = Path(os.getenv(
    "MODEL_PATH",
    str(BASE / "models" / "agrovision.tflite")
))
MODEL_VERSION = "agrovision-mobilenetv3-tflite-v1"

app = FastAPI(title="AgroVision AI Lite API")
_interpreter = None


def load_model():
    global _interpreter

    if _interpreter is None:
        if not MODEL_PATH.exists():
            raise RuntimeError("TFLite model not found")

        _interpreter = Interpreter(
            model_path=str(MODEL_PATH),
            num_threads=1
        )
        _interpreter.allocate_tensors()

    return _interpreter


def preprocess(raw):
    try:
        image = Image.open(io.BytesIO(raw))
        image = image.convert("RGB").resize((224, 224))
    except (UnidentifiedImageError, OSError) as exc:
        raise HTTPException(
            status_code=422,
            detail="Invalid image"
        ) from exc

    return np.expand_dims(
        np.asarray(image, dtype=np.float32),
        axis=0
    )


def quantize_if_needed(values, detail):
    dtype = detail["dtype"]

    if np.issubdtype(dtype, np.integer):
        scale, zero_point = detail["quantization"]
        if scale == 0:
            raise RuntimeError("Invalid input quantization")

        limits = np.iinfo(dtype)
        values = np.clip(
            np.rint(values / scale + zero_point),
            limits.min,
            limits.max
        )

    return values.astype(dtype)


def dequantize_if_needed(values, detail):
    if np.issubdtype(values.dtype, np.integer):
        scale, zero_point = detail["quantization"]
        return (values.astype(np.float32) - zero_point) * scale

    return values.astype(np.float32)


@app.get("/health")
def health():
    return {
        "status": "ok",
        "model_exists": MODEL_PATH.exists(),
        "model_version": MODEL_VERSION,
        "classes": len(CLASSES)
    }


@app.post("/predict")
async def predict(file: UploadFile = File(...)):
    if file.content_type not in {
        "image/jpeg", "image/png", "image/webp"
    }:
        raise HTTPException(415, "Unsupported image type")

    raw = await file.read()

    if len(raw) > 8 * 1024 * 1024:
        raise HTTPException(413, "Image exceeds 8 MB")

    try:
        interpreter = load_model()
    except RuntimeError as exc:
        raise HTTPException(503, str(exc)) from exc

    inputs = interpreter.get_input_details()
    outputs = interpreter.get_output_details()

    image_array = preprocess(raw)
    input_array = quantize_if_needed(image_array, inputs[0])

    interpreter.set_tensor(
        inputs[0]["index"],
        input_array
    )
    interpreter.invoke()

    probabilities = interpreter.get_tensor(
        outputs[0]["index"]
    )
    probabilities = dequantize_if_needed(
        probabilities, outputs[0]
    ).flatten()

    if len(probabilities) != len(CLASSES):
        raise HTTPException(500, "Class count mismatch")

    top_indices = np.argsort(probabilities)[-3:][::-1]

    top = [
        {
            "class": CLASSES[int(i)],
            "confidence": float(probabilities[i])
        }
        for i in top_indices
    ]

    return {
        "predicted_class": top[0]["class"],
        "confidence": top[0]["confidence"],
        "top_predictions": top,
        "model_version": MODEL_VERSION,
        "is_demo": False
    }
