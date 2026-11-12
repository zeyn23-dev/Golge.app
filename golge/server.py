"""
Gölge – anonim sohbet sunucusu (FastAPI + WebSocket)

Kurulum:   pip install fastapi "uvicorn[standard]"
Çalıştır:  uvicorn server:app --reload
Adres:     http://localhost:8000

Not: Veriler bellekte tutulur, sunucu kapanınca silinir.
Kalıcı olması için users ve history yerine SQLite/Redis kullanılabilir.
"""
import random
import re
import time
import uuid
from pathlib import Path

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from pydantic import BaseModel

app = FastAPI(title="Gölge")

ADJ = ["Sessiz", "Gizli", "Gece", "Puslu", "Kayıp", "Yalnız", "Neşeli", "Tuhaf"]
NOUN = ["Kurt", "Baykuş", "Bulut", "Gölge", "Martı", "Yıldız", "Rüzgâr", "Karga"]
COLORS = ["#6b7bff", "#ff7aa8", "#2cc5a8", "#ffa94d", "#4fa3ff", "#a678ff"]
MAX_LEN = 1000

users: dict[str, dict] = {}                 # id -> {id, name, color}
sockets: dict[str, WebSocket] = {}          # id -> açık bağlantı
history: dict[tuple, list[dict]] = {}       # (id1, id2) -> mesajlar


def pair(a: str, b: str) -> tuple:
    return tuple(sorted((a, b)))


@app.get("/")
def index():
    page = Path(__file__).with_name("anonim-sohbet.html")
    if not page.exists():
        raise HTTPException(404, "anonim-sohbet.html bu dosyanın yanında olmalı")
    return FileResponse(page)


@app.post("/api/identity")
def create_identity():
    """Ad, soyad ya da e-posta istemeden rastgele bir kimlik üretir."""
    uid = uuid.uuid4().hex
    users[uid] = {
        "id": uid,
        "name": f"{random.choice(ADJ)} {random.choice(NOUN)}",
        "color": random.choice(COLORS),
    }
    return users[uid]


class Profile(BaseModel):
    name: str
    color: str


@app.put("/api/identity/{uid}")
def update_identity(uid: str, p: Profile):
    """Takma adı ve rengi değiştirir."""
    if uid not in users:
        raise HTTPException(404, "Kullanıcı bulunamadı")
    if not re.fullmatch(r"#[0-9a-fA-F]{6}", p.color):
        raise HTTPException(422, "Geçersiz renk")
    users[uid]["name"] = p.name.strip()[:24] or "Adsız"
    users[uid]["color"] = p.color
    return users[uid]


@app.get("/api/users")
def list_users(q: str = ""):
    """Arama çubuğu için: ada göre filtreler, çevrimiçi durumunu ekler."""
    q = q.strip().lower()
    return [
        {**u, "online": u["id"] in sockets}
        for u in users.values()
        if q in u["name"].lower()
    ]


@app.get("/api/history/{me}/{other}")
def get_history(me: str, other: str):
    if me not in users or other not in users:
        raise HTTPException(404, "Kullanıcı bulunamadı")
    return history.get(pair(me, other), [])


@app.websocket("/ws/{uid}")
async def chat(ws: WebSocket, uid: str):
    if uid not in users:
        await ws.close(code=4401)
        return
    await ws.accept()
    sockets[uid] = ws
    try:
        while True:
            data = await ws.receive_json()
            to = data.get("to")
            text = str(data.get("text", "")).strip()[:MAX_LEN]
            if to not in users or not text:
                await ws.send_json({"error": "Geçersiz mesaj"})
                continue
            msg = {"from": uid, "to": to, "text": text, "ts": int(time.time())}
            history.setdefault(pair(uid, to), []).append(msg)
            await ws.send_json(msg)                      # gönderene onay
            if to in sockets:                            # alıcı çevrimiçiyse ilet
                await sockets[to].send_json(msg)
    except WebSocketDisconnect:
        pass
    finally:
        if sockets.get(uid) is ws:
            del sockets[uid]
