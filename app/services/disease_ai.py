"""Backend-only YOLO11m plant disease inference, image validation, and quality analysis."""

from __future__ import annotations

import io
import json
import os
import threading
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, UnidentifiedImageError
from werkzeug.datastructures import FileStorage

try:
    import cv2  # type: ignore[import-not-found]
except ImportError:
    cv2 = None

_MODEL_LOCK = threading.Lock()
_MODEL_INSTANCE: Any = None
_MODEL_PATH_LOADED: str | None = None
_CLASS_MAP_LOADED: dict[str, str] | None = None


@dataclass
class ImageValidationResult:
    valid: bool
    error_message: str | None = None
    width: int = 0
    height: int = 0
    quality_status: str = "ok"
    quality_notes: list[str] | None = None


def _load_class_map(class_map_path: str) -> dict[str, str]:
    if not class_map_path:
        return {}
    path = Path(class_map_path)
    if not path.is_file():
        return {}
    with path.open("r", encoding="utf-8") as fh:
        data = json.load(fh)
    return {str(k): str(v) for k, v in data.items()}


def get_yolo_model(model_path: str, class_map_path: str = "") -> tuple[Any, dict[str, str]]:
    """Load YOLO11m weights once per process/worker in a thread-safe singleton."""
    global _MODEL_INSTANCE, _MODEL_PATH_LOADED, _CLASS_MAP_LOADED

    if not model_path or not Path(model_path).is_file():
        return None, {}

    with _MODEL_LOCK:
        if _MODEL_INSTANCE is not None and _MODEL_PATH_LOADED == model_path:
            return _MODEL_INSTANCE, _CLASS_MAP_LOADED or {}

        from ultralytics import YOLO

        model = YOLO(model_path)
        _MODEL_INSTANCE = model
        _MODEL_PATH_LOADED = model_path
        _CLASS_MAP_LOADED = _load_class_map(class_map_path)
        return _MODEL_INSTANCE, _CLASS_MAP_LOADED


def validate_and_assess_image(
    file_storage: FileStorage | None,
    allowed_extensions: set[str],
    max_bytes: int,
) -> tuple[ImageValidationResult, bytes | None]:
    """Validate uploaded image extension, size, readability, and visual quality."""
    if not file_storage or not file_storage.filename:
        return ImageValidationResult(False, "Please select an image file to upload.", quality_status="rejected"), None

    ext = file_storage.filename.rsplit(".", 1)[-1].lower() if "." in file_storage.filename else ""
    if ext not in allowed_extensions:
        return (
            ImageValidationResult(
                False,
                f"Unsupported file format '.{ext}'. Allowed: JPG, JPEG, PNG, WEBP.",
                quality_status="rejected",
            ),
            None,
        )

    raw_bytes = file_storage.read()
    if not raw_bytes:
        return ImageValidationResult(False, "Uploaded file is empty.", quality_status="rejected"), None

    if len(raw_bytes) > max_bytes:
        max_mb = max_bytes // (1024 * 1024)
        return (
            ImageValidationResult(False, f"Image exceeds maximum allowed size of {max_mb} MB.", quality_status="rejected"),
            None,
        )

    try:
        with Image.open(io.BytesIO(raw_bytes)) as img:
            img.verify()
        with Image.open(io.BytesIO(raw_bytes)) as img:
            rgb_img = img.convert("RGB")
            width, height = rgb_img.size
            np_img = np.array(rgb_img)
    except (UnidentifiedImageError, OSError, ValueError):
        return (
            ImageValidationResult(False, "The uploaded file is corrupt or unreadable as an image.", quality_status="rejected"),
            None,
        )

    if width < 64 or height < 64:
        return (
            ImageValidationResult(
                False,
                "Image resolution is too small (minimum 64x64 pixels required).",
                width=width,
                height=height,
                quality_status="rejected",
            ),
            None,
        )

    notes: list[str] = []
    if cv2 is not None:
        gray = cv2.cvtColor(np_img, cv2.COLOR_RGB2GRAY)
        blur_score = float(cv2.Laplacian(gray, cv2.CV_64F).var())
        brightness = float(np.mean(gray))
    else:
        gray = np.asarray(rgb_img.convert("L"), dtype=np.float64)
        padded = np.pad(gray, 1, mode="edge")
        lap = (
            padded[:-2, 1:-1]
            + padded[2:, 1:-1]
            + padded[1:-1, :-2]
            + padded[1:-1, 2:]
            - 4.0 * gray
        )
        blur_score = float(np.var(lap))
        brightness = float(np.mean(gray))

    if blur_score < 35.0:
        notes.append("Photo appears blurry; hold the camera steady and refocus on the leaf.")
    if brightness < 45.0:
        notes.append("Photo is too dark; capture in brighter natural daylight.")
    elif brightness > 230.0:
        notes.append("Photo is overexposed; avoid harsh direct glare on the leaf.")
    if width < 224 or height < 224:
        notes.append("Low resolution image; closer framing around the affected leaf improves screening.")

    quality_status = "warning" if notes else "ok"
    return (
        ImageValidationResult(
            valid=True,
            width=width,
            height=height,
            quality_status=quality_status,
            quality_notes=notes,
        ),
        raw_bytes,
    )


