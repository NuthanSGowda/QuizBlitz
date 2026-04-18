"""
WebSocket handlers — QuizBlitz v3
- Each DB op uses its own SessionLocal() scope.
- next_question broadcasts a 'sync' message first so stuck participants
  are immediately moved to the waiting screen before the new question arrives.
- end_quiz_early action added.
- pin_answer_reveal removed — always auto-reveal.
"""

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from models.database import SessionLocal, GameSession, Participant, Answer, QuestionOption
from typing import Dict, Optional
import json, asyncio, logging, random
from datetime import datetime

log = logging.getLogger("quizblitz.ws")
router = APIRouter()

rooms: Dict[str, dict] = {}
active_timers: Dict[str, asyncio.Task] = {}


def get_room(code: str) -> dict:
    if code not in rooms:
        rooms[code] = {"host": None, "participants": {}}
    return rooms[code]


async def _send(ws: WebSocket, payload: dict):
    try:
        await ws.send_text(json.dumps(payload))
    except Exception:
        pass


async def send_host(code: str, payload: dict):
    ws = get_room(code)["host"]
    if ws:
        await _send(ws, payload)


async def broadcast(code: str, payload: dict):
    """Send to host + all participants."""
    room = get_room(code)
    txt = json.dumps(payload)
    if room["host"]:
        try: await room["host"].send_text(txt)
        except Exception: pass
    for ws in list(room["participants"].values()):
        try: await ws.send_text(txt)
        except Exception: pass


async def broadcast_participants_only(code: str, payload: dict):
    """Send only to participants, not host."""
    room = get_room(code)
    txt = json.dumps(payload)
    for ws in list(room["participants"].values()):
        try: await ws.send_text(txt)
        except Exception: pass


def cancel_timer(code: str):
    task = active_timers.pop(code, None)
    if task and not task.done():
        task.cancel()


def _build_reveal_payload(code: str, question_id: int) -> Optional[dict]:
    with SessionLocal() as db:
        s = db.query(GameSession).filter(GameSession.room_code == code).first()
        if not s or s.status != "active":
            return None
        qi = s.current_question_index
        q_order = json.loads(s.question_order) if s.question_order else [q.id for q in sorted(s.quiz.questions, key=lambda x: x.order)]
        if qi < 0 or qi >= len(q_order):
            return None
        if q_order[qi] != question_id:
            return None  # stale
        question = next((q for q in s.quiz.questions if q.id == question_id), None)
        if not question:
            return None
        correct_ids = [o.id for o in question.options if o.is_correct]
        answers = db.query(Answer).filter(Answer.session_id == s.id, Answer.question_id == question.id).all()
        breakdown = {str(o.id): 0 for o in question.options}
        for a in answers:
            if str(a.option_id) in breakdown:
                breakdown[str(a.option_id)] += 1
        participants = sorted(
            db.query(Participant).filter(Participant.session_id == s.id).all(),
            key=lambda p: p.score, reverse=True
        )
        leaderboard = [{"rank": i+1, "nickname": p.nickname, "score": p.score} for i, p in enumerate(participants[:10])]
        return {
            "type": "answer_reveal",
            "correct_option_ids": correct_ids,
            "breakdown": breakdown,
            "leaderboard": leaderboard if s.quiz.show_leaderboard else []
        }


async def do_reveal(code: str, question_id: int):
    payload = _build_reveal_payload(code, question_id)
    if payload:
        await broadcast(code, payload)


async def _auto_reveal_task(code: str, time_limit: int, question_id: int):
    try:
        await asyncio.sleep(time_limit)
        await do_reveal(code, question_id)
    except asyncio.CancelledError:
        pass


def _db_count_answers(session_id: int, question_id: int) -> int:
    with SessionLocal() as db:
        return db.query(Answer).filter(
            Answer.session_id == session_id, Answer.question_id == question_id
        ).count()


async def _maybe_auto_reveal(code: str, session_id: int, question_id: int):
    """If all connected participants answered, cancel timer and reveal immediately."""
    room = get_room(code)
    connected = len(room["participants"])
    if connected == 0:
        return
    answered = _db_count_answers(session_id, question_id)
    if answered >= connected:
        cancel_timer(code)
        await do_reveal(code, question_id)


