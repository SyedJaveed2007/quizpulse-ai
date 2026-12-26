import pytest
from datetime import datetime, timedelta, timezone
from app import create_app
from app.extensions import db
from app.ml.predictor import predict_student_performance
from app.models import (
    Achievement,
    Question,
    QuestionOption,
    Quiz,
    QuizAttempt,
    QuizQuestion,
    Result,
    Role,
    Student,
    StudentAnswer,
    Subject,
    SystemSetting,
    Topic,
    TopicDependency,
    User,
)
from app.services.adaptive_engine import record_adaptive_outcome, select_next_question
from app.services.battle_service import create_battle_room, get_current_question_payload, join_battle_room, score_battle_answer
from app.services.duplicate_detector import find_similar_questions
from app.services.exam_service import finalize_attempt, save_student_answer, start_or_resume_attempt
from app.services.knowledge_graph_service import build_knowledge_graph
from app.services.llm_service import ask_ai_tutor, generate_questions_ai
from app.services.misconception_service import detect_student_misconceptions
from app.services.pdf_service import generate_student_report_pdf


@pytest.fixture()
def app():
    application = create_app("testing")
    with application.app_context():
        db.create_all()
        for rname in ("super_admin", "admin", "student"):
            db.session.add(Role(name=rname))
        db.session.add(Achievement(code="first_exam", name="First Pulse", description="First exam", xp_reward=50))
        db.session.add(SystemSetting(setting_key="allow_student_registration", setting_value="true"))
        db.session.add(SystemSetting(setting_key="min_misconception_evidence", setting_value="2"))
        db.session.commit()
        yield application
        db.session.remove()
        db.drop_all()


@pytest.fixture()
def client(app):
    return app.test_client()


def _create_user(role_name, email, pw="StrongPass123!", name="Test User"):
    role = Role.query.filter_by(name=role_name).first()
    u = User(role_id=role.id, full_name=name, email=email, is_active=True)
    u.set_password(pw)
    db.session.add(u)
    db.session.flush()
    if role_name == "student":
        s = Student(user_id=u.id, roll_number=f"R{u.id}", department="CS", semester=5)
        db.session.add(s)
        db.session.flush()
    db.session.commit()
    return u


def _seed_subject_and_questions():
    subj = Subject(code="PY101", name="Python")
    db.session.add(subj)
    db.session.flush()
    t1 = Topic(subject_id=subj.id, name="Basics", level_order=1)
    t2 = Topic(subject_id=subj.id, name="Loops", level_order=2)
    t3 = Topic(subject_id=subj.id, name="OOP", level_order=3)
    db.session.add_all([t1, t2, t3])
    db.session.flush()
    db.session.add(TopicDependency(topic_id=t2.id, prerequisite_topic_id=t1.id))
    db.session.add(TopicDependency(topic_id=t3.id, prerequisite_topic_id=t2.id))

    created = []
    for idx, (topic, diff) in enumerate([
        (t1, "easy"), (t1, "easy"),
        (t2, "medium"), (t2, "medium"),
        (t3, "hard"), (t3, "hard"),
    ]):
        q = Question(
            subject_id=subj.id,
            topic_id=topic.id,
            question_text=f"Sample Python question {idx} on {topic.name} ({diff})?",
            difficulty=diff,
            marks=1.0,
            explanation=f"Explanation for Q{idx}",
            misconception_tag=f"{topic.name} Trap",
            status="approved",
        )
        q.update_hash()
        db.session.add(q)
        db.session.flush()
        for lbl, correct in [("A", True), ("B", False), ("C", False), ("D", False)]:
            db.session.add(QuestionOption(question_id=q.id, option_label=lbl, option_text=f"Opt {lbl} {idx}", is_correct=correct))
        created.append(q)
    db.session.commit()
    return subj, [t1, t2, t3], created


