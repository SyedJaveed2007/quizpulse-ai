from flask import Blueprint, jsonify, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from app.extensions import db
from app.models import Notification, Quiz, Result, Student, Subject
from app.services.auth_service import dashboard_url_for

main_bp = Blueprint("main", __name__)


@main_bp.route("/")
def index():
    stats = {
        "subjects": Subject.query.count(),
        "exams": Quiz.query.filter_by(status="published").count(),
        "students": Student.query.count(),
        "results": Result.query.count(),
    }
    return render_template("landing.html", stats=stats)


@main_bp.route("/dashboard")
@login_required
def dashboard_redirect():
    return redirect(dashboard_url_for(current_user))


@main_bp.route("/health")
def health():
    return jsonify({"status": "ok", "app": "QuizPulse AI"})


@main_bp.route("/notifications")
@login_required
def notifications():
    items = (
        Notification.query.filter_by(user_id=current_user.id)
        .order_by(Notification.created_at.desc())
        .limit(50)
        .all()
    )
    return render_template("notifications.html", notifications=items)


@main_bp.route("/notifications/mark-read", methods=["POST"])
@login_required
def mark_notifications_read():
    Notification.query.filter_by(user_id=current_user.id, is_read=False).update({"is_read": True})
    db.session.commit()
    if request.is_json:
        return jsonify({"ok": True})
    return redirect(url_for("main.notifications"))
