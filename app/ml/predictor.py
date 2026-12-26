import json
import math
from flask import current_app
from sqlalchemy import func
from app.extensions import db
from app.models import PerformancePrediction, Question, QuizAttempt, Result, StudentAnswer


def _load_sklearn():
    """Lazy-import scikit-learn so the app starts cleanly on lean serverless hosts or blocked DLL policies."""
    try:
        import numpy as np
        from sklearn.ensemble import RandomForestRegressor
        from sklearn.model_selection import cross_val_score
        return np, RandomForestRegressor, cross_val_score, None
    except ImportError as exc:
        return None, None, None, str(exc)


def _solve_linear_system(a: list[list[float]], b: list[float]) -> list[float]:
    """Pure-Python Gaussian elimination with partial pivoting for small Ridge normal equations."""
    n = len(b)
    mat = [row[:] + [b[i]] for i, row in enumerate(a)]
    for col in range(n):
        pivot = max(range(col, n), key=lambda r: abs(mat[r][col]))
        mat[col], mat[pivot] = mat[pivot], mat[col]
        diag = mat[col][col]
        if abs(diag) < 1e-12:
            continue
        for c in range(col, n + 1):
            mat[col][c] /= diag
        for r in range(n):
            if r == col:
                continue
            factor = mat[r][col]
            for c in range(col, n + 1):
                mat[r][c] -= factor * mat[col][c]
    return [mat[i][n] for i in range(n)]


def _ridge_predict_pure_python(X: list[list[float]], y: list[float], x_pred: list[float]) -> tuple[float, float, list[float]]:
    """Lightweight Ridge Regression in pure Python (no NumPy/SciPy required)."""
    n_samples = len(X)
    n_features = len(X[0])

    means = [sum(row[j] for row in X) / n_samples for j in range(n_features)]
    stds = []
    for j in range(n_features):
        var = sum((row[j] - means[j]) ** 2 for row in X) / n_samples
        s = math.sqrt(var)
        stds.append(s if s > 1e-8 else 1.0)

    Xs = [[(row[j] - means[j]) / stds[j] for j in range(n_features)] for row in X]
    xb = [[1.0] + row for row in Xs]
    d = n_features + 1

    # Normal equations: (X^T X + lambda * I) w = X^T y (do not regularize bias term)
    xtx = [[0.0] * d for _ in range(d)]
    xty = [0.0] * d
    for i in range(n_samples):
        for j in range(d):
            xty[j] += xb[i][j] * y[i]
            for k in range(d):
                xtx[j][k] += xb[i][j] * xb[i][k]
    for j in range(1, d):
        xtx[j][j] += 1.0

    w = _solve_linear_system(xtx, xty)
    mae = sum(abs(y[i] - sum(xb[i][j] * w[j] for j in range(d))) for i in range(n_samples)) / n_samples

    xps = [1.0] + [(x_pred[j] - means[j]) / stds[j] for j in range(n_features)]
    pred = sum(xps[j] * w[j] for j in range(d))
    pred = max(0.0, min(100.0, pred))

    raw_imp = [abs(w[j]) for j in range(1, d)]
    total_imp = sum(raw_imp) or 1.0
    importances = [v / total_imp for v in raw_imp]
    return pred, mae, importances


def _categorize_score(score: float) -> tuple[str, str]:
    """Return (performance_category, risk_level) from predicted percentage."""
    if score >= 80:
        return "High Performer", "low"
    if score >= 65:
        return "Proficient", "low"
    if score >= 50:
        return "Developing", "medium"
    return "At Academic Risk", "high"


