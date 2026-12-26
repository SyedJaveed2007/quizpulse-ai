import json
import random
from app.models import Question, StudentAnswer

DIFFICULTY_LEVELS = ["easy", "medium", "hard"]

ALGORITHM_EXPLANATION = {
    "title": "Rule-Based Adaptive Difficulty Engine",
    "note": "This module uses a deterministic, transparent rule-based algorithm (not deep learning or generative AI) to adjust question difficulty during an exam.",
    "rules": [
        "Every adaptive attempt starts at Medium difficulty.",
        "After 2 consecutive correct answers, difficulty steps up one tier (Easy -> Medium -> Hard).",
        "After 2 consecutive incorrect answers, difficulty steps down one tier (Hard -> Medium -> Easy).",
        "Changing difficulty resets the streak counter to prevent rapid oscillation.",
        "Questions are never repeated within the same attempt.",
        "If no unasked questions remain at the target difficulty, the engine picks the closest available tier.",
        "Total question count is capped at the exam's configured balanced target.",
    ],
}


def get_history(attempt) -> list:
    if not attempt.adaptive_history_json:
        return []
    try:
        return json.loads(attempt.adaptive_history_json)
    except (ValueError, TypeError):
        return []


def save_history(attempt, history: list):
    attempt.adaptive_history_json = json.dumps(history)


def _candidate_tiers(target: str) -> list:
    if target == "easy":
        return ["easy", "medium", "hard"]
    if target == "hard":
        return ["hard", "medium", "easy"]
    return ["medium", "easy", "hard"]


def select_next_question(attempt, quiz) -> Question | None:
    """Pick the next unseen approved question matching the student's current adaptive tier."""
    answered_ids = {
        row.question_id
        for row in StudentAnswer.query.filter_by(attempt_id=attempt.id).all()
    }
    history = get_history(attempt)
    if len(answered_ids) >= quiz.adaptive_question_count:
        return None

    # Include any already-issued unanswered question in history to avoid switching mid-question
    if history and history[-1].get("answered") is False:
        pending_q = Question.query.get(history[-1]["question_id"])
        if pending_q and pending_q.id not in answered_ids:
            return pending_q

    target_diff = attempt.current_difficulty or "medium"
    for tier in _candidate_tiers(target_diff):
        pool = (
            Question.query.filter_by(
                subject_id=quiz.subject_id, status="approved", difficulty=tier
            )
            .filter(~Question.id.in_(answered_ids) if answered_ids else True)
            .all()
        )
        if pool:
            chosen = random.choice(pool)
            history.append({
                "step": len(history) + 1,
                "question_id": chosen.id,
                "target_difficulty": target_diff,
                "actual_difficulty": chosen.difficulty,
                "answered": False,
                "is_correct": None,
                "next_difficulty": target_diff,
            })
            save_history(attempt, history)
            return chosen
    return None


def record_adaptive_outcome(attempt, question: Question, is_correct: bool) -> str:
    """Update streak counters and transition difficulty tier after an answer."""
    old_diff = attempt.current_difficulty or "medium"
    idx = DIFFICULTY_LEVELS.index(old_diff) if old_diff in DIFFICULTY_LEVELS else 1

    if is_correct:
        attempt.consecutive_correct += 1
        attempt.consecutive_wrong = 0
        if attempt.consecutive_correct >= 2 and idx < len(DIFFICULTY_LEVELS) - 1:
            idx += 1
            attempt.consecutive_correct = 0
    else:
        attempt.consecutive_wrong += 1
        attempt.consecutive_correct = 0
        if attempt.consecutive_wrong >= 2 and idx > 0:
            idx -= 1
            attempt.consecutive_wrong = 0

    new_diff = DIFFICULTY_LEVELS[idx]
    attempt.current_difficulty = new_diff

    history = get_history(attempt)
    if history and history[-1].get("question_id") == question.id:
        history[-1]["answered"] = True
        history[-1]["is_correct"] = bool(is_correct)
        history[-1]["next_difficulty"] = new_diff
        history[-1]["transition"] = (
            f"{old_diff} -> {new_diff}" if new_diff != old_diff else f"stayed {old_diff}"
        )
    else:
        history.append({
            "step": len(history) + 1,
            "question_id": question.id,
            "target_difficulty": old_diff,
            "actual_difficulty": question.difficulty,
            "answered": True,
            "is_correct": bool(is_correct),
            "next_difficulty": new_diff,
            "transition": f"{old_diff} -> {new_diff}" if new_diff != old_diff else f"stayed {old_diff}",
        })
    save_history(attempt, history)
    return new_diff
