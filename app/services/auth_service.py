from datetime import date, timedelta
from functools import wraps
from urllib.parse import urlparse, urljoin
from flask import abort, flash, redirect, request, url_for
from flask_login import current_user
from app.extensions import db
from app.models import Notification


def role_required(*roles):
    """Enforce role-based access control on Flask routes."""
    def decorator(view_func):
        @wraps(view_func)
        def wrapped(*args, **kwargs):
            if not current_user.is_authenticated:
                return redirect(url_for("auth.login", next=request.path))
            if current_user.role_name not in roles:
                if request.is_json or request.path.startswith("/api/"):
                    return {"error": "Access denied. Insufficient permissions."}, 403
                abort(403)
            return view_func(*args, **kwargs)
        return wrapped
    return decorator


admin_required = role_required("admin", "super_admin")
super_admin_required = role_required("super_admin")
student_required = role_required("student")


def is_safe_url(target: str) -> bool:
    if not target:
        return False
    ref_url = urlparse(request.host_url)
    test_url = urlparse(urljoin(request.host_url, target))
    return test_url.scheme in ("http", "https") and ref_url.netloc == test_url.netloc


def dashboard_url_for(user) -> str:
    if user.role_name == "super_admin":
        return url_for("super_admin.dashboard")
    if user.role_name == "admin":
        return url_for("admin.dashboard")
    return url_for("student.dashboard")


def push_notification(user_id: int, title: str, message: str, category: str = "info", link_url: str = None):
    notif = Notification(
        user_id=user_id,
        title=title[:150],
        message=message[:500],
        category=category,
        link_url=link_url,
    )
    db.session.add(notif)


def update_learning_streak(student):
    """Update student's consecutive daily learning streak on completed exam activity."""
    today = date.today()
    if student.last_activity_date == today:
        return
    if student.last_activity_date == today - timedelta(days=1):
        student.learning_streak += 1
    else:
        student.learning_streak = 1
    if student.learning_streak > student.longest_streak:
        student.longest_streak = student.learning_streak
    student.last_activity_date = today