def _build_training_rows() -> list[dict]:
    """
    Build real historical student feature rows strictly from completed database results.
    Each row represents a real result predicted from PRIOR student attempts + question difficulty.
    Never generates synthetic rows.
    """
    results = (
        Result.query.join(QuizAttempt, QuizAttempt.id == Result.attempt_id)
        .order_by(Result.student_id, Result.evaluated_at)
        .all()
    )
    if not results:
        return []

    diff_map = {"easy": 1.0, "medium": 2.0, "hard": 3.0}
    attempt_ids = [r.attempt_id for r in results]
    answers = (
        db.session.query(
            StudentAnswer.attempt_id,
            StudentAnswer.is_correct,
            Question.difficulty,
        )
        .join(Question, Question.id == StudentAnswer.question_id)
        .filter(StudentAnswer.attempt_id.in_(attempt_ids))
        .all()
    )
    diff_by_attempt = {}
    for aid, _is_corr, diff in answers:
        diff_by_attempt.setdefault(aid, []).append(diff_map.get(diff, 2.0))

    rows = []
    by_student = {}
    for r in results:
        by_student.setdefault(r.student_id, []).append(r)

    for sid, s_results in by_student.items():
        if len(s_results) < 2:
            continue
        prior_scores = []
        prior_diffs = []
        for idx, r in enumerate(s_results):
            att_diffs = diff_by_attempt.get(r.attempt_id, [])
            avg_diff = (sum(att_diffs) / len(att_diffs)) if att_diffs else 2.0
            if idx >= 1:
                avg_prev = sum(prior_scores) / len(prior_scores)
                last_score = prior_scores[-1]
                trend = (prior_scores[-1] - prior_scores[0]) if len(prior_scores) >= 2 else 0.0
                avg_prior_diff = (sum(prior_diffs) / len(prior_diffs)) if prior_diffs else 2.0
                rows.append({
                    "student_id": sid,
                    "subject_id": r.quiz.subject_id if r.quiz else None,
                    "avg_prev_score": float(avg_prev),
                    "last_score": float(last_score),
                    "trend": float(trend),
                    "participation": float(idx),
                    "avg_difficulty": float(avg_prior_diff),
                    "target_score": float(r.percentage),
                })
            prior_scores.append(float(r.percentage))
            prior_diffs.append(avg_diff)

    return rows


def _student_latest_features(student_id: int) -> dict | None:
    results = (
        Result.query.filter_by(student_id=student_id)
        .order_by(Result.evaluated_at.asc())
        .all()
    )
    if not results:
        return None
    scores = [float(r.percentage) for r in results]
    diff_map = {"easy": 1.0, "medium": 2.0, "hard": 3.0}
    attempt_ids = [r.attempt_id for r in results]
    ans_diffs = (
        db.session.query(Question.difficulty)
        .join(StudentAnswer, StudentAnswer.question_id == Question.id)
        .filter(StudentAnswer.attempt_id.in_(attempt_ids))
        .all()
    )
    avg_diff = (sum(diff_map.get(d[0], 2.0) for d in ans_diffs) / len(ans_diffs)) if ans_diffs else 2.0
    trend = (scores[-1] - scores[0]) if len(scores) >= 2 else 0.0

    topic_acc = (
        db.session.query(
            func.count(StudentAnswer.id).label("cnt"),
            func.sum(db.case((StudentAnswer.is_correct.is_(True), 1), else_=0)).label("corr"),
        )
        .join(QuizAttempt, QuizAttempt.id == StudentAnswer.attempt_id)
        .filter(QuizAttempt.student_id == student_id, StudentAnswer.selected_option_id.isnot(None))
        .first()
    )
    overall_topic_acc = (
        round((float(topic_acc.corr or 0) / float(topic_acc.cnt)) * 100, 1)
        if topic_acc and topic_acc.cnt
        else scores[-1]
    )

    return {
        "avg_prev_score": sum(scores) / len(scores),
        "last_score": scores[-1],
        "trend": trend,
        "participation": float(len(scores)),
        "avg_difficulty": avg_diff,
        "topic_accuracy": overall_topic_acc,
    }


