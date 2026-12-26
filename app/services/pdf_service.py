import io
from datetime import datetime
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle


NAVY = colors.HexColor("#0f172a")
INDIGO = colors.HexColor("#4f46e5")
LIGHT_BG = colors.HexColor("#f1f5f9")
MUTED = colors.HexColor("#64748b")


def generate_student_report_pdf(student, results, prediction, confidence, misconceptions) -> io.BytesIO:
    """Generate a polished Student Performance Report PDF using ReportLab."""
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A4, leftMargin=0.6 * inch, rightMargin=0.6 * inch, topMargin=0.6 * inch)
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle("TitleCustom", parent=styles["Heading1"], textColor=NAVY, fontSize=20, spaceAfter=4)
    sub_style = ParagraphStyle("SubCustom", parent=styles["Normal"], textColor=INDIGO, fontSize=10, spaceAfter=14)
    h2_style = ParagraphStyle("H2Custom", parent=styles["Heading2"], textColor=NAVY, fontSize=13, spaceBefore=14, spaceAfter=6)
    body = ParagraphStyle("BodyCustom", parent=styles["Normal"], fontSize=9.5, leading=13, textColor=colors.HexColor("#1e293b"))

    story = [
        Paragraph("QuizPulse AI — Student Performance Report", title_style),
        Paragraph("Don't Just Measure Marks. Understand Learning.", sub_style),
    ]

    info_data = [
        ["Student Name", student.user.full_name, "Roll Number", student.roll_number or "N/A"],
        ["Department", student.department or "N/A", "Semester", str(student.semester or "N/A")],
        ["Learning Streak", f"{student.learning_streak} day(s)", "Generated On", datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC")],
    ]
    info_table = Table(info_data, colWidths=[1.3 * inch, 2.2 * inch, 1.3 * inch, 2.0 * inch])
    info_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (0, -1), LIGHT_BG),
        ("BACKGROUND", (2, 0), (2, -1), LIGHT_BG),
        ("TEXTCOLOR", (0, 0), (-1, -1), NAVY),
        ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
        ("FONTNAME", (2, 0), (2, -1), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 9),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#cbd5e1")),
        ("PADDING", (0, 0), (-1, -1), 6),
    ]))
    story.append(info_table)

    # Summary KPIs
    story.append(Paragraph("Examination History", h2_style))
    if results:
        rows = [["Examination", "Score", "Percentage", "Correct / Wrong", "Status"]]
        for r in results[:20]:
            rows.append([
                (r.quiz.title if r.quiz else "Exam")[:34],
                f"{r.score:.1f} / {r.max_score:.1f}",
                f"{r.percentage:.1f}%",
                f"{r.correct_count} / {r.wrong_count}",
                "Passed" if r.passed else "Needs Review",
            ])
        tbl = Table(rows, colWidths=[2.5 * inch, 1.1 * inch, 1.0 * inch, 1.15 * inch, 1.05 * inch])
        tbl.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), NAVY),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("FONTSIZE", (0, 0), (-1, -1), 8.5),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, LIGHT_BG]),
            ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#cbd5e1")),
            ("PADDING", (0, 0), (-1, -1), 5),
        ]))
        story.append(tbl)
    else:
        story.append(Paragraph("No completed examinations recorded yet.", body))

    # ML Performance Prediction
    story.append(Paragraph("ML Performance Prediction", h2_style))
    if prediction.get("status") == "available":
        story.append(Paragraph(
            f"<b>Predicted Range:</b> {prediction['predicted_score_low']}% – {prediction['predicted_score_high']}% "
            f"| <b>Category:</b> {prediction['predicted_category']} "
            f"| <b>Risk Level:</b> {prediction['risk_level'].title()}",
            body,
        ))
        story.append(Paragraph(f"<i>{prediction['confidence_note']}</i>", body))
    else:
        story.append(Paragraph(f"Status: {prediction.get('confidence_note', 'Insufficient real training data.')}", body))

    # Confidence Calibration
    story.append(Paragraph("Confidence vs Accuracy Analysis", h2_style))
    counts = confidence.get("counts", {})
    story.append(Paragraph(
        f"Calibration Score: <b>{confidence.get('calibration_score', 0)}%</b> — "
        f"Correct &amp; Confident: {counts.get('correct_confident', 0)}, "
        f"Correct &amp; Uncertain: {counts.get('correct_uncertain', 0)}, "
        f"Incorrect &amp; Confident: {counts.get('incorrect_confident', 0)}, "
        f"Incorrect &amp; Uncertain: {counts.get('incorrect_uncertain', 0)}.",
        body,
    ))
    story.append(Paragraph(confidence.get("summary", ""), body))

    # Misconceptions
    story.append(Paragraph("Evidence-Based Misconception Insights", h2_style))
    confirmed = misconceptions.get("confirmed_misconceptions", [])
    if confirmed:
        for m in confirmed[:5]:
            story.append(Paragraph(
                f"• <b>{m['topic_name']}</b> ({m['wrong_count']} repeated errors) — {m['concept_label']}",
                body,
            ))
    else:
        story.append(Paragraph("No repeated misconception patterns confirmed with sufficient evidence.", body))

    story.append(Spacer(1, 20))
    story.append(Paragraph("Generated automatically by QuizPulse AI Analytics Engine.", ParagraphStyle("Foot", fontSize=8, textColor=MUTED)))

    doc.build(story)
    buffer.seek(0)
    return buffer


