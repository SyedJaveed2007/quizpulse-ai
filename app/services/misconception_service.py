from collections import defaultdict
from app.extensions import db
from app.models import (
    Question,
    QuestionOption,
    QuizAttempt,
    StudentAnswer,
    SystemSetting,
    Topic,
)


def _min_evidence() -> int:
    try:
        return max(2, int(SystemSetting.get_value("min_misconception_evidence", "2")))
    except ValueError:
        return 2


def detect_student_misconceptions(student_id: int, subject_id: int = None) -> dict:
    """
    Analyze repeated incorrect answers by topic.
    STRICT EVIDENCE RULE: Never infer a misconception from a single incorrect answer.
    """
    min_ev = _min_evidence()
    query = (
        db.session.query(StudentAnswer, Question, Topic, QuestionOption)
        .join(QuizAttempt, QuizAttempt.id == StudentAnswer.attempt_id)
        .join(Question, Question.id == StudentAnswer.question_id)
        .join(Topic, Topic.id == Question.topic_id)
        .outerjoin(QuestionOption, QuestionOption.id == StudentAnswer.selected_option_id)
        .filter(
            QuizAttempt.student_id == student_id,
            QuizAttempt.status.in_(["submitted", "auto_submitted"]),
            StudentAnswer.selected_option_id.isnot(None),
            StudentAnswer.is_correct.is_(False),
        )
    )
    if subject_id:
        query = query.filter(Question.subject_id == subject_id)

    grouped = defaultdict(lambda: {
        "topic_id": None,
        "topic_name": "",
        "subject_id": None,
        "wrong_count": 0,
        "tags": defaultdict(int),
        "hints": [],
        "questions": [],
    })

    for ans, q, topic, opt in query.all():
        bucket = grouped[topic.id]
        bucket["topic_id"] = topic.id
        bucket["topic_name"] = topic.name
        bucket["subject_id"] = topic.subject_id
        bucket["wrong_count"] += 1
        if q.misconception_tag:
            bucket["tags"][q.misconception_tag] += 1
        if opt and opt.misconception_hint and opt.misconception_hint not in bucket["hints"]:
            bucket["hints"].append(opt.misconception_hint)
        if q.explanation:
            bucket["questions"].append({
                "question_id": q.id,
                "question_text": q.question_text,
                "chosen_option": opt.option_text if opt else "",
                "explanation": q.explanation,
                "difficulty": q.difficulty,
            })

    confirmed = []
    insufficient = []
    for data in grouped.values():
        primary_tag = (
            max(data["tags"].items(), key=lambda item: item[1])[0]
            if data["tags"]
            else f"Repeated mistakes in {data['topic_name']}"
        )
        remedial = (
            Question.query.filter_by(topic_id=data["topic_id"], status="approved", difficulty="easy")
            .limit(3)
            .all()
        )
        entry = {
            "topic_id": data["topic_id"],
            "topic_name": data["topic_name"],
            "wrong_count": data["wrong_count"],
            "concept_label": primary_tag,
            "common_hints": data["hints"][:3],
            "sample_mistakes": data["questions"][:3],
            "remedial_questions": [
                {"id": rq.id, "text": rq.question_text, "difficulty": rq.difficulty}
                for rq in remedial
            ],
        }
        if data["wrong_count"] >= min_ev:
            confirmed.append(entry)
        else:
            insufficient.append(entry)

    confirmed.sort(key=lambda x: x["wrong_count"], reverse=True)
    return {
        "min_evidence_required": min_ev,
        "confirmed_misconceptions": confirmed,
        "watching_single_errors": insufficient,
        "policy_note": (
            f"A misconception pattern is only flagged after at least {min_ev} incorrect answers "
            "in the same topic to avoid false conclusions from one-off slips."
        ),
    }


def detect_class_misconceptions(subject_id: int = None, quiz_id: int = None) -> dict:
    """Aggregate repeated wrong-answer patterns across all students for faculty review."""
    min_ev = _min_evidence()
    query = (
        db.session.query(StudentAnswer, Question, Topic, QuestionOption)
        .join(QuizAttempt, QuizAttempt.id == StudentAnswer.attempt_id)
        .join(Question, Question.id == StudentAnswer.question_id)
        .join(Topic, Topic.id == Question.topic_id)
        .outerjoin(QuestionOption, QuestionOption.id == StudentAnswer.selected_option_id)
        .filter(
            QuizAttempt.status.in_(["submitted", "auto_submitted"]),
            StudentAnswer.selected_option_id.isnot(None),
            StudentAnswer.is_correct.is_(False),
        )
    )
    if subject_id:
        query = query.filter(Question.subject_id == subject_id)
    if quiz_id:
        query = query.filter(QuizAttempt.quiz_id == quiz_id)

    by_topic = defaultdict(lambda: {
        "topic_id": None,
        "topic_name": "",
        "wrong_count": 0,
        "student_ids": set(),
        "tags": defaultdict(int),
        "common_wrong_options": defaultdict(int),
        "explanation_sample": "",
    })

    for ans, q, topic, opt in query.all():
        b = by_topic[topic.id]
        b["topic_id"] = topic.id
        b["topic_name"] = topic.name
        b["wrong_count"] += 1
        b["student_ids"].add(ans.attempt.student_id)
        if q.misconception_tag:
            b["tags"][q.misconception_tag] += 1
        if opt:
            label = f"{opt.option_text[:80]}"
            b["common_wrong_options"][label] += 1
        if not b["explanation_sample"] and q.explanation:
            b["explanation_sample"] = q.explanation

    items = []
    for b in by_topic.values():
        if b["wrong_count"] < min_ev:
            continue
        top_tag = max(b["tags"].items(), key=lambda x: x[1])[0] if b["tags"] else b["topic_name"]
        top_wrong = sorted(b["common_wrong_options"].items(), key=lambda x: x[1], reverse=True)[:3]
        items.append({
            "topic_id": b["topic_id"],
            "topic_name": b["topic_name"],
            "concept_label": top_tag,
            "wrong_count": b["wrong_count"],
            "affected_students": len(b["student_ids"]),
            "top_wrong_answers": [{"text": k, "count": v} for k, v in top_wrong],
            "explanation_sample": b["explanation_sample"],
        })

    items.sort(key=lambda x: x["wrong_count"], reverse=True)
    return {"min_evidence_required": min_ev, "misconceptions": items}
