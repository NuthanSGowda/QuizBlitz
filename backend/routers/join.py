from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from models.database import get_db, GameSession, Participant
from pydantic import BaseModel

router = APIRouter(prefix="/api/join", tags=["join"])


class JoinRequest(BaseModel):
    nickname: str


@router.get("/{room_code}")
def check_room(room_code: str, db: Session = Depends(get_db)):
    session = db.query(GameSession).filter(GameSession.room_code == room_code).first()
    if not session:
        raise HTTPException(status_code=404, detail="Room not found")
    if session.status == "finished":
        raise HTTPException(status_code=400, detail="Game has already ended")
    return {
        "room_code": room_code,
        "quiz_title": session.quiz.title,
        "status": session.status,
        "participant_count": len(session.participants)
    }


@router.post("/{room_code}")
def join_room(room_code: str, req: JoinRequest, db: Session = Depends(get_db)):
    session = db.query(GameSession).filter(GameSession.room_code == room_code).first()
    if not session:
        raise HTTPException(status_code=404, detail="Room not found")
    if session.status == "finished":
        raise HTTPException(status_code=400, detail="Game has already ended")
    if session.status == "active":
        raise HTTPException(status_code=400, detail="Game already in progress")

    # Check nickname not taken
    existing = db.query(Participant).filter(Participant.session_id == session.id, Participant.nickname == req.nickname).first()
    if existing:
        raise HTTPException(status_code=400, detail="Nickname already taken")

    participant = Participant(session_id=session.id, nickname=req.nickname)
    db.add(participant)
    db.commit()
    db.refresh(participant)
    return {"participant_id": participant.id, "nickname": participant.nickname, "session_id": session.id}
