import csv
import io
import json
from flask import Blueprint, Response, flash, redirect, render_template, request, send_file, session, url_for
from flask_login import current_user, login_required
from sqlalchemy import func
from app.extensions import db
from app.ml.predictor import get_model_status, predict_student_performance
from app.models import (
    ExamActivityLog,
    Question,
    QuestionOption,
    Quiz,
    QuizAttempt,
    QuizQuestion,
    Result,
    Student,
    Subject,
    Topic,
    TopicDependency,
    User,
)
from app.services.adaptive_engine import ALGORITHM_EXPLANATION
from app.services.analytics_service import (
    get_admin_charts_data,
    get_admin_dashboard_metrics,
    get_at_risk_students,
    get_class_weakness_heatmap,
    get_confidence_analysis,
)
from app.services.auth_service import admin_required, push_notification
from app.services.duplicate_detector import find_similar_questions
from app.services.llm_service import generate_questions_ai, get_llm_status
from app.services.misconception_service import detect_class_misconceptions, detect_student_misconceptions
from app.services.pdf_service import generate_class_report_pdf, generate_student_report_pdf

admin_bp = Blueprint("admin", __name__, url_prefix="/admin")


@admin_bp.route("/dashboard")
@login_required
@admin_required
def dashboard():
    metrics = get_admin_dashboard_metrics()
    at_risk = get_at_risk_students()
    ml_status = get_model_status()
    return render_template(
        "admin/dashboard.html",
        metrics=metrics,
        at_risk=at_risk[:6],
        ml_status=ml_status,
        llm_status=get_llm_status(),
    )


# ----------------- Subjects, Topics & Prerequisites -----------------
@admin_bp.route("/curriculum", methods=["GET", "POST"])
@login_required
@admin_required
def curriculum():
    if request.method == "POST":
        action = request.form.get("action")
        if action == "add_subject":
            code = request.form.get("code", "").strip().upper()
            name = request.form.get("name", "").strip()
            desc = request.form.get("description", "").strip()
            if not code or not name:
                flash("Subject code and name are required.", "danger")
            elif Subject.query.filter_by(code=code).first():
                flash("A subject with that code already exists.", "warning")
            else:
                db.session.add(Subject(code=code, name=name, description=desc, created_by=current_user.id))
                db.session.commit()
                flash(f"Subject '{name}' created.", "success")
        elif action == "add_topic":
            subject_id = request.form.get("subject_id", type=int)
            name = request.form.get("name", "").strip()
            desc = request.form.get("description", "").strip()
            level_order = request.form.get("level_order", type=int) or 1
            if not subject_id or not name:
                flash("Subject and topic name are required.", "danger")
            elif Topic.query.filter_by(subject_id=subject_id, name=name).first():
                flash("Topic already exists in this subject.", "warning")
            else:
                db.session.add(Topic(subject_id=subject_id, name=name, description=desc, level_order=level_order))
                db.session.commit()
                flash(f"Topic '{name}' added.", "success")
        elif action == "add_dependency":
            topic_id = request.form.get("topic_id", type=int)
            prereq_id = request.form.get("prerequisite_topic_id", type=int)
            if not topic_id or not prereq_id or topic_id == prereq_id:
                flash("Choose two distinct topics for prerequisite mapping.", "danger")
            elif TopicDependency.query.filter_by(topic_id=topic_id, prerequisite_topic_id=prereq_id).first():
                flash("That dependency already exists.", "warning")
            else:
                db.session.add(TopicDependency(topic_id=topic_id, prerequisite_topic_id=prereq_id))
                db.session.commit()
                flash("Prerequisite link saved to Knowledge Graph.", "success")
        return redirect(url_for("admin.curriculum"))

    subjects = Subject.query.order_by(Subject.name).all()
    topics = Topic.query.order_by(Topic.subject_id, Topic.level_order).all()
    dependencies = TopicDependency.query.all()
    return render_template("admin/curriculum.html", subjects=subjects, topics=topics, dependencies=dependencies)


