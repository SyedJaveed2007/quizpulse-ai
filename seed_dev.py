"""
QuizPulse AI — Development Seed Script (Idempotent)
---------------------------------------------------
Populates ONLY development/demo data:
- Roles (super_admin, admin, student)
- Achievements & System Settings
- Demo Accounts (passwords read from .env if set, otherwise generated/dev-only notice printed)
- Subjects, Topics & Prerequisite Graph Dependencies
- Rich MCQ Question Bank (Easy / Medium / Hard) with explanations & misconception hints
- Published Standard & Adaptive Examinations
- Sample historical exam attempts (so analytics, heatmap, knowledge graph,
  misconceptions, confidence quadrants, roadmaps, and ML predictor can be explored immediately)

NOTE: Clearly labeled as DEVELOPMENT DEMO DATA. Never use default demo passwords in production.
"""

import os
import random
from datetime import datetime, timedelta, timezone
from app import create_app
from app.extensions import db
from app.models import (
    Achievement,
    ExamActivityLog,
    Question,
    QuestionOption,
    Quiz,
    QuizAttempt,
    QuizQuestion,
    Result,
    Role,
    Student,
    StudentAnswer,
    StudentConfidence,
    Subject,
    SystemSetting,
    Topic,
    TopicDependency,
    User,
)
from app.services.badge_service import evaluate_and_award_badges
from app.services.roadmap_service import refresh_student_roadmap