# ── HOST WebSocket ─────────────────────────────────────────────────
@router.websocket("/ws/host/{room_code}")
async def host_ws(websocket: WebSocket, room_code: str):
    await websocket.accept()
    room = get_room(room_code)
    room["host"] = websocket

    with SessionLocal() as db:
        s = db.query(GameSession).filter(GameSession.room_code == room_code).first()
        if not s:
            await websocket.close(code=4004)
            return
        participants = [{"id": p.id, "nickname": p.nickname, "score": p.score} for p in s.participants]
        await _send(websocket, {
            "type": "connected",
            "participants": participants,
            "status": s.status,
            "quiz_title": s.quiz.title,
            "total_questions": len(s.quiz.questions)
        })

    try:
        while True:
            raw = await websocket.receive_text()
            try:
                msg = json.loads(raw)
            except Exception:
                continue
            action = msg.get("action")

            # ── start_game ────────────────────────────────────────
            if action == "start_game":
                with SessionLocal() as db:
                    s = db.query(GameSession).filter(GameSession.room_code == room_code).first()
                    if not s: continue
                    s.status = "active"
                    s.started_at = datetime.utcnow()
                    s.current_question_index = -1
                    questions = sorted(s.quiz.questions, key=lambda q: q.order)
                    q_ids = [q.id for q in questions]
                    if s.quiz.randomize_questions:
                        random.shuffle(q_ids)
                    s.question_order = json.dumps(q_ids)
                    db.commit()
                await broadcast(room_code, {"type": "game_started"})

            # ── next_question ─────────────────────────────────────
            elif action == "next_question":
                cancel_timer(room_code)

                # SYNC: immediately tell all participants to clear whatever screen
                # they are stuck on and show the waiting/loading screen.
                # This fixes the "stuck on leaderboard" bug.
                await broadcast_participants_only(room_code, {"type": "prepare_next"})

                with SessionLocal() as db:
                    s = db.query(GameSession).filter(GameSession.room_code == room_code).first()
                    if not s: continue
                    s.current_question_index += 1
                    db.commit()
                    qi = s.current_question_index
                    q_order = json.loads(s.question_order) if s.question_order else []
                    total = len(q_order)

                    if qi >= total:
                        # Game finished
                        s.status = "finished"
                        s.ended_at = datetime.utcnow()
                        db.commit()
                        participants_sorted = sorted(s.participants, key=lambda p: p.score, reverse=True)
                        final_lb = [{"rank": i+1, "nickname": p.nickname, "score": p.score} for i, p in enumerate(participants_sorted)]
                        await broadcast(room_code, {"type": "game_over", "leaderboard": final_lb})
                    else:
                        cur_qid = q_order[qi]
                        question = next((q for q in s.quiz.questions if q.id == cur_qid), None)
                        if not question: continue
                        time_limit = question.time_limit or s.quiz.time_limit_per_question
                        payload = {
                            "type": "question",
                            "question_index": qi,
                            "total_questions": total,
                            "question_id": question.id,
                            "question_text": question.question_text,
                            "question_type": question.question_type,
                            "image_url": question.image_url,
                            "time_limit": time_limit,
                            "points": question.points,
                            "options": [{"id": o.id, "option_text": o.option_text}
                                        for o in sorted(question.options, key=lambda x: x.order)]
                        }
                        session_id = s.id
                        await broadcast(room_code, payload)
                        if time_limit:
                            task = asyncio.create_task(_auto_reveal_task(room_code, time_limit, question.id))
                            active_timers[room_code] = task

            # ── skip_question ─────────────────────────────────────
            elif action == "skip_question":
                cancel_timer(room_code)
                with SessionLocal() as db:
                    s = db.query(GameSession).filter(GameSession.room_code == room_code).first()
                    if not s: continue
                    qi = s.current_question_index
                    q_order = json.loads(s.question_order) if s.question_order else []
                    if 0 <= qi < len(q_order):
                        await do_reveal(room_code, q_order[qi])

            # ── end_timer ─────────────────────────────────────────
            elif action == "end_timer":
                cancel_timer(room_code)
                with SessionLocal() as db:
                    s = db.query(GameSession).filter(GameSession.room_code == room_code).first()
                    if not s: continue
                    qi = s.current_question_index
                    q_order = json.loads(s.question_order) if s.question_order else []
                    if 0 <= qi < len(q_order):
                        await do_reveal(room_code, q_order[qi])

            # ── end_quiz_early ────────────────────────────────────
            elif action == "end_quiz_early":
                cancel_timer(room_code)
                with SessionLocal() as db:
                    s = db.query(GameSession).filter(GameSession.room_code == room_code).first()
                    if not s: continue
                    s.status = "finished"
                    s.ended_at = datetime.utcnow()
                    db.commit()
                    participants_sorted = sorted(s.participants, key=lambda p: p.score, reverse=True)
                    final_lb = [{"rank": i+1, "nickname": p.nickname, "score": p.score} for i, p in enumerate(participants_sorted)]
                await broadcast(room_code, {"type": "game_over", "leaderboard": final_lb})

    except WebSocketDisconnect:
        room["host"] = None


