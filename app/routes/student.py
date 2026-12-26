import json
from datetime import datetime, timezone
from flask import Blueprint, abort, flash, redirect, render_template, request, send_file, url_for
from flask_login import current_user, login_required
from app.extensions import db
from app.ml.predictor import predict_student_performance
from app.models import (
    Achievement,
    LearningRoadmap,
    Question,
    Quiz,
    QuizAttempt,
    Result,
    Student,
    StudentAchievement,
    StudentAnswer,
    StudentConfidence,
    Subject,
    SystemSetting,
)
from app.services.adaptive_engine import get_history, select_next_question
from app.services.analytics_service import get_confidence_analysis, get_leaderboard
from app.services.auth_service import student_required
from app.services.exam_service import finalize_attempt, start_or_resume_attempt
from app.services.knowledge_graph_service import build_knowledge_graph, get_student_topic_stats
from app.services.llm_service import get_llm_status
from app.services.misconception_service import detect_student_misconceptions
from app.services.pdf_service import generate_student_report_pdf
from app.services.roadmap_service import refresh_student_roadmap

student_bp = Blueprint("student", __name__, url_prefix="/student")


def _get_student():
    return current_user.student_profile


@student_bp.route("/dashboard")
@login_required
@student_required
def dashboard():
    student = _get_student()
    results = Result.query.filter_by(student_id=student.id).order_by(Result.evaluated_at.desc()).all()
    avg_score = round(sum(r.percentage for r in results) / len(results), 1) if results else 0.0

    # Topic strengths / weaknesses
    stats = get_student_topic_stats(student.id)
    from app.models import Topic
    topic_items = []
    for tid, s in stats.items():
        t = Topic.query.get(tid)
        if t:
            topic_items.append({"id": tid, "name": t.name, "accuracy": s["accuracy"], "attempts": s["attempts"]})
    strongest = sorted([t for t in topic_items if t["accuracy"] >= 70], key=lambda x: x["accuracy"], reverse=True)[:3]
    weakest = sorted([t for t in topic_items if t["accuracy"] < 65], key=lambda x: x["accuracy"])[:3]

    prediction = predict_student_performance(student.id, persist=False)
    upcoming_exams = Quiz.query.filter_by(status="published").order_by(Quiz.created_at.desc()).limit(5).all()
    roadmaps = LearningRoadmap.query.filter_by(student_id=student.id).all()
    badges = StudentAchievement.query.filter_by(student_id=student.id).all()

    return render_template(
        "student/dashboard.html",
        student=student,
        results=results[:6],
        total_exams=len(results),
        avg_score=avg_score,
        strongest=strongest,
        weakest=weakest,
        prediction=prediction,
        upcoming_exams=upcoming_exams,
        roadmaps=roadmaps,
        badges=badges,
    )


@student_bp.route("/exams")
@login_required
@student_required
def exams():
    student = _get_student()
    dept_query = request.args.get("department", "").strip()
    search_query = request.args.get("q", "").strip()

    query = Quiz.query.join(Subject, Subject.id == Quiz.subject_id).filter(Quiz.status == "published")
    if dept_query:
        query = query.filter(Quiz.department.ilike(f"%{dept_query}%"))
    if search_query:
        query = query.filter(
            db.or_(
                Quiz.title.ilike(f"%{search_query}%"),
                Subject.name.ilike(f"%{search_query}%"),
                Quiz.department.ilike(f"%{search_query}%"),
            )
        )

    quizzes = query.order_by(Quiz.created_at.desc()).all()
    available_departments = sorted({
        *(d[0] for d in db.session.query(Quiz.department).filter(Quiz.status == "published").distinct().all() if d[0]),
        *(d[0] for d in db.session.query(Student.department).distinct().all() if d[0]),
    })
    attempts = QuizAttempt.query.filter_by(student_id=student.id).all()
    attempt_map = {}
    for a in attempts:
        attempt_map.setdefault(a.quiz_id, []).append(a)

    # Latest result per quiz for immediate score display on quiz cards
    results_map = {}
    for r in Result.query.filter_by(student_id=student.id).order_by(Result.evaluated_at.asc()).all():
        results_map[r.quiz_id] = r

    return render_template(
        "student/exams.html",
        quizzes=quizzes,
        attempt_map=attempt_map,
        results_map=results_map,
        departments=available_departments,
        dept_query=dept_query,
        search_query=search_query,
        student=student,
    )


