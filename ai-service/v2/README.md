# AgroVision Bangladesh Edition V2 — candidate training

This is an isolated training pipeline. Production classes and model remain untouched.
First target: retain 18 legacy classes, add rice, mango, jackfruit, banana, papaya,
eggplant and chilli as verified data becomes available. Do not label pests or
physical damage as infectious disease.

## Candidate data sources (inspect original files and license before use)
- Rice: https://data.mendeley.com/datasets/86s4jzj2m4/3
- Mango: https://data.mendeley.com/datasets/hxsnvwty3r/1
- Jackfruit: https://data.mendeley.com/datasets/94srbmydkw/2
- Banana: https://data.mendeley.com/datasets/wzshm7ky49/1
- Eggplant and chilli: https://data.mendeley.com/datasets/c93cpkfb5p/1
- Papaya: source pending.
- Legacy dataset: original training/test images or a verified compatible dataset needed.

## Dataset layout
Organize original leaf images under ROOT/train, ROOT/val, ROOT/test, each
containing the same Crop___condition folders. Keep old label names exactly
as in ai-service/classes.json. Map source labels manually and retain provenance
(including license, source, capture group and original filename).
Split by plant/farm/capture session before augmentation. Check near duplicates
manually; prepare.py rejects exact byte duplicates across splits/labels.
The script's minimum counts are sanity checks, not a scientific sample target.
Do not reuse published augmented versions across splits.

## GPU run
From repo root on a Kaggle or Colab GPU session:
    pip install tensorflow pillow numpy scikit-learn ai-edge-litert
    python ai-service/v2/prepare.py /path/to/curated-data /path/to/audit
    python ai-service/v2/train.py /path/to/audit /path/to/candidate
    python ai-service/v2/evaluate_lite.py /path/to/audit /path/to/candidate

Output includes candidate model, classes, actual crop-first test metrics and
per-class report. Do not publish training accuracy as final accuracy.
GPU session and dataset access must be provided separately.

## Release checklist
- Review per-class metrics, legacy class regression and independent field tests.
- Calibrate unknown rejection on held-out known and unknown images; do not
  claim confidence alone detects unknown crops.
- Add verified bilingual knowledge-base records for each new class.
- Update supported crop labels dynamically and model version.
- Verify preprocessing parity, TFLite artifact size, service peak memory and latency
  on an equivalent 512 MB Render instance. Leave headroom; no guarantee from model size.
- Release model, class mapping, backend metadata and evaluation together.
- Keep prior release available for rollback. Never deploy raw training data.
