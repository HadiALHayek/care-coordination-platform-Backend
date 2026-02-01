"""
MRI Segmentation API - FastAPI Service

This service provides MRI brain scan analysis using a deep learning model.
It processes uploaded MRI images and returns segmentation results with detailed metrics.

CAPACITY NOTES:
- Current setup uses a single worker (default Uvicorn configuration)
- Model inference is synchronous and CPU-bound, blocking the event loop
- Each MRI analysis takes approximately 2-30 seconds depending on image size
- Current capacity: ~10-20 concurrent users (limited by synchronous model inference)
- To increase capacity: Use multiple workers (--workers 4) or implement async processing

ARCHITECTURE:
- FastAPI application with single model instance loaded at startup
- Model is shared across all requests (memory efficient)
- Output files are saved to 'outputs/' directory
- Each analysis generates: overlay image, mask, and JSON report
"""

import os
import cv2
import json
import uuid
import time
import asyncio
import numpy as np
from PIL import Image as PILImage
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor

from fastapi import FastAPI, UploadFile, File, HTTPException
from tensorflow.keras.models import load_model

# Image preprocessing constants
# Model expects 240x240 images with 4 channels (repeated grayscale for compatibility)
IMG_HEIGHT   = 240
IMG_WIDTH    = 240
IMG_CHANNELS = 4

# Output directory for analysis results (overlay images, masks, JSON reports)
OUTPUT_DIR   = "outputs"

# Model path - adjust if running from different directory
# Model is loaded once at startup and reused for all requests (memory efficient)
MODEL_PATH   = os.path.join(os.path.dirname(__file__), "models", "unet_brats_binary.keras")
SCHEMA_VERSION = "1.2.0"

# Analysis parameters
# Probability threshold: minimum confidence for positive pixel classification
DEFAULT_PROB_THRESHOLD = 0.45
# Minimum area: remove small noise components (in pixels)
DEFAULT_MIN_AREA_PX    = 150
# Area percentage threshold: minimum % of image area to be considered "positive"
AREA_PERCENT_POS_THRESHOLD = 0.10

# FastAPI application instance
app = FastAPI(title="MRI Segmentation API", version=SCHEMA_VERSION)

# Model loaded at startup for better performance (avoids loading delay on first request)
# PERFORMANCE NOTE: This is a global model instance shared across all requests.
# For production with multiple workers, each worker will load its own model instance.
# Consider using model caching or lazy loading if memory is constrained.
# BOTTLENECK: Model inference is CPU-bound and synchronous, blocking the event loop.
# This limits concurrent request handling. Consider using run_in_executor for async processing.
model = load_model(MODEL_PATH, compile=False)
os.makedirs(OUTPUT_DIR, exist_ok=True)

# Thread pool executor for async model inference
# This allows handling multiple requests concurrently even with a single worker
# CAPACITY IMPROVEMENT: With 4 workers + thread pool, can handle 8-16 concurrent analyses
# Adjust max_workers based on CPU cores (typically 2-4 per worker)
executor = ThreadPoolExecutor(max_workers=4, thread_name_prefix="mri_analysis")

def _now_stamp():
    """
    Generate a timestamp string for file naming.
    Format: YYYYMMDD_HHMMSS
    """
    return datetime.now().strftime("%Y%m%d_%H%M%S")

def _normalize_01(x: np.ndarray) -> np.ndarray:
    """
    Normalize numpy array to [0, 1] range.
    
    This is required for model input preprocessing.
    Normalizes pixel values by dividing by the maximum value.
    
    Args:
        x: Input numpy array (image data)
        
    Returns:
        Normalized array with values in [0, 1] range
    """
    x = x.astype("float32")
    mx = float(np.max(x)) if x.size else 0.0
    if mx > 0:
        x = x / mx
    return x

def _get_image_meta(img_raw: np.ndarray):
    """
    Extract metadata from image array.
    
    Returns image dimensions and data type for logging and validation.
    
    Args:
        img_raw: Raw image numpy array
        
    Returns:
        Dictionary with height, width, channels, and dtype
    """
    if img_raw is None:
        return {"height": None, "width": None, "channels": None, "dtype": None}
    if img_raw.ndim == 2:
        h, w = img_raw.shape
        c = 1
    else:
        h, w, c = img_raw.shape
    return {"height": int(h), "width": int(w), "channels": int(c), "dtype": str(img_raw.dtype)}