@student_bp.route("/exams/<int:quiz_id>/start", methods=["POST"])
@login_required
@student_required
def start_exam(quiz_id):
    quiz = Quiz.query.get_or_404(quiz_id)
    if quiz.status != "published":
        flash("This examination is not currently open.", "warning")
        return redirect(url_for("student.exams"))
    attempt = start_or_resume_attempt(quiz, _get_student())
    return redirect(url_for("student.take_exam", attempt_id=attempt.id))


@student_bp.route("/attempts/<int:attempt_id>")
@login_required
@student_required
def take_exam(attempt_id):
    attempt = QuizAttempt.query.get_or_404(attempt_id)
    if attempt.student_id != _get_student().id:
        abort(403)
    if attempt.status in ("submitted", "auto_submitted"):
        return redirect(url_for("student.view_result", attempt_id=attempt.id))

    quiz = attempt.quiz
    deadline = attempt.deadline_at
    if deadline and deadline.tzinfo is None:
        deadline = deadline.replace(tzinfo=timezone.utc)
    remaining_seconds = max(0, int((deadline - datetime.now(timezone.utc)).total_seconds())) if deadline else quiz.duration_minutes * 60
    if remaining_seconds == 0:
        finalize_attempt(attempt, auto_submitted=True)
        flash("Time expired — your examination was automatically submitted.", "info")
        return redirect(url_for("student.view_result", attempt_id=attempt.id))

    monitoring_enabled = SystemSetting.get_value("integrity_monitoring_enabled", "true").lower() == "true"

    if quiz.is_adaptive:
        current_q = select_next_question(attempt, quiz)
        db.session.commit()
        answered_count = StudentAnswer.query.filter_by(attempt_id=attempt.id).count()
        if not current_q:
            finalize_attempt(attempt, auto_submitted=False)
            return redirect(url_for("student.view_result", attempt_id=attempt.id))
        # Do NOT pass is_correct to template!
        safe_options = [{"id": o.id, "label": o.option_label, "text": o.option_text} for o in current_q.options]
        return render_template(
            "student/exam_adaptive.html",
            attempt=attempt,
            quiz=quiz,
            question=current_q,
            options=safe_options,
            step_number=answered_count + 1,
            total_steps=quiz.adaptive_question_count,
            remaining_seconds=remaining_seconds,
            monitoring_enabled=monitoring_enabled,
        )

    # Standard fixed examination — NEVER include is_correct in payload
    q_ids = json.loads(attempt.question_order_json or "[]")
    opt_order = json.loads(attempt.option_order_json or "{}")
    saved_answers = {a.question_id: a.selected_option_id for a in attempt.answers.all()}
    saved_confs = {c.question_id: c.confidence_level for c in attempt.confidences.all()}

    questions_payload = []
    for qid in q_ids:
        q = Question.query.get(qid)
        if not q:
            continue
        o_map = {o.id: o for o in q.options}
        ordered_ids = opt_order.get(str(qid), [o.id for o in q.options])
        safe_opts = [
            {"id": oid, "text": o_map[oid].option_text}
            for oid in ordered_ids
            if oid in o_map
        ]
        questions_payload.append({
            "id": q.id,
            "text": q.question_text,
            "difficulty": q.difficulty,
            "marks": q.marks,
            "topic": q.topic.name if q.topic else "",
            "options": safe_opts,
            "selected_option_id": saved_answers.get(q.id),
            "confidence": saved_confs.get(q.id, "medium"),
        })

    return render_template(
        "student/exam_runner.html",
        attempt=attempt,
        quiz=quiz,
        questions=questions_payload,
        remaining_seconds=remaining_seconds,
        monitoring_enabled=monitoring_enabled,
    )


