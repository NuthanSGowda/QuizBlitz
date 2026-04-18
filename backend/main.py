from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from models.database import create_tables
from routers import auth, quizzes, sessions, websocket, join
import os
import asyncio

app = FastAPI(title="QuizBlitz API", version="2.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(quizzes.router)
app.include_router(sessions.router)
app.include_router(websocket.router)
app.include_router(join.router)

FRONTEND_DIR = os.path.join(os.path.dirname(__file__), "..", "frontend", "dist")

@app.on_event("startup")
async def on_startup():
    create_tables()
    try:
        from models.database import SessionLocal
        import sqlalchemy
        with SessionLocal() as db:
            db.execute(sqlalchemy.text("SELECT 1"))
        print("✅ QuizBlitz v2.1 — DB OK, multi-host async ready")
        print(f"   Worker event loop: {asyncio.get_event_loop()}")
    except Exception as e:
        print(f"❌ STARTUP ERROR: {e}")

@app.get("/api/health")
def health():
    return {"status": "ok", "version": "2.1.0"}

# Serve frontend
if os.path.exists(FRONTEND_DIR):
    assets_dir = os.path.join(FRONTEND_DIR, "assets")
    if os.path.exists(assets_dir):
        app.mount("/assets", StaticFiles(directory=assets_dir), name="assets")

    @app.get("/{full_path:path}")
    def serve_frontend(full_path: str):
        return FileResponse(os.path.join(FRONTEND_DIR, "index.html"))

if __name__ == "__main__":
    import uvicorn
    # workers=1 for dev (WebSocket rooms are in-memory per-process)
    # For multi-core prod: use Redis pub/sub. For classroom use, 1 worker is fine.
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True, workers=1)