# ----------------- Question Bank -----------------
@admin_bp.route("/questions")
@login_required
@admin_required
def questions():
    subject_id = request.args.get("subject_id", type=int)
    difficulty = request.args.get("difficulty", "").strip()
    status = request.args.get("status", "").strip()
    search = request.args.get("q", "").strip()

    query = Question.query
    if subject_id:
        query = query.filter_by(subject_id=subject_id)
    if difficulty in ("easy", "medium", "hard"):
        query = query.filter_by(difficulty=difficulty)
    if status in ("draft", "approved", "rejected", "archived"):
        query = query.filter_by(status=status)
    if search:
        query = query.filter(Question.question_text.ilike(f"%{search}%"))

    q_list = query.order_by(Question.created_at.desc()).all()
    subjects = Subject.query.order_by(Subject.name).all()
    return render_template(
        "admin/questions.html",
        questions=q_list,
        subjects=subjects,
        filters={"subject_id": subject_id, "difficulty": difficulty, "status": status, "q": search},
    )


@admin_bp.route("/questions/new", methods=["GET", "POST"])
@login_required
@admin_required
def create_question():
    subjects = Subject.query.order_by(Subject.name).all()
    topics = Topic.query.order_by(Topic.subject_id, Topic.level_order).all()
    if request.method == "POST":
        subject_id = request.form.get("subject_id", type=int)
        topic_id = request.form.get("topic_id", type=int)
        question_text = request.form.get("question_text", "").strip()
        q_type = request.form.get("question_type", "mcq")
        difficulty = request.form.get("difficulty", "medium")
        marks = float(request.form.get("marks", 1) or 1)
        explanation = request.form.get("explanation", "").strip()
        misconception_tag = request.form.get("misconception_tag", "").strip()[:120]
        correct_label = request.form.get("correct_option", "A")
        allow_duplicate = bool(request.form.get("allow_duplicate"))

        if not subject_id or not topic_id or not question_text:
            flash("Subject, topic, and question text are required.", "danger")
            return render_template("admin/question_form.html", subjects=subjects, topics=topics, question=None)

        dups = find_similar_questions(question_text, subject_id=subject_id)
        if dups and not allow_duplicate:
            flash(
                f"Potential duplicate detected ({int(dups[0]['similarity']*100)}% similar to Question #{dups[0]['id']}). "
                "Review below or check 'Save anyway' to proceed.",
                "warning",
            )
            return render_template(
                "admin/question_form.html",
                subjects=subjects,
                topics=topics,
                question=None,
                duplicates=dups,
                form_data=request.form,
            )

        q = Question(
            subject_id=subject_id,
            topic_id=topic_id,
            created_by=current_user.id,
            question_text=question_text,
            question_type=q_type,
            difficulty=difficulty,
            marks=marks,
            explanation=explanation,
            misconception_tag=misconception_tag,
            source="manual",
            status="approved",
        )
        q.update_hash()
        db.session.add(q)
        db.session.flush()

        labels = ["A", "B"] if q_type == "true_false" else ["A", "B", "C", "D"]
        for lbl in labels:
            opt_text = request.form.get(f"option_{lbl}", "").strip()
            if q_type == "true_false" and not opt_text:
                opt_text = "True" if lbl == "A" else "False"
            if not opt_text:
                continue
            hint = request.form.get(f"hint_{lbl}", "").strip()[:255] or None
            db.session.add(
                QuestionOption(
                    question_id=q.id,
                    option_label=lbl,
                    option_text=opt_text,
                    is_correct=(lbl == correct_label),
                    misconception_hint=hint,
                )
            )
        db.session.commit()
        flash("Question added to the approved bank.", "success")
        return redirect(url_for("admin.questions"))

    return render_template("admin/question_form.html", subjects=subjects, topics=topics, question=None)


