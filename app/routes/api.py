from flask import Blueprint, jsonify, request
from flask_login import current_user, login_required
from app.extensions import db
from app.ml.predictor import predict_student_performance
from app.models import (
    ExamActivityLog,
    Question,
    QuestionOption,
    QuizAttempt,
    Subject,
    Topic,
)
from app.services.adaptive_engine import record_adaptive_outcome, select_next_question
from app.services.analytics_service import (
    get_admin_charts_data,
    get_class_weakness_heatmap,
    get_student_charts_data,
)
from app.services.auth_service import admin_required, student_required
from app.services.duplicate_detector import find_similar_questions
from app.services.exam_service import finalize_attempt, save_student_answer
from app.services.knowledge_graph_service import build_knowledge_graph, get_student_topic_stats
from app.services.llm_service import ask_ai_tutor

api_bp = Blueprint("api", __name__, url_prefix="/api")


# ------------- Charts APIs -------------
@api_bp.route("/admin/charts")
@login_required
@admin_required
def admin_charts():
    return jsonify(get_admin_charts_data())


@api_bp.route("/admin/heatmap")
@login_required
@admin_required
def admin_heatmap():
    return jsonify(
        get_class_weakness_heatmap(
            subject_id=request.args.get("subject_id", type=int),
            quiz_id=request.args.get("quiz_id", type=int),
            department=request.args.get("department") or None,
            topic_id=request.args.get("topic_id", type=int),
        )
    )


@api_bp.route("/admin/topics/<int:subject_id>")
@login_required
@admin_required
def subject_topics(subject_id):
    topics = Topic.query.filter_by(subject_id=subject_id).order_by(Topic.level_order).all()
    return jsonify([{"id": t.id, "name": t.name, "level_order": t.level_order} for t in topics])


@api_bp.route("/admin/check-duplicate", methods=["POST"])
@login_required
@admin_required
def check_duplicate():
    payload = request.get_json(silent=True) or {}
    text = payload.get("question_text", "")
    subject_id = payload.get("subject_id")
    matches = find_similar_questions(text, subject_id=subject_id)
    return jsonify({"duplicates": matches})


@api_bp.route("/student/charts")
@login_required
@student_required
def student_charts():
    return jsonify(get_student_charts_data(current_user.student_profile.id))


@api_bp.route("/student/prediction")
@login_required
@student_required
def student_prediction():
    return jsonify(predict_student_performance(current_user.student_profile.id, persist=False))


@api_bp.route("/student/knowledge-graph/<int:subject_id>")
@login_required
@student_required
def student_knowledge_graph(subject_id):
    return jsonify(build_knowledge_graph(subject_id, student_id=current_user.student_profile.id))


# ------------- Exam Autosave & Adaptive Engine -------------
@api_bp.route("/exam/<int:attempt_id>/autosave", methods=["POST"])
@login_required
@student_required
def autosave_answer(attempt_id):
    attempt = QuizAttempt.query.get_or_404(attempt_id)
    if attempt.student_id != current_user.student_profile.id:
        return jsonify({"error": "Forbidden"}), 403
    if attempt.status != "in_progress":
        return jsonify({"error": "Attempt already closed"}), 400

    data = request.get_json(silent=True) or {}
    qid = data.get("question_id")
    opt_id = data.get("option_id")
    confidence = data.get("confidence", "medium")
    time_spent = data.get("time_spent", 0)
    if not qid:
        return jsonify({"error": "question_id required"}), 400

    save_student_answer(attempt, int(qid), int(opt_id) if opt_id else None, confidence, int(time_spent or 0))
    return jsonify({"ok": True, "saved": True})


