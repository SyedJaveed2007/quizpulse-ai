import json
import numpy as np
import pandas as pd
from flask import current_app
from sqlalchemy import func
from app.extensions import db
from app.models import PerformancePrediction, Question, QuizAttempt, Result, StudentAnswer


def _load_sklearn():
    """Lazy-import scikit-learn so the app starts cleanly even if an OS policy blocks a .pyd extension."""
    try:
        from sklearn.ensemble import RandomForestRegressor
        from sklearn.model_selection import cross_val_score
        return RandomForestRegressor, cross_val_score, None
    except ImportError as exc:
        return None, None, str(exc)


def _categorize_score(score: float) -> tuple[str, str]:
    """Return (performance_category, risk_level) from predicted percentage."""
    if score >= 80:
        return "High Performer", "low"
    if score >= 65:
        return "Proficient", "low"
    if score >= 50:
        return "Developing", "medium"
    return "At Academic Risk", "high"


def _build_training_dataframe() -> pd.DataFrame:
    """
    Build real historical student feature matrix strictly from completed database results.
    Each row represents a real result predicted from PRIOR student attempts + question difficulty.
    Never generates synthetic rows.
    """
    results = (
        Result.query.join(QuizAttempt, QuizAttempt.id == Result.attempt_id)
        .order_by(Result.student_id, Result.evaluated_at)
        .all()
    )
    if not results:
        return pd.DataFrame()

    # Preload per-attempt average difficulty numerically (easy=1, medium=2, hard=3)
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
    for aid, is_corr, diff in answers:
        diff_by_attempt.setdefault(aid, []).append((diff_map.get(diff, 2.0), 1.0 if is_corr else 0.0))

    rows = []
    by_student = {}
    for r in results:
        by_student.setdefault(r.student_id, []).append(r)

    for sid, s_results in by_student.items():
        if len(s_results) < 2:
            # First-ever attempt has no prior history to learn trend from
            continue
        prior_scores = []
        prior_diffs = []
        for idx, r in enumerate(s_results):
            att_pairs = diff_by_attempt.get(r.attempt_id, [])
            avg_diff = float(np.mean([p[0] for p in att_pairs])) if att_pairs else 2.0
            if idx >= 1:
                avg_prev = float(np.mean(prior_scores))
                last_score = float(prior_scores[-1])
                trend = float(prior_scores[-1] - prior_scores[0]) if len(prior_scores) >= 2 else 0.0
                participation = float(idx)
                avg_prior_diff = float(np.mean(prior_diffs)) if prior_diffs else 2.0
                rows.append({
                    "student_id": sid,
                    "subject_id": r.quiz.subject_id if r.quiz else None,
                    "avg_prev_score": avg_prev,
                    "last_score": last_score,
                    "trend": trend,
                    "participation": participation,
                    "avg_difficulty": avg_prior_diff,
                    "target_score": float(r.percentage),
                })
            prior_scores.append(float(r.percentage))
            prior_diffs.append(avg_diff)

    return pd.DataFrame(rows)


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
    avg_diff = float(np.mean([diff_map.get(d[0], 2.0) for d in ans_diffs])) if ans_diffs else 2.0
    trend = float(scores[-1] - scores[0]) if len(scores) >= 2 else 0.0

    # Topic-wise accuracy for factor context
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
        "avg_prev_score": float(np.mean(scores)),
        "last_score": float(scores[-1]),
        "trend": trend,
        "participation": float(len(scores)),
        "avg_difficulty": avg_diff,
        "topic_accuracy": overall_topic_acc,
    }


