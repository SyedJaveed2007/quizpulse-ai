from datetime import datetime, timezone
from app.extensions import db


def utcnow():
    return datetime.now(timezone.utc)


class QuizRoom(db.Model):
    __tablename__ = "quiz_rooms"

    id = db.Column(db.Integer, primary_key=True)
    room_code = db.Column(db.String(10), unique=True, nullable=False, index=True)
    host_user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    subject_id = db.Column(db.Integer, db.ForeignKey("subjects.id", ondelete="CASCADE"), nullable=False)
    title = db.Column(db.String(150), nullable=False)
    question_ids_json = db.Column(db.Text, nullable=False)
    question_duration_seconds = db.Column(db.Integer, default=20, nullable=False)
    current_question_index = db.Column(db.Integer, default=-1, nullable=False)
    current_question_started_at = db.Column(db.DateTime, nullable=True)
    status = db.Column(db.String(20), default="waiting", nullable=False)  # waiting, active, finished
    created_at = db.Column(db.DateTime, default=utcnow)

    host = db.relationship("User", foreign_keys=[host_user_id])
    subject = db.relationship("Subject")
    participants = db.relationship(
        "QuizRoomParticipant",
        backref="room",
        lazy="dynamic",
        cascade="all, delete-orphan",
        order_by="QuizRoomParticipant.score.desc()",
    )


class QuizRoomParticipant(db.Model):
    __tablename__ = "quiz_room_participants"
    __table_args__ = (db.UniqueConstraint("room_id", "user_id", name="uq_room_user"),)

    id = db.Column(db.Integer, primary_key=True)
    room_id = db.Column(db.Integer, db.ForeignKey("quiz_rooms.id", ondelete="CASCADE"), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    display_name = db.Column(db.String(100), nullable=False)
    score = db.Column(db.Integer, default=0, nullable=False)
    correct_count = db.Column(db.Integer, default=0, nullable=False)
    answered_indices_json = db.Column(db.Text, default="[]", nullable=False)
    joined_at = db.Column(db.DateTime, default=utcnow)


class ExamActivityLog(db.Model):
    __tablename__ = "exam_activity_logs"

    id = db.Column(db.Integer, primary_key=True)
    attempt_id = db.Column(
        db.Integer, db.ForeignKey("quiz_attempts.id", ondelete="CASCADE"), nullable=False, index=True
    )
    student_id = db.Column(db.Integer, db.ForeignKey("students.id", ondelete="CASCADE"), nullable=False)
    quiz_id = db.Column(db.Integer, db.ForeignKey("quizzes.id", ondelete="CASCADE"), nullable=False, index=True)
    event_type = db.Column(db.String(40), nullable=False)  # tab_hidden, fullscreen_exit, page_reload, unusual_submit, started, submitted
    severity = db.Column(db.String(15), default="low", nullable=False)  # info, low, medium
    details = db.Column(db.String(255), nullable=True)
    created_at = db.Column(db.DateTime, default=utcnow)

    student = db.relationship("Student")
    quiz = db.relationship("Quiz")
