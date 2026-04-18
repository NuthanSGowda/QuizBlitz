from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from models.database import get_db, Quiz, Question, QuestionOption, Folder, GameSession, Answer, User
from utils.auth import get_current_user
from pydantic import BaseModel
from typing import Optional, List
from datetime import datetime

router = APIRouter(prefix="/api/quizzes", tags=["quizzes"])


class OptionIn(BaseModel):
    option_text: str
    is_correct: bool
    order: int = 0


class QuestionIn(BaseModel):
    question_text: str
    question_type: str = "multiple_choice"
    image_url: Optional[str] = None
    time_limit: Optional[int] = None
    points: int = 1000
    order: int = 0
    options: List[OptionIn] = []


class QuizIn(BaseModel):
    title: str
    description: Optional[str] = None
    is_draft: bool = True
    cover_color: str = "#4f46e5"
    folder_id: Optional[int] = None
    time_limit_per_question: Optional[int] = None
    show_leaderboard: bool = True
    randomize_questions: bool = False
    pin_answer_reveal: bool = False
    questions: List[QuestionIn] = []


class FolderIn(BaseModel):
    name: str
    color: str = "#4f46e5"


def quiz_to_dict(quiz: Quiz):
    return {
        "id": quiz.id,
        "title": quiz.title,
        "description": quiz.description,
        "owner_id": quiz.owner_id,
        "folder_id": quiz.folder_id,
        "folder_name": quiz.folder.name if quiz.folder else None,
        "is_draft": quiz.is_draft,
        "cover_color": quiz.cover_color,
        "time_limit_per_question": quiz.time_limit_per_question,
        "show_leaderboard": quiz.show_leaderboard,
        "randomize_questions": quiz.randomize_questions,
        "pin_answer_reveal": quiz.pin_answer_reveal,
        "created_at": quiz.created_at.isoformat() if quiz.created_at else None,
        "updated_at": quiz.updated_at.isoformat() if quiz.updated_at else None,
        "question_count": len(quiz.questions),
        "questions": [
            {
                "id": q.id,
                "question_text": q.question_text,
                "question_type": q.question_type,
                "image_url": q.image_url,
                "time_limit": q.time_limit,
                "points": q.points,
                "order": q.order,
                "options": [
                    {"id": o.id, "option_text": o.option_text, "is_correct": o.is_correct, "order": o.order}
                    for o in q.options
                ]
            }
            for q in quiz.questions
        ]
    }