@admin_bp.route("/questions/<int:qid>/edit", methods=["GET", "POST"])
@login_required
@admin_required
def edit_question(qid):
    q = Question.query.get_or_404(qid)
    subjects = Subject.query.order_by(Subject.name).all()
    topics = Topic.query.order_by(Topic.subject_id, Topic.level_order).all()

    if request.method == "POST":
        q.subject_id = request.form.get("subject_id", type=int) or q.subject_id
        q.topic_id = request.form.get("topic_id", type=int) or q.topic_id
        q.question_text = request.form.get("question_text", "").strip() or q.question_text
        q.difficulty = request.form.get("difficulty", q.difficulty)
        q.marks = float(request.form.get("marks", q.marks) or q.marks)
        q.explanation = request.form.get("explanation", "").strip()
        q.misconception_tag = request.form.get("misconception_tag", "").strip()[:120]
        q.status = request.form.get("status", q.status)
        q.update_hash()

        correct_label = request.form.get("correct_option", "A")
        for opt in q.options:
            new_text = request.form.get(f"option_{opt.option_label}", "").strip()
            if new_text:
                opt.option_text = new_text
            opt.is_correct = opt.option_label == correct_label
            opt.misconception_hint = request.form.get(f"hint_{opt.option_label}", "").strip()[:255] or None

        db.session.commit()
        flash("Question updated successfully.", "success")
        return redirect(url_for("admin.questions"))

    return render_template("admin/question_form.html", subjects=subjects, topics=topics, question=q)


@admin_bp.route("/questions/<int:qid>/status", methods=["POST"])
@login_required
@admin_required
def update_question_status(qid):
    q = Question.query.get_or_404(qid)
    new_status = request.form.get("status", "approved")
    if new_status in ("draft", "approved", "rejected", "archived"):
        q.status = new_status
        db.session.commit()
        flash(f"Question #{q.id} marked as {new_status}.", "success")
    return redirect(request.referrer or url_for("admin.questions"))


@admin_bp.route("/questions/<int:qid>/delete", methods=["POST"])
@login_required
@admin_required
def delete_question(qid):
    q = Question.query.get_or_404(qid)
    db.session.delete(q)
    db.session.commit()
    flash("Question deleted.", "info")
    return redirect(request.referrer or url_for("admin.questions"))


# ----------------- AI Question Paper Generator -----------------
@admin_bp.route("/ai-generator", methods=["GET", "POST"])
@login_required
@admin_required
def ai_generator():
    subjects = Subject.query.order_by(Subject.name).all()
    topics = Topic.query.order_by(Topic.subject_id, Topic.level_order).all()
    llm_status = get_llm_status()
    gen_error = None
    setup_message = None

    if request.method == "POST":
        action = request.form.get("action", "generate")
        if action == "generate":
            subject_id = request.form.get("subject_id", type=int)
            topic_id = request.form.get("topic_id", type=int)
            count = max(1, min(15, request.form.get("count", type=int) or 5))
            difficulty = request.form.get("difficulty", "medium")
            q_type = request.form.get("question_type", "mcq")
            marks = float(request.form.get("marks", 1.0) or 1.0)

            subj = Subject.query.get(subject_id)
            topic = Topic.query.get(topic_id)
            if not subj or not topic:
                flash("Please select a valid subject and topic.", "danger")
            else:
                res = generate_questions_ai(subj.name, topic.name, count, difficulty, q_type, marks)
                if not res["ok"]:
                    gen_error = res["error"]
                    setup_message = res.get("setup_message")
                else:
                    saved = 0
                    for item in res["questions"]:
                        q = Question(
                            subject_id=subj.id,
                            topic_id=topic.id,
                            created_by=current_user.id,
                            question_text=item["question_text"],
                            question_type=item["question_type"],
                            difficulty=item["difficulty"],
                            marks=item["marks"],
                            explanation=item["explanation"],
                            misconception_tag=item["misconception_tag"],
                            source="ai_generated",
                            status="draft",  # NEVER auto-publish AI-generated questions
                        )
                        q.update_hash()
                        db.session.add(q)
                        db.session.flush()
                        for opt in item["options"]:
                            db.session.add(
                                QuestionOption(
                                    question_id=q.id,
                                    option_label=opt["label"],
                                    option_text=opt["text"],
                                    is_correct=opt["is_correct"],
                                )
                            )
                        saved += 1
                    db.session.commit()
                    flash(
                        f"Generated {saved} draft AI question(s). Review, edit, and approve them before publishing.",
                        "success",
                    )

    draft_questions = (
        Question.query.filter_by(source="ai_generated", status="draft")
        .order_by(Question.created_at.desc())
        .all()
    )
    return render_template(
        "admin/ai_generator.html",
        subjects=subjects,
        topics=topics,
        llm_status=llm_status,
        draft_questions=draft_questions,
        gen_error=gen_error,
        setup_message=setup_message,
    )


