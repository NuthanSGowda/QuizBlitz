from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from sqlalchemy.orm import Session
from models.database import get_db, Quiz, GameSession, Participant, Answer, Question, User
from utils.auth import get_current_user
from utils.room_code import generate_unique_room_code
from utils.qr_generator import generate_qr_base64
import pandas as pd
import io, socket, json
from datetime import datetime

router = APIRouter(prefix="/api/sessions", tags=["sessions"])


def get_server_ip():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except:
        return "localhost"


@router.post("/create/{quiz_id}")
def create_session(quiz_id: int, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    quiz = db.query(Quiz).filter(Quiz.id == quiz_id, Quiz.owner_id == current_user.id).first()
    if not quiz:
        raise HTTPException(status_code=404, detail="Quiz not found")
    if not quiz.questions:
        raise HTTPException(status_code=400, detail="Quiz has no questions")
    room_code = generate_unique_room_code(db, GameSession)
    session = GameSession(quiz_id=quiz_id, room_code=room_code, host_id=current_user.id, status="waiting")
    db.add(session)
    db.commit()
    db.refresh(session)
    return {"session_id": session.id, "room_code": room_code}


@router.get("/{room_code}/qr")
def get_qr(room_code: str, db: Session = Depends(get_db)):
    session = db.query(GameSession).filter(GameSession.room_code == room_code).first()
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
    server_ip = get_server_ip()
    join_url = f"http://{server_ip}:8000/join/{room_code}"
    qr_b64 = generate_qr_base64(join_url)
    return {"qr_base64": qr_b64, "join_url": join_url, "room_code": room_code, "server_ip": server_ip}


@router.get("/my-sessions")
def get_my_sessions(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    sessions = db.query(GameSession).filter(
        GameSession.host_id == current_user.id,
        GameSession.status == "finished"
    ).order_by(GameSession.ended_at.desc()).all()
    result = []
    for s in sessions:
        total_answers = len(s.answers)
        correct_answers = sum(1 for a in s.answers if a.is_correct)
        result.append({
            "room_code": s.room_code,
            "quiz_title": s.quiz.title,
            "quiz_id": s.quiz_id,
            "participant_count": len(s.participants),
            "question_count": len(s.quiz.questions),
            "started_at": s.started_at.isoformat() if s.started_at else None,
            "ended_at": s.ended_at.isoformat() if s.ended_at else None,
            "avg_accuracy": round(correct_answers / total_answers * 100, 1) if total_answers else 0,
            "top_score": max((p.score for p in s.participants), default=0)
        })
    return result


@router.get("/{room_code}/analytics")
def get_analytics(room_code: str, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    session = db.query(GameSession).filter(GameSession.room_code == room_code, GameSession.host_id == current_user.id).first()
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")

    participants = sorted(session.participants, key=lambda p: p.score, reverse=True)
    leaderboard = []
    for i, p in enumerate(participants):
        p_answers = [a for a in session.answers if a.participant_id == p.id]
        correct = sum(1 for a in p_answers if a.is_correct)
        answered = len(p_answers)
        times = [a.response_time_ms for a in p_answers if a.response_time_ms]
        avg_time = sum(times) / len(times) if times else 0
        leaderboard.append({
            "rank": i+1, "nickname": p.nickname, "score": p.score,
            "correct": correct, "answered": answered,
            "total_questions": len(session.quiz.questions),
            "accuracy_pct": round(correct / answered * 100, 1) if answered else 0,
            "avg_response_ms": round(avg_time)
        })

    question_stats = []
    for q in session.quiz.questions:
        q_answers = [a for a in session.answers if a.question_id == q.id]
        correct = sum(1 for a in q_answers if a.is_correct)
        total = len(q_answers)
        times = [a.response_time_ms for a in q_answers if a.response_time_ms]
        avg_time = sum(times) / len(times) if times else 0
        option_breakdown = [{"id": o.id, "option": o.option_text, "is_correct": o.is_correct,
                              "count": sum(1 for a in q_answers if a.option_id == o.id)} for o in q.options]
        question_stats.append({
            "question": q.question_text, "question_type": q.question_type, "points": q.points,
            "correct_count": correct, "total_answers": total,
            "accuracy_pct": round(correct / total * 100, 1) if total else 0,
            "avg_response_ms": round(avg_time), "options": option_breakdown
        })

    return {
        "quiz_title": session.quiz.title, "room_code": room_code,
        "quiz_id": session.quiz_id,
        "total_participants": len(participants), "total_questions": len(session.quiz.questions),
        "started_at": session.started_at.isoformat() if session.started_at else None,
        "ended_at": session.ended_at.isoformat() if session.ended_at else None,
        "leaderboard": leaderboard, "question_stats": question_stats
    }


@router.get("/{room_code}/download")
def download_analytics(room_code: str, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    session = db.query(GameSession).filter(GameSession.room_code == room_code, GameSession.host_id == current_user.id).first()
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")

    output = io.BytesIO()
    with pd.ExcelWriter(output, engine='openpyxl') as writer:
        participants = sorted(session.participants, key=lambda p: p.score, reverse=True)
        lb_data = []
        for i, p in enumerate(participants):
            p_answers = [a for a in session.answers if a.participant_id == p.id]
            correct = sum(1 for a in p_answers if a.is_correct)
            answered = len(p_answers)
            times = [a.response_time_ms for a in p_answers if a.response_time_ms]
            avg_time = sum(times) / len(times) if times else 0
            lb_data.append({"Rank": i+1, "Nickname": p.nickname, "Score": p.score,
                             "Questions Answered": answered, "Correct Answers": correct,
                             "Accuracy %": round(correct / answered * 100, 1) if answered else 0,
                             "Avg Response Time (ms)": round(avg_time)})
        pd.DataFrame(lb_data).to_excel(writer, sheet_name="Leaderboard", index=False)

        q_data = []
        for q in session.quiz.questions:
            q_answers = [a for a in session.answers if a.question_id == q.id]
            correct = sum(1 for a in q_answers if a.is_correct)
            total = len(q_answers)
            times = [a.response_time_ms for a in q_answers if a.response_time_ms]
            q_data.append({"Question": q.question_text, "Type": q.question_type, "Points": q.points,
                           "Total Answers": total, "Correct": correct,
                           "Accuracy %": round(correct / total * 100, 1) if total else 0,
                           "Avg Response Time (ms)": round(sum(times)/len(times)) if times else 0})
        pd.DataFrame(q_data).to_excel(writer, sheet_name="Questions", index=False)

        raw = []
        for a in session.answers:
            q_obj = db.query(Question).filter(Question.id == a.question_id).first()
            raw.append({"Participant": a.participant.nickname,
                        "Question": q_obj.question_text if q_obj else "",
                        "Correct": a.is_correct, "Points Earned": a.points_earned,
                        "Response Time (ms)": a.response_time_ms,
                        "Answered At": a.answered_at.strftime("%H:%M:%S") if a.answered_at else ""})
        pd.DataFrame(raw).to_excel(writer, sheet_name="Raw Answers", index=False)

    output.seek(0)
    return Response(content=output.read(),
                    media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f"attachment; filename=quiz_{room_code}_analytics.xlsx"})
