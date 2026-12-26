from collections import defaultdict
from sqlalchemy import func
from app.extensions import db
from app.models import (
    Question,
    Quiz,
    QuizAttempt,
    Result,
    Student,
    StudentAnswer,
    StudentConfidence,
    Subject,
    Topic,
)


def get_admin_dashboard_metrics() -> dict:
    total_students = Student.query.count()
    total_exams = Quiz.query.count()
    total_questions = Question.query.filter_by(status="approved").count()
    pending_ai_questions = Question.query.filter_by(source="ai_generated", status="draft").count()

    agg = db.session.query(
        func.avg(Result.percentage),
        func.max(Result.percentage),
        func.min(Result.percentage),
        func.count(Result.id),
    ).first()
    avg_perf = round(float(agg[0]), 1) if agg and agg[0] is not None else 0.0
    highest = round(float(agg[1]), 1) if agg and agg[1] is not None else 0.0
    lowest = round(float(agg[2]), 1) if agg and agg[2] is not None else 0.0
    total_results = int(agg[3] or 0)

    # Students at academic risk: real average below 50%
    at_risk_rows = (
        db.session.query(Result.student_id, func.avg(Result.percentage).label("avg_p"))
        .group_by(Result.student_id)
        .having(func.avg(Result.percentage) < 50.0)
        .all()
    )
    at_risk_count = len(at_risk_rows)

    recent_results = (
        Result.query.order_by(Result.evaluated_at.desc()).limit(8).all()
    )

    return {
        "total_students": total_students,
        "total_exams": total_exams,
        "total_questions": total_questions,
        "pending_ai_questions": pending_ai_questions,
        "avg_performance": avg_perf,
        "highest_score": highest,
        "lowest_score": lowest,
        "total_results": total_results,
        "at_risk_count": at_risk_count,
        "recent_results": recent_results,
    }


def get_admin_charts_data() -> dict:
    """Return real database-derived datasets for Admin Chart.js visualizations."""
    results = Result.query.order_by(Result.evaluated_at.asc()).all()

    # 1. Score distribution buckets
    buckets = {"0-39%": 0, "40-59%": 0, "60-79%": 0, "80-100%": 0}
    for r in results:
        p = float(r.percentage)
        if p < 40:
            buckets["0-39%"] += 1
        elif p < 60:
            buckets["40-59%"] += 1
        elif p < 80:
            buckets["60-79%"] += 1
        else:
            buckets["80-100%"] += 1

    # 2. Subject-wise average scores
    subj_rows = (
        db.session.query(Subject.name, func.avg(Result.percentage), func.count(Result.id))
        .join(Quiz, Quiz.subject_id == Subject.id)
        .join(Result, Result.quiz_id == Quiz.id)
        .group_by(Subject.id, Subject.name)
        .all()
    )
    subject_labels = [r[0] for r in subj_rows]
    subject_avgs = [round(float(r[1]), 1) for r in subj_rows]

    # 3. Monthly trend (portable Python grouping for MySQL & SQLite)
    month_buckets = defaultdict(list)
    for r in results:
        key = r.evaluated_at.strftime("%Y-%m") if r.evaluated_at else "Unknown"
        month_buckets[key].append(float(r.percentage))
    month_labels = sorted(month_buckets.keys())
    month_avgs = [round(sum(month_buckets[m]) / len(month_buckets[m]), 1) for m in month_labels]

    # 4. Exam participation stats
    part_rows = (
        db.session.query(Quiz.title, func.count(Result.id))
        .outerjoin(Result, Result.quiz_id == Quiz.id)
        .group_by(Quiz.id, Quiz.title)
        .order_by(func.count(Result.id).desc())
        .limit(8)
        .all()
    )
    participation_labels = [r[0][:24] for r in part_rows]
    participation_counts = [int(r[1] or 0) for r in part_rows]

    return {
        "distribution": {"labels": list(buckets.keys()), "values": list(buckets.values())},
        "subjects": {"labels": subject_labels, "values": subject_avgs},
        "monthly_trend": {"labels": month_labels, "values": month_avgs},
        "participation": {"labels": participation_labels, "values": participation_counts},
    }