# ----------------- Examinations -----------------
@admin_bp.route("/exams")
@login_required
@admin_required
def exams():
    quizzes = Quiz.query.order_by(Quiz.created_at.desc()).all()
    return render_template("admin/exams.html", quizzes=quizzes)


@admin_bp.route("/exams/new", methods=["GET", "POST"])
@login_required
@admin_required
def create_exam():
    subjects = Subject.query.order_by(Subject.name).all()
    approved_questions = Question.query.filter_by(status="approved").order_by(Question.subject_id, Question.difficulty).all()
    departments = sorted({
        *(d[0] for d in db.session.query(Student.department).distinct().all() if d[0]),
        *(d[0] for d in db.session.query(Quiz.department).distinct().all() if d[0]),
        "Computer Science",
        "AI & Data Science",
        "Electronics & Communication",
        "Mechanical Engineering",
        "Civil Engineering",
        "Information Technology",
    })

    if request.method == "POST":
        title = request.form.get("title", "").strip()
        subject_id = request.form.get("subject_id", type=int)
        description = request.form.get("description", "").strip()
        duration = max(1, request.form.get("duration_minutes", type=int) or 20)
        passing_pct = max(0.0, min(100.0, float(request.form.get("passing_percentage", 40) or 40)))
        neg_enabled = bool(request.form.get("negative_marking_enabled"))
        neg_marks = float(request.form.get("negative_marks_per_wrong", 0.25) or 0.0)
        is_adaptive = bool(request.form.get("is_adaptive"))
        adaptive_count = max(3, min(30, request.form.get("adaptive_question_count", type=int) or 10))
        shuffle_q = bool(request.form.get("shuffle_questions"))
        shuffle_o = bool(request.form.get("shuffle_options"))
        target_class = request.form.get("target_class", "").strip() or None
        department = request.form.get("department", "").strip() or None
        selected_qids = request.form.getlist("question_ids", type=int)

        if not title or not subject_id:
            flash("Exam title and subject are required.", "danger")
            return render_template("admin/exam_form.html", subjects=subjects, questions=approved_questions, departments=departments)

        if not is_adaptive and not selected_qids:
            flash("Select at least one approved question, or enable Adaptive Mode.", "danger")
            return render_template("admin/exam_form.html", subjects=subjects, questions=approved_questions, departments=departments)

        quiz = Quiz(
            subject_id=subject_id,
            created_by=current_user.id,
            title=title,
            description=description,
            duration_minutes=duration,
            passing_percentage=passing_pct,
            negative_marking_enabled=neg_enabled,
            negative_marks_per_wrong=neg_marks if neg_enabled else 0.0,
            is_adaptive=is_adaptive,
            adaptive_question_count=adaptive_count,
            shuffle_questions=shuffle_q,
            shuffle_options=shuffle_o,
            target_class=target_class,
            department=department,
            status="published",
        )
        db.session.add(quiz)
        db.session.flush()

        if not is_adaptive:
            for order, qid in enumerate(selected_qids, start=1):
                db.session.add(QuizQuestion(quiz_id=quiz.id, question_id=qid, question_order=order))
        quiz.recalculate_total_marks()

        # Notify students (filtered by department if set)
        target_students = (
            Student.query.filter(Student.department.ilike(f"%{department}%")).all()
            if department
            else Student.query.all()
        )
        for s in target_students:
            push_notification(
                s.user_id,
                f"New Exam: {quiz.title}",
                f"{'Adaptive' if is_adaptive else 'Timed'} exam ({duration} min)"
                + (f" for {department}" if department else "")
                + " is now available.",
                category="info",
                link_url="/student/exams",
            )
        db.session.commit()
        flash(f"Examination '{quiz.title}' published!", "success")
        return redirect(url_for("admin.exams"))

    return render_template("admin/exam_form.html", subjects=subjects, questions=approved_questions, departments=departments)


