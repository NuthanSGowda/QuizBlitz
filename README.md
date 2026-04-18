# ⚡ QuizBlitz — Live Quiz Platform

**Host unlimited live quizzes on your local network. Real-time leaderboards, speed scoring, deep analytics, and zero subscription fees.**

Built entirely with Python + FastAPI on the backend and a zero-dependency single-file frontend — no Node.js, no build step, no cloud required.

---

## ✨ Features

### For Hosts (Teachers)
| Feature | Description |
|---|---|
| **Quiz Builder** | Create quizzes with multiple choice or true/false questions. Add images, set per-question time limits and point values. |
| **Folders** | Organise quizzes by subject, class, or term. Delete folders with or without their quizzes. |
| **Duplicate Quiz** | Clone any quiz as a starting draft. Duplicate individual questions too. |
| **Randomise Order** | Shuffle question order each game to prevent answer-sharing. |
| **QR Code Joining** | One QR code joins participants from any device on the network — no app download needed. |
| **Live Answer Tracking** | See answer count in real time. Timer auto-ends when everyone answers. |
| **Leaderboard** | Live leaderboard shown after each question. Animated podium at game end with confetti. |
| **Skip / End Timer** | Skip any question or cut the timer early without losing the session. |
| **End Quiz Early** | End the game at any point and jump straight to results. |
| **Re-host** | Run the same quiz again for a new class with one click from the analytics page. |
| **Deep Analytics** | Per-student accuracy, questions answered, avg response time. Per-question answer breakdowns. |
| **Excel Export** | Download full session data: leaderboard, per-question stats, and raw answers. |
| **Past Sessions** | All finished sessions saved and accessible from the dashboard. |

### For Participants (Students)
- No login, no app — just enter a room code or scan QR
- Animated 3-2-1 countdown before each question
- Speed bonus scoring (faster correct answers = more points)
- Live score shown after each answer
- Mini leaderboard between questions
- Works on any phone, tablet, or laptop

---

## 🏗️ Architecture

```
quizapp/
├── backend/
│   ├── main.py                  # FastAPI entry point
│   ├── models/
│   │   └── database.py          # SQLAlchemy models (User, Quiz, Question, GameSession, Answer…)
│   ├── routers/
│   │   ├── auth.py              # Register / login (JWT)
│   │   ├── quizzes.py           # Quiz + folder CRUD
│   │   ├── sessions.py          # Session creation, QR, analytics, Excel export
│   │   ├── join.py              # Participant join (no auth)
│   │   └── websocket.py         # Real-time game engine (host + participant WS)
│   └── utils/
│       ├── auth.py              # bcrypt + JWT helpers
│       ├── qr_generator.py      # QR code → base64 PNG
│       └── room_code.py         # Unique 6-digit room code generator
└── frontend/
    └── dist/
        └── index.html           # Complete SPA — no build step required
```

**WebSocket flow:**
- Host connects → `/ws/host/{room_code}`
- Each participant connects → `/ws/participant/{room_code}/{participant_id}`
- `next_question` broadcasts `prepare_next` to all participants (clears stuck screens), then sends the full question payload
- Auto-reveal triggers when everyone answers OR the timer runs out
- `game_over` broadcasts final leaderboard to everyone simultaneously

---

## 🚀 Quick Start

### Prerequisites
- Python 3.10+
- MySQL 8.0+

### 1. Create the database

```sql
CREATE DATABASE quizapp CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE USER 'quizapp'@'localhost' IDENTIFIED BY 'yourpassword';
GRANT ALL PRIVILEGES ON quizapp.* TO 'quizapp'@'localhost';
FLUSH PRIVILEGES;
```

If upgrading from an earlier version:
```sql
ALTER TABLE answers MODIFY COLUMN question_id INT NULL;
ALTER TABLE quizzes ADD COLUMN IF NOT EXISTS folder_id INT NULL REFERENCES folders(id);
ALTER TABLE quizzes ADD COLUMN IF NOT EXISTS randomize_questions BOOLEAN DEFAULT FALSE;
ALTER TABLE quizzes ADD COLUMN IF NOT EXISTS pin_answer_reveal BOOLEAN DEFAULT FALSE;
ALTER TABLE questions ADD COLUMN IF NOT EXISTS image_url TEXT NULL;
ALTER TABLE game_sessions ADD COLUMN IF NOT EXISTS question_order TEXT NULL;
```

