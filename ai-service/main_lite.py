from __future__ import annotations

import io
import hashlib
import threading
import json
import os
from pathlib import Path

import numpy as np
from PIL import Image, UnidentifiedImageError
from fastapi import FastAPI, File, HTTPException, UploadFile
from ai_edge_litert.interpreter import Interpreter
from crop_pipeline import crop_first_prediction


BASE = Path(__file__).resolve().parent

CLASSES = json.loads(
    (BASE / "classes_v2.json").read_text()
)

MODEL_PATH = Path(
    os.getenv(
        "MODEL_PATH",
        str(BASE / "models" / "agrovision-v2.tflite")
    )
)

MODEL_VERSION = "agrovision-mobilenetv3-tflite-v2"
EXPECTED_SHA256 = "c3ce702ee7845e427dd17514294e57f851427be7afdc8c528479f9d1435a8ad1"
_lock = threading.Lock()

app = FastAPI(
    title="AgroVision AI Lite API",
    version="1.0.0"
)

_interpreter = None


# ---------------------------------
# Homepage Route
# ---------------------------------

@app.get("/")
def home():
    return {
        "message": "AgroVision AI Service Running",
        "status": "ok",
        "model_exists": MODEL_PATH.exists(),
        "model_version": MODEL_VERSION,
        "docs": "/docs",
        "health": "/health",
        "predict": "/predict"
    }


# ---------------------------------
# Load TFLite Model
# ---------------------------------

def load_model():
    global _interpreter

    if _interpreter is None:
        if not MODEL_PATH.exists():
            raise RuntimeError(
                f"TFLite model not found: {MODEL_PATH}"
            )

        if hashlib.sha256(MODEL_PATH.read_bytes()).hexdigest() != EXPECTED_SHA256:
            raise RuntimeError("V2 model checksum mismatch")
        candidate = Interpreter(model_path=str(MODEL_PATH), num_threads=1)
        candidate.allocate_tensors()
        if tuple(candidate.get_input_details()[0]["shape"]) != (1, 224, 224, 3):
            raise RuntimeError("Unexpected input shape")
        if candidate.get_output_details()[0]["shape"][-1] != len(CLASSES) or len(CLASSES) != 34:
            raise RuntimeError("Unexpected V2 output classes")
        _interpreter = candidate

    return _interpreter


# ---------------------------------
# Image Preprocessing
# ---------------------------------

def preprocess(raw):
    try:
        image = Image.open(io.BytesIO(raw))
        if image.width * image.height > 16_000_000:
            raise HTTPException(status_code=422, detail="Image dimensions too large")
        image = image.convert("RGB")
        image = image.resize((224, 224))

    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
        raise HTTPException(
            status_code=422,
            detail="Invalid or unreadable image"
        ) from exc

    array = np.asarray(
        image,
        dtype=np.float32
    )

    return np.expand_dims(array, axis=0)


# ---------------------------------
# Input Quantization
# ---------------------------------

def quantize_if_needed(values, detail):
    dtype = detail["dtype"]

    if np.issubdtype(dtype, np.integer):
        scale, zero_point = detail["quantization"]

        if scale == 0:
            raise RuntimeError(
                "Invalid input quantization"
            )

        limits = np.iinfo(dtype)

        values = np.clip(
            np.rint(values / scale + zero_point),
            limits.min,
            limits.max
        )

    return values.astype(dtype)


# ---------------------------------
# Output Dequantization
# ---------------------------------

def dequantize_if_needed(values, detail):
    if np.issubdtype(values.dtype, np.integer):
        scale, zero_point = detail["quantization"]

        return (
            values.astype(np.float32) - zero_point
        ) * scale

    return values.astype(np.float32)


# ---------------------------------
# Health Check API
# ---------------------------------

@app.get("/health")
def health():
    try:
        with _lock:
            load_model()
    except Exception as exc:
        raise HTTPException(status_code=503, detail="V2 model not ready") from exc
    return {
        "status": "ok",
        "model_exists": MODEL_PATH.exists(),
        "model_version": MODEL_VERSION,
        "classes": len(CLASSES)
    }


# ---------------------------------
# AI Disease Prediction API
# ---------------------------------

@app.post("/predict")
async def predict(file: UploadFile = File(...)):

    allowed_types = {
        "image/jpeg",
        "image/png",
        "image/webp"
    }

    if file.content_type not in allowed_types:
        raise HTTPException(
            status_code=415,
            detail="Unsupported image type"
        )

    raw = await file.read(8 * 1024 * 1024 + 1)

    if len(raw) > 8 * 1024 * 1024:
        raise HTTPException(
            status_code=413,
            detail="Image exceeds 8 MB"
        )

    try:
        with _lock:
            interpreter = load_model()

    except RuntimeError as exc:
        raise HTTPException(
            status_code=503,
            detail=str(exc)
        ) from exc

    inputs = interpreter.get_input_details()
    outputs = interpreter.get_output_details()

    image_array = preprocess(raw)

    input_array = quantize_if_needed(
        image_array,
        inputs[0]
    )

    with _lock:
        interpreter.set_tensor(inputs[0]["index"], input_array)
        interpreter.invoke()
        probabilities = interpreter.get_tensor(outputs[0]["index"])

    probabilities = dequantize_if_needed(
        probabilities,
        outputs[0]
    ).flatten()

    if len(probabilities) != len(CLASSES):
        raise HTTPException(
            status_code=500,
            detail="Class count mismatch"
        )

    try:
        result = crop_first_prediction(CLASSES, probabilities)
    except ValueError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    return {**result, "model_version": MODEL_VERSION, "is_demo": False}