@admin_bp.route("/exams/upload/sample.csv")
@login_required
@admin_required
def download_quiz_sample_csv():
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["question", "option_a", "option_b", "option_c", "option_d", "correct", "marks", "difficulty", "topic", "explanation"])
    writer.writerow([
        "Which data structure follows LIFO (Last In First Out)?",
        "Queue",
        "Stack",
        "Linked List",
        "Tree",
        "B",
        "1",
        "easy",
        "Stacks & Queues",
        "A stack pushes and pops elements from the top (LIFO).",
    ])
    writer.writerow([
        "What is the time complexity of binary search on a sorted array?",
        "O(n)",
        "O(log n)",
        "O(n log n)",
        "O(1)",
        "B",
        "2",
        "medium",
        "Searching",
        "Binary search halves the search space on every step.",
    ])
    return Response(
        output.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=quizpulse_upload_template.csv"},
    )


@admin_bp.route("/exams/upload", methods=["GET", "POST"])
@login_required
@admin_required
def upload_quiz():
    subjects = Subject.query.order_by(Subject.name).all()
    departments = sorted({
        *(d[0] for d in db.session.query(Student.department).distinct().all() if d[0]),
        *(d[0] for d in db.session.query(Quiz.department).distinct().all() if d[0]),
        "Computer Science",
        "AI & Data Science",
        "Electronics & Communication",
        "Mechanical Engineering",
        "Civil Engineering",
        "Information Technology",
    })

    if request.method == "POST":
        title = request.form.get("title", "").strip()
        department = request.form.get("department", "").strip()
        target_class = request.form.get("target_class", "").strip() or None
        subject_id = request.form.get("subject_id", type=int)
        new_subject_name = request.form.get("new_subject_name", "").strip()
        duration = max(1, request.form.get("duration_minutes", type=int) or 20)
        passing_pct = max(0.0, min(100.0, float(request.form.get("passing_percentage", 40) or 40)))
        description = request.form.get("description", "").strip()
        uploaded = request.files.get("quiz_file")

        if not title or not department:
            flash("Quiz title and department are required.", "danger")
            return render_template("admin/upload_quiz.html", subjects=subjects, departments=departments), 400
        if not uploaded or not uploaded.filename:
            flash("Please choose a CSV or JSON file to upload.", "danger")
            return render_template("admin/upload_quiz.html", subjects=subjects, departments=departments), 400

        # Resolve subject (existing or newly typed)
        subj = Subject.query.get(subject_id) if subject_id else None
        if not subj and new_subject_name:
            code_base = "".join(ch for ch in new_subject_name.upper() if ch.isalnum())[:6] or "SUBJ"
            code = code_base
            suffix = 1
            while Subject.query.filter_by(code=code).first():
                suffix += 1
                code = f"{code_base}{suffix}"
            subj = Subject(code=code, name=new_subject_name, description=f"Uploaded for {department}", created_by=current_user.id)
            db.session.add(subj)
            db.session.flush()
        if not subj:
            flash("Please select an existing subject or enter a new subject name.", "danger")
            return render_template("admin/upload_quiz.html", subjects=subjects, departments=departments), 400

        # Parse CSV or JSON
        fname = uploaded.filename.lower()
        try:
            raw_text = uploaded.read().decode("utf-8-sig")
            rows = []
            if fname.endswith(".json"):
                parsed = json.loads(raw_text)
                if not isinstance(parsed, list):
                    raise ValueError("JSON file must contain an array of question objects.")
                rows = parsed
            elif fname.endswith(".csv"):
                reader = csv.DictReader(io.StringIO(raw_text))
                for r in reader:
                    rows.append({(k or "").strip().lower(): (v or "").strip() for k, v in r.items()})
            else:
                raise ValueError("Only .csv or .json files are supported.")
        except Exception as exc:
            flash(f"Could not parse uploaded file: {exc}", "danger")
            return render_template("admin/upload_quiz.html", subjects=subjects, departments=departments), 400

        # Validate & create questions
        topic_cache = {t.name.lower(): t for t in Topic.query.filter_by(subject_id=subj.id).all()}
        created_questions = []
        for idx, row in enumerate(rows, start=1):
            q_text = str(row.get("question") or row.get("question_text") or "").strip()
            opt_a = str(row.get("option_a") or row.get("a") or "").strip()
            opt_b = str(row.get("option_b") or row.get("b") or "").strip()
            opt_c = str(row.get("option_c") or row.get("c") or "").strip()
            opt_d = str(row.get("option_d") or row.get("d") or "").strip()
            correct = str(row.get("correct") or row.get("answer") or "A").strip().upper()
            if not q_text or not opt_a or not opt_b:
                continue

            topic_name = str(row.get("topic") or "General").strip() or "General"
            topic = topic_cache.get(topic_name.lower())
            if not topic:
                topic = Topic(subject_id=subj.id, name=topic_name[:120], description=f"Imported with quiz: {title}", level_order=len(topic_cache) + 1)
                db.session.add(topic)
                db.session.flush()
                topic_cache[topic_name.lower()] = topic

            diff = str(row.get("difficulty") or "medium").strip().lower()
            if diff not in ("easy", "medium", "hard"):
                diff = "medium"
            try:
                marks = max(0.5, float(row.get("marks") or 1))
            except (ValueError, TypeError):
                marks = 1.0
            expl = str(row.get("explanation") or "").strip() or None

            q = Question(
                subject_id=subj.id,
                topic_id=topic.id,
                created_by=current_user.id,
                question_text=q_text,
                question_type="mcq",
                difficulty=diff,
                marks=marks,
                explanation=expl,
                source="manual",
                status="approved",
            )
            q.update_hash()
            db.session.add(q)
            db.session.flush()

            opts = [("A", opt_a), ("B", opt_b)]
            if opt_c:
                opts.append(("C", opt_c))
            if opt_d:
                opts.append(("D", opt_d))
            valid_labels = {lbl for lbl, _ in opts}
            if correct not in valid_labels:
                correct = "A"
            for lbl, otext in opts:
                db.session.add(QuestionOption(
                    question_id=q.id,
                    option_label=lbl,
                    option_text=otext,
                    is_correct=(lbl == correct),
                ))
            created_questions.append(q)

        if not created_questions:
            db.session.rollback()
            flash("No valid questions were found in the uploaded file. Check the sample CSV template.", "danger")
            return render_template("admin/upload_quiz.html", subjects=subjects, departments=departments), 400

        quiz = Quiz(
            subject_id=subj.id,
            created_by=current_user.id,
            title=title,
            description=description or f"Uploaded quiz for {department}.",
            duration_minutes=duration,
            passing_percentage=passing_pct,
            shuffle_questions=True,
            shuffle_options=True,
            target_class=target_class,
            department=department,
            status="published",
        )
        db.session.add(quiz)
        db.session.flush()
        for order, q in enumerate(created_questions, start=1):
            db.session.add(QuizQuestion(quiz_id=quiz.id, question_id=q.id, question_order=order))
        quiz.recalculate_total_marks()

        for s in Student.query.filter(Student.department.ilike(f"%{department}%")).all():
            push_notification(
                s.user_id,
                f"New {department} Quiz: {quiz.title}",
                f"{len(created_questions)} question(s) • {duration} min. Attend now!",
                category="info",
                link_url="/student/exams",
            )
        db.session.commit()
        flash(f"Uploaded and published '{quiz.title}' ({len(created_questions)} questions) for {department}!", "success")
        return redirect(url_for("admin.exams"))

    return render_template("admin/upload_quiz.html", subjects=subjects, departments=departments)


