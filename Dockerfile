FROM python:3.12-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    FLASK_ENV=production \
    PORT=8000

COPY requirements.txt requirements-ml.txt ./
RUN pip install --no-cache-dir -r requirements.txt -r requirements-ml.txt

COPY . .

EXPOSE 8000

# Threading async mode works cleanly with Gunicorn gthread worker for Flask-SocketIO
CMD ["gunicorn", "--worker-class", "gthread", "--threads", "25", "-w", "1", "-b", "0.0.0.0:8000", "run:app"]
