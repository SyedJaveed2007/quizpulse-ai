import hashlib
import re
from datetime import datetime, timezone
from app.extensions import db


def utcnow():
    return datetime.now(timezone.utc)


def compute_question_hash(text: str) -> str:
    """Normalize whitespace/punctuation and return SHA-256 hex digest for duplicate detection."""
    cleaned = re.sub(r"[^a-z0-9\s]", "", (text or "").lower())
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return hashlib.sha256(cleaned.encode("utf-8")).hexdigest()


class Subject(db.Model):
    __tablename__ = "subjects"

    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(30), unique=True, nullable=False)
    name = db.Column(db.String(120), nullable=False)
    description = db.Column(db.Text, nullable=True)
    created_by = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = db.Column(db.DateTime, default=utcnow)

    topics = db.relationship("Topic", backref="subject", lazy="dynamic", cascade="all, delete-orphan")
    questions = db.relationship("Question", backref="subject", lazy="dynamic", cascade="all, delete-orphan")
    quizzes = db.relationship("Quiz", backref="subject", lazy="dynamic", cascade="all, delete-orphan")

    def __repr__(self):
        return f"<Subject {self.code}: {self.name}>"


class Topic(db.Model):
    __tablename__ = "topics"
    __table_args__ = (db.UniqueConstraint("subject_id", "name", name="uq_subject_topic"),)

    id = db.Column(db.Integer, primary_key=True)
    subject_id = db.Column(
        db.Integer, db.ForeignKey("subjects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name = db.Column(db.String(120), nullable=False)
    description = db.Column(db.Text, nullable=True)
    level_order = db.Column(db.Integer, default=1, nullable=False)
    created_at = db.Column(db.DateTime, default=utcnow)

    questions = db.relationship("Question", backref="topic", lazy="dynamic", cascade="all, delete-orphan")

    def __repr__(self):
        return f"<Topic {self.name}>"


class TopicDependency(db.Model):
    """Directed prerequisite edge: prerequisite_topic_id -> topic_id."""

    __tablename__ = "topic_dependencies"
    __table_args__ = (
        db.UniqueConstraint("topic_id", "prerequisite_topic_id", name="uq_topic_prereq"),
    )

    id = db.Column(db.Integer, primary_key=True)
    topic_id = db.Column(db.Integer, db.ForeignKey("topics.id", ondelete="CASCADE"), nullable=False)
    prerequisite_topic_id = db.Column(
        db.Integer, db.ForeignKey("topics.id", ondelete="CASCADE"), nullable=False
    )
    weight = db.Column(db.Float, default=1.0, nullable=False)
    created_at = db.Column(db.DateTime, default=utcnow)

    topic = db.relationship("Topic", foreign_keys=[topic_id], backref="prerequisite_links")
    prerequisite = db.relationship("Topic", foreign_keys=[prerequisite_topic_id], backref="unlocks_links")


class Question(db.Model):
    __tablename__ = "questions"

    id = db.Column(db.Integer, primary_key=True)
    subject_id = db.Column(
        db.Integer, db.ForeignKey("subjects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    topic_id = db.Column(
        db.Integer, db.ForeignKey("topics.id", ondelete="CASCADE"), nullable=False, index=True
    )
    created_by = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    question_text = db.Column(db.Text, nullable=False)
    normalized_hash = db.Column(db.String(64), nullable=True, index=True)
    question_type = db.Column(db.String(20), default="mcq", nullable=False)  # mcq, true_false
    difficulty = db.Column(db.String(20), default="medium", nullable=False, index=True)  # easy, medium, hard
    marks = db.Column(db.Float, default=1.0, nullable=False)
    negative_marks = db.Column(db.Float, default=0.0, nullable=False)
    explanation = db.Column(db.Text, nullable=True)
    misconception_tag = db.Column(db.String(120), nullable=True)
    source = db.Column(db.String(20), default="manual", nullable=False)  # manual, ai_generated
    status = db.Column(db.String(20), default="approved", nullable=False, index=True)  # draft, approved, rejected, archived
    times_answered = db.Column(db.Integer, default=0, nullable=False)
    times_correct = db.Column(db.Integer, default=0, nullable=False)
    created_at = db.Column(db.DateTime, default=utcnow)
    updated_at = db.Column(db.DateTime, default=utcnow, onupdate=utcnow)

    options = db.relationship(
        "QuestionOption",
        backref="question",
        lazy="joined",
        cascade="all, delete-orphan",
        order_by="QuestionOption.option_label",
    )

    @property
    def accuracy_rate(self):
        if self.times_answered == 0:
            return None
        return round((self.times_correct / self.times_answered) * 100, 1)

    @property
    def correct_option(self):
        for opt in self.options:
            if opt.is_correct:
                return opt
        return None

    def update_hash(self):
        self.normalized_hash = compute_question_hash(self.question_text)

    def __repr__(self):
        return f"<Question {self.id} [{self.difficulty}/{self.status}]>"


class QuestionOption(db.Model):
    __tablename__ = "question_options"

    id = db.Column(db.Integer, primary_key=True)
    question_id = db.Column(
        db.Integer, db.ForeignKey("questions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    option_label = db.Column(db.String(4), nullable=False)  # A, B, C, D
    option_text = db.Column(db.Text, nullable=False)
    is_correct = db.Column(db.Boolean, default=False, nullable=False)
    misconception_hint = db.Column(db.String(255), nullable=True)

    def __repr__(self):
        return f"<Option {self.option_label} Q{self.question_id}>"
