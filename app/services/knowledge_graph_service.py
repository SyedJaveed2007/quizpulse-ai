import networkx as nx
from sqlalchemy import func
from app.extensions import db
from app.models import Topic, TopicDependency, Question, StudentAnswer, QuizAttempt


def get_student_topic_stats(student_id: int, subject_id: int = None) -> dict:
    """Return {topic_id: {'attempts': int, 'correct': int, 'accuracy': float}} from real DB answers."""
    query = (
        db.session.query(
            Question.topic_id,
            func.count(StudentAnswer.id).label("attempts"),
            func.sum(db.case((StudentAnswer.is_correct.is_(True), 1), else_=0)).label("correct"),
        )
        .join(StudentAnswer, StudentAnswer.question_id == Question.id)
        .join(QuizAttempt, QuizAttempt.id == StudentAnswer.attempt_id)
        .filter(
            QuizAttempt.student_id == student_id,
            QuizAttempt.status.in_(["submitted", "auto_submitted"]),
            StudentAnswer.selected_option_id.isnot(None),
        )
    )
    if subject_id:
        query = query.filter(Question.subject_id == subject_id)

    rows = query.group_by(Question.topic_id).all()
    stats = {}
    for row in rows:
        attempts = int(row.attempts or 0)
        correct = int(row.correct or 0)
        acc = round((correct / attempts) * 100, 1) if attempts > 0 else 0.0
        stats[row.topic_id] = {"attempts": attempts, "correct": correct, "accuracy": acc}
    return stats


def build_knowledge_graph(subject_id: int, student_id: int = None) -> dict:
    """
    Build a directed NetworkX prerequisite graph for a subject.
    Classifies nodes as mastered / strong / developing / weak / not_attempted,
    flags missing foundational prerequisites, and recommends the next topic to study.
    """
    topics = Topic.query.filter_by(subject_id=subject_id).order_by(Topic.level_order, Topic.id).all()
    topic_map = {t.id: t for t in topics}
    deps = (
        TopicDependency.query.join(Topic, TopicDependency.topic_id == Topic.id)
        .filter(Topic.subject_id == subject_id)
        .all()
    )

    G = nx.DiGraph()
    for t in topics:
        G.add_node(t.id, name=t.name, description=t.description or "", level=t.level_order)

    for d in deps:
        if d.prerequisite_topic_id in topic_map and d.topic_id in topic_map:
            G.add_edge(d.prerequisite_topic_id, d.topic_id, weight=d.weight)

    stats = get_student_topic_stats(student_id, subject_id) if student_id else {}

    def classify(tid):
        s = stats.get(tid)
        if not s or s["attempts"] == 0:
            return "not_attempted"
        if s["accuracy"] >= 80:
            return "mastered"
        if s["accuracy"] >= 60:
            return "developing"
        return "weak"

    nodes = []
    weak_topics = []
    missing_foundations = []

    for tid in nx.topological_sort(G) if nx.is_directed_acyclic_graph(G) else list(G.nodes()):
        t = topic_map[tid]
        s = stats.get(tid, {"attempts": 0, "correct": 0, "accuracy": 0.0})
        status = classify(tid)
        prereqs = list(G.predecessors(tid))
        unlocks = list(G.successors(tid))

        weak_prereqs = [
            {"id": pid, "name": topic_map[pid].name, "status": classify(pid)}
            for pid in prereqs
            if classify(pid) in ("weak", "not_attempted")
        ]
        if status == "weak":
            weak_topics.append({"id": tid, "name": t.name, "accuracy": s["accuracy"]})
        if status in ("weak", "not_attempted") and weak_prereqs:
            missing_foundations.append({
                "topic_id": tid,
                "topic_name": t.name,
                "missing_prerequisites": weak_prereqs,
            })

        nodes.append({
            "id": tid,
            "name": t.name,
            "description": t.description or "",
            "level": t.level_order,
            "status": status,
            "attempts": s["attempts"],
            "correct": s["correct"],
            "accuracy": s["accuracy"],
            "prerequisites": [topic_map[p].name for p in prereqs],
            "prerequisite_ids": prereqs,
            "unlocks": [topic_map[u].name for u in unlocks],
            "has_missing_prereq": bool(weak_prereqs) and status != "mastered",
        })

    edges = [
        {"from": u, "to": v, "weight": data.get("weight", 1.0)}
        for u, v, data in G.edges(data=True)
    ]

    # Recommend next topic: earliest topological topic that is weak/not_attempted whose prerequisites are satisfied
    node_by_id = {n["id"]: n for n in nodes}
    recommended = None
    for n in nodes:
        if n["status"] == "weak" and not n["has_missing_prereq"]:
            recommended = {
                "id": n["id"],
                "name": n["name"],
                "reason": f"Weak accuracy ({n['accuracy']}%) with foundational prerequisites met.",
            }
            break
    if not recommended:
        for n in nodes:
            if n["status"] == "weak":
                first_prereq = next(
                    (pid for pid in n["prerequisite_ids"] if node_by_id[pid]["status"] != "mastered"),
                    None,
                )
                if first_prereq:
                    p = node_by_id[first_prereq]
                    recommended = {
                        "id": p["id"],
                        "name": p["name"],
                        "reason": f"Foundational prerequisite needed before mastering {n['name']}.",
                    }
                    break
    if not recommended:
        for n in nodes:
            if n["status"] in ("not_attempted", "developing"):
                recommended = {
                    "id": n["id"],
                    "name": n["name"],
                    "reason": "Next logical topic along the prerequisite learning path.",
                }
                break

    return {
        "subject_id": subject_id,
        "nodes": nodes,
        "edges": edges,
        "weak_topics": weak_topics,
        "missing_foundations": missing_foundations,
        "recommended_next": recommended,
        "is_dag": nx.is_directed_acyclic_graph(G),
        "mastered_count": sum(1 for n in nodes if n["status"] == "mastered"),
        "total_topics": len(nodes),
    }
