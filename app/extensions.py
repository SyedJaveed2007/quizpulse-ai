from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager
from flask_wtf.csrf import CSRFProtect
from flask_socketio import SocketIO

db = SQLAlchemy()
login_manager = LoginManager()
csrf = CSRFProtect()
socketio = SocketIO(cors_allowed_origins="*", async_mode="threading")

login_manager.login_view = "auth.login"
login_manager.login_message = "Please sign in to access QuizPulse AI."
login_manager.login_message_category = "info"
