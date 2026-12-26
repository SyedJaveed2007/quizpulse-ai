from datetime import datetime, timezone
from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required, login_user, logout_user
from app.extensions import db
from app.models import Role, Student, SystemSetting, User
from app.services.auth_service import dashboard_url_for, is_safe_url, push_notification

auth_bp = Blueprint("auth", __name__, url_prefix="/auth")


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(dashboard_url_for(current_user))

    portal = request.args.get("role", "student").lower()
    if portal not in ("student", "faculty"):
        portal = "student"

    if request.method == "POST":
        portal = request.form.get("portal", "student").lower()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        remember = bool(request.form.get("remember"))

        user = User.query.filter_by(email=email).first()
        if not user or not user.check_password(password):
            flash("Invalid email or password.", "danger")
            return render_template("auth/login.html", email=email, portal=portal), 401
        if not user.is_active:
            flash("Your account has been deactivated. Contact an administrator.", "warning")
            return render_template("auth/login.html", email=email, portal=portal), 403

        if portal == "faculty" and not user.is_admin:
            flash("This account is a Student account. Signing you into your Student Learning Hub.", "info")
        elif portal == "student" and user.is_admin:
            flash("Signed in as Faculty / Admin.", "info")

        user.last_login_at = datetime.now(timezone.utc)
        db.session.commit()
        login_user(user, remember=remember)
        flash(f"Welcome back, {user.full_name}!", "success")

        next_page = request.args.get("next")
        if next_page and is_safe_url(next_page):
            return redirect(next_page)
        return redirect(dashboard_url_for(user))

    return render_template("auth/login.html", portal=portal)


@auth_bp.route("/register", methods=["GET", "POST"])
def register():
    if current_user.is_authenticated:
        return redirect(dashboard_url_for(current_user))

    allow_reg = SystemSetting.get_value("allow_student_registration", "true").lower() == "true"
    if not allow_reg:
        flash("Self-registration is currently disabled by the administrator.", "warning")
        return redirect(url_for("auth.login"))

    if request.method == "POST":
        full_name = request.form.get("full_name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        confirm = request.form.get("confirm_password", "")
        roll_number = request.form.get("roll_number", "").strip().upper() or None
        department = request.form.get("department", "Computer Science").strip()
        semester_raw = request.form.get("semester", "5").strip()

        if len(full_name) < 2:
            flash("Please enter your full name.", "danger")
            return render_template("auth/register.html"), 400
        if "@" not in email or "." not in email:
            flash("Please enter a valid email address.", "danger")
            return render_template("auth/register.html"), 400
        if len(password) < 8:
            flash("Password must be at least 8 characters long.", "danger")
            return render_template("auth/register.html"), 400
        if password != confirm:
            flash("Passwords do not match.", "danger")
            return render_template("auth/register.html"), 400
        if User.query.filter_by(email=email).first():
            flash("An account with this email already exists.", "danger")
            return render_template("auth/register.html"), 409
        if roll_number and Student.query.filter_by(roll_number=roll_number).first():
            flash("This roll number is already registered.", "danger")
            return render_template("auth/register.html"), 409

        student_role = Role.query.filter_by(name="student").first()
        if not student_role:
            flash("System roles are not initialized. Contact administrator.", "danger")
            return render_template("auth/register.html"), 500

        user = User(role_id=student_role.id, full_name=full_name, email=email, is_active=True)
        user.set_password(password)
        db.session.add(user)
        db.session.flush()

        try:
            semester = max(1, min(10, int(semester_raw)))
        except ValueError:
            semester = 5

        profile = Student(
            user_id=user.id,
            roll_number=roll_number,
            department=department,
            semester=semester,
            batch_year=datetime.now(timezone.utc).year,
        )
        db.session.add(profile)
        push_notification(
            user.id,
            "Welcome to QuizPulse AI!",
            "Explore available examinations, track your Knowledge Graph, and build your learning roadmap.",
            category="info",
            link_url="/student/dashboard",
        )
        db.session.commit()

        login_user(user)
        flash("Account created successfully! Welcome to QuizPulse AI.", "success")
        return redirect(url_for("student.dashboard"))

    return render_template("auth/register.html")


@auth_bp.route("/logout", methods=["POST"])
@login_required
def logout():
    logout_user()
    flash("You have been signed out safely.", "info")
    return redirect(url_for("main.index"))


@auth_bp.route("/profile", methods=["GET", "POST"])
@login_required
def profile():
    if request.method == "POST":
        full_name = request.form.get("full_name", "").strip()
        if len(full_name) >= 2:
            current_user.full_name = full_name
        if current_user.is_student and current_user.student_profile:
            current_user.student_profile.department = request.form.get("department", "").strip() or current_user.student_profile.department
            try:
                sem = int(request.form.get("semester", current_user.student_profile.semester or 1))
                current_user.student_profile.semester = max(1, min(10, sem))
            except ValueError:
                pass
        new_pw = request.form.get("new_password", "")
        if new_pw:
            old_pw = request.form.get("current_password", "")
            if not current_user.check_password(old_pw):
                flash("Current password is incorrect.", "danger")
                return redirect(url_for("auth.profile"))
            if len(new_pw) < 8:
                flash("New password must be at least 8 characters.", "danger")
                return redirect(url_for("auth.profile"))
            current_user.set_password(new_pw)
        db.session.commit()
        flash("Profile updated successfully.", "success")
        return redirect(url_for("auth.profile"))
    return render_template("auth/profile.html")
