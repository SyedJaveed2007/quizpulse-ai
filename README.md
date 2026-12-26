# QuizPulse AI

> **"Don't Just Measure Marks. Understand Learning."**

QuizPulse AI is a complete, cloud-ready, intelligent examination, performance prediction, and personalized learning platform built with **Python Flask**, **MySQL**, **Scikit-learn**, **NetworkX**, **Flask-SocketIO**, **Chart.js**, **ReportLab**, and **Bootstrap 5**.

---

## Key Features

- **Role-Based Access Control (`super_admin`, `admin`, `student`)** with PBKDF2 password hashing, Flask-Login sessions, CSRF protection, and server-side validation.
- **Admin / Faculty Dashboard** with live KPIs and interactive Chart.js analytics (score distribution, subject averages, monthly trend, participation).
- **Curriculum & Knowledge Graph Manager** for Subjects, Topics, and directed NetworkX prerequisite relationships.
- **Question Bank + Duplicate Detector** (normalized SHA-256 hash + Jaccard token similarity) + per-question difficulty accuracy stats.
- **AI Question Paper Generator** using a configurable LLM API (`openai_compatible` or `gemini`). **All generated questions are saved strictly as Drafts** for human review before publishing.
- **Distraction-Free Examination Engine** with countdown timer, auto-submit, autosave, randomized questions & options, negative marking, and **Confidence Selector (Low / Medium / High)** before answering. Never exposes correct answers before submission.
- **Rule-Based Adaptive Difficulty Engine** (transparently documented in Admin Analytics — starts Medium, steps up after 2 consecutive correct, steps down after 2 consecutive wrong, no repeats).
- **ML Performance Prediction (Scikit-learn Random Forest)** with an honest data-sufficiency guard: never fabricates predictions when real student history is insufficient.
- **Evidence-Based Misconception Detector** requiring repeated wrong answers per topic (default >= 2) before flagging a misconception.
- **Interactive NetworkX Knowledge Graph** visualizing mastered, developing, weak, and unattempted topics, missing prerequisites, and next-topic recommendations.
- **Personal AI Tutor** supporting explanations, hints (without revealing answers), worked examples, why-wrong analysis, and extra practice questions with graceful fallback when no API key is configured.
- **Personalized Learning Roadmap** automatically refreshed after every exam using weak topics and prerequisite dependencies.
- **Real-Time Multiplayer Quiz Battle (Flask-SocketIO)** with room codes, synchronized countdowns, server-authoritative speed + accuracy scoring, and live leaderboard.
- **Smart Exam Integrity Monitor** logging warning signals (tab visibility changes, fullscreen exits, page reloads, rapid submissions) strictly as advisory signals with full student transparency — no webcam/mic recording.
- **ReportLab PDF Reports** for both individual students and class analytics summaries.
- **Gamification & Notifications** with achievement badges, XP points, learning streaks, leaderboard, and in-app notifications.

---

## Project Structure

```text
quizpulse/
├── app/
│   ├── __init__.py          # Flask app factory & Blueprint registration
│   ├── extensions.py        # db, login_manager, csrf, socketio
│   ├── models/              # Normalized SQLAlchemy models (24 tables)
│   ├── routes/              # Modular Flask Blueprints (auth, admin, super_admin, student, battle, api)
│   ├── services/            # Business logic (adaptive, analytics, graph, misconception, roadmap, llm, pdf, battle, badges)
│   ├── ml/predictor.py      # Scikit-learn Random Forest predictor + data guard
│   ├── templates/           # Modern SaaS Bootstrap 5 HTML templates
│   └── static/css/style.css # Custom SaaS theme (blue/indigo/white + dark navy sidebar)
├── database/
│   ├── schema.sql           # Normalized MySQL 8 DDL
│   └── seed.sql             # Roles, achievements & settings seed
├── tests/test_quizpulse.py  # Automated pytest test suite
├── config.py
├── run.py
├── seed_dev.py              # Development demo seeder (clearly labeled)
├── requirements.txt
├── .env.example
├── Dockerfile & Procfile    # Azure / AWS deployment readiness
└── README.md
```

---

## Windows + VS Code Setup Guide

### 1. Open the Folder in VS Code
Open `quizpulse` in VS Code and open the integrated PowerShell terminal (`Ctrl + ~`).

### 2. Create a Virtual Environment & Install Dependencies
```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
```
*(If PowerShell blocks script activation, run `Set-ExecutionPolicy -ExecutionPolicy RemoteSigned -Scope CurrentUser` once.)*

### 3. Configure Environment Variables
Copy `.env.example` to `.env`:
```powershell
Copy-Item .env.example .env
```
Open `.env` and set a strong `SECRET_KEY`.

### 4. Configure MySQL 8 (Recommended)
1. Install **MySQL Server 8** or **XAMPP / MySQL Workbench** on Windows.
2. Create the database and schema:
   ```powershell
   mysql -u root -p < database/schema.sql
   mysql -u root -p < database/seed.sql
   ```
3. Update `.env`:
   ```env
   DATABASE_URL=mysql+pymysql://YOUR_USER:YOUR_PASSWORD@localhost:3306/quizpulse_db?charset=utf8mb4
   ```

> **Quick Local Preview Without MySQL:** Keep `DATABASE_URL=sqlite:///quizpulse_dev.db` in `.env` — SQLAlchemy creates all tables automatically so you can test the entire app immediately.

### 5. Seed Development Demo Data (Optional — Development Only)
```powershell
python seed_dev.py
```
The script prints the clearly labeled **development-only** demo accounts (`super_admin`, `admin`, and sample `student` accounts). You can override their passwords via `DEV_SUPERADMIN_PASSWORD`, `DEV_ADMIN_PASSWORD`, and `DEV_STUDENT_PASSWORD` in `.env`. Never use demo accounts in production.

### 6. Configure AI Features (Optional LLM API)
In `.env`, configure either an OpenAI-compatible provider or Google Gemini:

**OpenAI-compatible (OpenAI, Groq, OpenRouter, Azure proxy, etc.):**
```env
LLM_PROVIDER=openai_compatible
LLM_API_KEY=your-api-key-here
LLM_MODEL=gpt-4o-mini
LLM_BASE_URL=https://api.openai.com/v1
```

**Google Gemini:**
```env
LLM_PROVIDER=gemini
LLM_API_KEY=your-gemini-api-key-here
LLM_MODEL=gemini-2.0-flash
```
If left blank, AI features display a clear setup message and graceful fallback without breaking the app.

### 7. Run the Application
```powershell
python run.py
```
Open **http://127.0.0.1:5000** in your browser.

### 8. Run Automated Tests
```powershell
pytest -v
```

---

## Cloud Deployment (Azure / AWS)

- **Azure App Service / Container Apps:** Deploy using the included `Dockerfile` or `Procfile`, provision **Azure Database for MySQL**, and set `FLASK_ENV=production`, `SECRET_KEY`, `DATABASE_URL`, and `LLM_API_KEY` as Application Settings.
- **AWS Elastic Beanstalk / ECS / App Runner:** Point to `Dockerfile` (port `8000`) with **Amazon RDS for MySQL** and store secrets in AWS Secrets Manager / Environment variables.
- Note: Keep `SESSION_COOKIE_SECURE=true` behind HTTPS in production.