def generate_class_report_pdf(metrics, charts, at_risk, class_misconceptions) -> io.BytesIO:
    """Generate a Class Analytics Summary PDF for faculty."""
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A4, leftMargin=0.6 * inch, rightMargin=0.6 * inch, topMargin=0.6 * inch)
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle("CTitle", parent=styles["Heading1"], textColor=NAVY, fontSize=19, spaceAfter=4)
    sub_style = ParagraphStyle("CSub", parent=styles["Normal"], textColor=INDIGO, fontSize=10, spaceAfter=14)
    h2_style = ParagraphStyle("CH2", parent=styles["Heading2"], textColor=NAVY, fontSize=13, spaceBefore=14, spaceAfter=6)
    body = ParagraphStyle("CBody", parent=styles["Normal"], fontSize=9.5, leading=13)

    story = [
        Paragraph("QuizPulse AI — Class Analytics Report", title_style),
        Paragraph(f"Generated on {datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')}", sub_style),
    ]

    kpi_rows = [
        ["Metric", "Value", "Metric", "Value"],
        ["Total Students", str(metrics["total_students"]), "Average Score", f"{metrics['avg_performance']}%"],
        ["Total Exams", str(metrics["total_exams"]), "Highest Score", f"{metrics['highest_score']}%"],
        ["Approved Questions", str(metrics["total_questions"]), "Lowest Score", f"{metrics['lowest_score']}%"],
        ["Total Results", str(metrics["total_results"]), "Students at Risk", str(metrics["at_risk_count"])],
    ]
    t = Table(kpi_rows, colWidths=[1.8 * inch, 1.5 * inch, 1.8 * inch, 1.5 * inch])
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), NAVY),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, LIGHT_BG]),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#cbd5e1")),
        ("PADDING", (0, 0), (-1, -1), 6),
    ]))
    story.append(t)

    story.append(Paragraph("Students Needing Academic Support", h2_style))
    if at_risk:
        rows = [["Student", "Exams", "Average", "Lowest", "Risk Level"]]
        for item in at_risk[:15]:
            rows.append([
                item["student"].user.full_name,
                str(item["exam_count"]),
                f"{item['avg_score']}%",
                f"{item['min_score']}%",
                item["risk_level"],
            ])
        rt = Table(rows, colWidths=[2.3 * inch, 0.9 * inch, 1.0 * inch, 1.0 * inch, 1.4 * inch])
        rt.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), INDIGO),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, LIGHT_BG]),
            ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#cbd5e1")),
            ("PADDING", (0, 0), (-1, -1), 5),
        ]))
        story.append(rt)
    else:
        story.append(Paragraph("No students are currently flagged below 60% average.", body))

    story.append(Paragraph("Top Class Misconceptions (Evidence-Backed)", h2_style))
    miscs = class_misconceptions.get("misconceptions", [])
    if miscs:
        for m in miscs[:8]:
            story.append(Paragraph(
                f"• <b>{m['topic_name']}</b> — {m['concept_label']} ({m['wrong_count']} errors across {m['affected_students']} student(s))",
                body,
            ))
    else:
        story.append(Paragraph("No repeated misconception patterns detected yet.", body))

    doc.build(story)
    buffer.seek(0)
    return buffer
