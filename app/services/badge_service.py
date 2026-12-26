from app.extensions import db
from app.models import Achievement, Result, StudentAchievement
from app.services.analytics_service import get_confidence_analysis
from app.services.auth_service import push_notification


def evaluate_and_award_badges(student, latest_result: Result, is_adaptive: bool = False):
    """Award achievement badges based on real student milestones."""
    earned_codes = {
        sa.achievement.code
        for sa in StudentAchievement.query.filter_by(student_id=student.id).all()
        if sa.achievement
    }
    total_exams = Result.query.filter_by(student_id=student.id).count()
    to_award = []

    if total_exams >= 1:
        to_award.append("first_exam")
    if total_exams >= 5:
        to_award.append("five_exams")
    if latest_result.percentage >= 100.0:
        to_award.append("perfect_score")
    if latest_result.percentage >= 85.0:
        to_award.append("high_achiever")
    if student.learning_streak >= 3:
        to_award.append("streak_3")
    if student.learning_streak >= 7:
        to_award.append("streak_7")
    if is_adaptive:
        to_award.append("adaptive_master")

    conf = get_confidence_analysis(student.id)
    if conf["total"] >= 5 and conf["calibration_score"] >= 75:
        to_award.append("calibrated")

    awarded = []
    for code in to_award:
        if code in earned_codes:
            continue
        ach = Achievement.query.filter_by(code=code).first()
        if not ach:
            continue
        db.session.add(StudentAchievement(student_id=student.id, achievement_id=ach.id))
        student.xp_points += ach.xp_reward
        push_notification(
            student.user_id,
            f"Badge Unlocked: {ach.name}",
            f"{ach.description} (+{ach.xp_reward} XP)",
            category="success",
            link_url="/student/dashboard",
        )
        awarded.append(ach)

    db.session.commit()
    return awarded