# ── PARTICIPANT WebSocket ──────────────────────────────────────────
@router.websocket("/ws/participant/{room_code}/{participant_id}")
async def participant_ws(websocket: WebSocket, room_code: str, participant_id: int):
    await websocket.accept()
    room = get_room(room_code)
    room["participants"][participant_id] = websocket

    with SessionLocal() as db:
        s = db.query(GameSession).filter(GameSession.room_code == room_code).first()
        p = db.query(Participant).filter(Participant.id == participant_id).first()
        if not s or not p:
            await websocket.close(code=4004)
            return
        await _send(websocket, {"type": "joined", "nickname": p.nickname, "session_status": s.status})
        await send_host(room_code, {"type": "participant_joined",
                                    "participant": {"id": p.id, "nickname": p.nickname, "score": p.score}})

    try:
        while True:
            raw = await websocket.receive_text()
            try:
                msg = json.loads(raw)
            except Exception:
                continue
            action = msg.get("action")

            if action == "submit_answer":
                option_id = msg.get("option_id")
                response_time_ms = msg.get("response_time_ms") or 0
                try:
                    option_id = int(option_id)
                    response_time_ms = int(response_time_ms)
                except (TypeError, ValueError):
                    await _send(websocket, {"type": "error", "msg": "Invalid data"})
                    continue

                with SessionLocal() as db:
                    s = db.query(GameSession).filter(GameSession.room_code == room_code).first()
                    if not s or s.status != "active":
                        await _send(websocket, {"type": "error", "msg": "Game not active"})
                        continue
                    qi = s.current_question_index
                    q_order = json.loads(s.question_order) if s.question_order else []
                    if qi < 0 or qi >= len(q_order):
                        continue
                    cur_qid = q_order[qi]
                    question = next((q for q in s.quiz.questions if q.id == cur_qid), None)
                    if not question:
                        continue

                    session_id = s.id
                    question_id = question.id
                    q_points = question.points
                    time_limit = question.time_limit or s.quiz.time_limit_per_question

                    # Prevent duplicate answers
                    existing = db.query(Answer).filter(
                        Answer.session_id == session_id,
                        Answer.participant_id == participant_id,
                        Answer.question_id == question_id
                    ).first()
                    if existing:
                        await _send(websocket, {"type": "error", "msg": "Already answered"})
                        continue

                    # Validate option belongs to this question
                    option = db.query(QuestionOption).filter(
                        QuestionOption.id == option_id,
                        QuestionOption.question_id == question_id
                    ).first()
                    if not option:
                        await _send(websocket, {"type": "error", "msg": f"Invalid option"})
                        continue

                    is_correct = bool(option.is_correct)
                    if is_correct:
                        base = q_points // 2
                        if time_limit and time_limit > 0:
                            ratio = max(0.0, 1.0 - (response_time_ms / 1000.0 / float(time_limit)))
                            points = base + int((q_points // 2) * ratio)
                        else:
                            points = q_points
                    else:
                        points = 0

                    answer = Answer(
                        session_id=session_id, participant_id=participant_id,
                        question_id=question_id, option_id=option_id,
                        is_correct=is_correct, points_earned=points, response_time_ms=response_time_ms
                    )
                    db.add(answer)
                    participant_row = db.query(Participant).filter(Participant.id == participant_id).first()
                    participant_row.score += points
                    db.commit()
                    new_score = participant_row.score
                    answered_count = db.query(Answer).filter(
                        Answer.session_id == session_id, Answer.question_id == question_id
                    ).count()

                await _send(websocket, {
                    "type": "answer_received",
                    "is_correct": is_correct,
                    "points_earned": points,
                    "total_score": new_score
                })
                await send_host(room_code, {
                    "type": "answer_update",
                    "answer_count": answered_count,
                    "total_participants": len(room["participants"])
                })
                await _maybe_auto_reveal(room_code, session_id, question_id)

    except WebSocketDisconnect:
        if participant_id in room["participants"]:
            del room["participants"][participant_id]
        await send_host(room_code, {"type": "participant_left", "participant_id": participant_id})
