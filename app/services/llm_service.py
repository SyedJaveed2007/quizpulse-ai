import json
import re
import requests
from flask import current_app


def is_llm_configured() -> bool:
    return bool(current_app.config.get("LLM_API_KEY", "").strip())


def get_llm_status() -> dict:
    return {
        "configured": is_llm_configured(),
        "provider": current_app.config.get("LLM_PROVIDER", "openai_compatible"),
        "model": current_app.config.get("LLM_MODEL", "gpt-4o-mini"),
    }


def _call_llm(system_prompt: str, user_prompt: str, temperature: float = 0.4) -> str:
    """Call configured LLM REST API (supports OpenAI-compatible and Google Gemini endpoints)."""
    api_key = current_app.config.get("LLM_API_KEY", "").strip()
    provider = current_app.config.get("LLM_PROVIDER", "openai_compatible").lower()
    model = current_app.config.get("LLM_MODEL", "gpt-4o-mini")
    base_url = current_app.config.get("LLM_BASE_URL", "https://api.openai.com/v1").rstrip("/")
    timeout = current_app.config.get("LLM_TIMEOUT_SECONDS", 30)

    if not api_key:
        raise RuntimeError("LLM_API_KEY is not configured. Add it in your .env file to enable AI features.")

    if provider == "gemini":
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
        payload = {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
            "generationConfig": {"temperature": temperature},
        }
        resp = requests.post(url, json=payload, timeout=timeout)
        resp.raise_for_status()
        data = resp.json()
        return data["candidates"][0]["content"]["parts"][0]["text"]

    # Default: OpenAI-compatible chat completions (works with OpenAI, Azure OpenAI proxies, Groq, OpenRouter, Ollama)
    url = f"{base_url}/chat/completions"
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": model,
        "temperature": temperature,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
    }
    resp = requests.post(url, headers=headers, json=payload, timeout=timeout)
    resp.raise_for_status()
    data = resp.json()
    return data["choices"][0]["message"]["content"]


def _extract_json_array(raw_text: str) -> list:
    cleaned = raw_text.strip()
    match = re.search(r"```(?:json)?\s*([\s\S]*?)```", cleaned)
    if match:
        cleaned = match.group(1).strip()
    start = cleaned.find("[")
    end = cleaned.rfind("]")
    if start != -1 and end != -1:
        cleaned = cleaned[start : end + 1]
    parsed = json.loads(cleaned)
    if not isinstance(parsed, list):
        raise ValueError("LLM output was not a JSON array.")
    return parsed


