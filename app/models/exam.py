from datetime import datetime, timezone
from app.extensions import db


def utcnow():
    return datetime.now(timezone.utc)


class Quiz(db.Model):
    __tablename__ = "quizzes"

    id = db.Column(db.Integer, primary_key=True)
    subject_id = db.Column(
        db.Integer, db.ForeignKey("subjects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    created_by = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    title = db.Column(db.String(180), nullable=False)
    description = db.Column(db.Text, nullable=True)
    duration_minutes = db.Column(db.Integer, default=20, nullable=False)
    total_marks = db.Column(db.Float, default=0.0, nullable=False)
    passing_percentage = db.Column(db.Float, default=40.0, nullable=False)
    negative_marking_enabled = db.Column(db.Boolean, default=False, nullable=False)
    negative_marks_per_wrong = db.Column(db.Float, default=0.0, nullable=False)
    is_adaptive = db.Column(db.Boolean, default=False, nullable=False)
    adaptive_question_count = db.Column(db.Integer, default=10, nullable=False)
    shuffle_questions = db.Column(db.Boolean, default=True, nullable=False)
    shuffle_options = db.Column(db.Boolean, default=True, nullable=False)
    scheduled_at = db.Column(db.DateTime, nullable=True)
    expires_at = db.Column(db.DateTime, nullable=True)
    status = db.Column(db.String(20), default="published", nullable=False, index=True)  # draft, published, closed
    target_class = db.Column(db.String(80), nullable=True)
    department = db.Column(db.String(100), nullable=True, index=True)
    created_at = db.Column(db.DateTime, default=utcnow)
    updated_at = db.Column(db.DateTime, default=utcnow, onupdate=utcnow)

    quiz_questions = db.relationship(
        "QuizQuestion",
        backref="quiz",
        lazy="dynamic",
        cascade="all, delete-orphan",
        order_by="QuizQuestion.question_order",
    )
    attempts = db.relationship("QuizAttempt", backref="quiz", lazy="dynamic", cascade="all, delete-orphan")
    results = db.relationship("Result", backref="quiz", lazy="dynamic", cascade="all, delete-orphan")

    def recalculate_total_marks(self):
        if self.is_adaptive:
            self.total_marks = float(self.adaptive_question_count)
            return
        total = 0.0
        for qq in self.quiz_questions.all():
            if qq.marks_override is not None:
                total += float(qq.marks_override)
            elif qq.question:
                total += float(qq.question.marks)
        self.total_marks = round(total, 2)

    @property
    def question_count(self):
        if self.is_adaptive:
            return self.adaptive_question_count
        return self.quiz_questions.count()

    def __repr__(self):
        return f"<Quiz {self.title}>"


class QuizQuestion(db.Model):
    __tablename__ = "quiz_questions"
    __table_args__ = (db.UniqueConstraint("quiz_id", "question_id", name="uq_quiz_question"),)

    id = db.Column(db.Integer, primary_key=True)
    quiz_id = db.Column(db.Integer, db.ForeignKey("quizzes.id", ondelete="CASCADE"), nullable=False, index=True)
    question_id = db.Column(db.Integer, db.ForeignKey("questions.id", ondelete="CASCADE"), nullable=False)
    question_order = db.Column(db.Integer, default=0, nullable=False)
    marks_override = db.Column(db.Float, nullable=True)

    question = db.relationship("Question", backref="quiz_links")


class QuizAttempt(db.Model):
    __tablename__ = "quiz_attempts"

    id = db.Column(db.Integer, primary_key=True)
    quiz_id = db.Column(db.Integer, db.ForeignKey("quizzes.id", ondelete="CASCADE"), nullable=False, index=True)
    student_id = db.Column(
        db.Integer, db.ForeignKey("students.id", ondelete="CASCADE"), nullable=False, index=True
    )
    started_at = db.Column(db.DateTime, default=utcnow)
    submitted_at = db.Column(db.DateTime, nullable=True)
    deadline_at = db.Column(db.DateTime, nullable=True)
    status = db.Column(db.String(25), default="in_progress", nullable=False, index=True)  # in_progress, submitted, auto_submitted
    current_difficulty = db.Column(db.String(20), default="medium", nullable=False)
    consecutive_correct = db.Column(db.Integer, default=0, nullable=False)
    consecutive_wrong = db.Column(db.Integer, default=0, nullable=False)
    adaptive_history_json = db.Column(db.Text, nullable=True)
    question_order_json = db.Column(db.Text, nullable=True)
    option_order_json = db.Column(db.Text, nullable=True)
    integrity_warning_count = db.Column(db.Integer, default=0, nullable=False)

    answers = db.relationship(
        "StudentAnswer", backref="attempt", lazy="dynamic", cascade="all, delete-orphan"
    )
    confidences = db.relationship(
        "StudentConfidence", backref="attempt", lazy="dynamic", cascade="all, delete-orphan"
    )
    result = db.relationship(
        "Result", backref="attempt", uselist=False, cascade="all, delete-orphan"
    )
    activity_logs = db.relationship(
        "ExamActivityLog", backref="attempt", lazy="dynamic", cascade="all, delete-orphan"
    )


class StudentAnswer(db.Model):
    __tablename__ = "student_answers"
    __table_args__ = (db.UniqueConstraint("attempt_id", "question_id", name="uq_attempt_question"),)

    id = db.Column(db.Integer, primary_key=True)
    attempt_id = db.Column(
        db.Integer, db.ForeignKey("quiz_attempts.id", ondelete="CASCADE"), nullable=False, index=True
    )
    question_id = db.Column(
        db.Integer, db.ForeignKey("questions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    selected_option_id = db.Column(
        db.Integer, db.ForeignKey("question_options.id", ondelete="SET NULL"), nullable=True
    )
    is_correct = db.Column(db.Boolean, nullable=True)
    marks_awarded = db.Column(db.Float, default=0.0, nullable=False)
    difficulty_at_answer = db.Column(db.String(20), nullable=True)
    sequence_number = db.Column(db.Integer, default=0, nullable=False)
    time_spent_seconds = db.Column(db.Integer, default=0, nullable=False)
    answered_at = db.Column(db.DateTime, default=utcnow, onupdate=utcnow)

    question = db.relationship("Question")
    selected_option = db.relationship("QuestionOption")


class StudentConfidence(db.Model):
    __tablename__ = "student_confidence"
    __table_args__ = (
        db.UniqueConstraint("attempt_id", "question_id", name="uq_conf_attempt_question"),
    )

    id = db.Column(db.Integer, primary_key=True)
    attempt_id = db.Column(
        db.Integer, db.ForeignKey("quiz_attempts.id", ondelete="CASCADE"), nullable=False, index=True
    )
    question_id = db.Column(db.Integer, db.ForeignKey("questions.id", ondelete="CASCADE"), nullable=False)
    student_id = db.Column(
        db.Integer, db.ForeignKey("students.id", ondelete="CASCADE"), nullable=False, index=True
    )
    confidence_level = db.Column(db.String(15), default="medium", nullable=False)  # low, medium, high
    quadrant = db.Column(db.String(40), nullable=True)
    created_at = db.Column(db.DateTime, default=utcnow)
    updated_at = db.Column(db.DateTime, default=utcnow, onupdate=utcnow)

    question = db.relationship("Question")


class Result(db.Model):
    __tablename__ = "results"

    id = db.Column(db.Integer, primary_key=True)
    attempt_id = db.Column(
        db.Integer, db.ForeignKey("quiz_attempts.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    quiz_id = db.Column(db.Integer, db.ForeignKey("quizzes.id", ondelete="CASCADE"), nullable=False, index=True)
    student_id = db.Column(
        db.Integer, db.ForeignKey("students.id", ondelete="CASCADE"), nullable=False, index=True
    )
    score = db.Column(db.Float, default=0.0, nullable=False)
    max_score = db.Column(db.Float, default=0.0, nullable=False)
    percentage = db.Column(db.Float, default=0.0, nullable=False)
    correct_count = db.Column(db.Integer, default=0, nullable=False)
    wrong_count = db.Column(db.Integer, default=0, nullable=False)
    unanswered_count = db.Column(db.Integer, default=0, nullable=False)
    negative_deductions = db.Column(db.Float, default=0.0, nullable=False)
    passed = db.Column(db.Boolean, default=False, nullable=False)
    time_taken_seconds = db.Column(db.Integer, default=0, nullable=False)
    evaluated_at = db.Column(db.DateTime, default=utcnow, index=True)
