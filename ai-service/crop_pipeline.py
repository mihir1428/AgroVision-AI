"""Crop-first interpretation of a single joint crop/disease model.
No independent plant classifier is trained or deployed.
"""
from math import isfinite

def crop_first_prediction(classes, probabilities):
    if len(classes) != len(probabilities):
        raise ValueError("Class/probability count mismatch")
    scores = []
    for value in probabilities:
        value = float(value)
        scores.append(max(0.0, value) if isfinite(value) else 0.0)
    total = sum(scores)
    if total <= 0:
        raise ValueError("Model returned no positive class probability")
    scores = [value / total for value in scores]
    groups = {}
    for class_name, score in zip(classes, scores):
        crop = class_name.split("___", 1)[0]
        groups.setdefault(crop, []).append((class_name, score))
    crop_scores = [
        {"crop": crop, "confidence": sum(score for _, score in rows)}
        for crop, rows in groups.items()
    ]
    crop_scores.sort(key=lambda row: row["confidence"], reverse=True)
    selected = crop_scores[0]
    crop_confidence = selected["confidence"]
    candidates = sorted(groups[selected["crop"]], key=lambda pair: pair[1], reverse=True)
    top = [
        {
            "class": key,
            "confidence": score,
            "within_crop_confidence": score / crop_confidence,
        }
        for key, score in candidates[:3]
    ]
    return {
        "predicted_class": top[0]["class"],
        "confidence": top[0]["confidence"],
        "top_predictions": top,
        "crop_pipeline": {
            "method": "joint_class_probability_aggregation",
            "plant_class": selected["crop"],
            "plant_confidence": crop_confidence,
            "disease_confidence": top[0]["within_crop_confidence"],
            "crop_predictions": crop_scores,
            "independent_plant_model": False,
        },
    }
