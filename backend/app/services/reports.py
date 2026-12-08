from __future__ import annotations

from datetime import datetime, timezone
from io import BytesIO
from typing import Optional

from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import Image, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from backend.app.models.incident import Incident


def generate_incident_pdf(
    incident: Incident,
    *,
    camera_name: str,
    video_filename: str,
    thumbnail_bytes: Optional[bytes] = None,
) -> bytes:
    """Generate a downloadable PDF report for a detected anomaly incident."""
    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=letter,
        rightMargin=0.75 * inch,
        leftMargin=0.75 * inch,
        topMargin=0.75 * inch,
        bottomMargin=0.75 * inch,
    )
    styles = getSampleStyleSheet()
    story = []

    story.append(Paragraph("AI-Based Human Activity Anomaly Detection", styles["Title"]))
    story.append(Paragraph(f"Incident Forensic Report — #{incident.id}", styles["Heading2"]))
    story.append(
        Paragraph(
            f"Generated UTC: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')}",
            styles["Normal"],
        )
    )
    story.append(Spacer(1, 0.2 * inch))

    summary_rows = [
        ["Field", "Value"],
        ["Incident ID", str(incident.id)],
        ["Camera / Scene", camera_name],
        ["Source Video", video_filename],
        ["Time Window", f"{incident.start_timestamp_sec:.2f}s — {incident.end_timestamp_sec:.2f}s"],
        ["Peak Anomaly Score", f"{incident.peak_score:.4f}"],
        ["Threshold Used", f"{incident.threshold_used:.4f}"],
        ["Severity", incident.severity.upper()],
        ["Review Status", incident.status.replace("_", " ").title()],
        ["Bounding Box", str(incident.bounding_box or "N/A")],
    ]
    table = Table(summary_rows, colWidths=[2.1 * inch, 4.4 * inch])
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1E293B")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
                ("BACKGROUND", (0, 1), (0, -1), colors.HexColor("#F8FAFC")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("PADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    story.append(table)
    story.append(Spacer(1, 0.2 * inch))

    story.append(Paragraph("Detection Explanation", styles["Heading3"]))
    story.append(Paragraph(incident.explanation, styles["Normal"]))
    story.append(Spacer(1, 0.15 * inch))

    if thumbnail_bytes:
        story.append(Paragraph("Captured Anomaly Frame", styles["Heading3"]))
        img = Image(BytesIO(thumbnail_bytes), width=4.8 * inch, height=2.7 * inch)
        story.append(img)
        story.append(Spacer(1, 0.15 * inch))

    if incident.feedback_items:
        story.append(Paragraph("Operator Review History", styles["Heading3"]))
        fb_rows = [["Timestamp", "Decision", "Suggested Threshold", "Notes"]]
        for fb in incident.feedback_items:
            fb_rows.append(
                [
                    fb.created_at.strftime("%Y-%m-%d %H:%M"),
                    fb.decision,
                    f"{fb.suggested_threshold:.2f}" if fb.suggested_threshold else "-",
                    fb.notes or "-",
                ]
            )
        fb_table = Table(fb_rows, colWidths=[1.4 * inch, 1.2 * inch, 1.3 * inch, 2.6 * inch])
        fb_table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#334155")),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
                    ("PADDING", (0, 0), (-1, -1), 5),
                ]
            )
        )
        story.append(fb_table)

    story.append(Spacer(1, 0.25 * inch))
    story.append(
        Paragraph(
            "Privacy & Ethics Notice: This system does not perform facial recognition or "
            "persistent identity tracking. Scores represent unsupervised deviation from learned "
            "normal motion and appearance patterns.",
            styles["Italic"],
        )
    )

    doc.build(story)
    return buffer.getvalue()