def _filtered_results_query():
    quiz_id = request.args.get("quiz_id", type=int)
    department = request.args.get("department", "").strip()
    search = request.args.get("q", "").strip()

    query = (
        Result.query
        .join(Student, Student.id == Result.student_id)
        .join(User, User.id == Student.user_id)
        .join(Quiz, Quiz.id == Result.quiz_id)
    )
    if quiz_id:
        query = query.filter(Result.quiz_id == quiz_id)
    if department:
        query = query.filter(
            db.or_(
                Student.department.ilike(f"%{department}%"),
                Quiz.department.ilike(f"%{department}%"),
            )
        )
    if search:
        query = query.filter(
            db.or_(
                User.full_name.ilike(f"%{search}%"),
                Student.roll_number.ilike(f"%{search}%"),
                Quiz.title.ilike(f"%{search}%"),
            )
        )
    return query.order_by(Result.evaluated_at.desc()), {"quiz_id": quiz_id, "department": department, "q": search}


@admin_bp.route("/results")
@login_required
@admin_required
def results():
    query, filters = _filtered_results_query()
    rows = query.all()
    quizzes = Quiz.query.order_by(Quiz.title).all()
    departments = sorted({
        *(d[0] for d in db.session.query(Student.department).distinct().all() if d[0]),
        *(d[0] for d in db.session.query(Quiz.department).distinct().all() if d[0]),
    })
    avg_pct = round(sum(r.percentage for r in rows) / len(rows), 1) if rows else 0.0
    pass_count = sum(1 for r in rows if r.passed)
    return render_template(
        "admin/results.html",
        results=rows,
        quizzes=quizzes,
        departments=departments,
        filters=filters,
        summary={"total": len(rows), "avg_pct": avg_pct, "pass_count": pass_count},
    )


