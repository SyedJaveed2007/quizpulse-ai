from app.extensions import db
from app.models import LearningProgress, LearningRoadmap, Quiz, Subject, Topic
from app.services.knowledge_graph_service import build_knowledge_graph


def refresh_student_roadmap(student_id: int, subject_id: int = None):
    """
    Create or update personalized learning roadmaps from real student performance
    and NetworkX topic prerequisite dependencies.
    """
    subjects = [Subject.query.get(subject_id)] if subject_id else Subject.query.all()
    roadmaps = []

    for subj in subjects:
        if not subj:
            continue
        kg = build_knowledge_graph(subj.id, student_id=student_id)
        if not kg["nodes"]:
            continue

        roadmap = LearningRoadmap.query.filter_by(student_id=student_id, subject_id=subj.id).first()
        if not roadmap:
            roadmap = LearningRoadmap(
                student_id=student_id,
                subject_id=subj.id,
                title=f"{subj.name} Mastery Roadmap",
            )
            db.session.add(roadmap)
            db.session.flush()

        # Priority: weak foundational topics first, then weak topics, then developing, then not_attempted, then mastered
        status_rank = {"weak": 0, "not_attempted": 2, "developing": 1, "mastered": 4}
        ordered_nodes = sorted(
            kg["nodes"],
            key=lambda n: (
                0 if (n["status"] in ("weak", "not_attempted") and not n["has_missing_prereq"]) else 1,
                status_rank.get(n["status"], 3),
                n["level"],
            ),
        )

        # Upcoming exam awareness
        upcoming_count = Quiz.query.filter_by(subject_id=subj.id, status="published").count()

        mastered_count = 0
        total_minutes = 0
        existing_items = {item.topic_id: item for item in roadmap.items.all()}

        for idx, node in enumerate(ordered_nodes, start=1):
            st = node["status"]
            if st == "mastered":
                mapped_status = "mastered"
                rec_mins = 10
                reason = f"Strong mastery ({node['accuracy']}%). Light revision recommended."
                mastered_count += 1
            elif st == "weak":
                mapped_status = "needs_review"
                rec_mins = 35
                reason = (
                    f"Low accuracy ({node['accuracy']}%)."
                    + (" Revise prerequisite(s) first." if node["has_missing_prereq"] else " Focus on concept clarity and practice.")
                )
            elif st == "developing":
                mapped_status = "in_progress"
                rec_mins = 25
                reason = f"Moderate accuracy ({node['accuracy']}%). Practice medium questions to reach mastery."
            else:
                mapped_status = "not_started"
                rec_mins = 20
                reason = "Not yet attempted. Start with foundational concepts."

            if st != "mastered":
                total_minutes += rec_mins

            item = existing_items.get(node["id"])
            if not item:
                item = LearningProgress(
                    roadmap_id=roadmap.id,
                    student_id=student_id,
                    topic_id=node["id"],
                )
                db.session.add(item)
            item.status = mapped_status
            item.accuracy_percentage = node["accuracy"]
            item.attempts_count = node["attempts"]
            item.priority_order = idx
            item.reason = reason
            item.recommended_minutes = rec_mins

        total = len(ordered_nodes)
        roadmap.completion_percentage = round((mastered_count / total) * 100, 1) if total else 0.0
        roadmap.daily_practice_minutes = min(90, max(20, total_minutes // max(1, total)))
        rec_next = kg.get("recommended_next")
        roadmap.next_recommended_topic_id = rec_next["id"] if rec_next else None
        roadmap.summary = (
            f"{mastered_count}/{total} topics mastered. "
            + (f"Next focus: {rec_next['name']}. " if rec_next else "All topics on track. ")
            + (f"{upcoming_count} active exam(s) available for practice." if upcoming_count else "")
        )
        roadmaps.append(roadmap)

    db.session.commit()
    return roadmaps
