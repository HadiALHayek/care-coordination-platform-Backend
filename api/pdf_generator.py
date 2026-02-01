from reportlab.platypus import SimpleDocTemplate, Paragraph, Image, Spacer
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.lib.pagesizes import letter
from django.core.files.base import ContentFile
from django.conf import settings
from io import BytesIO
import os
from PIL import Image as PILImage

def generate_brain_scan_pdf(scan, ai_report):
    buffer = BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=letter)
    styles = getSampleStyleSheet()

    content = [
        Paragraph("<b>Brain MRI AI Analysis Report</b>", styles["Title"]),
        Spacer(1, 0.2*inch),
        Paragraph(f"Patient: {scan.patient.full_name}", styles["Normal"]),
        Paragraph(f"Scan ID: {scan.id}", styles["Normal"]),
        Paragraph(f"Scan Type: {scan.scan_type}", styles["Normal"]),
        Spacer(1, 0.2*inch),
        Paragraph(f"AI Decision: <b>{scan.ai_result}</b>", styles["Normal"]),
        Paragraph(f"Confidence Score: {scan.ai_confidence}", styles["Normal"]),
    ]

    # Safely access nested dictionary keys with error handling
    try:
        area_percent = ai_report.get('metrics', {}).get('largest_component', {}).get('area_percent', 'N/A')
        content.append(Paragraph(f"Detected Area (%): {area_percent}", styles["Normal"]))
    except (KeyError, TypeError):
        content.append(Paragraph("Detected Area (%): N/A", styles["Normal"]))

    try:
        region_hint = ai_report.get('output', {}).get('region_hint_ui', {}).get('region_hint', 'N/A')
        content.append(Paragraph(f"Region Hint: {region_hint}", styles["Normal"]))
    except (KeyError, TypeError):
        content.append(Paragraph("Region Hint: N/A", styles["Normal"]))

    # Add decision reason if available
    try:
        decision_reason = ai_report.get('decision', {}).get('reason', '')
        if decision_reason:
            content.append(Paragraph(f"Decision Reason: {decision_reason}", styles["Normal"]))
    except (KeyError, TypeError):
        pass

    content.append(Spacer(1, 0.3*inch))

    # Helper function to resolve image path
    def resolve_image_path(path):
        """Try to resolve image path - check absolute, then relative to BASE_DIR"""
        if not path:
            return None
        # Try absolute path first
        if os.path.isabs(path) and os.path.exists(path):
            return path
        # Try relative to BASE_DIR
        base_dir_path = os.path.join(settings.BASE_DIR, path)
        if os.path.exists(base_dir_path):
            return base_dir_path
        # Try as-is (relative to current working directory)
        if os.path.exists(path):
            return path
        return None
    
    # Helper function to add image with proper aspect ratio
    def add_image_to_content(image_path, title, max_width=5*inch, max_height=5*inch):
        """Add image to content with preserved aspect ratio"""
        try:
            resolved_path = resolve_image_path(image_path)
            if not resolved_path:
                return False
            
            # Get image dimensions to preserve aspect ratio
            with PILImage.open(resolved_path) as pil_img:
                img_width, img_height = pil_img.size
                aspect_ratio = img_width / img_height
                
                # Calculate dimensions maintaining aspect ratio
                if aspect_ratio > 1:  # Landscape
                    width = max_width
                    height = width / aspect_ratio
                    if height > max_height:
                        height = max_height
                        width = height * aspect_ratio
                else:  # Portrait or square
                    height = max_height
                    width = height * aspect_ratio
                    if width > max_width:
                        width = max_width
                        height = width / aspect_ratio
            
            content.append(Paragraph(f"<b>{title}</b>", styles["Normal"]))
            img = Image(resolved_path, width=width, height=height)
            content.append(img)
            content.append(Spacer(1, 0.2*inch))
            return True
        except Exception as e:
            return False

    # Add AI-generated scan images
    try:
        artifacts = ai_report.get('output', {}).get('artifacts', {})
        
        # Add overlay image (original scan with AI overlay)
        overlay_path = artifacts.get('overlay_png')
        if overlay_path:
            if not add_image_to_content(overlay_path, "AI Analysis Overlay"):
                content.append(Paragraph("<i>Note: AI Analysis Overlay image not available</i>", styles["Italic"]))
        
        # Add mask image (detected regions)
        mask_path = artifacts.get('mask_png')
        if mask_path:
            if not add_image_to_content(mask_path, "Detected Regions Mask"):
                content.append(Paragraph("<i>Note: Detected Regions Mask image not available</i>", styles["Italic"]))
    except Exception as e:
        # If images can't be loaded, continue without them
        content.append(Paragraph(f"<i>Note: Scan images could not be loaded ({str(e)})</i>", styles["Italic"]))
        content.append(Spacer(1, 0.2*inch))

    # Add original scan image if available
    try:
        if scan.image:
            if add_image_to_content(scan.image.path, "Original Scan"):
                pass  # Image added successfully
    except Exception as e:
        pass

    # Add disclaimer
    try:
        disclaimer = ai_report.get("disclaimer", "")
        if disclaimer:
            content.append(Spacer(1, 0.2*inch))
            content.append(Paragraph(disclaimer, styles["Italic"]))
    except (KeyError, TypeError):
        content.append(Paragraph(
            "This output is generated by an AI model for research/engineering use. "
            "It is NOT a medical diagnosis and must NOT be used alone for clinical decisions.",
            styles["Italic"]
        ))

    # Add warnings if available
    try:
        warnings = ai_report.get("warnings", [])
        if warnings:
            content.append(Spacer(1, 0.2*inch))
            for warning in warnings:
                content.append(Paragraph(f"<i>Warning: {warning}</i>", styles["Italic"]))
    except (KeyError, TypeError):
        pass

    doc.build(content)
    buffer.seek(0)

    scan.pdf_file.save(
        f"brain_scan_{scan.id}.pdf",
        ContentFile(buffer.read()),
        save=True
    )




