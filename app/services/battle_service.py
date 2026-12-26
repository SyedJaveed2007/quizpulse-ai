import json
import random
import string
from datetime import datetime, timezone
from app.extensions import db
from app.models import Question, QuestionOption, QuizRoom, QuizRoomParticipant


def _generate_code(length: int = 6) -> str:
    alphabet = string.ascii_uppercase + string.digits
    for _ in range(20):
        code = "".join(random.choices(alphabet, k=length))
        if not QuizRoom.query.filter_by(room_code=code).first():
            return code
    return "".join(random.choices(alphabet, k=8))


def create_battle_room(host_user_id: int, subject_id: int, title: str, question_count: int = 5, duration_seconds: int = 20):
    pool = Question.query.filter_by(subject_id=subject_id, status="approved").all()
    if not pool:
        return None, "No approved questions available for this subject yet."
    selected = random.sample(pool, min(question_count, len(pool)))
    room = QuizRoom(
        room_code=_generate_code(6),
        host_user_id=host_user_id,
        subject_id=subject_id,
        title=title.strip()[:150] or "QuizPulse Live Battle",
        question_ids_json=json.dumps([q.id for q in selected]),
        question_duration_seconds=max(10, min(60, int(duration_seconds))),
        current_question_index=-1,
        status="waiting",
    )
    db.session.add(room)
    db.session.commit()
    return room, None


def join_battle_room(room: QuizRoom, user_id: int, display_name: str):
    existing = QuizRoomParticipant.query.filter_by(room_id=room.id, user_id=user_id).first()
    if existing:
        return existing
    participant = QuizRoomParticipant(
        room_id=room.id,
        user_id=user_id,
        display_name=display_name[:100],
        score=0,
        correct_count=0,
        answered_indices_json="[]",
    )
    db.session.add(participant)
    db.session.commit()
    return participant


def get_leaderboard_payload(room: QuizRoom) -> list:
    parts = (
        QuizRoomParticipant.query.filter_by(room_id=room.id)
        .order_by(QuizRoomParticipant.score.desc(), QuizRoomParticipant.correct_count.desc())
        .all()
    )
    return [
        {
            "rank": idx,
            "user_id": p.user_id,
            "display_name": p.display_name,
            "score": p.score,
            "correct_count": p.correct_count,
        }
        for idx, p in enumerate(parts, start=1)
    ]


def get_current_question_payload(room: QuizRoom) -> dict | None:
    """Return current question WITHOUT revealing which option is correct."""
    q_ids = json.loads(room.question_ids_json or "[]")
    if room.current_question_index < 0 or room.current_question_index >= len(q_ids):
        return None
    q = Question.query.get(q_ids[room.current_question_index])
    if not q:
        return None
    started = room.current_question_started_at
    if started and started.tzinfo is None:
        started = started.replace(tzinfo=timezone.utc)
    elapsed = (datetime.now(timezone.utc) - started).total_seconds() if started else 0
    remaining = max(0, int(room.question_duration_seconds - elapsed))
    return {
        "index": room.current_question_index,
        "total": len(q_ids),
        "question_id": q.id,
        "question_text": q.question_text,
        "difficulty": q.difficulty,
        "duration_seconds": room.question_duration_seconds,
        "remaining_seconds": remaining,
        "options": [
            {"id": o.id, "label": o.option_label, "text": o.option_text}
            for o in q.options
        ],
    }


def score_battle_answer(room: QuizRoom, user_id: int, option_id: int) -> dict:
    """Server-authoritative scoring based on correctness and response speed."""
    if room.status != "active":
        return {"accepted": False, "error": "Battle is not active."}

    participant = QuizRoomParticipant.query.filter_by(room_id=room.id, user_id=user_id).first()
    if not participant:
        return {"accepted": False, "error": "Not a participant in this room."}

    answered = json.loads(participant.answered_indices_json or "[]")
    idx = room.current_question_index
    if idx in answered:
        return {"accepted": False, "error": "Already answered this question."}

    q_ids = json.loads(room.question_ids_json or "[]")
    if idx < 0 or idx >= len(q_ids):
        return {"accepted": False, "error": "Invalid question index."}

    question = Question.query.get(q_ids[idx])
    option = QuestionOption.query.filter_by(id=option_id, question_id=question.id).first()
    if not option:
        return {"accepted": False, "error": "Invalid answer option."}

    started = room.current_question_started_at
    if started and started.tzinfo is None:
        started = started.replace(tzinfo=timezone.utc)
    elapsed = (datetime.now(timezone.utc) - started).total_seconds() if started else room.question_duration_seconds
    time_left = max(0.0, room.question_duration_seconds - elapsed)

    points = 0
    is_correct = bool(option.is_correct)
    if is_correct and time_left > 0:
        speed_bonus = int((time_left / room.question_duration_seconds) * 500)
        points = 500 + speed_bonus
        participant.score += points
        participant.correct_count += 1
    elif is_correct:
        points = 500
        participant.score += points
        participant.correct_count += 1

    answered.append(idx)
    participant.answered_indices_json = json.dumps(answered)
    db.session.commit()

    return {
        "accepted": True,
        "is_correct": is_correct,
        "points_awarded": points,
        "total_score": participant.score,
        "leaderboard": get_leaderboard_payload(room),
    }