def get_class_weakness_heatmap(subject_id: int = None, quiz_id: int = None, department: str = None, topic_id: int = None) -> dict:
    """Build color-coded topic accuracy matrix for faculty weakness heatmap."""
    query = (
        db.session.query(
            Subject.name.label("subject_name"),
            Topic.id.label("topic_id"),
            Topic.name.label("topic_name"),
            func.count(StudentAnswer.id).label("attempts"),
            func.sum(db.case((StudentAnswer.is_correct.is_(True), 1), else_=0)).label("correct"),
        )
        .join(Question, Question.topic_id == Topic.id)
        .join(Subject, Subject.id == Topic.subject_id)
        .join(StudentAnswer, StudentAnswer.question_id == Question.id)
        .join(QuizAttempt, QuizAttempt.id == StudentAnswer.attempt_id)
        .join(Student, Student.id == QuizAttempt.student_id)
        .filter(
            QuizAttempt.status.in_(["submitted", "auto_submitted"]),
            StudentAnswer.selected_option_id.isnot(None),
        )
    )
    if subject_id:
        query = query.filter(Topic.subject_id == subject_id)
    if topic_id:
        query = query.filter(Topic.id == topic_id)
    if quiz_id:
        query = query.filter(QuizAttempt.quiz_id == quiz_id)
    if department:
        query = query.filter(Student.department == department)

    rows = query.group_by(Subject.name, Topic.id, Topic.name).all()
    cells = []
    for r in rows:
        att = int(r.attempts or 0)
        corr = int(r.correct or 0)
        acc = round((corr / att) * 100, 1) if att else 0.0
        if acc >= 80:
            band = "strong"
        elif acc >= 60:
            band = "moderate"
        else:
            band = "weak"
        cells.append({
            "subject_name": r.subject_name,
            "topic_id": r.topic_id,
            "topic_name": r.topic_name,
            "attempts": att,
            "correct": corr,
            "accuracy": acc,
            "band": band,
        })
    cells.sort(key=lambda c: c["accuracy"])
    return {"cells": cells}


def get_at_risk_students() -> list:
    rows = (
        db.session.query(
            Student,
            func.avg(Result.percentage).label("avg_score"),
            func.count(Result.id).label("exam_count"),
            func.min(Result.percentage).label("min_score"),
        )
        .join(Result, Result.student_id == Student.id)
        .group_by(Student.id)
        .having(func.avg(Result.percentage) < 60.0)
        .order_by(func.avg(Result.percentage).asc())
        .all()
    )
    items = []
    for student, avg_score, exam_count, min_score in rows:
        avg_val = round(float(avg_score), 1)
        items.append({
            "student": student,
            "avg_score": avg_val,
            "min_score": round(float(min_score), 1),
            "exam_count": int(exam_count),
            "risk_level": "High Risk" if avg_val < 45 else "Needs Support",
        })
    return items


def get_confidence_analysis(student_id: int, attempt_id: int = None) -> dict:
    """Compute the 4 confidence-vs-accuracy quadrants for a student or single attempt."""
    query = (
        db.session.query(StudentConfidence, StudentAnswer, Question, Topic)
        .join(
            StudentAnswer,
            (StudentAnswer.attempt_id == StudentConfidence.attempt_id)
            & (StudentAnswer.question_id == StudentConfidence.question_id),
        )
        .join(Question, Question.id == StudentConfidence.question_id)
        .join(Topic, Topic.id == Question.topic_id)
        .join(QuizAttempt, QuizAttempt.id == StudentConfidence.attempt_id)
        .filter(
            StudentConfidence.student_id == student_id,
            QuizAttempt.status.in_(["submitted", "auto_submitted"]),
            StudentAnswer.selected_option_id.isnot(None),
        )
    )
    if attempt_id:
        query = query.filter(StudentConfidence.attempt_id == attempt_id)

    counts = {
        "correct_confident": 0,
        "correct_uncertain": 0,
        "incorrect_confident": 0,
        "incorrect_uncertain": 0,
    }
    samples = defaultdict(list)

    for conf, ans, q, topic in query.all():
        is_conf = conf.confidence_level == "high"
        is_corr = bool(ans.is_correct)
        if is_corr and is_conf:
            key = "correct_confident"
        elif is_corr and not is_conf:
            key = "correct_uncertain"
        elif not is_corr and is_conf:
            key = "incorrect_confident"
        else:
            key = "incorrect_uncertain"
        counts[key] += 1
        if len(samples[key]) < 5:
            samples[key].append({
                "topic": topic.name,
                "question": q.question_text[:120],
                "confidence": conf.confidence_level,
            })

    total = sum(counts.values())
    aligned = counts["correct_confident"] + counts["incorrect_uncertain"]
    calibration_score = round((aligned / total) * 100, 1) if total else 0.0

    if total == 0:
        summary = "No confidence ratings recorded yet. Select your confidence before answering exam questions."
    elif counts["incorrect_confident"] > counts["correct_uncertain"]:
        summary = "Watch for overconfidence blind spots: review the topics where high confidence led to wrong answers."
    elif counts["correct_uncertain"] > counts["incorrect_confident"]:
        summary = "You know more than you think! Reinforce these topics to build exam confidence."
    else:
        summary = f"Healthy calibration score of {calibration_score}%. Keep aligning self-assessment with mastery."

    return {
        "total": total,
        "counts": counts,
        "calibration_score": calibration_score,
        "summary": summary,
        "samples": dict(samples),
    }


