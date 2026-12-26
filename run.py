import os
from app import create_app
from app.extensions import socketio

env_name = os.environ.get("FLASK_ENV", "development").lower()
app = create_app(env_name)

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    debug = app.config.get("DEBUG", False)
    socketio.run(app, host="0.0.0.0", port=port, debug=debug, allow_unsafe_werkzeug=True)
