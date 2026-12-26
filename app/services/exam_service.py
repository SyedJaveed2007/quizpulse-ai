import json
import random
from datetime import datetime, timedelta, timezone
from app.extensions import db
from app.models import (
    ExamActivityLog,
    Question,
    QuestionOption,
    Quiz,
    QuizAttempt,
    QuizQuestion,
    Result,
    Student,
    StudentAnswer,
    StudentConfidence,
)
from app.services.adaptive_engine import record_adaptive_outcome, select_next_question
from app.services.auth_service import push_notification, update_learning_streak
from app.services.badge_service import evaluate_and_award_badges
from app.services.roadmap_service import refresh_student_roadmap


def start_or_resume_attempt(quiz: Quiz, student: Student) -> QuizAttempt:
    existing = QuizAttempt.query.filter_by(
        quiz_id=quiz.id, student_id=student.id, status="in_progress"
    ).first()
    if existing:
        return existing

    now = datetime.now(timezone.utc)
    deadline = now + timedelta(minutes=quiz.duration_minutes)

    attempt = QuizAttempt(
        quiz_id=quiz.id,
        student_id=student.id,
        started_at=now,
        deadline_at=deadline,
        status="in_progress",
        current_difficulty="medium",
    )

    if not quiz.is_adaptive:
        qq_list = quiz.quiz_questions.order_by(QuizQuestion.question_order).all()
        q_ids = [qq.question_id for qq in qq_list]
        if quiz.shuffle_questions:
            random.shuffle(q_ids)
        attempt.question_order_json = json.dumps(q_ids)

        option_map = {}
        for qid in q_ids:
            q = Question.query.get(qid)
            if not q:
                continue
            opt_ids = [o.id for o in q.options]
            if quiz.shuffle_options:
                random.shuffle(opt_ids)
            option_map[str(qid)] = opt_ids
        attempt.option_order_json = json.dumps(option_map)

    db.session.add(attempt)
    db.session.flush()

    db.session.add(
        ExamActivityLog(
            attempt_id=attempt.id,
            student_id=student.id,
            quiz_id=quiz.id,
            event_type="started",
            severity="info",
            details="Student began examination.",
        )
    )
    if quiz.is_adaptive:
        select_next_question(attempt, quiz)

    db.session.commit()
    return attempt


def save_student_answer(attempt: QuizAttempt, question_id: int, option_id: int | None, confidence: str = "medium", time_spent: int = 0) -> StudentAnswer:
    """Persist an answer & confidence selection during an exam WITHOUT exposing correctness."""
    if confidence not in ("low", "medium", "high"):
        confidence = "medium"

    ans = StudentAnswer.query.filter_by(attempt_id=attempt.id, question_id=question_id).first()
    if not ans:
        q = Question.query.get(question_id)
        seq = StudentAnswer.query.filter_by(attempt_id=attempt.id).count() + 1
        ans = StudentAnswer(
            attempt_id=attempt.id,
            question_id=question_id,
            difficulty_at_answer=q.difficulty if q else attempt.current_difficulty,
            sequence_number=seq,
        )
        db.session.add(ans)

    if option_id is not None:
        valid_opt = QuestionOption.query.filter_by(id=option_id, question_id=question_id).first()
        ans.selected_option_id = valid_opt.id if valid_opt else None
    ans.time_spent_seconds = max(0, int(time_spent or 0))

    conf = StudentConfidence.query.filter_by(attempt_id=attempt.id, question_id=question_id).first()
    if not conf:
        conf = StudentConfidence(
            attempt_id=attempt.id,
            question_id=question_id,
            student_id=attempt.student_id,
            confidence_level=confidence,
        )
        db.session.add(conf)
    else:
        conf.confidence_level = confidence

    db.session.commit()
    return ans


