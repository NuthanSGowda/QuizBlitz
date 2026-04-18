import random
import string


def generate_room_code(length=6):
    return ''.join(random.choices(string.digits, k=length))


def generate_unique_room_code(db, GameSession):
    from models.database import GameSession as GS
    while True:
        code = generate_room_code()
        existing = db.query(GS).filter(GS.room_code == code, GS.status != "finished").first()
        if not existing:
            return code