@student_bp.route("/attempts/<int:attempt_id>/submit", methods=["POST"])
@login_required
@student_required
def submit_exam(attempt_id):
    attempt = QuizAttempt.query.get_or_404(attempt_id)
    if attempt.student_id != _get_student().id:
        abort(403)
    auto_flag = request.form.get("auto_submitted") == "true"
    finalize_attempt(attempt, auto_submitted=auto_flag)
    flash("Examination submitted and evaluated!", "success")
    return redirect(url_for("student.view_result", attempt_id=attempt.id))


@student_bp.route("/results/<int:attempt_id>")
@login_required
@student_required
def view_result(attempt_id):
    attempt = QuizAttempt.query.get_or_404(attempt_id)
    if attempt.student_id != _get_student().id:
        abort(403)
    if not attempt.result:
        return redirect(url_for("student.take_exam", attempt_id=attempt.id))

    answers = attempt.answers.order_by(StudentAnswer.sequence_number).all()
    confs = {c.question_id: c for c in attempt.confidences.all()}
    conf_report = get_confidence_analysis(_get_student().id, attempt_id=attempt.id)
    adaptive_history = get_history(attempt) if attempt.quiz.is_adaptive else []
    return render_template(
        "student/result_detail.html",
        attempt=attempt,
        result=attempt.result,
        answers=answers,
        confs=confs,
        conf_report=conf_report,
        adaptive_history=adaptive_history,
    )


@student_bp.route("/knowledge-graph")
@login_required
@student_required
def knowledge_graph():
    subjects = Subject.query.order_by(Subject.name).all()
    selected_id = request.args.get("subject_id", type=int) or (subjects[0].id if subjects else None)
    graph = build_knowledge_graph(selected_id, student_id=_get_student().id) if selected_id else None
    misconceptions = detect_student_misconceptions(_get_student().id, subject_id=selected_id)
    return render_template(
        "student/knowledge_graph.html",
        subjects=subjects,
        selected_subject_id=selected_id,
        graph=graph,
        misconceptions=misconceptions,
    )


@student_bp.route("/roadmap")
@login_required
@student_required
def roadmap():
    student = _get_student()
    roadmaps = refresh_student_roadmap(student.id)
    conf_report = get_confidence_analysis(student.id)
    misconceptions = detect_student_misconceptions(student.id)
    return render_template(
        "student/roadmap.html",
        roadmaps=roadmaps,
        conf_report=conf_report,
        misconceptions=misconceptions,
    )


@student_bp.route("/tutor")
@login_required
@student_required
def ai_tutor():
    student = _get_student()
    subjects = Subject.query.order_by(Subject.name).all()
    stats = get_student_topic_stats(student.id)
    from app.models import Topic
    weak_topics = []
    for tid, s in stats.items():
        if s["accuracy"] < 65:
            t = Topic.query.get(tid)
            if t:
                weak_topics.append(t.name)
    return render_template(
        "student/ai_tutor.html",
        subjects=subjects,
        weak_topics=weak_topics,
        llm_status=get_llm_status(),
    )


@student_bp.route("/leaderboard")
@login_required
@student_required
def leaderboard():
    student = _get_student()
    rows = get_leaderboard(20)
    all_achievements = Achievement.query.all()
    earned_ids = {sa.achievement_id for sa in StudentAchievement.query.filter_by(student_id=student.id).all()}
    return render_template(
        "student/leaderboard.html",
        rows=rows,
        all_achievements=all_achievements,
        earned_ids=earned_ids,
        student=student,
    )


@student_bp.route("/report.pdf")
@login_required
@student_required
def my_report_pdf():
    student = _get_student()
    results = Result.query.filter_by(student_id=student.id).order_by(Result.evaluated_at.desc()).all()
    pred = predict_student_performance(student.id, persist=False)
    conf = get_confidence_analysis(student.id)
    misc = detect_student_misconceptions(student.id)
    pdf_buf = generate_student_report_pdf(student, results, pred, conf, misc)
    return send_file(
        pdf_buf,
        mimetype="application/pdf",
        as_attachment=True,
        download_name="My_QuizPulse_Performance_Report.pdf",
    )
