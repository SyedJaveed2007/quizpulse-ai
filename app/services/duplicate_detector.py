import re
from app.models import Question, compute_question_hash


def _tokenize(text: str) -> set:
    words = re.findall(r"[a-z0-9]+", (text or "").lower())
    stopwords = {"the", "is", "in", "of", "a", "an", "to", "and", "or", "for", "what", "which", "are", "be", "with", "on", "by"}
    return {w for w in words if w not in stopwords and len(w) > 1}


def find_similar_questions(question_text: str, subject_id: int = None, threshold: float = 0.72, exclude_id: int = None):
    """
    Detect exact or near-duplicate questions using SHA-256 normalized hash
    and Jaccard token similarity.
    """
    target_hash = compute_question_hash(question_text)
    target_tokens = _tokenize(question_text)

    query = Question.query
    if subject_id:
        query = query.filter_by(subject_id=subject_id)
    if exclude_id:
        query = query.filter(Question.id != exclude_id)

    matches = []
    for q in query.all():
        if q.normalized_hash == target_hash:
            matches.append({"id": q.id, "text": q.question_text, "similarity": 1.0, "exact": True})
            continue
        other_tokens = _tokenize(q.question_text)
        if not target_tokens or not other_tokens:
            continue
        overlap = len(target_tokens & other_tokens)
        union = len(target_tokens | other_tokens)
        score = overlap / union if union else 0.0
        if score >= threshold:
            matches.append({"id": q.id, "text": q.question_text, "similarity": round(score, 2), "exact": False})

    matches.sort(key=lambda m: m["similarity"], reverse=True)
    return matches[:5]