def preprocess_external_image_bytes(image_bytes: bytes, target_size=(IMG_HEIGHT, IMG_WIDTH)):
    """
    Preprocess uploaded image for model inference.
    
    This function handles the complete preprocessing pipeline:
    1. Decode image from bytes
    2. Convert to grayscale if needed
    3. Center crop to square (handles rectangular images)
    4. Apply CLAHE (Contrast Limited Adaptive Histogram Equalization) for better contrast
    5. Resize to model input size (240x240)
    6. Normalize to [0, 1] range
    7. Expand dimensions and repeat channels to match model input (4 channels)
    
    PERFORMANCE NOTE: This is CPU-bound and runs synchronously.
    Consider optimizing with parallel processing for batch operations.
    
    Args:
        image_bytes: Raw image file bytes (PNG/JPG)
        target_size: Target image dimensions (default: 240x240)
        
    Returns:
        tuple: (preprocessed_input, resized_gray_image, image_metadata, preprocessing_info)
    """
    # Decode image from bytes
    file_bytes = np.frombuffer(image_bytes, np.uint8)
    img_raw = cv2.imdecode(file_bytes, cv2.IMREAD_UNCHANGED)
    if img_raw is None:
        raise ValueError("Cannot decode image. Please upload a valid PNG/JPG.")

    image_meta = _get_image_meta(img_raw)

    # Convert to grayscale if color image
    if img_raw.ndim == 3:
        img_gray = cv2.cvtColor(img_raw, cv2.COLOR_BGR2GRAY)
    else:
        img_gray = img_raw

    # Center crop to square (handles rectangular images)
    H, W = img_gray.shape
    side = min(H, W)
    y0 = (H - side) // 2
    x0 = (W - side) // 2
    img_crop = img_gray[y0:y0 + side, x0:x0 + side]

    # Apply CLAHE (Contrast Limited Adaptive Histogram Equalization)
    # This improves image contrast and helps with model accuracy
    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
    img_crop = clahe.apply(img_crop)

    # Resize to model input size
    img_resized = cv2.resize(img_crop, target_size, interpolation=cv2.INTER_AREA)
    img_float = _normalize_01(img_resized)

    # Expand dimensions for model input: (H,W) -> (1,H,W,4)
    # Model expects 4 channels (originally for multi-modal MRI: T1, T1ce, T2, FLAIR)
    # We repeat the grayscale channel 4 times for compatibility
    img_float = np.expand_dims(img_float, axis=-1)            # (H,W,1)
    img_4ch = np.repeat(img_float, IMG_CHANNELS, axis=-1)     # (H,W,4)
    img_input = np.expand_dims(img_4ch, axis=0)               # (1,H,W,4)

    preprocess_info = {
        "target_size": [int(target_size[0]), int(target_size[1])],
        "grayscale": True,
        "center_crop_square": True,
        "clahe": {"clipLimit": 2.0, "tileGridSize": [8, 8]},
        "channel_repeat_to": IMG_CHANNELS,
        "note": "Channels are repeated to match model input shape; this does not recreate true MRI modalities."
    }

    return img_input, img_resized, image_meta, preprocess_info

def binarize_prediction(prob2d: np.ndarray, threshold: float) -> np.ndarray:
    """
    Convert probability map to binary mask using threshold.
    
    Pixels with probability >= threshold are classified as positive (1),
    others as negative (0).
    
    Args:
        prob2d: 2D probability array from model output
        threshold: Probability threshold (default: 0.45)
        
    Returns:
        Binary mask (0 or 1) as uint8 array
    """
    prob2d = np.clip(prob2d.astype("float32"), 0.0, 1.0)
    return (prob2d >= threshold).astype("uint8")

def remove_small_components(mask: np.ndarray, min_area_px: int = DEFAULT_MIN_AREA_PX) -> np.ndarray:
    """
    Remove small connected components from mask (noise filtering).
    
    Uses connected component analysis to identify and remove small regions
    that are likely noise rather than actual findings.
    
    Args:
        mask: Binary mask (0 or 1)
        min_area_px: Minimum area in pixels to keep a component (default: 150)
        
    Returns:
        Cleaned binary mask with small components removed
    """
    mask_u8 = mask.astype("uint8")
    if mask_u8.sum() == 0:
        return mask_u8

    # Find all connected components
    num_labels, labels, stats, _ = cv2.connectedComponentsWithStats(mask_u8, connectivity=8)
    out = np.zeros_like(mask_u8)
    
    # Keep only components larger than min_area_px
    for lab in range(1, num_labels):
        area = int(stats[lab, cv2.CC_STAT_AREA])
        if area >= int(min_area_px):
            out[labels == lab] = 1
    return out

