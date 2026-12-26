from flask import Flask, render_template
from flask_login import current_user
from config import CONFIG_MAP
from app.extensions import csrf, db, login_manager, socketio
from app.models import Notification, User


def create_app(config_name: str = "development") -> Flask:
    app = Flask(__name__)
    cfg_class = CONFIG_MAP.get(config_name, CONFIG_MAP["development"])
    app.config.from_object(cfg_class)

    # Initialize extensions
    db.init_app(app)
    login_manager.init_app(app)
    csrf.init_app(app)
    socketio.init_app(app)

    @login_manager.user_loader
    def load_user(user_id):
        return db.session.get(User, int(user_id))

    # Register Blueprints
    from app.routes.main import main_bp
    from app.routes.auth import auth_bp
    from app.routes.admin import admin_bp
    from app.routes.super_admin import super_admin_bp
    from app.routes.student import student_bp
    from app.routes.battle import battle_bp, register_socketio_events
    from app.routes.api import api_bp

    app.register_blueprint(main_bp)
    app.register_blueprint(auth_bp)
    app.register_blueprint(admin_bp)
    app.register_blueprint(super_admin_bp)
    app.register_blueprint(student_bp)
    app.register_blueprint(battle_bp)
    app.register_blueprint(api_bp)
    register_socketio_events()

    # Template globals
    @app.context_processor
    def inject_globals():
        unread_count = 0
        if current_user.is_authenticated:
            unread_count = Notification.query.filter_by(user_id=current_user.id, is_read=False).count()
        return {
            "app_name": app.config.get("APP_NAME", "QuizPulse AI"),
            "app_tagline": app.config.get("APP_TAGLINE", "Don't Just Measure Marks. Understand Learning."),
            "unread_notifications": unread_count,
        }

    # Friendly error handlers
    @app.errorhandler(403)
    def forbidden(_err):
        return render_template("error.html", code=403, title="Access Denied", message="You do not have permission to view this page."), 403

    @app.errorhandler(404)
    def not_found(_err):
        return render_template("error.html", code=404, title="Page Not Found", message="The page you requested could not be found."), 404

    @app.errorhandler(500)
    def server_error(_err):
        db.session.rollback()
        return render_template("error.html", code=500, title="Server Error", message="Something unexpected happened. Please try again."), 500

    with app.app_context():
        db.create_all()
        # Safe lightweight migration: ensure quizzes.department exists on older local DBs
        from sqlalchemy import inspect, text
        try:
            cols = [c["name"] for c in inspect(db.engine).get_columns("quizzes")]
            if "department" not in cols:
                db.session.execute(text("ALTER TABLE quizzes ADD COLUMN department VARCHAR(100)"))
                db.session.commit()
        except Exception:
            db.session.rollback()

    return app
