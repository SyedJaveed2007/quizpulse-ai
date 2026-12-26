from datetime import datetime, timezone
from app.extensions import db


def utcnow():
    return datetime.now(timezone.utc)


class PerformancePrediction(db.Model):
    __tablename__ = "performance_predictions"

    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(
        db.Integer, db.ForeignKey("students.id", ondelete="CASCADE"), nullable=False, index=True
    )
    subject_id = db.Column(db.Integer, db.ForeignKey("subjects.id", ondelete="SET NULL"), nullable=True)
    model_name = db.Column(db.String(80), nullable=False)
    status = db.Column(db.String(25), default="insufficient_data", nullable=False)  # available, insufficient_data
    predicted_score_low = db.Column(db.Float, nullable=True)
    predicted_score_high = db.Column(db.Float, nullable=True)
    predicted_category = db.Column(db.String(40), nullable=True)
    risk_level = db.Column(db.String(20), default="unknown", nullable=False)  # low, medium, high, unknown
    confidence_note = db.Column(db.String(255), nullable=True)
    factors_json = db.Column(db.Text, nullable=True)
    training_sample_size = db.Column(db.Integer, default=0, nullable=False)
    created_at = db.Column(db.DateTime, default=utcnow)

    student = db.relationship("Student", backref="predictions")


class LearningRoadmap(db.Model):
    __tablename__ = "learning_roadmaps"

    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(
        db.Integer, db.ForeignKey("students.id", ondelete="CASCADE"), nullable=False, index=True
    )
    subject_id = db.Column(db.Integer, db.ForeignKey("subjects.id", ondelete="SET NULL"), nullable=True)
    title = db.Column(db.String(180), nullable=False)
    completion_percentage = db.Column(db.Float, default=0.0, nullable=False)
    next_recommended_topic_id = db.Column(
        db.Integer, db.ForeignKey("topics.id", ondelete="SET NULL"), nullable=True
    )
    daily_practice_minutes = db.Column(db.Integer, default=30, nullable=False)
    summary = db.Column(db.Text, nullable=True)
    updated_at = db.Column(db.DateTime, default=utcnow, onupdate=utcnow)
    created_at = db.Column(db.DateTime, default=utcnow)

    subject = db.relationship("Subject")
    next_topic = db.relationship("Topic")
    items = db.relationship(
        "LearningProgress",
        backref="roadmap",
        lazy="dynamic",
        cascade="all, delete-orphan",
        order_by="LearningProgress.priority_order",
    )


class LearningProgress(db.Model):
    __tablename__ = "learning_progress"
    __table_args__ = (db.UniqueConstraint("roadmap_id", "topic_id", name="uq_roadmap_topic"),)

    id = db.Column(db.Integer, primary_key=True)
    roadmap_id = db.Column(
        db.Integer, db.ForeignKey("learning_roadmaps.id", ondelete="CASCADE"), nullable=False
    )
    student_id = db.Column(
        db.Integer, db.ForeignKey("students.id", ondelete="CASCADE"), nullable=False, index=True
    )
    topic_id = db.Column(db.Integer, db.ForeignKey("topics.id", ondelete="CASCADE"), nullable=False)
    status = db.Column(db.String(25), default="not_started", nullable=False)  # not_started, in_progress, needs_review, mastered
    accuracy_percentage = db.Column(db.Float, default=0.0, nullable=False)
    attempts_count = db.Column(db.Integer, default=0, nullable=False)
    priority_order = db.Column(db.Integer, default=1, nullable=False)
    reason = db.Column(db.String(255), nullable=True)
    recommended_minutes = db.Column(db.Integer, default=20, nullable=False)
    updated_at = db.Column(db.DateTime, default=utcnow, onupdate=utcnow)

    topic = db.relationship("Topic")


class Achievement(db.Model):
    __tablename__ = "achievements"

    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(60), unique=True, nullable=False)
    name = db.Column(db.String(120), nullable=False)
    description = db.Column(db.String(255), nullable=False)
    icon = db.Column(db.String(60), default="bi-award", nullable=False)
    color = db.Column(db.String(30), default="primary", nullable=False)
    xp_reward = db.Column(db.Integer, default=50, nullable=False)


class StudentAchievement(db.Model):
    __tablename__ = "student_achievements"
    __table_args__ = (
        db.UniqueConstraint("student_id", "achievement_id", name="uq_student_achievement"),
    )

    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(
        db.Integer, db.ForeignKey("students.id", ondelete="CASCADE"), nullable=False
    )
    achievement_id = db.Column(
        db.Integer, db.ForeignKey("achievements.id", ondelete="CASCADE"), nullable=False
    )
    earned_at = db.Column(db.DateTime, default=utcnow)

    achievement = db.relationship("Achievement")