def percentiles_on_positive(prob: np.ndarray, mask: np.ndarray, ps=(50, 90, 95, 99)):
    vals = prob[mask.astype(bool)]
    if vals.size == 0:
        return {f"p{p}": None for p in ps}
    pr = np.percentile(vals, ps)
    return {f"p{p}": float(round(v, 6)) for p, v in zip(ps, pr)}

def shape_features(mask: np.ndarray):
    if mask.sum() == 0:
        return {"perimeter_px": None, "equivalent_diameter_px": None, "compactness": None}
    mask_u8 = (mask.astype("uint8") * 255)
    contours, _ = cv2.findContours(mask_u8, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        return {"perimeter_px": None, "equivalent_diameter_px": None, "compactness": None}
    c = max(contours, key=cv2.contourArea)
    area = float(cv2.contourArea(c))
    perim = float(cv2.arcLength(c, True))
    eq_d = float(np.sqrt(4 * area / np.pi)) if area > 0 else 0.0
    comp = float((4 * np.pi * area) / (perim**2)) if perim > 0 else None
    return {
        "perimeter_px": round(perim, 6),
        "equivalent_diameter_px": round(eq_d, 6),
        "compactness": round(comp, 6) if comp is not None else None
    }

def compute_largest_component(mask: np.ndarray):
    mask_u8 = mask.astype("uint8")
    if mask_u8.sum() == 0:
        return None, {"largest_component_pixels": 0, "largest_component_bbox_xyxy": None, "largest_component_centroid_xy": None}

    num_labels, labels, stats, centroids = cv2.connectedComponentsWithStats(mask_u8, connectivity=8)
    if num_labels <= 1:
        return None, {"largest_component_pixels": 0, "largest_component_bbox_xyxy": None, "largest_component_centroid_xy": None}

    best_lab = 1
    best_area = int(stats[1, cv2.CC_STAT_AREA])
    for lab in range(2, num_labels):
        area = int(stats[lab, cv2.CC_STAT_AREA])
        if area > best_area:
            best_area = area
            best_lab = lab

    x = int(stats[best_lab, cv2.CC_STAT_LEFT])
    y = int(stats[best_lab, cv2.CC_STAT_TOP])
    w = int(stats[best_lab, cv2.CC_STAT_WIDTH])
    h = int(stats[best_lab, cv2.CC_STAT_HEIGHT])
    bbox = [x, y, x + w - 1, y + h - 1]

    cx, cy = centroids[best_lab]
    centroid = [round(float(cx), 3), round(float(cy), 3)]

    largest_mask = (labels == best_lab).astype("uint8")
    return largest_mask, {"largest_component_pixels": best_area, "largest_component_bbox_xyxy": bbox, "largest_component_centroid_xy": centroid}

def compute_mask_metrics(mask: np.ndarray, prob: np.ndarray) -> dict:
    H, W = mask.shape
    total_px = int(H * W)
    pos_px = int(mask.sum())
    area_ratio = (pos_px / total_px) if total_px else 0.0
    area_percent = float(area_ratio * 100.0)

    mean_prob_all = float(np.mean(prob))
    max_prob_all  = float(np.max(prob))
    std_prob_all  = float(np.std(prob))

    metrics = {
        "has_positive_region": bool(pos_px > 0),
        "positive_pixels": pos_px,
        "area_ratio": float(area_ratio),
        "area_percent": float(round(area_percent, 6)),
        "mean_prob_all": float(round(mean_prob_all, 6)),
        "max_prob_all": float(round(max_prob_all, 6)),
        "std_prob_all": float(round(std_prob_all, 6)),
    }

    if pos_px == 0:
        metrics.update({
            "centroid_xy": None, "bbox_xyxy": None, "connected_components": 0,
            "mean_prob_on_positive": None, "max_prob_on_positive": None,
            "bbox_area_px": None, "bbox_fill_ratio": None,
            "confidence_percentiles_on_positive": percentiles_on_positive(prob, mask),
            **shape_features(mask),
            "confidence_gap_mean_pos_minus_all": None
        })
        return metrics

    ys, xs = np.where(mask > 0)
    cx = float(xs.mean()); cy = float(ys.mean())
    x_min, x_max = int(xs.min()), int(xs.max())
    y_min, y_max = int(ys.min()), int(ys.max())

    num_labels, labels = cv2.connectedComponents(mask.astype("uint8"))
    comp_count = int(max(num_labels - 1, 0))

    prob_pos = prob[mask.astype(bool)]
    mean_prob_pos = float(np.mean(prob_pos))
    max_prob_pos  = float(np.max(prob_pos))

    bbox_w = (x_max - x_min + 1)
    bbox_h = (y_max - y_min + 1)
    bbox_area = int(bbox_w * bbox_h)
    fill_ratio = float(pos_px / bbox_area) if bbox_area > 0 else None

    metrics.update({
        "centroid_xy": [round(cx, 3), round(cy, 3)],
        "bbox_xyxy": [x_min, y_min, x_max, y_max],
        "connected_components": comp_count,
        "mean_prob_on_positive": float(round(mean_prob_pos, 6)),
        "max_prob_on_positive": float(round(max_prob_pos, 6)),
        "bbox_area_px": bbox_area,
        "bbox_fill_ratio": float(round(fill_ratio, 6)) if fill_ratio is not None else None,
        "confidence_percentiles_on_positive": percentiles_on_positive(prob, mask),
        **shape_features(mask),
        "confidence_gap_mean_pos_minus_all": float(round(mean_prob_pos - mean_prob_all, 6))
    })
    return metrics

def estimate_region_hint_ui(mask: np.ndarray):
    H, W = mask.shape
    ys, xs = np.where(mask > 0)
    if xs.size == 0:
        return {"region_hint": "No positive region", "side_hint": None}
    cx, cy = xs.mean(), ys.mean()
    vertical = "Upper" if cy < H/2 else "Lower"
    side = "Left" if cx < W/2 else "Right"
    return {"region_hint": f"{vertical}-{side}", "side_hint": side}

def estimate_reliability(image_meta: dict, preprocess_info: dict):
    flags = []
    channels = image_meta.get("channels", None)
    dtype = str(image_meta.get("dtype", "")).lower()

    reliability_label = "medium"
    reliability_score = 0.60

    if channels in (3, 4) and "uint8" in dtype:
        reliability_label = "low"
        reliability_score = 0.30
        flags.append("input_likely_photo_or_screenshot")

    if preprocess_info.get("channel_repeat_to", None) == 4:
        flags.append("channels_repeated_not_true_modalities")

    return {"reliability_label": reliability_label, "reliability_score": reliability_score, "flags": flags}

def save_overlay(gray_img: np.ndarray, mask: np.ndarray, output_path: str, alpha=0.6):
    """
    Save overlay image showing segmentation mask over original image.
    
    Creates a visualization where the segmentation mask is overlaid on the
    grayscale MRI image with transparency. Used for visual inspection of results.
    
    PERFORMANCE: Uses PIL instead of matplotlib for faster image saving.
    
    Args:
        gray_img: Grayscale MRI image
        mask: Binary segmentation mask
        output_path: Path to save the overlay image
        alpha: Transparency factor for overlay (default: 0.6)
    """
    gray_norm = _normalize_01(gray_img)
    overlay = np.stack([gray_norm]*3, axis=-1)
    overlay[:, :, 0] = np.clip(overlay[:, :, 0] + (mask.astype("float32") * alpha), 0, 1)
    
    # Convert to uint8 and save with PIL (much faster than matplotlib)
    overlay_uint8 = (overlay * 255).astype(np.uint8)
    pil_image = PILImage.fromarray(overlay_uint8)
    pil_image.save(output_path, format='PNG', optimize=True)
    return output_path

def save_mask_png(mask: np.ndarray, output_path: str):
    """
    Save binary mask as PNG file.
    
    Saves the segmentation mask as a PNG image for further analysis or visualization.
    Uses optimized compression settings for balance between file size and save speed.
    
    Args:
        mask: Binary mask array (0 or 1)
        output_path: Path to save the mask image
    """
    # Use PNG compression level 6 (balance between speed and file size)
    cv2.imwrite(output_path, (mask.astype("uint8") * 255), [cv2.IMWRITE_PNG_COMPRESSION, 6])
    return output_path

def save_report_json(report: dict, output_dir: str, base_name: str):
    """
    Save analysis report as JSON file.
    
    Persists the complete analysis results to disk for later retrieval or auditing.
    Uses optimized JSON settings (indent=2) for balance between readability and file size.
    
    Args:
        report: Complete analysis report dictionary
        output_dir: Directory to save the JSON file
        base_name: Base filename (without extension)
        
    Returns:
        Path to saved JSON file
    """
    json_path = os.path.join(output_dir, f"{base_name}_report.json")
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2, separators=(',', ': '))
    return json_path