@admin_bp.route("/results.csv")
@login_required
@admin_required
def results_csv():
    query, _ = _filtered_results_query()
    rows = query.all()
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["Student Name", "Roll Number", "Student Department", "Quiz Title", "Quiz Department", "Score", "Max Score", "Percentage", "Correct", "Wrong", "Status", "Submitted At"])
    for r in rows:
        writer.writerow([
            r.student.user.full_name,
            r.student.roll_number or "",
            r.student.department or "",
            r.quiz.title if r.quiz else "",
            (r.quiz.department or "") if r.quiz else "",
            r.score,
            r.max_score,
            r.percentage,
            r.correct_count,
            r.wrong_count,
            "Passed" if r.passed else "Needs Review",
            r.evaluated_at.strftime("%Y-%m-%d %H:%M") if r.evaluated_at else "",
        ])
    return Response(
        output.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=quizpulse_student_scores.csv"},
    )


@admin_bp.route("/exams/<int:quiz_id>/toggle", methods=["POST"])
@login_required
@admin_required
def toggle_exam_status(quiz_id):
    quiz = Quiz.query.get_or_404(quiz_id)
    quiz.status = "closed" if quiz.status == "published" else "published"
    db.session.commit()
    flash(f"Exam '{quiz.title}' status changed to {quiz.status}.", "info")
    return redirect(url_for("admin.exams"))


# ----------------- Students & Risk Insights -----------------
@admin_bp.route("/students")
@login_required
@admin_required
def students():
    all_students = Student.query.all()
    enriched = []
    for s in all_students:
        avg = db.session.query(func.avg(Result.percentage)).filter_by(student_id=s.id).scalar()
        cnt = Result.query.filter_by(student_id=s.id).count()
        enriched.append({
            "student": s,
            "avg_score": round(float(avg), 1) if avg is not None else None,
            "exam_count": cnt,
        })
    return render_template("admin/students.html", students=enriched)