def generate_questions_ai(
    subject_name: str,
    topic_name: str,
    count: int = 5,
    difficulty: str = "medium",
    question_type: str = "mcq",
    marks: float = 1.0,
) -> dict:
    """
    Generate draft questions using configured LLM API.
    IMPORTANT: Caller must ALWAYS save as `draft` for human faculty review before publishing.
    """
    if not is_llm_configured():
        return {
            "ok": False,
            "error": "AI Question Generator requires an LLM API key.",
            "setup_message": (
                "Set LLM_PROVIDER, LLM_API_KEY, and LLM_MODEL in your .env file "
                "(supports OpenAI-compatible APIs and Google Gemini), then restart QuizPulse AI. "
                "You can still create questions manually anytime."
            ),
            "questions": [],
        }

    system_prompt = (
        "You are an expert university professor crafting rigorous academic exam questions. "
        "Respond ONLY with a valid JSON array. No markdown commentary outside the JSON."
    )
    user_prompt = f"""Generate {count} {question_type.upper()} questions for:
Subject: {subject_name}
Topic: {topic_name}
Difficulty: {difficulty}
Marks per question: {marks}

Each item in the JSON array MUST have these exact keys:
{{
  "question_text": "...",
  "options": [
    {{"label": "A", "text": "...", "is_correct": false}},
    {{"label": "B", "text": "...", "is_correct": true}},
    {{"label": "C", "text": "...", "is_correct": false}},
    {{"label": "D", "text": "...", "is_correct": false}}
  ],
  "explanation": "Concise explanation of why the correct option is right",
  "difficulty": "{difficulty}",
  "misconception_tag": "Short label describing the common mistake students make"
}}
Ensure EXACTLY one option has "is_correct": true. For true_false questions, provide 2 options (A: True, B: False)."""

    try:
        raw = _call_llm(system_prompt, user_prompt, temperature=0.4)
        items = _extract_json_array(raw)
        normalized = []
        for item in items[:count]:
            opts = item.get("options", [])
            if not item.get("question_text") or len(opts) < 2:
                continue
            # Ensure exactly one correct answer
            if not any(o.get("is_correct") for o in opts):
                opts[0]["is_correct"] = True
            normalized.append({
                "question_text": str(item["question_text"]).strip(),
                "options": [
                    {
                        "label": str(o.get("label", chr(65 + i)))[:4],
                        "text": str(o.get("text", "")).strip(),
                        "is_correct": bool(o.get("is_correct", False)),
                    }
                    for i, o in enumerate(opts[:4])
                ],
                "explanation": str(item.get("explanation", "")).strip(),
                "difficulty": str(item.get("difficulty", difficulty)).lower()
                if str(item.get("difficulty", difficulty)).lower() in ("easy", "medium", "hard")
                else difficulty,
                "marks": float(marks),
                "question_type": question_type,
                "misconception_tag": str(item.get("misconception_tag", ""))[:120],
            })
        return {"ok": True, "questions": normalized}
    except Exception as exc:
        return {
            "ok": False,
            "error": f"LLM generation failed: {exc}",
            "setup_message": "Verify your LLM_API_KEY, LLM_BASE_URL, and LLM_MODEL configuration or create questions manually.",
            "questions": [],
        }


def ask_ai_tutor(
    student_question: str,
    subject_name: str,
    weak_topics: list,
    mode: str = "explain",
    history: list = None,
) -> dict:
    """
    Personal AI Tutor focused on the selected subject and student's weak topics.
    Supports modes: explain, hint, example, why_wrong, practice.
    """
    if not is_llm_configured():
        return {
            "ok": False,
            "fallback": True,
            "reply": (
                "The Personal AI Tutor is currently offline because no LLM API key is configured. "
                "Ask your faculty or add `LLM_API_KEY` (OpenAI-compatible or Gemini) in `.env` and restart the server. "
                "Meanwhile, explore your Knowledge Graph, Misconception Insights, and Personalized Roadmap for guided revision."
            ),
        }

    mode_instructions = {
        "hint": "Give ONLY a helpful guiding hint or leading question. Do NOT reveal the final answer yet.",
        "example": "Explain using a crisp, relatable real-world analogy and a short worked example.",
        "why_wrong": "Clearly break down why the student's misconception occurred and contrast it with the correct reasoning.",
        "practice": "Generate 2 short practice MCQs with options A-D and keep answers hidden in a collapsible 'Answer Key' at the bottom.",
        "explain": "Explain simply and clearly step-by-step suitable for a third-year B.Tech student.",
    }
    weak_str = ", ".join(weak_topics[:5]) if weak_topics else "None identified yet"
    system_prompt = (
        f"You are QuizPulse AI Tutor helping a student master {subject_name}. "
        f"The student's current weak topics are: {weak_str}. "
        f"Instruction: {mode_instructions.get(mode, mode_instructions['explain'])} "
        "Be encouraging, concise, accurate, and stay focused on the selected academic subject."
    )
    context_prefix = ""
    if history:
        recent = history[-4:]
        context_prefix = "Recent conversation:\n" + "\n".join(
            f"{m.get('role', 'user')}: {m.get('text', '')[:300]}" for m in recent
        ) + "\n\nCurrent question: "

    try:
        reply = _call_llm(system_prompt, context_prefix + student_question, temperature=0.5)
        return {"ok": True, "fallback": False, "reply": reply.strip()}
    except Exception as exc:
        return {
            "ok": False,
            "fallback": True,
            "reply": f"The AI Tutor could not reach the configured language model ({exc}). Please try again shortly.",
        }