def save_uploaded_image(raw_bytes: bytes, upload_folder: str, original_filename: str) -> str:
    os.makedirs(upload_folder, exist_ok=True)
    ext = original_filename.rsplit(".", 1)[-1].lower() if "." in original_filename else "jpg"
    if ext not in {"jpg", "jpeg", "png", "webp"}:
        ext = "jpg"
    safe_name = f"{uuid.uuid4().hex}.{ext}"
    (Path(upload_folder) / safe_name).write_bytes(raw_bytes)
    return safe_name


def normalize_class_label(raw_label: str) -> str:
    return raw_label.strip().replace("___", "_").replace(" ", "_").lower()


def _format_candidates_result(
    candidates: list[dict[str, Any]],
    confidence_threshold: float,
    uncertain_threshold: float,
    inference_mode: str = "yolo11m",
) -> dict[str, Any]:
    """Normalize candidate predictions into identified/uncertain response payload."""
    if not candidates:
        return {
            "ok": True,
            "inference_mode": inference_mode,
            "is_demo": False,
            "status": "uncertain",
            "predicted_class": None,
            "display_label": "Uncertain / Unknown",
            "confidence": 0.0,
            "top_predictions": [],
            "uncertain_reason": "No recognizable plant disease pattern detected in this image.",
        }

    top1 = candidates[0]
    top2_conf = candidates[1]["confidence"] if len(candidates) > 1 else 0.0
    margin = top1["confidence"] - top2_conf
    is_uncertain = (
        top1["confidence"] < uncertain_threshold
        or (len(candidates) > 1 and top1["confidence"] < confidence_threshold and margin < 0.15)
        or top1["class_key"] in {"uncertain", "unknown", ""}
    )

    if is_uncertain:
        return {
            "ok": True,
            "inference_mode": inference_mode,
            "is_demo": False,
            "status": "uncertain",
            "predicted_class": None if top1["class_key"] in {"uncertain", "unknown", ""} else top1["class_key"],
            "display_label": "Uncertain / Low-Confidence Screening",
            "confidence": top1["confidence"],
            "top_predictions": candidates[:3],
            "uncertain_reason": "Prediction confidence is too low to reliably identify a condition.",
        }

    return {
        "ok": True,
        "inference_mode": inference_mode,
        "is_demo": False,
        "status": "identified",
        "predicted_class": top1["class_key"],
        "display_label": top1["label"],
        "confidence": top1["confidence"],
        "top_predictions": candidates[:3],
        "uncertain_reason": None,
    }


def _parse_gradio_sse_payload(sse_text: str) -> dict[str, Any] | None:
    """Extract the JSON object from Gradio 5 SSE `event: complete\\ndata: [...]` output."""
    import json as _json

    data_line = None
    for line in sse_text.splitlines():
        if line.startswith("data:"):
            data_line = line[5:].strip()
    if not data_line:
        return None
    try:
        parsed = _json.loads(data_line)
        if isinstance(parsed, list) and parsed and isinstance(parsed[0], dict):
            return parsed[0]
        if isinstance(parsed, dict):
            return parsed
    except ValueError:
        return None
    return None