@admin_bp.route("/students/<int:student_id>")
@login_required
@admin_required
def student_detail(student_id):
    student = Student.query.get_or_404(student_id)
    results = Result.query.filter_by(student_id=student.id).order_by(Result.evaluated_at.desc()).all()
    prediction = predict_student_performance(student.id, persist=False)
    confidence = get_confidence_analysis(student.id)
    misconceptions = detect_student_misconceptions(student.id)
    return render_template(
        "admin/student_detail.html",
        student=student,
        results=results,
        prediction=prediction,
        confidence=confidence,
        misconceptions=misconceptions,
    )


# ----------------- Analytics, Heatmap, Misconceptions & Integrity -----------------
@admin_bp.route("/analytics")
@login_required
@admin_required
def analytics():
    subjects = Subject.query.order_by(Subject.name).all()
    topics = Topic.query.order_by(Topic.name).all()
    quizzes = Quiz.query.order_by(Quiz.title).all()
    departments = [
        d[0] for d in db.session.query(Student.department).distinct().all() if d[0]
    ]
    subject_id = request.args.get("subject_id", type=int)
    topic_id = request.args.get("topic_id", type=int)
    quiz_id = request.args.get("quiz_id", type=int)
    department = request.args.get("department", "").strip() or None

    heatmap = get_class_weakness_heatmap(subject_id=subject_id, quiz_id=quiz_id, department=department, topic_id=topic_id)
    misconceptions = detect_class_misconceptions(subject_id=subject_id, quiz_id=quiz_id)
    ml_status = get_model_status()
    at_risk = get_at_risk_students()
    return render_template(
        "admin/analytics.html",
        subjects=subjects,
        topics=topics,
        quizzes=quizzes,
        departments=departments,
        filters={"subject_id": subject_id, "topic_id": topic_id, "quiz_id": quiz_id, "department": department},
        heatmap=heatmap,
        misconceptions=misconceptions,
        adaptive_info=ALGORITHM_EXPLANATION,
        ml_status=ml_status,
        at_risk=at_risk,
    )


@admin_bp.route("/integrity")
@login_required
@admin_required
def integrity_logs():
    logs = (
        ExamActivityLog.query.filter(ExamActivityLog.event_type.notin_(["started", "submitted"]))
        .order_by(ExamActivityLog.created_at.desc())
        .limit(100)
        .all()
    )
    flagged_attempts = (
        QuizAttempt.query.filter(QuizAttempt.integrity_warning_count > 0)
        .order_by(QuizAttempt.integrity_warning_count.desc())
        .limit(30)
        .all()
    )
    return render_template("admin/integrity.html", logs=logs, flagged_attempts=flagged_attempts)


# ----------------- PDF Reports -----------------
@admin_bp.route("/reports/class.pdf")
@login_required
@admin_required
def class_report_pdf():
    metrics = get_admin_dashboard_metrics()
    charts = get_admin_charts_data()
    at_risk = get_at_risk_students()
    class_misc = detect_class_misconceptions()
    pdf_buf = generate_class_report_pdf(metrics, charts, at_risk, class_misc)
    return send_file(
        pdf_buf,
        mimetype="application/pdf",
        as_attachment=True,
        download_name="QuizPulse_Class_Analytics_Report.pdf",
    )


@admin_bp.route("/reports/student/<int:student_id>.pdf")
@login_required
@admin_required
def student_report_pdf(student_id):
    student = Student.query.get_or_404(student_id)
    results = Result.query.filter_by(student_id=student.id).order_by(Result.evaluated_at.desc()).all()
    pred = predict_student_performance(student.id, persist=False)
    conf = get_confidence_analysis(student.id)
    misc = detect_student_misconceptions(student.id)
    pdf_buf = generate_student_report_pdf(student, results, pred, conf, misc)
    return send_file(
        pdf_buf,
        mimetype="application/pdf",
        as_attachment=True,
        download_name=f"QuizPulse_Student_{student.id}_Report.pdf",
    )