def seed():
    app = create_app(os.environ.get("FLASK_ENV", "development"))
    with app.app_context():
        db.create_all()

        # 1. Roles
        role_defs = [
            ("super_admin", "Manages administrators, system settings, and global platform oversight"),
            ("admin", "Faculty / Admin managing questions, exams, analytics, and students"),
            ("student", "Learner attending exams, AI tutor, roadmaps, and quiz battles"),
        ]
        roles = {}
        for rname, rdesc in role_defs:
            r = Role.query.filter_by(name=rname).first()
            if not r:
                r = Role(name=rname, description=rdesc)
                db.session.add(r)
                db.session.flush()
            roles[rname] = r

        # 2. System Settings
        defaults = [
            ("platform_name", "QuizPulse AI", "Displayed platform brand name"),
            ("integrity_monitoring_enabled", "true", "Display transparent warning-signal monitoring during exams"),
            ("allow_student_registration", "true", "Allow new students to self-register"),
            ("default_battle_timer_seconds", "20", "Default countdown timer per question in Quiz Battle"),
            ("min_misconception_evidence", "2", "Minimum repeated wrong answers before flagging a misconception"),
            ("ml_min_training_records", "20", "Minimum real attempt transitions before enabling ML predictions"),
        ]
        for k, v, d in defaults:
            if not SystemSetting.query.filter_by(setting_key=k).first():
                db.session.add(SystemSetting(setting_key=k, setting_value=v, description=d))

        # 3. Achievements
        ach_defs = [
            ("first_exam", "First Pulse", "Completed your first QuizPulse examination.", "bi-lightning-charge-fill", "primary", 50),
            ("perfect_score", "Perfectionist", "Achieved 100% score in an examination.", "bi-trophy-fill", "warning", 150),
            ("high_achiever", "Honor Roll", "Scored 85% or higher in an examination.", "bi-star-fill", "success", 100),
            ("streak_3", "Consistent Learner", "Maintained a 3-day learning streak.", "bi-fire", "danger", 75),
            ("streak_7", "Unstoppable Week", "Maintained a 7-day learning streak.", "bi-calendar-check-fill", "info", 150),
            ("calibrated", "Self-Aware Scholar", "Achieved strong confidence-to-accuracy alignment.", "bi-bullseye", "primary", 80),
            ("adaptive_master", "Adaptive Challenger", "Completed an adaptive difficulty examination.", "bi-sliders", "indigo", 100),
            ("five_exams", "Dedicated Scholar", "Completed 5 or more examinations.", "bi-award-fill", "success", 120),
        ]
        for code, name, desc, icon, color, xp in ach_defs:
            if not Achievement.query.filter_by(code=code).first():
                db.session.add(Achievement(code=code, name=name, description=desc, icon=icon, color=color, xp_reward=xp))
        db.session.commit()

        # 4. Demo Accounts (dev-only passwords from env or explicit dev notice)
        sa_email = os.environ.get("DEV_SUPERADMIN_EMAIL", "superadmin@quizpulse.local")
        sa_pw = os.environ.get("DEV_SUPERADMIN_PASSWORD") or "SuperPulse@Dev1"
        admin_email = os.environ.get("DEV_ADMIN_EMAIL", "faculty@quizpulse.local")
        admin_pw = os.environ.get("DEV_ADMIN_PASSWORD") or "FacultyPulse@Dev1"
        student_pw = os.environ.get("DEV_STUDENT_PASSWORD") or "StudentPulse@Dev1"

        def get_or_create_user(email, full_name, role_name, pw):
            u = User.query.filter_by(email=email).first()
            if not u:
                u = User(role_id=roles[role_name].id, full_name=full_name, email=email, is_active=True)
                u.set_password(pw)
                db.session.add(u)
                db.session.flush()
            return u

        get_or_create_user(sa_email, "Dr. Kavita Nair (Super Admin)", "super_admin", sa_pw)
        admin_user = get_or_create_user(admin_email, "Prof. Arjun Mehta", "admin", admin_pw)

        demo_students = [
            ("aarav@quizpulse.local", "Aarav Sharma", "CS2201", "Computer Science", 5, 0.86),
            ("ananya@quizpulse.local", "Ananya Reddy", "CS2202", "Computer Science", 5, 0.78),
            ("rohan@quizpulse.local", "Rohan Verma", "CS2203", "Computer Science", 5, 0.42),
            ("priya@quizpulse.local", "Priya Patel", "AI2201", "AI & Data Science", 5, 0.90),
            ("vikram@quizpulse.local", "Vikram Singh", "AI2202", "AI & Data Science", 5, 0.56),
            ("meera@quizpulse.local", "Meera Iyer", "CS2204", "Computer Science", 5, 0.71),
        ]
        student_profiles = []
        for email, name, roll, dept, sem, skill in demo_students:
            u = get_or_create_user(email, name, "student", student_pw)
            sp = Student.query.filter_by(user_id=u.id).first()
            if not sp:
                sp = Student(
                    user_id=u.id,
                    roll_number=roll,
                    department=dept,
                    semester=sem,
                    batch_year=2026,
                    learning_streak=random.randint(1, 5),
                    longest_streak=random.randint(3, 8),
                    last_activity_date=datetime.now(timezone.utc).date(),
                )
                db.session.add(sp)
                db.session.flush()
            student_profiles.append((sp, skill))
        db.session.commit()

        # 5. Subjects, Topics & Prerequisite Graph
        def ensure_subject(code, name, desc):
            s = Subject.query.filter_by(code=code).first()
            if not s:
                s = Subject(code=code, name=name, description=desc, created_by=admin_user.id)
                db.session.add(s)
                db.session.flush()
            return s

        py_subj = ensure_subject("CS301", "Python Programming", "Core Python syntax, control flow, functions, and OOP.")
        dbms_subj = ensure_subject("CS302", "Database Systems (DBMS)", "Relational modeling, SQL, normalization, and transactions.")

        def ensure_topics(subj, names):
            out = {}
            for idx, (tname, tdesc) in enumerate(names, start=1):
                t = Topic.query.filter_by(subject_id=subj.id, name=tname).first()
                if not t:
                    t = Topic(subject_id=subj.id, name=tname, description=tdesc, level_order=idx)
                    db.session.add(t)
                    db.session.flush()
                out[tname] = t
            return out

        py_topics = ensure_topics(py_subj, [
            ("Python Basics", "Interpreted execution, syntax, comments, and I/O."),
            ("Variables & Types", "Dynamic typing, mutability, int/float/str/list/dict."),
            ("Conditions", "Boolean expressions, if/elif/else branching."),
            ("Loops", "for/while iteration, range(), break/continue."),
            ("Functions", "Parameters, return values, scope, recursion."),
            ("OOP", "Classes, inheritance, polymorphism, encapsulation."),
        ])
        dbms_topics = ensure_topics(dbms_subj, [
            ("ER Modeling", "Entities, attributes, relationships, cardinality."),
            ("Relational Model", "Keys, integrity constraints, relational algebra."),
            ("SQL Queries", "SELECT, JOIN, GROUP BY, subqueries."),
            ("Normalization", "Functional dependencies, 1NF to BCNF."),
            ("Transactions", "ACID properties, concurrency, locking."),
        ])

        def link_prereq(prereq_topic, target_topic):
            if not TopicDependency.query.filter_by(topic_id=target_topic.id, prerequisite_topic_id=prereq_topic.id).first():
                db.session.add(TopicDependency(topic_id=target_topic.id, prerequisite_topic_id=prereq_topic.id))

        for a, b in [
            ("Python Basics", "Variables & Types"),
            ("Variables & Types", "Conditions"),
            ("Conditions", "Loops"),
            ("Loops", "Functions"),
            ("Functions", "OOP"),
        ]:
            link_prereq(py_topics[a], py_topics[b])

        for a, b in [
            ("ER Modeling", "Relational Model"),
            ("Relational Model", "SQL Queries"),
            ("Relational Model", "Normalization"),
            ("SQL Queries", "Transactions"),
            ("Normalization", "Transactions"),
        ]:
            link_prereq(dbms_topics[a], dbms_topics[b])
        db.session.commit()

        # 6. Questions (only insert if bank is empty to remain idempotent)
        if Question.query.count() == 0:
            py_bank = [
                ("Python Basics", "easy", "What is the file extension for standard Python source files?", [("A", ".py", True), ("B", ".pt", False), ("C", ".python", False), ("D", ".pyc", False)], "Python source scripts use the .py extension; .pyc stores compiled bytecode.", "Source vs Bytecode Extension"),
                ("Python Basics", "easy", "Which function displays output to the standard console in Python 3?", [("A", "echo()", False), ("B", "print()", True), ("C", "console.log()", False), ("D", "printf()", False)], "Python 3 uses the built-in print() function.", "Language Syntax Mix-up"),
                ("Variables & Types", "easy", "Which of the following data types is mutable in Python?", [("A", "tuple", False), ("B", "str", False), ("C", "list", True), ("D", "int", False)], "Lists can be modified in place; tuples, strings, and ints are immutable.", "Mutable vs Immutable Types"),
                ("Variables & Types", "medium", "What is the result of `type(3 / 2)` in Python 3?", [("A", "int", False), ("B", "float", True), ("C", "double", False), ("D", "decimal", False)], "Single-slash division `/` always returns a float in Python 3.", "Integer vs True Division"),
                ("Variables & Types", "hard", "What happens when two variables reference the same list `b = a; b.append(4)`?", [("A", "Only b changes", False), ("B", "Both a and b reflect 4", True), ("C", "Raises TypeError", False), ("D", "Creates a deep copy", False)], "Assignment copies the reference, not the underlying list object.", "Reference Aliasing"),
                ("Conditions", "easy", "Which keyword introduces an alternate condition in Python?", [("A", "elseif", False), ("B", "elif", True), ("C", "else if", False), ("D", "otherwise", False)], "Python uses `elif` for chained conditional branches.", "Branch Keyword Confusion"),
                ("Conditions", "medium", "What does `bool([])` evaluate to in Python?", [("A", "True", False), ("B", "False", True), ("C", "None", False), ("D", "Error", False)], "Empty sequences such as `[]`, `''`, and `{}` are falsy.", "Truthiness of Empty Containers"),
                ("Conditions", "medium", "Which operator checks object identity rather than value equality?", [("A", "==", False), ("B", "is", True), ("C", "===", False), ("D", "equals", False)], "`is` compares memory identity while `==` compares equality.", "Identity vs Equality"),
                ("Loops", "easy", "How many iterations does `for i in range(5):` perform?", [("A", "4", False), ("B", "5", True), ("C", "6", False), ("D", "Infinite", False)], "`range(5)` generates 0, 1, 2, 3, 4 — exactly 5 iterations.", "Off-by-One Range Error"),
                ("Loops", "medium", "Which statement immediately skips the rest of the current loop iteration?", [("A", "break", False), ("B", "continue", True), ("C", "pass", False), ("D", "exit", False)], "`continue` jumps to the next iteration; `break` terminates the loop.", "Break vs Continue"),
                ("Loops", "hard", "When does the `else` block attached to a Python `for` loop execute?", [("A", "Whenever the loop runs at least once", False), ("B", "Only if the loop finishes without hitting break", True), ("C", "Only when a break occurs", False), ("D", "Never", False)], "Loop-else executes on normal completion with no `break`.", "For-Else Semantics"),
                ("Functions", "medium", "What value does a Python function return if it has no `return` statement?", [("A", "0", False), ("B", "False", False), ("C", "None", True), ("D", "Empty string", False)], "Functions without an explicit return implicitly return `None`.", "Implicit Return Value"),
                ("Functions", "hard", "Why should mutable objects like `[]` be avoided as default function arguments?", [("A", "SyntaxError in Python 3", False), ("B", "The same default list is shared across calls", True), ("C", "Makes recursion impossible", False), ("D", "Slows compilation", False)], "Default arguments are evaluated once at definition time, causing state leakage.", "Mutable Default Argument Trap"),
                ("OOP", "medium", "Which special method initializes a newly created Python object?", [("A", "__start__", False), ("B", "__init__", True), ("C", "__newobj__", False), ("D", "constructor", False)], "`__init__` configures instance attributes right after allocation.", "Constructor Naming"),
                ("OOP", "hard", "Which concept allows a subclass to provide its own version of a parent method?", [("A", "Encapsulation", False), ("B", "Method Overriding", True), ("C", "Data Hiding", False), ("D", "Name Mangling", False)], "Overriding replaces inherited behavior dynamically at runtime.", "Overriding vs Overloading"),
            ]
            dbms_bank = [
                ("ER Modeling", "easy", "In an ER diagram, what symbol typically represents an entity set?", [("A", "Oval", False), ("B", "Rectangle", True), ("C", "Diamond", False), ("D", "Dashed line", False)], "Rectangles denote entities, ovals denote attributes, diamonds denote relationships.", "ER Symbol Confusion"),
                ("Relational Model", "easy", "Which key uniquely identifies each tuple in a relation and cannot be NULL?", [("A", "Foreign key", False), ("B", "Primary key", True), ("C", "Alternate key", False), ("D", "Partial key", False)], "Entity integrity mandates that a primary key is unique and NOT NULL.", "Key Constraints"),
                ("Relational Model", "medium", "What does referential integrity ensure?", [("A", "Fast indexing", False), ("B", "Every foreign key matches an existing primary key or is NULL", True), ("C", "No duplicate column names", False), ("D", "Automatic backups", False)], "Referential integrity prevents dangling references across linked tables.", "Integrity Rule Confusion"),
                ("SQL Queries", "easy", "Which SQL clause filters grouped aggregate results?", [("A", "WHERE", False), ("B", "HAVING", True), ("C", "ORDER BY", False), ("D", "DISTINCT", False)], "`WHERE` filters rows before grouping; `HAVING` filters groups after aggregation.", "WHERE vs HAVING"),
                ("SQL Queries", "medium", "Which JOIN returns all rows from the left table and matched rows from the right?", [("A", "INNER JOIN", False), ("B", "LEFT OUTER JOIN", True), ("C", "CROSS JOIN", False), ("D", "SELF JOIN", False)], "LEFT OUTER JOIN preserves unmatched left rows with NULLs on the right.", "JOIN Semantics"),
                ("Normalization", "medium", "A table is in 2NF if it is in 1NF and has no:", [("A", "Transitive dependencies", False), ("B", "Partial dependencies on a composite key", True), ("C", "Foreign keys", False), ("D", "Indexes", False)], "2NF removes partial dependencies of non-prime attributes on part of a candidate key.", "2NF vs 3NF"),
                ("Normalization", "hard", "Which normal form eliminates transitive dependencies of non-prime attributes?", [("A", "1NF", False), ("B", "2NF", False), ("C", "3NF", True), ("D", "UNF", False)], "3NF requires non-prime attributes to depend directly on superkeys.", "Normal Form Hierarchy"),
                ("Transactions", "medium", "Which ACID property guarantees that partial updates are never left behind?", [("A", "Atomicity", True), ("B", "Isolation", False), ("C", "Durability", False), ("D", "Consistency", False)], "Atomicity treats a transaction as all-or-nothing.", "ACID Property Mix-up"),
                ("Transactions", "hard", "Which concurrency anomaly occurs when a transaction reads uncommitted data?", [("A", "Lost update", False), ("B", "Dirty read", True), ("C", "Deadlock", False), ("D", "Phantom write", False)], "A dirty read accesses uncommitted modifications that may later roll back.", "Concurrency Anomalies"),
            ]

            def insert_bank(subj, topic_dict, bank):
                created = []
                for tname, diff, text, opts, expl, mtag in bank:
                    q = Question(
                        subject_id=subj.id,
                        topic_id=topic_dict[tname].id,
                        created_by=admin_user.id,
                        question_text=text,
                        question_type="mcq",
                        difficulty=diff,
                        marks=2.0 if diff == "hard" else 1.0,
                        explanation=expl,
                        misconception_tag=mtag,
                        source="manual",
                        status="approved",
                    )
                    q.update_hash()
                    db.session.add(q)
                    db.session.flush()
                    for lbl, otext, is_corr in opts:
                        db.session.add(QuestionOption(
                            question_id=q.id,
                            option_label=lbl,
                            option_text=otext,
                            is_correct=is_corr,
                            misconception_hint=None if is_corr else f"Common trap related to: {mtag}",
                        ))
                    created.append(q)
                return created

            py_qs = insert_bank(py_subj, py_topics, py_bank)
            dbms_qs = insert_bank(dbms_subj, dbms_topics, dbms_bank)
            db.session.commit()
        else:
            py_qs = Question.query.filter_by(subject_id=py_subj.id, status="approved").all()
            dbms_qs = Question.query.filter_by(subject_id=dbms_subj.id, status="approved").all()

        # 7. Published Exams (Standard + Adaptive)
        if Quiz.query.count() == 0:
            quizzes_spec = [
                ("Python Fundamentals Assessment", py_subj, py_qs[:8], False, 15, False, 0.0, "Computer Science"),
                ("Python Adaptive Challenge", py_subj, [], True, 15, False, 0.0, "Computer Science"),
                ("DBMS Core Concepts Midterm", dbms_subj, dbms_qs[:8], False, 20, True, 0.25, "AI & Data Science"),
                ("Python OOP & Functions Quiz", py_subj, py_qs[6:14], False, 15, False, 0.0, "Computer Science"),
                ("DBMS Transactions & SQL Test", dbms_subj, dbms_qs[2:9], False, 15, False, 0.0, "AI & Data Science"),
            ]
            for title, subj, qs, is_ad, dur, neg_en, neg_val, dept in quizzes_spec:
                quiz = Quiz(
                    subject_id=subj.id,
                    created_by=admin_user.id,
                    title=title,
                    description=f"Development demo examination for {subj.name}.",
                    duration_minutes=dur,
                    passing_percentage=45.0,
                    negative_marking_enabled=neg_en,
                    negative_marks_per_wrong=neg_val,
                    is_adaptive=is_ad,
                    adaptive_question_count=8,
                    shuffle_questions=True,
                    shuffle_options=True,
                    status="published",
                    target_class="B.Tech Sem 5",
                    department=dept,
                )
                db.session.add(quiz)
                db.session.flush()
                if not is_ad:
                    for i, q in enumerate(qs, start=1):
                        db.session.add(QuizQuestion(quiz_id=quiz.id, question_id=q.id, question_order=i))
                quiz.recalculate_total_marks()
            db.session.commit()

        # 8. Historical Attempts (for real demo charts, heatmap, misconceptions & ML predictor)
        if Result.query.count() == 0:
            rng = random.Random(42)
            std_quizzes = Quiz.query.filter_by(is_adaptive=False).all()
            now = datetime.now(timezone.utc)

            for student, skill in student_profiles:
                for q_idx, quiz in enumerate(std_quizzes):
                    days_ago = (len(std_quizzes) - q_idx) * 18 + rng.randint(0, 6)
                    eval_time = now - timedelta(days=days_ago)
                    attempt = QuizAttempt(
                        quiz_id=quiz.id,
                        student_id=student.id,
                        started_at=eval_time - timedelta(minutes=10),
                        submitted_at=eval_time,
                        deadline_at=eval_time + timedelta(minutes=quiz.duration_minutes),
                        status="submitted",
                        current_difficulty="medium",
                    )
                    db.session.add(attempt)
                    db.session.flush()

                    qq_rows = quiz.quiz_questions.all()
                    score = 0.0
                    max_score = 0.0
                    corr = 0
                    wrong = 0
                    neg_ded = 0.0

                    for seq, qq in enumerate(qq_rows, start=1):
                        q = qq.question
                        max_score += q.marks
                        diff_penalty = {"easy": 0.12, "medium": 0.0, "hard": -0.18}.get(q.difficulty, 0.0)
                        prob = max(0.15, min(0.96, skill + diff_penalty + (q_idx * 0.02)))
                        is_corr = rng.random() < prob

                        corr_opt = q.correct_option
                        wrong_opts = [o for o in q.options if not o.is_correct]
                        chosen = corr_opt if is_corr else rng.choice(wrong_opts)

                        q.times_answered += 1
                        if is_corr:
                            q.times_correct += 1
                            marks_aw = q.marks
                            score += marks_aw
                            corr += 1
                        else:
                            wrong += 1
                            neg = quiz.negative_marks_per_wrong if quiz.negative_marking_enabled else 0.0
                            marks_aw = -neg
                            score -= neg
                            neg_ded += neg

                        db.session.add(StudentAnswer(
                            attempt_id=attempt.id,
                            question_id=q.id,
                            selected_option_id=chosen.id,
                            is_correct=is_corr,
                            marks_awarded=marks_aw,
                            difficulty_at_answer=q.difficulty,
                            sequence_number=seq,
                            time_spent_seconds=rng.randint(15, 55),
                            answered_at=eval_time,
                        ))

                        conf_lvl = rng.choices(["high", "medium", "low"], weights=[0.55, 0.3, 0.15] if is_corr else [0.25, 0.35, 0.4])[0]
                        is_high = conf_lvl == "high"
                        quad = (
                            "correct_confident" if (is_corr and is_high)
                            else "correct_uncertain" if is_corr
                            else "incorrect_confident" if is_high
                            else "incorrect_uncertain"
                        )
                        db.session.add(StudentConfidence(
                            attempt_id=attempt.id,
                            question_id=q.id,
                            student_id=student.id,
                            confidence_level=conf_lvl,
                            quadrant=quad,
                        ))

                    score = round(max(0.0, score), 2)
                    pct = round((score / max_score) * 100, 2) if max_score else 0.0
                    res = Result(
                        attempt_id=attempt.id,
                        quiz_id=quiz.id,
                        student_id=student.id,
                        score=score,
                        max_score=round(max_score, 2),
                        percentage=pct,
                        correct_count=corr,
                        wrong_count=wrong,
                        unanswered_count=0,
                        negative_deductions=round(neg_ded, 2),
                        passed=pct >= quiz.passing_percentage,
                        time_taken_seconds=rng.randint(360, 780),
                        evaluated_at=eval_time,
                    )
                    db.session.add(res)
                    student.xp_points += int(pct / 2)
                    db.session.commit()
                    evaluate_and_award_badges(student, res, is_adaptive=False)

                # One sample integrity warning for Rohan to demonstrate the faculty log
                if student.roll_number == "CS2203":
                    last_att = QuizAttempt.query.filter_by(student_id=student.id).first()
                    if last_att:
                        last_att.integrity_warning_count = 1
                        db.session.add(ExamActivityLog(
                            attempt_id=last_att.id,
                            student_id=student.id,
                            quiz_id=last_att.quiz_id,
                            event_type="tab_hidden",
                            severity="low",
                            details="Demo warning signal: browser tab lost visibility once.",
                        ))
                        db.session.commit()

                refresh_student_roadmap(student.id)

        print("=====================================================")
        print(" QuizPulse AI Development Seed Complete!")
        print("=====================================================")
        print(" [DEMO ONLY - Change via .env before deployment]")
        print(f" Super Admin : {sa_email}  |  password: {sa_pw}")
        print(f" Faculty     : {admin_email}  |  password: {admin_pw}")
        print(f" Students    : aarav@quizpulse.local, rohan@quizpulse.local, priya@quizpulse.local")
        print(f" Student PW  : {student_pw}")
        print("=====================================================")


if __name__ == "__main__":
    seed()