def test_rbac_and_auth(client, app):
    with app.app_context():
        _create_user("student", "stu@test.local")
        _create_user("admin", "adm@test.local")

    # Student cannot access admin dashboard
    resp = client.post("/auth/login", data={"email": "stu@test.local", "password": "StrongPass123!"}, follow_redirects=False)
    assert resp.status_code == 302
    assert client.get("/admin/dashboard").status_code == 403
    assert client.get("/super-admin/dashboard").status_code == 403
    assert client.get("/student/dashboard").status_code == 200


def test_duplicate_detection(app):
    with app.app_context():
        subj, _, qs = _seed_subject_and_questions()
        matches = find_similar_questions(qs[0].question_text, subject_id=subj.id)
        assert matches and matches[0]["exact"] is True


def test_exam_flow_and_no_answer_leak(client, app):
    with app.app_context():
        stu_user = _create_user("student", "exam@test.local")
        subj, _, qs = _seed_subject_and_questions()
        subj_id = subj.id
        q0_id = qs[0].id
        quiz = Quiz(subject_id=subj.id, title="Neg Mark Quiz", duration_minutes=10, negative_marking_enabled=True, negative_marks_per_wrong=0.25, status="published")
        db.session.add(quiz)
        db.session.flush()
        for i, q in enumerate(qs[:4], start=1):
            db.session.add(QuizQuestion(quiz_id=quiz.id, question_id=q.id, question_order=i))
        quiz.recalculate_total_marks()
        db.session.commit()

        att = start_or_resume_attempt(quiz, stu_user.student_profile)
        # 2 right, 2 wrong -> 2.0 - 0.5 = 1.5
        for i, q in enumerate(qs[:4]):
            opt = q.correct_option if i < 2 else [o for o in q.options if not o.is_correct][0]
            save_student_answer(att, q.id, opt.id, confidence="high" if i < 2 else "low")
        res = finalize_attempt(att)
        assert res.score == 1.5
        assert res.correct_count == 2
        assert res.wrong_count == 2
        assert res.negative_deductions == 0.5

    # Verify runner page never leaks is_correct in JSON
    client.post("/auth/login", data={"email": "exam@test.local", "password": "StrongPass123!"})
    with app.app_context():
        quiz2 = Quiz(subject_id=subj_id, title="Check Leak Quiz", duration_minutes=10, status="published")
        db.session.add(quiz2)
        db.session.flush()
        db.session.add(QuizQuestion(quiz_id=quiz2.id, question_id=q0_id, question_order=1))
        db.session.commit()
        qid2 = quiz2.id
    r = client.post(f"/student/exams/{qid2}/start", follow_redirects=True)
    assert r.status_code == 200
    assert b"is_correct" not in r.data


def test_adaptive_difficulty_progression(app):
    with app.app_context():
        stu = _create_user("student", "adapt@test.local").student_profile
        subj, _, qs = _seed_subject_and_questions()
        quiz = Quiz(subject_id=subj.id, title="Adaptive", duration_minutes=10, is_adaptive=True, adaptive_question_count=4)
        db.session.add(quiz)
        db.session.commit()

        att = start_or_resume_attempt(quiz, stu)
        assert att.current_difficulty == "medium"
        q1 = select_next_question(att, quiz)
        assert q1 is not None
        save_student_answer(att, q1.id, q1.correct_option.id)
        d1 = record_adaptive_outcome(att, q1, True)
        assert d1 == "medium"  # 1 correct isn't enough yet

        q2 = select_next_question(att, quiz)
        assert q2.id != q1.id
        save_student_answer(att, q2.id, q2.correct_option.id)
        d2 = record_adaptive_outcome(att, q2, True)
        assert d2 == "hard"  # 2 consecutive correct upgrades to hard