def predict_student_performance(student_id: int, persist: bool = True) -> dict:
    """
    Train a Scikit-learn RandomForestRegressor when available and sufficient real training
    data exists; fall back to pure-Python Ridge Regression on lean serverless hosts.
    Never fabricates predictions on insufficient data.
    """
    min_records = int(current_app.config.get("ML_MIN_TRAINING_RECORDS", 20))
    rows = _build_training_rows()
    feature_cols = ["avg_prev_score", "last_score", "trend", "participation", "avg_difficulty"]

    student_feats = _student_latest_features(student_id)
    if student_feats is None:
        return {
            "status": "insufficient_data",
            "model_name": "RandomForestRegressor (Scikit-learn)",
            "training_sample_size": len(rows),
            "min_required": min_records,
            "predicted_score_low": None,
            "predicted_score_high": None,
            "predicted_category": "Not Yet Evaluated",
            "risk_level": "unknown",
            "confidence_note": "Complete at least one examination before requesting performance predictions.",
            "factors": [],
        }

    if len(rows) < min_records:
        return {
            "status": "insufficient_data",
            "model_name": "RandomForestRegressor (Scikit-learn)",
            "training_sample_size": len(rows),
            "min_required": min_records,
            "predicted_score_low": None,
            "predicted_score_high": None,
            "predicted_category": "Insufficient Training Data",
            "risk_level": "unknown",
            "confidence_note": (
                f"Currently {len(rows)} historical attempt-transition record(s) exist; "
                f"at least {min_records} real records are required to train a reliable prediction model. "
                "No fabricated predictions are displayed."
            ),
            "factors": [
                {"name": "Your current average", "value": f"{student_feats['avg_prev_score']:.1f}%"},
                {"name": "Completed exams", "value": int(student_feats["participation"])},
            ],
        }

    X_list = [[float(r[c]) for c in feature_cols] for r in rows]
    y_list = [float(r["target_score"]) for r in rows]
    x_pred_list = [float(student_feats[c]) for c in feature_cols]

    np, RandomForestRegressor, cross_val_score, _sk_err = _load_sklearn()
    label_map = {
        "avg_prev_score": "Previous Exam Average",
        "last_score": "Most Recent Score",
        "trend": "Performance Trend",
        "participation": "Quiz Participation Count",
        "avg_difficulty": "Attempted Difficulty Level",
    }

    if RandomForestRegressor is not None and np is not None:
        model_name = "RandomForestRegressor (Scikit-learn)"
        X = np.array(X_list, dtype=float)
        y = np.array(y_list, dtype=float)
        x_pred = np.array([x_pred_list], dtype=float)

        model = RandomForestRegressor(
            n_estimators=120,
            max_depth=6,
            min_samples_leaf=2,
            random_state=42,
        )
        model.fit(X, y)
        n_splits = min(5, max(2, len(rows) // 5))
        cv_scores = cross_val_score(model, X, y, cv=n_splits, scoring="neg_mean_absolute_error")
        mae = float(np.mean(-cv_scores))
        pred_point = float(np.clip(model.predict(x_pred)[0], 0.0, 100.0))
        importances = [float(i) for i in model.feature_importances_]
        engine_note = ""
    else:
        model_name = "Ridge Regression (Lightweight Serverless Engine)"
        pred_point, mae, importances = _ridge_predict_pure_python(X_list, y_list, x_pred_list)
        engine_note = " (running lightweight Ridge fallback because scikit-learn is unavailable on this runtime)"

    margin = round(max(4.0, min(15.0, mae)), 1)
    score_low = round(max(0.0, pred_point - margin), 1)
    score_high = round(min(100.0, pred_point + margin), 1)
    category, risk_level = _categorize_score(pred_point)

    factors = []
    for col, imp in sorted(zip(feature_cols, importances), key=lambda t: t[1], reverse=True):
        val = student_feats[col]
        if col == "trend":
            formatted = f"{val:+.1f} pts"
        elif col in ("avg_prev_score", "last_score"):
            formatted = f"{val:.1f}%"
        elif col == "participation":
            formatted = f"{int(val)} exams"
        else:
            formatted = f"{val:.2f} / 3.0"
        factors.append({
            "name": label_map[col],
            "importance_pct": round(float(imp) * 100, 1),
            "value": formatted,
        })

    if len(rows) >= 60:
        conf_note = f"Moderate-High model coverage ({len(rows)} records, MAE +/-{mae:.1f}%).{engine_note} Predictions are estimates, not guarantees."
    else:
        conf_note = f"Early-stage model ({len(rows)} real records, MAE +/-{mae:.1f}%).{engine_note} Accuracy improves as more exams are completed."

    if persist:
        rec = PerformancePrediction(
            student_id=student_id,
            model_name=model_name,
            status="available",
            predicted_score_low=score_low,
            predicted_score_high=score_high,
            predicted_category=category,
            risk_level=risk_level,
            confidence_note=conf_note,
            factors_json=json.dumps(factors),
            training_sample_size=len(rows),
        )
        db.session.add(rec)
        db.session.commit()

    return {
        "status": "available",
        "model_name": model_name,
        "training_sample_size": len(rows),
        "min_required": min_records,
        "predicted_point": round(pred_point, 1),
        "predicted_score_low": score_low,
        "predicted_score_high": score_high,
        "predicted_category": category,
        "risk_level": risk_level,
        "cv_mae": round(mae, 1),
        "confidence_note": conf_note,
        "factors": factors,
    }


def get_model_status() -> dict:
    min_records = int(current_app.config.get("ML_MIN_TRAINING_RECORDS", 20))
    rows = _build_training_rows()
    return {
        "training_records": len(rows),
        "min_required": min_records,
        "ready": len(rows) >= min_records,
        "model_name": "RandomForestRegressor (Scikit-learn)",
    }
