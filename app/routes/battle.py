import json
from datetime import datetime, timezone
from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from flask_socketio import emit, join_room
from app.extensions import db, socketio
from app.models import QuizRoom, Subject, SystemSetting
from app.services.battle_service import (
    create_battle_room,
    get_current_question_payload,
    get_leaderboard_payload,
    join_battle_room,
    score_battle_answer,
)

battle_bp = Blueprint("battle", __name__, url_prefix="/battle")


@battle_bp.route("/", methods=["GET"])
@login_required
def lobby():
    subjects = Subject.query.order_by(Subject.name).all()
    active_rooms = (
        QuizRoom.query.filter(QuizRoom.status.in_(["waiting", "active"]))
        .order_by(QuizRoom.created_at.desc())
        .limit(10)
        .all()
    )
    default_timer = int(SystemSetting.get_value("default_battle_timer_seconds", "20") or 20)
    return render_template(
        "battle/lobby.html",
        subjects=subjects,
        active_rooms=active_rooms,
        default_timer=default_timer,
    )


@battle_bp.route("/create", methods=["POST"])
@login_required
def create():
    subject_id = request.form.get("subject_id", type=int)
    title = request.form.get("title", "QuizPulse Live Battle").strip()
    count = max(3, min(15, request.form.get("question_count", type=int) or 5))
    timer = max(10, min(60, request.form.get("duration_seconds", type=int) or 20))
    room, err = create_battle_room(current_user.id, subject_id, title, count, timer)
    if err:
        flash(err, "danger")
        return redirect(url_for("battle.lobby"))
    join_battle_room(room, current_user.id, current_user.full_name)
    return redirect(url_for("battle.room", room_code=room.room_code))


@battle_bp.route("/join", methods=["POST"])
@login_required
def join():
    code = request.form.get("room_code", "").strip().upper()
    room = QuizRoom.query.filter_by(room_code=code).first()
    if not room:
        flash(f"Room '{code}' was not found.", "danger")
        return redirect(url_for("battle.lobby"))
    join_battle_room(room, current_user.id, current_user.full_name)
    return redirect(url_for("battle.room", room_code=room.room_code))


@battle_bp.route("/room/<room_code>")
@login_required
def room(room_code):
    battle_room = QuizRoom.query.filter_by(room_code=room_code.upper()).first_or_404()
    join_battle_room(battle_room, current_user.id, current_user.full_name)
    is_host = battle_room.host_user_id == current_user.id
    leaderboard = get_leaderboard_payload(battle_room)
    current_q = get_current_question_payload(battle_room) if battle_room.status == "active" else None
    return render_template(
        "battle/room.html",
        room=battle_room,
        is_host=is_host,
        leaderboard=leaderboard,
        current_q=current_q,
    )


def register_socketio_events():
    @socketio.on("join_battle")
    def handle_join(data):
        code = (data or {}).get("room_code", "").upper()
        room = QuizRoom.query.filter_by(room_code=code).first()
        if not room or not current_user.is_authenticated:
            return
        join_room(code)
        join_battle_room(room, current_user.id, current_user.full_name)
        emit(
            "room_state",
            {
                "status": room.status,
                "leaderboard": get_leaderboard_payload(room),
                "question": get_current_question_payload(room) if room.status == "active" else None,
            },
            room=code,
        )

    @socketio.on("start_battle")
    def handle_start(data):
        code = (data or {}).get("room_code", "").upper()
        room = QuizRoom.query.filter_by(room_code=code).first()
        if not room or not current_user.is_authenticated or room.host_user_id != current_user.id:
            return
        room.status = "active"
        room.current_question_index = 0
        room.current_question_started_at = datetime.now(timezone.utc)
        db.session.commit()
        emit(
            "new_question",
            {
                "question": get_current_question_payload(room),
                "leaderboard": get_leaderboard_payload(room),
            },
            room=code,
        )

    @socketio.on("next_battle_question")
    def handle_next(data):
        code = (data or {}).get("room_code", "").upper()
        room = QuizRoom.query.filter_by(room_code=code).first()
        if not room or not current_user.is_authenticated or room.host_user_id != current_user.id:
            return
        q_ids = json.loads(room.question_ids_json or "[]")
        if room.current_question_index + 1 >= len(q_ids):
            room.status = "finished"
            db.session.commit()
            emit("battle_finished", {"leaderboard": get_leaderboard_payload(room)}, room=code)
            return
        room.current_question_index += 1
        room.current_question_started_at = datetime.now(timezone.utc)
        db.session.commit()
        emit(
            "new_question",
            {
                "question": get_current_question_payload(room),
                "leaderboard": get_leaderboard_payload(room),
            },
            room=code,
        )

    @socketio.on("submit_battle_answer")
    def handle_answer(data):
        code = (data or {}).get("room_code", "").upper()
        option_id = (data or {}).get("option_id")
        room = QuizRoom.query.filter_by(room_code=code).first()
        if not room or not current_user.is_authenticated or option_id is None:
            return
        result = score_battle_answer(room, current_user.id, int(option_id))
        emit("answer_result", result)
        if result.get("accepted"):
            emit("leaderboard_update", {"leaderboard": result["leaderboard"]}, room=code)