def analyze_image_bytes(image_bytes: bytes, filename: str, prob_threshold: float, min_area_px: int):
    """
    Main analysis function: processes MRI image and generates segmentation report.
    
    This is the core function that orchestrates the entire analysis pipeline:
    1. Preprocess image
    2. Run model inference (BOTTLENECK: CPU-bound, synchronous)
    3. Post-process predictions (binarization, noise removal)
    4. Compute metrics and statistics
    5. Generate output files (overlay, mask, JSON report)
    
    PERFORMANCE NOTES:
    - Model inference is the main bottleneck (~2-30 seconds depending on hardware)
    - This function runs synchronously, blocking the event loop
    - For better concurrency, consider using run_in_executor with a thread pool
    - Current capacity: ~1-2 concurrent analyses per worker
    
    Args:
        image_bytes: Raw image file bytes
        filename: Original filename (for logging)
        prob_threshold: Probability threshold for binarization
        min_area_px: Minimum area for connected components
        
    Returns:
        Dictionary containing complete analysis report
    """
    t0 = time.time()

    # Step 1: Preprocess image
    img_input, gray_img, image_meta, preprocess_info = preprocess_external_image_bytes(image_bytes)

    # Step 2: Model inference (MAIN BOTTLENECK)
    # PERFORMANCE: This is CPU-bound and blocks the event loop.
    # For production, consider using run_in_executor to run in a thread pool.
    # Use batch_size=1 explicitly and disable verbose for better performance
    # Consider using model.predict_on_batch for single predictions (slightly faster)
    prob = model.predict(img_input, verbose=0, batch_size=1)[0, :, :, 0]
    prob = np.clip(prob.astype("float32"), 0.0, 1.0)

    mask = binarize_prediction(prob, prob_threshold)
    mask_clean = remove_small_components(mask, min_area_px=min_area_px)

    largest_mask, largest_stats = compute_largest_component(mask_clean)

    metrics_all = compute_mask_metrics(mask_clean, prob)
    metrics_largest = compute_mask_metrics(largest_mask, prob) if largest_mask is not None else compute_mask_metrics(np.zeros_like(mask_clean), prob)

    region_hint = estimate_region_hint_ui(largest_mask if largest_mask is not None else mask_clean)
    reliability = estimate_reliability(image_meta, preprocess_info)

    base = os.path.splitext(os.path.basename(filename))[0]
    stamp = _now_stamp()
    base_name = f"{base}_{stamp}_{uuid.uuid4().hex[:8]}"

    overlay_path = os.path.join(OUTPUT_DIR, f"{base_name}_overlay.png")
    mask_path    = os.path.join(OUTPUT_DIR, f"{base_name}_mask.png")

    save_overlay(gray_img, mask_clean, overlay_path, alpha=0.6)
    save_mask_png(mask_clean, mask_path)

    runtime_ms = int((time.time() - t0) * 1000)

    # model-positive based on largest area%
    model_positive = bool(metrics_largest.get("area_percent", 0.0) >= AREA_PERCENT_POS_THRESHOLD)

    # final decision
    if reliability["reliability_label"] == "low" and model_positive:
        final_label = "needs_review"
        final_reason = "Model output positive, but input reliability is low (photo/screenshot or non-modal input)."
    else:
        final_label = "positive" if model_positive else "negative"
        final_reason = "Largest-component area rule applied."

    report = {
        "schema_version": SCHEMA_VERSION,
        "report_id": str(uuid.uuid4()),
        "created_at": datetime.now().isoformat(timespec="seconds"),

        "input": {
            "file_name": filename,
            "image_meta": image_meta,
            "preprocess": preprocess_info
        },

        "model": {
            "model_path": MODEL_PATH,
            "task": "binary segmentation (model-output mask)",
            "threshold_prob": float(prob_threshold)
        },

        "reliability": reliability,

        "decision": {
            "label": final_label,
            "reason": final_reason,
            "model_positive": model_positive,
            "rules": {
                "area_percent_threshold": float(AREA_PERCENT_POS_THRESHOLD),
                "min_component_area_px": int(min_area_px),
                "prob_threshold": float(prob_threshold),
                "decision_based_on": "largest_connected_component"
            }
        },

        "output": {
            "has_positive_region": bool(metrics_all.get("has_positive_region", False)),
            "region_hint_ui": region_hint,
            "artifacts": {
                "overlay_png": overlay_path,
                "mask_png": mask_path,
                "report_json": None
            }
        },

        "metrics": {
            "all_components": metrics_all,
            "largest_component": {
                **largest_stats,
                "area_percent": float(round(metrics_largest.get("area_percent", 0.0), 6)),
                "mean_prob_on_positive": metrics_largest.get("mean_prob_on_positive", None),
                "bbox_xyxy": metrics_largest.get("bbox_xyxy", None),
                "centroid_xy": metrics_largest.get("centroid_xy", None),
                "connected_components": metrics_largest.get("connected_components", None),
                "bbox_fill_ratio": metrics_largest.get("bbox_fill_ratio", None),
                "compactness": metrics_largest.get("compactness", None),
                "equivalent_diameter_px": metrics_largest.get("equivalent_diameter_px", None),
            }
        },

        "runtime": {"analysis_time_ms": int(runtime_ms)},

        "disclaimer": (
            "This output is generated by an AI model for research/engineering use. "
            "It is NOT a medical diagnosis and must NOT be used alone for clinical decisions."
        ),

        "warnings": [
            "If the model was trained on multi-modal MRI (e.g., BraTS T1/T1ce/T2/FLAIR), "
            "feeding a single JPG/PNG grayscale image can reduce reliability."
        ]
    }

    json_path = save_report_json(report, OUTPUT_DIR, base_name)
    report["output"]["artifacts"]["report_json"] = json_path

    return report

