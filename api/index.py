import os
import sys

# Ensure project root is importable when invoked by Vercel's Python runtime
ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from app import create_app
from app.models import Role

env_name = os.environ.get("FLASK_ENV", "production").lower()
app = create_app(env_name)

# On ephemeral serverless filesystems (e.g. Vercel /tmp SQLite demo mode),
# seed demo data automatically on cold start so logins & department quizzes work immediately.
# Set AUTO_SEED_DEMO=false once you attach a persistent MySQL DATABASE_URL.
if os.environ.get("VERCEL") and os.environ.get("AUTO_SEED_DEMO", "true").lower() == "true":
    with app.app_context():
        try:
            if Role.query.count() == 0:
                from seed_dev import seed
                seed()
        except Exception:
            pass