@api_bp.route("/exam/<int:attempt_id>/adaptive-answer", methods=["POST"])
@login_required
@student_required
def adaptive_answer(attempt_id):
    attempt = QuizAttempt.query.get_or_404(attempt_id)
    if attempt.student_id != current_user.student_profile.id:
        return jsonify({"error": "Forbidden"}), 403
    if attempt.status != "in_progress":
        return jsonify({"finished": True, "redirect": f"/student/results/{attempt.id}"})

    data = request.get_json(silent=True) or {}
    qid = int(data.get("question_id", 0))
    opt_id = data.get("option_id")
    confidence = data.get("confidence", "medium")
    time_spent = int(data.get("time_spent", 0) or 0)

    q = Question.query.get_or_404(qid)
    save_student_answer(attempt, q.id, int(opt_id) if opt_id else None, confidence, time_spent)

    opt = QuestionOption.query.filter_by(id=int(opt_id), question_id=q.id).first() if opt_id else None
    is_corr = bool(opt and opt.is_correct)
    # Record server-side adaptive transition (do not reveal correct answer mid-exam!)
    next_diff = record_adaptive_outcome(attempt, q, is_corr)
    db.session.commit()

    next_q = select_next_question(attempt, attempt.quiz)
    db.session.commit()

    if not next_q:
        finalize_attempt(attempt, auto_submitted=False)
        return jsonify({"finished": True, "redirect": f"/student/results/{attempt.id}"})

    answered_count = attempt.answers.count()
    return jsonify({
        "finished": False,
        "next_difficulty": next_diff,
        "step_number": answered_count + 1,
        "total_steps": attempt.quiz.adaptive_question_count,
        "question": {
            "id": next_q.id,
            "question_text": next_q.question_text,
            "difficulty": next_q.difficulty,
            "topic": next_q.topic.name if next_q.topic else "",
            "options": [{"id": o.id, "label": o.option_label, "text": o.option_text} for o in next_q.options],
        },
    })


# ------------- Integrity Monitor Warning Logger -------------
@api_bp.route("/exam/<int:attempt_id>/integrity-event", methods=["POST"])
@login_required
@student_required
def log_integrity_event(attempt_id):
    attempt = QuizAttempt.query.get_or_404(attempt_id)
    if attempt.student_id != current_user.student_profile.id:
        return jsonify({"error": "Forbidden"}), 403
    if attempt.status != "in_progress":
        return jsonify({"ok": True})

    data = request.get_json(silent=True) or {}
    event_type = data.get("event_type", "")
    allowed = {"tab_hidden": "low", "fullscreen_exit": "medium", "page_reload": "medium"}
    if event_type not in allowed:
        return jsonify({"error": "Invalid event_type"}), 400

    details = str(data.get("details", ""))[:240]
    attempt.integrity_warning_count += 1
    db.session.add(
        ExamActivityLog(
            attempt_id=attempt.id,
            student_id=attempt.student_id,
            quiz_id=attempt.quiz_id,
            event_type=event_type,
            severity=allowed[event_type],
            details=details or f"Warning signal: {event_type.replace('_', ' ')}",
        )
    )
    db.session.commit()
    return jsonify({"ok": True, "warning_count": attempt.integrity_warning_count})


# ------------- Personal AI Tutor API -------------
@api_bp.route("/tutor/ask", methods=["POST"])
@login_required
@student_required
def tutor_ask():
    data = request.get_json(silent=True) or {}
    prompt = str(data.get("message", "")).strip()
    subject_id = data.get("subject_id")
    mode = str(data.get("mode", "explain")).strip()
    history = data.get("history", [])

    if not prompt:
        return jsonify({"ok": False, "reply": "Please type a question to ask your AI Tutor."}), 400

    subj = Subject.query.get(int(subject_id)) if subject_id else Subject.query.first()
    subject_name = subj.name if subj else "Computer Science"

    stats = get_student_topic_stats(current_user.student_profile.id, subj.id if subj else None)
    weak_topics = []
    for tid, s in stats.items():
        if s["accuracy"] < 65:
            t = Topic.query.get(tid)
            if t:
                weak_topics.append(t.name)

    res = ask_ai_tutor(prompt, subject_name, weak_topics, mode=mode, history=history)
    return jsonify(res)