### 2. Configure environment

```bash
cd backend
cp .env.example .env
```

Edit `.env`:
```
DATABASE_URL=mysql+pymysql://quizapp:yourpassword@localhost:3306/quizapp
SECRET_KEY=generate-a-random-64-char-string-here
ALGORITHM=HS256
ACCESS_TOKEN_EXPIRE_MINUTES=1440
```

### 3. Install dependencies

```bash
pip install -r requirements.txt
```

### 4. Run

```bash
cd backend
python main.py
```

Server starts at **http://localhost:8000**

### 5. Access from other devices on your network

Find your machine's local IP:
- Windows: `ipconfig`
- Mac/Linux: `ifconfig` or `ip addr`

Share `http://192.168.x.x:8000` with students — they enter the room code or scan the QR code shown in the lobby.

---

## 📡 API Reference

| Method | Endpoint | Auth | Description |
|--------|----------|------|-------------|
| POST | `/api/auth/register` | — | Register host account |
| POST | `/api/auth/login` | — | Login, receive JWT |
| GET | `/api/auth/me` | ✓ | Current user |
| GET | `/api/quizzes/` | ✓ | List quizzes (optionally filter by folder) |
| POST | `/api/quizzes/` | ✓ | Create quiz |
| GET | `/api/quizzes/{id}` | ✓ | Get quiz with questions |
| PUT | `/api/quizzes/{id}` | ✓ | Update quiz |
| DELETE | `/api/quizzes/{id}` | ✓ | Delete quiz |
| POST | `/api/quizzes/{id}/duplicate` | ✓ | Clone quiz |
| GET | `/api/quizzes/folders` | ✓ | List folders |
| POST | `/api/quizzes/folders` | ✓ | Create folder |
| DELETE | `/api/quizzes/folders/{id}` | ✓ | Delete folder (`?delete_quizzes=true` to also delete quizzes) |
| POST | `/api/sessions/create/{quiz_id}` | ✓ | Create game session |
| GET | `/api/sessions/{code}/qr` | — | Get QR code + join URL |
| GET | `/api/sessions/my-sessions` | ✓ | List finished sessions |
| GET | `/api/sessions/{code}/analytics` | ✓ | Full session analytics |
| GET | `/api/sessions/{code}/download` | ✓ | Download Excel report |
| GET | `/api/join/{code}` | — | Check room info |
| POST | `/api/join/{code}` | — | Join as participant |
| WS | `/ws/host/{room_code}` | — | Host WebSocket |
| WS | `/ws/participant/{room_code}/{pid}` | — | Participant WebSocket |

---

## 🔐 Adding Google OAuth

The auth system uses email/password with bcrypt + JWT. To add Google Sign-In later:

1. Create OAuth 2.0 credentials at [console.cloud.google.com](https://console.cloud.google.com)
2. Add `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET` to `.env`
3. Install: `pip install authlib httpx`
4. Add a `/api/auth/google` route using the Authorization Code flow

---

## 🛠️ Tech Stack

| Layer | Technology |
|---|---|
| Backend | Python 3.10+ · FastAPI · Uvicorn |
| Real-time | WebSockets (FastAPI native) |
| Database | MySQL 8 · SQLAlchemy 2 |
| Auth | bcrypt · python-jose (JWT) |
| QR Code | qrcode · Pillow |
| Analytics | pandas · openpyxl |
| Frontend | Vanilla HTML · CSS · JavaScript (no framework, no build) |
| Fonts | Plus Jakarta Sans · Outfit (Google Fonts) |

---

## 📋 Scoring Formula

Points are awarded only for correct answers, using a Kahoot-style speed bonus:

```
base_points   = question.points / 2        (guaranteed if correct)
speed_bonus   = (question.points / 2) × (1 − elapsed_seconds / time_limit)
total_earned  = base_points + speed_bonus
```

With no time limit set, the full point value is awarded for any correct answer.

---

## 📄 Licence

MIT — free to use, modify, and deploy for educational or personal use.