def test_ml_insufficient_data_guard_and_training(app):
    with app.app_context():
        stu = _create_user("student", "ml@test.local").student_profile
        subj, _, qs = _seed_subject_and_questions()
        quiz = Quiz(subject_id=subj.id, title="ML Test", duration_minutes=10)
        db.session.add(quiz)
        db.session.commit()

        # No data -> honest insufficient_data
        p0 = predict_student_performance(stu.id, persist=False)
        assert p0["status"] == "insufficient_data"

        # Add 18 real transitions (above TestingConfig min=15)
        now = datetime.now(timezone.utc)
        for s_idx in range(4):
            s = _create_user("student", f"s{s_idx}@test.local").student_profile
            for e_idx in range(6):
                t = now - timedelta(days=30 - e_idx)
                att = QuizAttempt(quiz_id=quiz.id, student_id=s.id, started_at=t, submitted_at=t, status="submitted")
                db.session.add(att)
                db.session.flush()
                pct = min(98.0, 50.0 + s_idx * 10 + e_idx * 3)
                db.session.add(Result(attempt_id=att.id, quiz_id=quiz.id, student_id=s.id, score=pct, max_score=100, percentage=pct, passed=True, evaluated_at=t))
        db.session.commit()

        p_ready = predict_student_performance(Student.query.filter_by(user_id=User.query.filter_by(email="s0@test.local").first().id).first().id, persist=True)
        assert p_ready["status"] == "available"
        assert p_ready["predicted_score_low"] <= p_ready["predicted_score_high"]


def test_knowledge_graph_and_misconception_evidence_rule(app):
    with app.app_context():
        stu = _create_user("student", "kg@test.local").student_profile
        subj, topics, qs = _seed_subject_and_questions()
        t_basics, t_loops, _ = topics
        quiz = Quiz(subject_id=subj.id, title="KG Quiz", duration_minutes=10)
        db.session.add(quiz)
        db.session.flush()
        for q in qs[:4]:
            db.session.add(QuizQuestion(quiz_id=quiz.id, question_id=q.id))
        db.session.commit()

        att = start_or_resume_attempt(quiz, stu)
        # 1 wrong in Basics (must NOT trigger misconception), 2 wrong in Loops (MUST trigger!)
        save_student_answer(att, qs[0].id, qs[0].correct_option.id)
        save_student_answer(att, qs[1].id, [o for o in qs[1].options if not o.is_correct][0].id)
        save_student_answer(att, qs[2].id, [o for o in qs[2].options if not o.is_correct][0].id)
        save_student_answer(att, qs[3].id, [o for o in qs[3].options if not o.is_correct][0].id)
        finalize_attempt(att)

        misc = detect_student_misconceptions(stu.id, subj.id)
        confirmed_names = [m["topic_name"] for m in misc["confirmed_misconceptions"]]
        assert "Loops" in confirmed_names
        assert "Basics" not in confirmed_names

        kg = build_knowledge_graph(subj.id, stu.id)
        assert kg["is_dag"] is True
        assert kg["recommended_next"] is not None


def test_llm_graceful_fallback_without_key(app):
    with app.app_context():
        res_gen = generate_questions_ai("Python", "Loops", 3)
        assert res_gen["ok"] is False
        assert "LLM_API_KEY" in res_gen["setup_message"]

        res_tutor = ask_ai_tutor("Explain loops", "Python", ["Loops"])
        assert res_tutor["fallback"] is True


def test_battle_server_authoritative_scoring(app):
    with app.app_context():
        host = _create_user("admin", "host@test.local")
        p1 = _create_user("student", "p1@test.local")
        subj, _, qs = _seed_subject_and_questions()
        room, err = create_battle_room(host.id, subj.id, "Speed Duel", 3, 20)
        assert err is None
        join_battle_room(room, p1.id, p1.full_name)
        room.status = "active"
        room.current_question_index = 0
        room.current_question_started_at = datetime.now(timezone.utc)
        db.session.commit()

        q_payload = get_current_question_payload(room)
        assert "is_correct" not in str(q_payload)
        q_obj = Question.query.get(q_payload["question_id"])
        res = score_battle_answer(room, p1.id, q_obj.correct_option.id)
        assert res["accepted"] is True
        assert res["is_correct"] is True
        assert res["points_awarded"] >= 500
        # Duplicate answer rejected
        dup = score_battle_answer(room, p1.id, q_obj.correct_option.id)
        assert dup["accepted"] is False