def get_student_charts_data(student_id: int) -> dict:
    results = (
        Result.query.filter_by(student_id=student_id)
        .order_by(Result.evaluated_at.asc())
        .all()
    )
    trend_labels = [r.quiz.title[:18] if r.quiz else f"Exam {i+1}" for i, r in enumerate(results)]
    trend_values = [round(float(r.percentage), 1) for r in results]

    topic_rows = (
        db.session.query(
            Topic.name,
            func.count(StudentAnswer.id),
            func.sum(db.case((StudentAnswer.is_correct.is_(True), 1), else_=0)),
        )
        .join(Question, Question.topic_id == Topic.id)
        .join(StudentAnswer, StudentAnswer.question_id == Question.id)
        .join(QuizAttempt, QuizAttempt.id == StudentAnswer.attempt_id)
        .filter(
            QuizAttempt.student_id == student_id,
            QuizAttempt.status.in_(["submitted", "auto_submitted"]),
            StudentAnswer.selected_option_id.isnot(None),
        )
        .group_by(Topic.id, Topic.name)
        .all()
    )
    topic_labels = [r[0] for r in topic_rows]
    topic_values = [round((int(r[2] or 0) / int(r[1])) * 100, 1) if r[1] else 0.0 for r in topic_rows]

    diff_rows = (
        db.session.query(
            Question.difficulty,
            func.count(StudentAnswer.id),
            func.sum(db.case((StudentAnswer.is_correct.is_(True), 1), else_=0)),
        )
        .join(StudentAnswer, StudentAnswer.question_id == Question.id)
        .join(QuizAttempt, QuizAttempt.id == StudentAnswer.attempt_id)
        .filter(
            QuizAttempt.student_id == student_id,
            QuizAttempt.status.in_(["submitted", "auto_submitted"]),
            StudentAnswer.selected_option_id.isnot(None),
        )
        .group_by(Question.difficulty)
        .all()
    )
    diff_map = {r[0]: (round((int(r[2] or 0) / int(r[1])) * 100, 1) if r[1] else 0.0) for r in diff_rows}

    conf = get_confidence_analysis(student_id)
    return {
        "trend": {"labels": trend_labels, "values": trend_values},
        "topics": {"labels": topic_labels, "values": topic_values},
        "difficulty": {
            "labels": ["Easy", "Medium", "Hard"],
            "values": [diff_map.get("easy", 0), diff_map.get("medium", 0), diff_map.get("hard", 0)],
        },
        "confidence": conf["counts"],
    }


def get_leaderboard(limit: int = 15) -> list:
    rows = (
        db.session.query(
            Student,
            func.avg(Result.percentage).label("avg_score"),
            func.count(Result.id).label("exam_count"),
        )
        .join(Result, Result.student_id == Student.id)
        .group_by(Student.id)
        .order_by(func.avg(Result.percentage).desc(), Student.xp_points.desc())
        .limit(limit)
        .all()
    )
    return [
        {
            "rank": idx,
            "student": student,
            "avg_score": round(float(avg_score), 1),
            "exam_count": int(exam_count),
            "xp": student.xp_points,
        }
        for idx, (student, avg_score, exam_count) in enumerate(rows, start=1)
    ]