def finalize_attempt(attempt: QuizAttempt, auto_submitted: bool = False) -> Result:
    """Server-side grading, negative marking, confidence quadrant tagging, streaks, badges, roadmap."""
    if attempt.status in ("submitted", "auto_submitted") and attempt.result:
        return attempt.result

    quiz = attempt.quiz
    student = attempt.student
    now = datetime.now(timezone.utc)
    started = attempt.started_at
    if started and started.tzinfo is None:
        started = started.replace(tzinfo=timezone.utc)
    time_taken = max(1, int((now - started).total_seconds())) if started else 0

    # Determine expected questions
    marks_overrides = {}
    if quiz.is_adaptive:
        expected_qids = [a.question_id for a in attempt.answers.all()]
    else:
        qq_rows = quiz.quiz_questions.all()
        expected_qids = [qq.question_id for qq in qq_rows]
        marks_overrides = {qq.question_id: qq.marks_override for qq in qq_rows if qq.marks_override is not None}

    score = 0.0
    max_score = 0.0
    correct_count = 0
    wrong_count = 0
    unanswered_count = 0
    negative_deductions = 0.0

    ans_by_qid = {a.question_id: a for a in attempt.answers.all()}
    conf_by_qid = {c.question_id: c for c in attempt.confidences.all()}

    for qid in expected_qids:
        q = Question.query.get(qid)
        if not q:
            continue
        q_marks = float(marks_overrides.get(qid, q.marks if not quiz.is_adaptive else 1.0))
        max_score += q_marks

        ans = ans_by_qid.get(qid)
        if not ans or ans.selected_option_id is None:
            unanswered_count += 1
            if ans:
                ans.is_correct = None
                ans.marks_awarded = 0.0
            continue

        opt = QuestionOption.query.get(ans.selected_option_id)
        is_corr = bool(opt and opt.question_id == q.id and opt.is_correct)
        ans.is_correct = is_corr
        q.times_answered += 1

        if is_corr:
            q.times_correct += 1
            ans.marks_awarded = q_marks
            score += q_marks
            correct_count += 1
        else:
            wrong_count += 1
            neg = float(quiz.negative_marks_per_wrong if quiz.negative_marking_enabled else 0.0)
            ans.marks_awarded = -neg
            score -= neg
            negative_deductions += neg

        # Tag confidence quadrant
        conf = conf_by_qid.get(qid)
        if conf:
            is_high = conf.confidence_level == "high"
            if is_corr and is_high:
                conf.quadrant = "correct_confident"
            elif is_corr:
                conf.quadrant = "correct_uncertain"
            elif is_high:
                conf.quadrant = "incorrect_confident"
            else:
                conf.quadrant = "incorrect_uncertain"

    if quiz.is_adaptive and max_score < quiz.adaptive_question_count:
        max_score = float(len(expected_qids) or quiz.adaptive_question_count)

    score = round(max(0.0, score), 2)
    max_score = round(max_score, 2)
    pct = round((score / max_score) * 100, 2) if max_score > 0 else 0.0
    passed = pct >= float(quiz.passing_percentage)

    attempt.status = "auto_submitted" if auto_submitted else "submitted"
    attempt.submitted_at = now

    result = Result(
        attempt_id=attempt.id,
        quiz_id=quiz.id,
        student_id=student.id,
        score=score,
        max_score=max_score,
        percentage=pct,
        correct_count=correct_count,
        wrong_count=wrong_count,
        unanswered_count=unanswered_count,
        negative_deductions=round(negative_deductions, 2),
        passed=passed,
        time_taken_seconds=time_taken,
        evaluated_at=now,
    )
    db.session.add(result)

    # Log unusual very-fast submission as warning signal (never auto-punish)
    if time_taken < 10 and (correct_count + wrong_count) >= 3:
        attempt.integrity_warning_count += 1
        db.session.add(
            ExamActivityLog(
                attempt_id=attempt.id,
                student_id=student.id,
                quiz_id=quiz.id,
                event_type="unusual_submit",
                severity="medium",
                details=f"Rapid submission completed in {time_taken}s. Treat as warning signal only.",
            )
        )

    db.session.add(
        ExamActivityLog(
            attempt_id=attempt.id,
            student_id=student.id,
            quiz_id=quiz.id,
            event_type="submitted",
            severity="info",
            details="Auto-submitted on timer expiry." if auto_submitted else "Submitted by student.",
        )
    )

    student.xp_points += int(round(pct / 2))
    update_learning_streak(student)

    push_notification(
        student.user_id,
        f"Result Ready: {quiz.title}",
        f"You scored {score}/{max_score} ({pct:.1f}%).",
        category="success" if passed else "warning",
        link_url=f"/student/results/{attempt.id}",
    )

    db.session.commit()

    # Post-exam intelligence updates
    evaluate_and_award_badges(student, result, is_adaptive=quiz.is_adaptive)
    refresh_student_roadmap(student.id, subject_id=quiz.subject_id)

    return result