def predict_student_performance(student_id: int, persist: bool = True) -> dict:
    """
    Train a Scikit-learn RandomForestRegressor on real historical transitions when
    sufficient training data exists. Otherwise return an honest `insufficient_data` response.
    """
    min_records = int(current_app.config.get("ML_MIN_TRAINING_RECORDS", 20))
    df = _build_training_dataframe()
    feature_cols = ["avg_prev_score", "last_score", "trend", "participation", "avg_difficulty"]

    student_feats = _student_latest_features(student_id)
    if student_feats is None:
        return {
            "status": "insufficient_data",
            "model_name": "RandomForestRegressor (Scikit-learn)",
            "training_sample_size": len(df),
            "min_required": min_records,
            "predicted_score_low": None,
            "predicted_score_high": None,
            "predicted_category": "Not Yet Evaluated",
            "risk_level": "unknown",
            "confidence_note": "Complete at least one examination before requesting performance predictions.",
            "factors": [],
        }

    if len(df) < min_records:
        payload = {
            "status": "insufficient_data",
            "model_name": "RandomForestRegressor (Scikit-learn)",
            "training_sample_size": len(df),
            "min_required": min_records,
            "predicted_score_low": None,
            "predicted_score_high": None,
            "predicted_category": "Insufficient Training Data",
            "risk_level": "unknown",
            "confidence_note": (
                f"Currently {len(df)} historical attempt-transition record(s) exist; "
                f"at least {min_records} real records are required to train a reliable Random Forest model. "
                "No fabricated predictions are displayed."
            ),
            "factors": [
                {"name": "Your current average", "value": f"{student_feats['avg_prev_score']:.1f}%"},
                {"name": "Completed exams", "value": int(student_feats["participation"])},
            ],
        }
        return payload

    X = df[feature_cols].values.astype(float)
    y = df["target_score"].values.astype(float)

    RandomForestRegressor, cross_val_score, sk_err = _load_sklearn()
    label_map = {
        "avg_prev_score": "Previous Exam Average",
        "last_score": "Most Recent Score",
        "trend": "Performance Trend",
        "participation": "Quiz Participation Count",
        "avg_difficulty": "Attempted Difficulty Level",
    }

    x_pred = np.array([[float(student_feats[c]) for c in feature_cols]])

    if RandomForestRegressor is not None:
        model_name = "RandomForestRegressor (Scikit-learn)"
        model = RandomForestRegressor(
            n_estimators=120,
            max_depth=6,
            min_samples_leaf=2,
            random_state=42,
        )
        model.fit(X, y)

        # Estimate model uncertainty via cross-validation MAE (when enough folds)
        n_splits = min(5, max(2, len(df) // 5))
        cv_scores = cross_val_score(model, X, y, cv=n_splits, scoring="neg_mean_absolute_error")
        mae = float(np.mean(-cv_scores))
        pred_point = float(np.clip(model.predict(x_pred)[0], 0.0, 100.0))
        importances = [float(i) for i in model.feature_importances_]
        engine_note = ""
    else:
        # Honest fallback when scikit-learn's compiled extension is blocked/unavailable on the host
        model_name = "Ridge Regression (NumPy Fallback)"
        means = X.mean(axis=0)
        stds = np.where(X.std(axis=0) > 1e-8, X.std(axis=0), 1.0)
        Xs = (X - means) / stds
        xb = np.hstack([np.ones((Xs.shape[0], 1)), Xs])
        reg = np.eye(xb.shape[1]) * 1.0
        reg[0, 0] = 0.0
        w = np.linalg.solve(xb.T @ xb + reg, xb.T @ y)

        preds_train = xb @ w
        mae = float(np.mean(np.abs(y - preds_train)))
        xps = np.hstack([np.ones((1, 1)), (x_pred - means) / stds])
        pred_point = float(np.clip((xps @ w)[0], 0.0, 100.0))
        raw_imp = np.abs(w[1:])
        total_imp = float(raw_imp.sum()) or 1.0
        importances = [float(v / total_imp) for v in raw_imp]
        engine_note = " (scikit-learn native DLL unavailable on this host; using NumPy Ridge fallback)"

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

    if len(df) >= 60:
        conf_note = f"Moderate-High model coverage ({len(df)} records, MAE +/-{mae:.1f}%).{engine_note} Predictions are estimates, not guarantees."
    else:
        conf_note = f"Early-stage model ({len(df)} real records, MAE +/-{mae:.1f}%).{engine_note} Accuracy improves as more exams are completed."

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
            training_sample_size=len(df),
        )
        db.session.add(rec)
        db.session.commit()

    return {
        "status": "available",
        "model_name": model_name,
        "training_sample_size": len(df),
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
    df = _build_training_dataframe()
    return {
        "training_records": len(df),
        "min_required": min_records,
        "ready": len(df) >= min_records,
        "model_name": "RandomForestRegressor (Scikit-learn)",
    }