# ── FOLDERS ──────────────────────────────────────────────────────
@router.get("/folders")
def list_folders(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    folders = db.query(Folder).filter(Folder.owner_id == current_user.id).order_by(Folder.name).all()
    return [{"id": f.id, "name": f.name, "color": f.color, "quiz_count": len(f.quizzes)} for f in folders]


@router.post("/folders")
def create_folder(data: FolderIn, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    folder = Folder(name=data.name, color=data.color, owner_id=current_user.id)
    db.add(folder)
    db.commit()
    db.refresh(folder)
    return {"id": folder.id, "name": folder.name, "color": folder.color, "quiz_count": 0}


@router.put("/folders/{folder_id}")
def update_folder(folder_id: int, data: FolderIn, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    folder = db.query(Folder).filter(Folder.id == folder_id, Folder.owner_id == current_user.id).first()
    if not folder:
        raise HTTPException(status_code=404, detail="Folder not found")
    folder.name = data.name
    folder.color = data.color
    db.commit()
    return {"id": folder.id, "name": folder.name, "color": folder.color}


@router.delete("/folders/{folder_id}")
def delete_folder(folder_id: int, delete_quizzes: bool = False, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    folder = db.query(Folder).filter(Folder.id == folder_id, Folder.owner_id == current_user.id).first()
    if not folder:
        raise HTTPException(status_code=404, detail="Folder not found")
    if delete_quizzes:
        for quiz in list(folder.quizzes):
            db.delete(quiz)
        db.flush()
    else:
        for quiz in folder.quizzes:
            quiz.folder_id = None
    db.delete(folder)
    db.commit()
    return {"ok": True}


# ── QUIZZES ───────────────────────────────────────────────────────
@router.get("/")
def list_quizzes(folder_id: Optional[int] = None, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    q = db.query(Quiz).filter(Quiz.owner_id == current_user.id)
    if folder_id is not None:
        q = q.filter(Quiz.folder_id == folder_id)
    quizzes = q.order_by(Quiz.updated_at.desc()).all()
    return [quiz_to_dict(quiz) for quiz in quizzes]


@router.post("/")
def create_quiz(data: QuizIn, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    quiz = Quiz(
        title=data.title, description=data.description, owner_id=current_user.id,
        folder_id=data.folder_id, is_draft=data.is_draft, cover_color=data.cover_color,
        time_limit_per_question=data.time_limit_per_question, show_leaderboard=data.show_leaderboard,
        randomize_questions=data.randomize_questions, pin_answer_reveal=data.pin_answer_reveal
    )
    db.add(quiz)
    db.flush()
    _save_questions(db, quiz.id, data.questions)
    db.commit()
    db.refresh(quiz)
    return quiz_to_dict(quiz)


@router.get("/{quiz_id}")
def get_quiz(quiz_id: int, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    quiz = db.query(Quiz).filter(Quiz.id == quiz_id, Quiz.owner_id == current_user.id).first()
    if not quiz:
        raise HTTPException(status_code=404, detail="Quiz not found")
    return quiz_to_dict(quiz)


@router.put("/{quiz_id}")
def update_quiz(quiz_id: int, data: QuizIn, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    quiz = db.query(Quiz).filter(Quiz.id == quiz_id, Quiz.owner_id == current_user.id).first()
    if not quiz:
        raise HTTPException(status_code=404, detail="Quiz not found")

    # Only block question updates if a session is LIVE right now (waiting/active)
    has_live = db.query(GameSession).filter(
        GameSession.quiz_id == quiz_id,
        GameSession.status.in_(["waiting", "active"])
    ).first()

    quiz.title = data.title
    quiz.description = data.description
    quiz.folder_id = data.folder_id
    quiz.is_draft = data.is_draft
    quiz.cover_color = data.cover_color
    quiz.time_limit_per_question = data.time_limit_per_question
    quiz.show_leaderboard = data.show_leaderboard
    quiz.randomize_questions = data.randomize_questions
    quiz.pin_answer_reveal = data.pin_answer_reveal
    quiz.updated_at = datetime.utcnow()

    if not has_live:
        # Detach old answers from old questions so FK delete works cleanly
        old_q_ids = [q.id for q in quiz.questions]
        if old_q_ids:
            # Null out answer.question_id for old questions (preserves session data)
            db.query(Answer).filter(Answer.question_id.in_(old_q_ids)).update(
                {"question_id": None}, synchronize_session=False
            )
            db.flush()
        for q in list(quiz.questions):
            db.delete(q)
        db.flush()
        _save_questions(db, quiz.id, data.questions)

    db.commit()
    db.refresh(quiz)
    return quiz_to_dict(quiz)


@router.post("/{quiz_id}/duplicate")
def duplicate_quiz(quiz_id: int, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    original = db.query(Quiz).filter(Quiz.id == quiz_id, Quiz.owner_id == current_user.id).first()
    if not original:
        raise HTTPException(status_code=404, detail="Quiz not found")
    new_quiz = Quiz(
        title=f"{original.title} (Copy)", description=original.description,
        owner_id=current_user.id, folder_id=original.folder_id, is_draft=True,
        cover_color=original.cover_color, time_limit_per_question=original.time_limit_per_question,
        show_leaderboard=original.show_leaderboard, randomize_questions=original.randomize_questions,
        pin_answer_reveal=original.pin_answer_reveal
    )
    db.add(new_quiz)
    db.flush()
    for q in original.questions:
        new_q = Question(
            quiz_id=new_quiz.id, question_text=q.question_text, question_type=q.question_type,
            image_url=q.image_url, time_limit=q.time_limit, points=q.points, order=q.order
        )
        db.add(new_q)
        db.flush()
        for o in q.options:
            db.add(QuestionOption(question_id=new_q.id, option_text=o.option_text, is_correct=o.is_correct, order=o.order))
    db.commit()
    db.refresh(new_quiz)
    return quiz_to_dict(new_quiz)


@router.delete("/{quiz_id}")
def delete_quiz(quiz_id: int, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    quiz = db.query(Quiz).filter(Quiz.id == quiz_id, Quiz.owner_id == current_user.id).first()
    if not quiz:
        raise HTTPException(status_code=404, detail="Quiz not found")
    db.delete(quiz)
    db.commit()
    return {"ok": True}


def _save_questions(db, quiz_id, questions_data):
    for q_data in questions_data:
        q = Question(
            quiz_id=quiz_id, question_text=q_data.question_text, question_type=q_data.question_type,
            image_url=q_data.image_url, time_limit=q_data.time_limit, points=q_data.points, order=q_data.order
        )
        db.add(q)
        db.flush()
        for o_data in q_data.options:
            db.add(QuestionOption(question_id=q.id, option_text=o_data.option_text, is_correct=o_data.is_correct, order=o_data.order))