def _run_remote_yolo_inference(
    raw_bytes: bytes,
    remote_url: str,
    remote_token: str = "",
    class_map_path: str = "",
    confidence_threshold: float = 0.55,
    uncertain_threshold: float = 0.35,
) -> dict[str, Any]:
    """Call hosted Hugging Face (Gradio 5 or FastAPI /predict) YOLO inference endpoint."""
    import base64
    import requests

    base_url = remote_url.strip().rstrip("/")
    headers: dict[str, str] = {}
    if remote_token:
        headers["X-API-Token"] = remote_token
        headers["Authorization"] = f"Bearer {remote_token}"

    data: dict[str, Any] | None = None

    # 1. Gradio 5 Space API (when URL does not explicitly target /predict)
    if not base_url.endswith("/predict"):
        try:
            b64_img = base64.b64encode(raw_bytes).decode("ascii")
            call_resp = requests.post(
                f"{base_url}/gradio_api/call/predict_disease",
                json={"data": [{"url": f"data:image/jpeg;base64,{b64_img}"}]},
                headers=headers,
                timeout=25,
            )
            if call_resp.status_code == 200:
                event_id = (call_resp.json() or {}).get("event_id")
                if event_id:
                    res_resp = requests.get(
                        f"{base_url}/gradio_api/call/predict_disease/{event_id}",
                        headers=headers,
                        timeout=25,
                    )
                    res_resp.raise_for_status()
                    data = _parse_gradio_sse_payload(res_resp.text)
        except requests.RequestException:
            data = None
        except ValueError:
            data = None

    # 2. FastAPI /predict fallback (or explicit /predict URL)
    if data is None:
        endpoint = base_url if base_url.endswith("/predict") else f"{base_url}/predict"
        try:
            resp = requests.post(
                endpoint,
                files={"file": ("leaf.jpg", raw_bytes, "image/jpeg")},
                headers=headers,
                timeout=25,
            )
            resp.raise_for_status()
            data = resp.json()
        except requests.RequestException as exc:
            return {
                "ok": False,
                "error": f"Remote plant disease AI service is temporarily unreachable ({type(exc).__name__}).",
            }
        except ValueError:
            return {
                "ok": False,
                "error": "Remote plant disease AI service returned an invalid response.",
            }

    class_map = _load_class_map(class_map_path)
    candidates: list[dict[str, Any]] = []

    def _norm_conf(val: Any) -> float:
        c = float(val or 0.0)
        if c > 1.0:
            c = c / 100.0
        return round(max(0.0, min(1.0, c)), 4)

    raw_list = data.get("top_predictions") or data.get("top_5_predictions")
    if isinstance(raw_list, list) and raw_list:
        for item in raw_list[:5]:
            raw_name = str(item.get("class_key") or item.get("disease") or item.get("label") or "").strip()
            if not raw_name:
                continue
            mapped = class_map.get(raw_name) or raw_name
            candidates.append(
                {
                    "class_key": normalize_class_label(mapped),
                    "label": mapped.replace("___", " — ").replace("_", " ").title(),
                    "confidence": _norm_conf(item.get("confidence")),
                }
            )
    elif data.get("predicted_class") is not None:
        raw_name = str(data.get("predicted_class") or "").strip()
        mapped = class_map.get(raw_name) or raw_name
        candidates.append(
            {
                "class_key": normalize_class_label(mapped),
                "label": mapped.replace("___", " — ").replace("_", " ").title(),
                "confidence": _norm_conf(data.get("confidence")),
            }
        )

    return _format_candidates_result(candidates, confidence_threshold, uncertain_threshold, inference_mode="yolo_remote")