def generate_mammo_scan_pdf(scan, ai_report):
    """
    Expected ai_report from your FastAPI:
    {
      "ok": True,
      "threshold": 0.475,
      "prob_malignant": 0.123456,
      "has_disease": False,
      "disease_label": "benign",
      "pred_class": 0,
      "filename": "...",
      "ms": 12
    }
    """
    buffer = BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=letter)
    styles = getSampleStyleSheet()

    label = ai_report.get("disease_label", "N/A")
    prob = ai_report.get("prob_malignant", "N/A")
    threshold = ai_report.get("threshold", "N/A")
    latency_ms = ai_report.get("ms", "N/A")
    has_disease = ai_report.get("has_disease", "N/A")

    content = [
        Paragraph("<b>Breast Mammogram AI Analysis Report</b>", styles["Title"]),
        Spacer(1, 0.2 * inch),
        Paragraph(f"Patient: {scan.patient.full_name}", styles["Normal"]),
        Paragraph(f"Scan ID: {scan.id}", styles["Normal"]),
        Paragraph("Scan Type: BREAST (Mammogram)", styles["Normal"]),
        Spacer(1, 0.2 * inch),

        Paragraph(f"AI Label: <b>{label}</b>", styles["Normal"]),
        Paragraph(f"Has Disease: {has_disease}", styles["Normal"]),
        Paragraph(f"Prob Malignant: {prob}", styles["Normal"]),
        Paragraph(f"Threshold: {threshold}", styles["Normal"]),
        Paragraph(f"Inference Latency (ms): {latency_ms}", styles["Normal"]),
        Spacer(1, 0.3 * inch),
    ]

    # --- Add original image (same approach as your brain PDF) ---
    def resolve_image_path(path):
        if not path:
            return None
        if os.path.isabs(path) and os.path.exists(path):
            return path
        if os.path.exists(path):
            return path
        return None

    def add_image_to_content(image_path, title, max_width=5 * inch, max_height=5 * inch):
        try:
            resolved_path = resolve_image_path(image_path)
            if not resolved_path:
                return False

            with PILImage.open(resolved_path) as pil_img:
                img_width, img_height = pil_img.size
                aspect_ratio = img_width / img_height

                if aspect_ratio > 1:
                    width = max_width
                    height = width / aspect_ratio
                    if height > max_height:
                        height = max_height
                        width = height * aspect_ratio
                else:
                    height = max_height
                    width = height * aspect_ratio
                    if width > max_width:
                        width = max_width
                        height = width / aspect_ratio

            content.append(Paragraph(f"<b>{title}</b>", styles["Normal"]))
            content.append(Image(resolved_path, width=width, height=height))
            content.append(Spacer(1, 0.2 * inch))
            return True
        except Exception:
            return False

    try:
        if scan.image and hasattr(scan.image, "path"):
            ok = add_image_to_content(scan.image.path, "Original Mammogram")
            if not ok:
                content.append(Paragraph("<i>Note: Original mammogram image not available</i>", styles["Italic"]))
    except Exception:
        pass

    # --- Optional: dump the raw JSON summary (short) ---
    try:
        content.append(Spacer(1, 0.2 * inch))
        content.append(Paragraph("<b>Raw AI Output (summary)</b>", styles["Normal"]))
        # keep it short so it doesn’t blow up the PDF
        summary_lines = [
            f"ok: {ai_report.get('ok')}",
            f"disease_label: {label}",
            f"prob_malignant: {prob}",
            f"threshold: {threshold}",
            f"ms: {latency_ms}",
            f"filename: {ai_report.get('filename', '')}",
        ]
        for line in summary_lines:
            content.append(Paragraph(line, styles["Normal"]))
    except Exception:
        pass

    # --- Disclaimer (same spirit as your brain one) ---
    content.append(Spacer(1, 0.2 * inch))
    content.append(
        Paragraph(
            "This output is generated by an AI model for research/engineering use. "
            "It is NOT a medical diagnosis and must NOT be used alone for clinical decisions.",
            styles["Italic"],
        )
    )

    doc.build(content)
    buffer.seek(0)

    # Save into MammoScan.pdf_file
    scan.pdf_file.save(
        f"mammo_scan_{scan.id}.pdf",
        ContentFile(buffer.read()),
        save=True
    )