def test_pdf_report_generation(app):
    with app.app_context():
        stu = _create_user("student", "pdf@test.local").student_profile
        buf = generate_student_report_pdf(stu, [], {"status": "insufficient_data", "confidence_note": "More data needed."}, {"counts": {}, "calibration_score": 0, "summary": ""}, {"confirmed_misconceptions": []})
        data = buf.getvalue()
        assert data.startswith(b"%PDF")


def test_faculty_upload_quiz_student_dept_search_and_scores(client, app):
    import io
    with app.app_context():
        _create_user("admin", "fac@test.local", name="Prof. Sharma")
        stu_user = _create_user("student", "ece@test.local", name="Kiran Kumar")
        stu_user.student_profile.department = "Electronics & Communication"
        db.session.commit()

    # 1. Faculty logs in via Faculty portal and uploads a CSV quiz
    client.post("/auth/login", data={"portal": "faculty", "email": "fac@test.local", "password": "StrongPass123!"})
    csv_data = (
        "question,option_a,option_b,option_c,option_d,correct,marks,difficulty,topic,explanation\n"
        "What is Ohm's Law?,V=IR,V=I/R,P=VI,Q=CV,A,2,easy,Circuits,Voltage equals current times resistance.\n"
        "SI unit of capacitance?,Henry,Farad,Ohm,Volt,B,2,medium,Circuits,Capacitance is measured in Farads.\n"
    )
    upload_resp = client.post(
        "/admin/exams/upload",
        data={
            "title": "ECE Basics Quiz",
            "department": "Electronics & Communication",
            "new_subject_name": "Basic Electronics",
            "duration_minutes": "15",
            "passing_percentage": "50",
            "quiz_file": (io.BytesIO(csv_data.encode("utf-8")), "ece.csv"),
        },
        content_type="multipart/form-data",
        follow_redirects=True,
    )
    assert upload_resp.status_code == 200
    assert b"ECE Basics Quiz" in upload_resp.data

    # 2. Student logs out/in, searches by department, attends quiz, views score
    client.post("/auth/logout")
    client.post("/auth/login", data={"portal": "student", "email": "ece@test.local", "password": "StrongPass123!"})
    search_resp = client.get("/student/exams?department=Electronics")
    assert search_resp.status_code == 200
    assert b"ECE Basics Quiz" in search_resp.data

    # Search another department -> should NOT show ECE quiz
    miss_resp = client.get("/student/exams?department=Mechanical")
    assert b"ECE Basics Quiz" not in miss_resp.data

    # Attend & score 100% (4/4)
    with app.app_context():
        quiz = Quiz.query.filter_by(title="ECE Basics Quiz").first()
        stu = User.query.filter_by(email="ece@test.local").first().student_profile
        att = start_or_resume_attempt(quiz, stu)
        for qq in quiz.quiz_questions.all():
            save_student_answer(att, qq.question_id, qq.question.correct_option.id, confidence="high")
        res = finalize_attempt(att)
        assert res.percentage == 100.0
        assert res.score == 4.0

    # Score appears right on student's quiz card
    after_resp = client.get("/student/exams?department=Electronics")
    assert b"100.0%" in after_resp.data

    # 3. Faculty checks /admin/results and sees student's FULL NAME + score
    client.post("/auth/logout")
    client.post("/auth/login", data={"portal": "faculty", "email": "fac@test.local", "password": "StrongPass123!"})
    fac_results = client.get("/admin/results?department=Electronics")
    assert fac_results.status_code == 200
    assert b"Kiran Kumar" in fac_results.data
    assert b"ECE Basics Quiz" in fac_results.data
    assert b"100.0%" in fac_results.data

    # CSV export also contains student's name
    csv_resp = client.get("/admin/results.csv?department=Electronics")
    assert csv_resp.status_code == 200
    assert b"Kiran Kumar" in csv_resp.data
