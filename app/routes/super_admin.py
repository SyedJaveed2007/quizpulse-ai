from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import login_required
from app.extensions import db
from app.models import (
    ExamActivityLog,
    Question,
    Quiz,
    Result,
    Role,
    Student,
    SystemSetting,
    User,
)
from app.services.auth_service import super_admin_required

super_admin_bp = Blueprint("super_admin", __name__, url_prefix="/super-admin")


@super_admin_bp.route("/dashboard")
@login_required
@super_admin_required
def dashboard():
    stats = {
        "total_users": User.query.count(),
        "total_admins": User.query.join(Role).filter(Role.name.in_(["admin", "super_admin"])).count(),
        "total_students": Student.query.count(),
        "total_exams": Quiz.query.count(),
        "total_questions": Question.query.count(),
        "total_results": Result.query.count(),
    }
    recent_users = User.query.order_by(User.created_at.desc()).limit(10).all()
    recent_logs = ExamActivityLog.query.order_by(ExamActivityLog.created_at.desc()).limit(12).all()
    return render_template("super_admin/dashboard.html", stats=stats, recent_users=recent_users, recent_logs=recent_logs)


@super_admin_bp.route("/admins", methods=["GET", "POST"])
@login_required
@super_admin_required
def manage_admins():
    if request.method == "POST":
        action = request.form.get("action")
        if action == "create":
            full_name = request.form.get("full_name", "").strip()
            email = request.form.get("email", "").strip().lower()
            password = request.form.get("password", "")
            if len(full_name) < 2 or "@" not in email or len(password) < 8:
                flash("Provide valid name, email, and password (min 8 chars).", "danger")
            elif User.query.filter_by(email=email).first():
                flash("Email already exists.", "warning")
            else:
                admin_role = Role.query.filter_by(name="admin").first()
                u = User(role_id=admin_role.id, full_name=full_name, email=email, is_active=True)
                u.set_password(password)
                db.session.add(u)
                db.session.commit()
                flash(f"Faculty admin '{full_name}' created.", "success")
        elif action == "toggle":
            uid = request.form.get("user_id", type=int)
            u = User.query.get(uid)
            if u and u.role_name == "admin":
                u.is_active = not u.is_active
                db.session.commit()
                flash(f"Account status updated for {u.email}.", "info")
        return redirect(url_for("super_admin.manage_admins"))

    admins = User.query.join(Role).filter(Role.name.in_(["admin", "super_admin"])).all()
    return render_template("super_admin/admins.html", admins=admins)


@super_admin_bp.route("/settings", methods=["GET", "POST"])
@login_required
@super_admin_required
def settings():
    if request.method == "POST":
        for key in (
            "platform_name",
            "integrity_monitoring_enabled",
            "allow_student_registration",
            "default_battle_timer_seconds",
            "min_misconception_evidence",
            "ml_min_training_records",
        ):
            val = request.form.get(key)
            if val is not None:
                SystemSetting.set_value(key, val.strip())
        db.session.commit()
        flash("System settings updated.", "success")
        return redirect(url_for("super_admin.settings"))

    all_settings = SystemSetting.query.order_by(SystemSetting.setting_key).all()
    return render_template("super_admin/settings.html", settings=all_settings)