@app.get("/")
def health():
    """
    Health check endpoint.
    
    Used by monitoring systems and the Django backend to verify service availability.
    Returns basic service information and schema version.
    
    Returns:
        Dictionary with service status and version information
    """
    return {"status": "ok", "service": "mri-segmentation", "schema_version": SCHEMA_VERSION}

@app.post("/analyze")
async def analyze(file: UploadFile = File(...), threshold: float = DEFAULT_PROB_THRESHOLD, min_area_px: int = DEFAULT_MIN_AREA_PX):
    """
    Analyze MRI scan image endpoint.
    
    This endpoint accepts an uploaded MRI image and returns a detailed analysis report
    including segmentation results, metrics, and output files.
    
    CAPACITY NOTES:
    - Current implementation: Synchronous model inference blocks the event loop
    - Each analysis takes ~2-30 seconds (CPU-bound)
    - Current capacity: ~10-20 concurrent users (limited by single worker + sync processing)
    - To increase capacity:
      1. Use multiple workers: uvicorn --workers 4
      2. Implement async processing: Use run_in_executor with thread pool
      3. Use GPU acceleration (if available)
    
    Args:
        file: Uploaded MRI image file (PNG/JPG)
        threshold: Probability threshold for segmentation (default: 0.45)
        min_area_px: Minimum area in pixels for connected components (default: 150)
        
    Returns:
        JSON report with analysis results, metrics, and file paths
        
    Raises:
        HTTPException: 400 for invalid input, 500 for server errors
    """
    try:
        # Read uploaded file
        image_bytes = await file.read()
        if not image_bytes:
            raise HTTPException(status_code=400, detail="Empty file.")

        # ASYNC PROCESSING: Run model inference in thread pool to avoid blocking event loop
        # This allows handling multiple requests concurrently (2-4x capacity improvement)
        # The thread pool executor runs CPU-bound model inference in separate threads
        loop = asyncio.get_event_loop()
        report = await loop.run_in_executor(
            executor,
            analyze_image_bytes,
            image_bytes,
            file.filename,
            threshold,
            min_area_px
        )
        return report

    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Server error: {str(e)}")