def run_plant_disease_inference(
    raw_bytes: bytes,
    model_path: str,
    class_map_path: str = "",
    confidence_threshold: float = 0.55,
    uncertain_threshold: float = 0.35,
    demo_mode: bool = False,
    remote_url: str = "",
    remote_token: str = "",
) -> dict[str, Any]:
    """Run backend YOLO11m inference (local .pt or remote Hugging Face endpoint)."""
    if demo_mode and (not model_path or not Path(model_path).is_file()) and not remote_url:
        return {
            "ok": True,
            "inference_mode": "demo",
            "is_demo": True,
            "status": "demo",
            "predicted_class": "tomato_early_blight",
            "display_label": "Tomato — Early Blight (Demo Data)",
            "confidence": 0.87,
            "top_predictions": [
                {"class_key": "tomato_early_blight", "label": "Tomato — Early Blight", "confidence": 0.87},
                {"class_key": "tomato_late_blight", "label": "Tomato — Late Blight", "confidence": 0.08},
                {"class_key": "healthy_leaf", "label": "Healthy Leaf", "confidence": 0.05},
            ],
            "uncertain_reason": None,
        }

    if remote_url and (not model_path or not Path(model_path).is_file()):
        return _run_remote_yolo_inference(
            raw_bytes=raw_bytes,
            remote_url=remote_url,
            remote_token=remote_token,
            class_map_path=class_map_path,
            confidence_threshold=confidence_threshold,
            uncertain_threshold=uncertain_threshold,
        )

    try:
        model, class_map = get_yolo_model(model_path, class_map_path)
    except (OSError, ImportError) as exc:
        return {
            "ok": False,
            "error": f"PyTorch / YOLO runtime could not be loaded on this host ({exc}). Check your Python environment and system policies.",
        }

    if model is None:
        return {
            "ok": False,
            "error": "YOLO11m model weights are not configured on this server (YOLO_MODEL_PATH or YOLO_REMOTE_URL).",
        }

    with Image.open(io.BytesIO(raw_bytes)) as img:
        rgb_img = img.convert("RGB")

    results = model.predict(source=rgb_img, verbose=False)
    if not results:
        return {
            "ok": True,
            "inference_mode": "yolo11m",
            "is_demo": False,
            "status": "uncertain",
            "predicted_class": None,
            "display_label": "Uncertain / Unknown",
            "confidence": 0.0,
            "top_predictions": [],
            "uncertain_reason": "Model returned no classification predictions.",
        }

    res = results[0]
    names = getattr(res, "names", None) or getattr(model, "names", {}) or {}
    candidates: list[dict[str, Any]] = []

    if getattr(res, "probs", None) is not None:
        top_indices = list(res.probs.top5)
        top_confs = [float(x) for x in res.probs.top5conf.tolist()]
        for idx, conf in zip(top_indices, top_confs):
            raw_name = class_map.get(str(idx)) or str(names.get(int(idx), f"class_{idx}"))
            candidates.append(
                {
                    "class_key": normalize_class_label(raw_name),
                    "label": raw_name.replace("___", " — ").replace("_", " ").title(),
                    "confidence": round(conf, 4),
                }
            )
    elif getattr(res, "boxes", None) is not None and len(res.boxes) > 0:
        confs = res.boxes.conf.tolist()
        clss = res.boxes.cls.tolist()
        paired = sorted(zip(clss, confs), key=lambda item: item[1], reverse=True)[:5]
        for cls_id, conf in paired:
            idx = int(cls_id)
            raw_name = class_map.get(str(idx)) or str(names.get(idx, f"class_{idx}"))
            candidates.append(
                {
                    "class_key": normalize_class_label(raw_name),
                    "label": raw_name.replace("___", " — ").replace("_", " ").title(),
                    "confidence": round(float(conf), 4),
                }
            )

    if not candidates:
        return {
            "ok": True,
            "inference_mode": "yolo11m",
            "is_demo": False,
            "status": "uncertain",
            "predicted_class": None,
            "display_label": "Uncertain / Unknown",
            "confidence": 0.0,
            "top_predictions": [],
            "uncertain_reason": "No recognizable plant disease pattern detected in this image.",
        }

    top1 = candidates[0]
    top2_conf = candidates[1]["confidence"] if len(candidates) > 1 else 0.0
    margin = top1["confidence"] - top2_conf
    is_uncertain = (
        top1["confidence"] < uncertain_threshold
        or (top1["confidence"] < confidence_threshold and margin < 0.15)
    )

    if is_uncertain:
        return {
            "ok": True,
            "inference_mode": "yolo11m",
            "is_demo": False,
            "status": "uncertain",
            "predicted_class": top1["class_key"],
            "display_label": "Uncertain / Low-Confidence Screening",
            "confidence": top1["confidence"],
            "top_predictions": candidates[:3],
            "uncertain_reason": "Prediction confidence is too low to reliably identify a condition.",
        }

    return {
        "ok": True,
        "inference_mode": "yolo11m",
        "is_demo": False,
        "status": "identified",
        "predicted_class": top1["class_key"],
        "display_label": top1["label"],
        "confidence": top1["confidence"],
        "top_predictions": candidates[:3],
        "uncertain_reason": None,
    }

