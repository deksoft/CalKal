# -*- coding: utf-8 -*-
"""
ห้องแชทส่วนตัว (ซ่อนอยู่ในแอปคำนวณพลังงาน)

- ทางเข้า: ปุ่ม 🧮 "เครื่องคิดเลข" มุมขวาล่างของหน้าแดชบอร์ด -> พิมพ์ PIN แล้วกด "="
  ถ้าใส่ผิด เครื่องคิดเลขก็ทำงานเหมือนเครื่องคิดเลขปกติ ไม่มีอะไรผิดสังเกต
- หน้าแชทแต่งให้หน้าตาเหมือน "บันทึกโภชนาการ" ของแอป
- ข้อความ/รูปเก็บแยกไว้ใน notes.db และโฟลเดอร์ private_uploads/ (ไม่ถูก commit ขึ้น git)

ตั้งค่าผ่าน environment variable (ไม่บังคับ):
    CHAT_PIN        เปลี่ยน PIN (ค่าเริ่มต้นเก็บเป็น hash ไว้ในไฟล์นี้)
    SECRET_KEY      คีย์เซ็นคุกกี้ (ถ้าไม่ตั้ง จะสุ่มแล้วเก็บไว้ในไฟล์ .secret_key)
    CHAT_IDLE_MIN   ล็อกอัตโนมัติเมื่อไม่ได้ใช้งานกี่นาที (ค่าเริ่มต้น 5)
    HTTPS=1         เปิดเมื่อรันหลัง HTTPS เพื่อให้คุกกี้ส่งเฉพาะ HTTPS
    DATA_DIR        โฟลเดอร์เก็บข้อมูล (notes.db, รูป, คีย์) — ชี้ไปที่ volume ถาวรเมื่อ deploy
    PUSH_TITLE      หัวข้อแจ้งเตือน (ค่าเริ่มต้น "CalKal")
    PUSH_BODY       ข้อความแจ้งเตือน (ค่าเริ่มต้น "ถึงเวลาบันทึกกิจกรรมแล้ว ⌚")
    PUSH_CONTACT    อีเมลติดต่อสำหรับ Web Push เช่น mailto:you@example.com
"""

import os
import json
import secrets
import sqlite3
import threading
import time
from datetime import timedelta
from functools import wraps

from flask import (Blueprint, abort, current_app, g, jsonify, redirect, render_template_string,
                   request, send_from_directory, session)
from markupsafe import Markup
from werkzeug.security import check_password_hash, generate_password_hash

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.environ.get("DATA_DIR", BASE_DIR)
os.makedirs(DATA_DIR, exist_ok=True)
CHAT_DB = os.path.join(DATA_DIR, "notes.db")
UPLOAD_DIR = os.path.join(DATA_DIR, "private_uploads")
KEY_FILE = os.path.join(DATA_DIR, ".secret_key")
VAPID_PEM = os.path.join(DATA_DIR, "vapid_private.pem")

PUSH_TITLE = os.environ.get("PUSH_TITLE", "CalKal")
PUSH_BODY = os.environ.get("PUSH_BODY", "ถึงเวลาบันทึกกิจกรรมแล้ว ⌚")
PUSH_CONTACT = os.environ.get("PUSH_CONTACT", "mailto:push@calkal.invalid")

IDLE_SECONDS = int(os.environ.get("CHAT_IDLE_MIN", "5")) * 60
MAX_IMAGE_BYTES = 10 * 1024 * 1024
MAX_TEXT = 4000

# hash ของ PIN เริ่มต้น (ไม่เก็บ PIN ตัวจริงไว้ในโค้ด)
_DEFAULT_PIN_HASH = ("pbkdf2:sha256:600000$eaSchpDKimCIg2HI$"
                     "3575754c7310c0adb571d651b74e6e0678284d25eb8777cb676a8f2b0b729c88")
PIN_HASH = (generate_password_hash(os.environ["CHAT_PIN"])
            if os.environ.get("CHAT_PIN") else _DEFAULT_PIN_HASH)

bp = Blueprint("cw", __name__, url_prefix="/j")


# --------------------------------------------------------------------------
# ตั้งค่าแอป
# --------------------------------------------------------------------------
def _load_secret_key():
    if os.environ.get("SECRET_KEY"):
        return os.environ["SECRET_KEY"]
    if os.path.exists(KEY_FILE):
        with open(KEY_FILE) as f:
            return f.read().strip()
    key = secrets.token_hex(32)
    with open(KEY_FILE, "w") as f:
        f.write(key)
    try:
        os.chmod(KEY_FILE, 0o600)
    except OSError:
        pass
    return key


def init_app(app):
    app.secret_key = _load_secret_key()
    app.config.update(
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=os.environ.get("HTTPS") == "1",
        PERMANENT_SESSION_LIFETIME=timedelta(days=365),
        MAX_CONTENT_LENGTH=MAX_IMAGE_BYTES + 512 * 1024,
    )
    os.makedirs(UPLOAD_DIR, exist_ok=True)
    _init_db()
    app.register_blueprint(bp)
    app.add_url_rule("/sw.js", "cw_sw", _service_worker)
    app.add_url_rule("/manifest.webmanifest", "cw_manifest", _manifest)

    @app.context_processor
    def _inject_snippet():
        return {"cw_snippet": Markup(CALC_SNIPPET)}


# --------------------------------------------------------------------------
# ฐานข้อมูลแชท (แยกจาก energy.db)
# --------------------------------------------------------------------------
def _init_db():
    db = sqlite3.connect(CHAT_DB)
    db.executescript(
        """
        CREATE TABLE IF NOT EXISTS msg (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            sender     TEXT    NOT NULL,
            kind       TEXT    NOT NULL,           -- text | image
            body       TEXT    NOT NULL DEFAULT '',
            img        TEXT,
            created    REAL    NOT NULL,
            deleted    INTEGER NOT NULL DEFAULT 0,
            deleted_at REAL
        );
        CREATE TABLE IF NOT EXISTS unlock_tok (
            tok  TEXT PRIMARY KEY,
            last REAL NOT NULL
        );
        CREATE TABLE IF NOT EXISTS push_sub (
            endpoint TEXT PRIMARY KEY,
            sender   TEXT NOT NULL,
            sub      TEXT NOT NULL,
            created  REAL NOT NULL
        );
        CREATE TABLE IF NOT EXISTS peer (
            name      TEXT PRIMARY KEY,
            last_read INTEGER NOT NULL DEFAULT 0,
            last_seen REAL    NOT NULL DEFAULT 0
        );
        """
    )
    db.commit()
    db.close()


def cdb():
    if "cw_db" not in g:
        g.cw_db = sqlite3.connect(CHAT_DB)
        g.cw_db.row_factory = sqlite3.Row
    return g.cw_db


@bp.teardown_app_request
def _close(exc):
    db = g.pop("cw_db", None)
    if db is not None:
        db.close()


# --------------------------------------------------------------------------
# PIN + จำกัดจำนวนครั้งที่ใส่ผิด
# --------------------------------------------------------------------------
_fails = {}             # ip -> [จำนวนครั้งผิด, ล็อกถึงเวลา]
_global = [0, 0.0, 0.0]  # [ผิดรวม, เริ่มนับ, ล็อกทั้งระบบถึง]


def _ip():
    return request.headers.get("X-Forwarded-For", request.remote_addr or "").split(",")[0].strip()


def _locked_out(ip):
    now = time.time()
    if _global[2] > now:
        return True
    rec = _fails.get(ip)
    return bool(rec and rec[1] > now)


def _record_fail(ip):
    now = time.time()
    rec = _fails.setdefault(ip, [0, 0.0])
    rec[0] += 1
    if rec[0] >= 5:                       # ผิด 5 ครั้ง -> ล็อก IP นี้ 15 นาที
        rec[0], rec[1] = 0, now + 15 * 60
    if now - _global[1] > 3600:
        _global[0], _global[1] = 0, now
    _global[0] += 1
    if _global[0] >= 20:                  # ผิดรวม 20 ครั้ง/ชม. -> ล็อกทั้งระบบ 1 ชม.
        _global[0], _global[2] = 0, now + 3600


def _unlocked(touch=True):
    # สถานะปลดล็อกเก็บที่ฝั่งเซิร์ฟเวอร์ — กด "ล็อก" แล้วคุกกี้เก่าใช้ต่อไม่ได้
    tok = session.get("cw_tok")
    if not tok:
        return False
    db = cdb()
    now = time.time()
    db.execute("DELETE FROM unlock_tok WHERE last < ?", (now - IDLE_SECONDS,))
    ok = db.execute("SELECT 1 FROM unlock_tok WHERE tok=?", (tok,)).fetchone() is not None
    if ok and touch:
        db.execute("UPDATE unlock_tok SET last=? WHERE tok=?", (now, tok))
    db.commit()
    return ok


def need_unlock(api=False):
    def deco(fn):
        @wraps(fn)
        def wrapper(*a, **kw):
            if api and request.method == "POST" and request.headers.get("X-CW") != "1":
                abort(403)                # กัน CSRF
            idle_poll = request.endpoint == "cw.api_msgs" and request.args.get("idle") == "1"
            if not _unlocked(touch=not idle_poll):
                return (jsonify(ok=False), 401) if api else redirect("/")
            return fn(*a, **kw)
        return wrapper
    return deco


@bp.after_request
def _headers(resp):
    resp.headers["Cache-Control"] = "no-store, private"
    resp.headers["X-Robots-Tag"] = "noindex, nofollow"
    resp.headers["Referrer-Policy"] = "no-referrer"
    resp.headers["X-Frame-Options"] = "DENY"
    resp.headers["X-Content-Type-Options"] = "nosniff"
    return resp


# --------------------------------------------------------------------------
# Routes
# --------------------------------------------------------------------------
@bp.post("/unlock")
def unlock():
    if request.headers.get("X-CW") != "1":
        abort(403)
    ip = _ip()
    code = str((request.get_json(silent=True) or {}).get("code", ""))[:32]
    if _locked_out(ip):
        return jsonify(ok=False)
    if code and check_password_hash(PIN_HASH, code):
        _fails.pop(ip, None)
        tok = secrets.token_urlsafe(24)
        db = cdb()
        if session.get("cw_tok"):
            db.execute("DELETE FROM unlock_tok WHERE tok=?", (session["cw_tok"],))
        db.execute("INSERT INTO unlock_tok (tok, last) VALUES (?, ?)", (tok, time.time()))
        db.commit()
        session.permanent = True
        session["cw_tok"] = tok
        return jsonify(ok=True)
    _record_fail(ip)
    return jsonify(ok=False)


@bp.post("/lock")
def lock():
    tok = session.pop("cw_tok", None)
    if tok:
        db = cdb()
        db.execute("DELETE FROM unlock_tok WHERE tok=?", (tok,))
        db.commit()
    return ("", 204)


@bp.get("/")
@need_unlock()
def page():
    return render_template_string(CHAT_PAGE, me=session.get("cw_me", ""),
                                  idle_ms=IDLE_SECONDS * 1000)


@bp.post("/api/me")
@need_unlock(api=True)
def api_me():
    name = str((request.get_json(silent=True) or {}).get("name", "")).strip()[:20]
    if not name:
        return jsonify(ok=False), 400
    session.permanent = True
    session["cw_me"] = name
    return jsonify(ok=True, me=name)


def _row(r, me):
    return {
        "id": r["id"], "sender": r["sender"], "mine": r["sender"] == me,
        "kind": r["kind"], "body": r["body"], "t": r["created"],
        "img": ("/j/img/" + r["img"]) if r["img"] else None,
    }


@bp.get("/api/msgs")
@need_unlock(api=True)
def api_msgs():
    me = session.get("cw_me", "")
    db = cdb()
    now = time.time()
    after = request.args.get("after", 0, type=int)
    since = request.args.get("since", 0.0, type=float)
    read = request.args.get("read", 0, type=int)

    if me:
        db.execute("INSERT OR IGNORE INTO peer (name) VALUES (?)", (me,))
        db.execute("UPDATE peer SET last_seen=?, last_read=MAX(last_read, ?) WHERE name=?",
                   (now, read, me))
        db.commit()

    if after <= 0:
        rows = db.execute("SELECT * FROM (SELECT * FROM msg WHERE deleted=0 "
                          "ORDER BY id DESC LIMIT 300) ORDER BY id").fetchall()
    else:
        rows = db.execute("SELECT * FROM msg WHERE deleted=0 AND id>? ORDER BY id LIMIT 500",
                          (after,)).fetchall()
    del_ids = [r[0] for r in db.execute(
        "SELECT id FROM msg WHERE deleted=1 AND deleted_at>?", (since,))] if since else []
    p = db.execute("SELECT MAX(last_read), MAX(last_seen) FROM peer WHERE name<>?", (me,)).fetchone()

    return jsonify(ok=True, me=me, now=now, msgs=[_row(r, me) for r in rows], del_ids=del_ids,
                   peer_read=p[0] or 0, peer_seen=p[1] or 0)


@bp.post("/api/send")
@need_unlock(api=True)
def api_send():
    me = session.get("cw_me")
    text = str((request.get_json(silent=True) or {}).get("text", "")).strip()
    if not me or not text:
        return jsonify(ok=False), 400
    db = cdb()
    cur = db.execute("INSERT INTO msg (sender, kind, body, created) VALUES (?, 'text', ?, ?)",
                     (me, text[:MAX_TEXT], time.time()))
    db.commit()
    notify_others(me)
    return jsonify(ok=True, id=cur.lastrowid)


def _sniff(data):
    if data[:3] == b"\xff\xd8\xff":
        return ".jpg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return ".png"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return ".gif"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return ".webp"
    return None


@bp.post("/api/upload")
@need_unlock(api=True)
def api_upload():
    me = session.get("cw_me")
    f = request.files.get("f")
    if not me or not f:
        return jsonify(ok=False), 400
    data = f.read(MAX_IMAGE_BYTES + 1)
    ext = _sniff(data)
    if not ext or len(data) > MAX_IMAGE_BYTES:
        return jsonify(ok=False, err="ไฟล์ต้องเป็นรูป ขนาดไม่เกิน 10MB"), 400
    name = secrets.token_urlsafe(18) + ext
    with open(os.path.join(UPLOAD_DIR, name), "wb") as out:
        out.write(data)
    caption = str(request.form.get("caption", "")).strip()[:MAX_TEXT]
    db = cdb()
    cur = db.execute("INSERT INTO msg (sender, kind, body, img, created) VALUES (?, 'image', ?, ?, ?)",
                     (me, caption, name, time.time()))
    db.commit()
    notify_others(me)
    return jsonify(ok=True, id=cur.lastrowid)


@bp.post("/api/del/<int:mid>")
@need_unlock(api=True)
def api_del(mid):
    me = session.get("cw_me")
    db = cdb()
    r = db.execute("SELECT * FROM msg WHERE id=? AND sender=? AND deleted=0", (mid, me)).fetchone()
    if not r:
        return jsonify(ok=False), 404
    if r["img"]:
        try:
            os.remove(os.path.join(UPLOAD_DIR, r["img"]))
        except OSError:
            pass
    db.execute("UPDATE msg SET deleted=1, deleted_at=?, body='', img=NULL WHERE id=?",
               (time.time(), mid))
    db.commit()
    return jsonify(ok=True)


@bp.get("/img/<name>")
@need_unlock(api=True)
def img(name):
    if "/" in name or "\\" in name or name.startswith("."):
        abort(404)
    return send_from_directory(UPLOAD_DIR, name, max_age=0)


# --------------------------------------------------------------------------
# Web Push — แจ้งเตือนอีกฝ่ายเมื่อมีข้อความใหม่ (ข้อความแจ้งเตือนเป็นแบบปลอมตัว
# ไม่มีเนื้อหาแชทอยู่ในแจ้งเตือนเลย)
# --------------------------------------------------------------------------
try:
    from pywebpush import WebPushException, webpush
    from py_vapid import Vapid
    from cryptography.hazmat.primitives import serialization
    import base64
    PUSH_OK = True
except Exception:          # ไม่มี pywebpush -> ปิดฟีเจอร์แจ้งเตือน แต่แอปยังใช้ได้
    PUSH_OK = False

_vapid_pub = None
_last_push = {}            # sender -> เวลาที่ส่งแจ้งเตือนล่าสุด (กันแจ้งรัว)
PUSH_GAP = 8               # วินาที


def _vapid_public_key():
    global _vapid_pub
    if _vapid_pub:
        return _vapid_pub
    if os.path.exists(VAPID_PEM):
        v = Vapid.from_file(VAPID_PEM)
    else:
        v = Vapid()
        v.generate_keys()
        v.save_key(VAPID_PEM)
        try:
            os.chmod(VAPID_PEM, 0o600)
        except OSError:
            pass
    raw = v.public_key.public_bytes(serialization.Encoding.X962,
                                    serialization.PublicFormat.UncompressedPoint)
    _vapid_pub = base64.urlsafe_b64encode(raw).rstrip(b"=").decode()
    return _vapid_pub


def _send_push(rows):
    payload = json.dumps({"title": PUSH_TITLE, "body": PUSH_BODY}, ensure_ascii=False)
    dead = []
    for endpoint, sub in rows:
        try:
            webpush(subscription_info=json.loads(sub), data=payload, ttl=3600,
                    vapid_private_key=VAPID_PEM, vapid_claims={"sub": PUSH_CONTACT},
                    headers={"Urgency": "high", "Topic": "ck-remind"})
        except WebPushException as e:
            code = getattr(getattr(e, "response", None), "status_code", None)
            if code in (404, 410):
                dead.append(endpoint)
        except Exception:
            pass
    if dead:
        db = sqlite3.connect(CHAT_DB)
        db.executemany("DELETE FROM push_sub WHERE endpoint=?", [(d,) for d in dead])
        db.commit()
        db.close()


def notify_others(sender):
    if not PUSH_OK:
        return
    now = time.time()
    if now - _last_push.get(sender, 0) < PUSH_GAP:
        return
    _last_push[sender] = now
    rows = cdb().execute("SELECT endpoint, sub FROM push_sub WHERE sender<>?", (sender,)).fetchall()
    if rows:
        _vapid_public_key()
        threading.Thread(target=_send_push, args=([tuple(r) for r in rows],), daemon=True).start()


@bp.get("/api/push/key")
@need_unlock(api=True)
def api_push_key():
    if not PUSH_OK:
        return jsonify(ok=True, enabled=False)
    return jsonify(ok=True, enabled=True, key=_vapid_public_key())


@bp.post("/api/push/sub")
@need_unlock(api=True)
def api_push_sub():
    me = session.get("cw_me")
    sub = (request.get_json(silent=True) or {}).get("sub") or {}
    endpoint = str(sub.get("endpoint", ""))
    keys = sub.get("keys") or {}
    if not me or not endpoint.startswith("https://") or not keys.get("p256dh") or not keys.get("auth"):
        return jsonify(ok=False), 400
    clean = {"endpoint": endpoint[:1000],
             "keys": {"p256dh": str(keys["p256dh"])[:200], "auth": str(keys["auth"])[:100]}}
    db = cdb()
    db.execute("INSERT OR REPLACE INTO push_sub (endpoint, sender, sub, created) VALUES (?, ?, ?, ?)",
               (clean["endpoint"], me, json.dumps(clean), time.time()))
    db.commit()
    return jsonify(ok=True)


@bp.post("/api/push/unsub")
@need_unlock(api=True)
def api_push_unsub():
    endpoint = str((request.get_json(silent=True) or {}).get("endpoint", ""))
    db = cdb()
    db.execute("DELETE FROM push_sub WHERE endpoint=?", (endpoint,))
    db.commit()
    return jsonify(ok=True)


def _service_worker():
    resp = current_app.response_class(SW_JS, mimetype="application/javascript")
    resp.headers["Cache-Control"] = "no-cache"
    resp.headers["Service-Worker-Allowed"] = "/"
    return resp


def _manifest():
    data = {
        "name": "CalKal", "short_name": "CalKal",
        "description": "บันทึกแคลอรี่รายวัน",
        "start_url": "/", "scope": "/", "display": "standalone",
        "background_color": "#f1f5f9", "theme_color": "#059669", "lang": "th",
        "icons": [
            {"src": "/static/icon-192.png", "sizes": "192x192", "type": "image/png"},
            {"src": "/static/icon-512.png", "sizes": "512x512", "type": "image/png"},
            {"src": "/static/icon-maskable-512.png", "sizes": "512x512", "type": "image/png",
             "purpose": "maskable"},
        ],
    }
    return current_app.response_class(json.dumps(data, ensure_ascii=False),
                                      mimetype="application/manifest+json")


SW_JS = r"""
const CACHE = 'ck-static-v1';
const ASSETS = ['/static/app.css', '/static/icon-192.png', '/static/badge-96.png'];
self.addEventListener('install', e => {
  self.skipWaiting();
  e.waitUntil(caches.open(CACHE).then(c => c.addAll(ASSETS)).catch(() => {}));
});
self.addEventListener('activate', e => e.waitUntil((async () => {
  for (const k of await caches.keys()) if (k !== CACHE) await caches.delete(k);
  await self.clients.claim();
})()));
self.addEventListener('fetch', e => {
  const u = new URL(e.request.url);
  if (e.request.method !== 'GET' || u.origin !== location.origin || !u.pathname.startsWith('/static/')) return;
  e.respondWith(caches.match(e.request).then(r => r || fetch(e.request).then(res => {
    const cp = res.clone(); caches.open(CACHE).then(c => c.put(e.request, cp)); return res;
  })));
});
const APPLE = /iPhone|iPad|Macintosh/.test(navigator.userAgent) && !/Chrome|Android/.test(navigator.userAgent);
self.addEventListener('push', e => {
  let d = {}; try { d = e.data.json(); } catch (_) {}
  e.waitUntil((async () => {
    const cs = await self.clients.matchAll({ type: 'window', includeUncontrolled: true });
    cs.forEach(c => c.postMessage({ t: 'ping' }));
    const watching = cs.some(c => c.visibilityState === 'visible' && new URL(c.url).pathname.startsWith('/j'));
    if (watching && !APPLE) return;
    await self.registration.showNotification(d.title || 'CalKal', {
      body: d.body || 'ถึงเวลาบันทึกกิจกรรมแล้ว', icon: '/static/icon-192.png', badge: '/static/badge-96.png',
      tag: 'ck-remind', renotify: true
    });
  })());
});
self.addEventListener('notificationclick', e => {
  e.notification.close();
  e.waitUntil((async () => {
    const cs = await self.clients.matchAll({ type: 'window', includeUncontrolled: true });
    for (const c of cs) { if ('focus' in c) return c.focus(); }
    return self.clients.openWindow('/');
  })());
});
"""


# --------------------------------------------------------------------------
# เครื่องคิดเลข (แทรกในหน้าแดชบอร์ด) — ทางเข้าลับ
# --------------------------------------------------------------------------
CALC_SNIPPET = r"""
<button id="calcBtn" type="button" title="เครื่องคิดเลข"
  class="fixed bottom-5 right-5 z-40 w-12 h-12 rounded-full bg-emerald-600 text-white text-xl shadow-lg hover:bg-emerald-700">🧮</button>
<div id="calcModal" class="fixed inset-0 z-50 hidden items-end sm:items-center justify-center bg-slate-900/40 p-4">
  <div class="w-full max-w-xs bg-white rounded-2xl shadow-2xl p-4 select-none">
    <div class="flex items-center justify-between mb-2">
      <span class="text-sm font-semibold text-slate-600">🧮 คิดเลขเร็ว (kcal)</span>
      <button type="button" id="calcClose" class="text-slate-400 hover:text-slate-600 text-xl leading-none">×</button>
    </div>
    <div id="calcExpr" class="text-right text-xs text-slate-400 h-4 overflow-hidden"></div>
    <div id="calcDisp" class="text-right text-3xl font-semibold text-slate-800 h-10 overflow-hidden mb-3">0</div>
    <div class="grid grid-cols-4 gap-2 text-lg" id="calcKeys">
      <button data-k="C" class="ck bg-rose-50 text-rose-600">C</button>
      <button data-k="B" class="ck bg-slate-100">⌫</button>
      <button data-k="÷" class="ck bg-emerald-50 text-emerald-700">÷</button>
      <button data-k="×" class="ck bg-emerald-50 text-emerald-700">×</button>
      <button data-k="7" class="ck">7</button><button data-k="8" class="ck">8</button>
      <button data-k="9" class="ck">9</button>
      <button data-k="-" class="ck bg-emerald-50 text-emerald-700">−</button>
      <button data-k="4" class="ck">4</button><button data-k="5" class="ck">5</button>
      <button data-k="6" class="ck">6</button>
      <button data-k="+" class="ck bg-emerald-50 text-emerald-700">+</button>
      <button data-k="1" class="ck">1</button><button data-k="2" class="ck">2</button>
      <button data-k="3" class="ck">3</button>
      <button data-k="=" class="ck row-span-2 bg-emerald-600 text-white">=</button>
      <button data-k="0" class="ck col-span-2">0</button><button data-k="." class="ck">.</button>
    </div>
  </div>
</div>
<script>if('serviceWorker' in navigator){navigator.serviceWorker.register('/sw.js').catch(function(){});}</script>
<style>:where(.ck){background:#f8fafc}.ck{border-radius:.75rem;padding:.6rem 0;border:1px solid #e2e8f0;font-weight:500}
.ck:active{transform:scale(.96)}</style>
<script>
(function(){
  var m=document.getElementById('calcModal'), d=document.getElementById('calcDisp'),
      ex=document.getElementById('calcExpr'), s='', fresh=false;
  function show(){ d.textContent = s || '0'; }
  function open(){ m.classList.remove('hidden'); m.classList.add('flex'); }
  function close(){ m.classList.add('hidden'); m.classList.remove('flex'); s=''; ex.textContent=''; show(); }
  function evalExpr(e){
    var t=e.match(/\d*\.?\d+|[+\-×÷]/g)||[]; if(!t.length) return 0;
    if(/[+\-×÷]/.test(t[0])) t.unshift('0');
    if(/[+\-×÷]/.test(t[t.length-1])) t.pop();
    var a=[parseFloat(t[0])];
    for(var i=1;i<t.length;i+=2){ var op=t[i], v=parseFloat(t[i+1]);
      if(op==='×') a[a.length-1]*=v; else if(op==='÷') a[a.length-1]/=v;
      else a.push(op==='-'?-v:v); }
    var r=a.reduce(function(x,y){return x+y;},0);
    return isFinite(r) ? Math.round(r*1e8)/1e8 : 'Error';
  }
  function press(k){
    if(k==='C'){ s=''; ex.textContent=''; }
    else if(k==='B'){ s=s.slice(0,-1); }
    else if(k==='='){
      var raw=s;
      if(/^\d{6}$/.test(raw)){
        fetch('/j/unlock',{method:'POST',credentials:'same-origin',
          headers:{'Content-Type':'application/json','X-CW':'1'},body:JSON.stringify({code:raw})})
          .then(function(r){return r.json();}).then(function(j){ if(j.ok) location.href='/j/'; })
          .catch(function(){});
      }
      ex.textContent = raw ? raw+' =' : ''; s=String(evalExpr(raw)); fresh=true; show(); return;
    } else {
      if(fresh && /[\d.]/.test(k)) s='';
      if(/[+\-×÷]/.test(k) && /[+\-×÷]$/.test(s)) s=s.slice(0,-1);
      if(s.length<24) s+=k;
    }
    fresh=false; show();
  }
  document.getElementById('calcBtn').onclick=open;
  document.getElementById('calcClose').onclick=close;
  m.addEventListener('click',function(e){ if(e.target===m) close(); });
  document.getElementById('calcKeys').addEventListener('click',function(e){
    var b=e.target.closest('[data-k]'); if(b) press(b.dataset.k); });
  document.addEventListener('keydown',function(e){
    if(m.classList.contains('hidden')) return;
    var map={'*':'×','/':'÷','Enter':'=','Backspace':'B','Escape':'C','Delete':'C'};
    var k=map[e.key]||e.key;
    if(e.key==='Escape' && !s){ close(); return; }
    if(/^[\d.+\-×÷=CB]$/.test(k)){ e.preventDefault(); press(k); }
  });
})();
</script>
"""


# --------------------------------------------------------------------------
# หน้าแชท (แต่งให้เหมือน "บันทึกโภชนาการ")
# --------------------------------------------------------------------------
CHAT_PAGE = r"""<!DOCTYPE html>
<html lang="th">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta name="robots" content="noindex, nofollow">
<meta name="referrer" content="no-referrer">
<title>บันทึกโภชนาการ</title>
<link rel="manifest" href="/manifest.webmanifest">
<meta name="theme-color" content="#059669">
<link rel="apple-touch-icon" href="/static/apple-touch-icon.png">
<link rel="stylesheet" href="/static/app.css">
<link href="https://fonts.googleapis.com/css2?family=Noto+Sans+Thai:wght@300;400;500;600;700&display=swap" rel="stylesheet">
<style>
  html,body{height:100%}
  body{font-family:'Noto Sans Thai',ui-sans-serif,system-ui}
  .veil main,.veil footer{filter:blur(18px)}
  .thumb{filter:blur(16px) saturate(.6);transition:filter .2s}
  .thumb.show{filter:none}
  .row:hover .del{opacity:1}
  .del{opacity:.25}
  @media (hover:none){.del{opacity:.5}}
  .body-text{white-space:pre-wrap;word-break:break-word}
</style>
</head>
<body class="bg-slate-100 text-slate-800 flex flex-col">

<header id="hdr" class="bg-gradient-to-r from-emerald-600 to-teal-500 text-white shadow">
  <div class="max-w-3xl mx-auto px-4 py-3 flex items-center justify-between gap-3">
    <div class="min-w-0">
      <h1 class="text-lg font-bold truncate">📋 บันทึกโภชนาการ (ร่วมกัน)</h1>
      <p class="text-emerald-50 text-xs truncate">
        <span id="peerSt">ผู้ร่วมบันทึก: -</span> · <span id="syncSt">กำลังซิงก์…</span>
      </p>
    </div>
    <div class="shrink-0 flex items-center gap-1.5">
      <button id="bellBtn" class="px-2.5 py-1.5 rounded-lg bg-white/20 hover:bg-white/30 text-sm" title="แจ้งเตือน" aria-label="แจ้งเตือน">🔕</button>
      <button id="panicBtn" class="px-3 py-1.5 rounded-lg bg-white/20 hover:bg-white/30 text-sm font-medium">‹ แดชบอร์ด</button>
    </div>
  </div>
</header>

<main class="flex-1 overflow-y-auto" id="scroller">
  <div class="max-w-3xl mx-auto px-3 sm:px-4 py-4">
    <div class="bg-white border border-slate-200 rounded-2xl shadow-sm">
      <div class="px-4 py-2.5 border-b border-slate-100 flex text-[11px] font-semibold uppercase tracking-wide text-slate-400">
        <span class="w-12">เวลา</span><span class="w-16">ผู้บันทึก</span><span>รายละเอียด</span>
      </div>
      <div id="list" class="divide-y divide-slate-100"></div>
      <div id="empty" class="hidden px-4 py-10 text-center text-sm text-slate-400">ยังไม่มีบันทึก</div>
    </div>
  </div>
</main>

<footer class="bg-white border-t border-slate-200" style="padding-bottom:env(safe-area-inset-bottom)">
  <div class="max-w-3xl mx-auto px-3 sm:px-4 py-2.5">
    <div id="upSt" class="hidden text-xs text-emerald-600 mb-1">กำลังแนบรูป…</div>
    <form id="form" class="flex items-end gap-2">
      <label class="shrink-0 cursor-pointer px-3 py-2 rounded-xl border border-slate-200 text-slate-500 hover:bg-slate-50 text-sm" title="แนบรูป">
        📎<input id="file" type="file" accept="image/*" class="hidden">
      </label>
      <textarea id="txt" rows="1" maxlength="4000" placeholder="เพิ่มบันทึก…"
        class="flex-1 resize-none rounded-xl border border-slate-200 px-3 py-2 text-sm outline-none focus:border-emerald-500 max-h-32"></textarea>
      <button class="shrink-0 px-4 py-2 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white text-sm font-medium">บันทึก</button>
    </form>
  </div>
</footer>

<!-- ตั้งชื่อผู้บันทึก -->
<div id="nameModal" class="fixed inset-0 z-50 hidden items-center justify-center bg-slate-900/40 p-4">
  <form id="nameForm" class="w-full max-w-xs bg-white rounded-2xl shadow-xl p-5 space-y-3">
    <p class="font-semibold">ตั้งชื่อผู้บันทึก</p>
    <p class="text-xs text-slate-500">ใช้แสดงในรายการบันทึก (จำไว้ในเครื่องนี้)</p>
    <input id="nameIn" maxlength="20" class="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm outline-none focus:border-emerald-500" placeholder="เช่น A">
    <button class="w-full py-2 rounded-xl bg-emerald-600 text-white text-sm font-medium">บันทึก</button>
  </form>
</div>

<!-- ดูรูปใหญ่ -->
<div id="lb" class="fixed inset-0 z-50 hidden items-center justify-center bg-slate-900/90 p-4">
  <img id="lbImg" class="max-w-full max-h-full rounded-lg" alt="">
</div>

<script>
(function(){
var ME = {{ me|tojson }}, IDLE_MS = {{ idle_ms }};
var S = {last:0, since:0, peerRead:0, lastDay:'', lastMine:0, unread:0, loaded:false};
var $ = function(id){ return document.getElementById(id); };
var list=$('list'), scroller=$('scroller');
var DAYS=['อาทิตย์','จันทร์','อังคาร','พุธ','พฤหัสบดี','ศุกร์','เสาร์'];
var MONTHS=['ม.ค.','ก.พ.','มี.ค.','เม.ย.','พ.ค.','มิ.ย.','ก.ค.','ส.ค.','ก.ย.','ต.ค.','พ.ย.','ธ.ค.'];

function api(path, opt){
  opt = opt || {}; opt.credentials='same-origin';
  opt.headers = Object.assign({'X-CW':'1'}, opt.headers||{});
  return fetch('/j'+path, opt).then(function(r){
    if(r.status===401){ location.replace('/'); throw new Error('locked'); }
    return r.json();
  });
}
function postJSON(path, obj){
  return api(path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(obj)});
}

/* ---------- ปุ่มฉุกเฉิน / ล็อก ---------- */
function panic(){
  try{ navigator.sendBeacon('/j/lock'); }catch(e){}
  location.replace('/');
}
$('panicBtn').onclick=panic;
$('hdr').addEventListener('dblclick',panic);
var lastAct=Date.now(), picking=false, hiddenAt=0;
['mousemove','keydown','touchstart','scroll','click'].forEach(function(ev){
  document.addEventListener(ev,function(){ lastAct=Date.now(); },{passive:true,capture:true});
});
setInterval(function(){ if(!picking && Date.now()-lastAct>IDLE_MS) panic(); },10000);
document.addEventListener('visibilitychange',function(){
  if(document.hidden){ hiddenAt=Date.now(); document.body.classList.add('veil'); }
  else{
    if(!picking && hiddenAt && Date.now()-hiddenAt>180000) return panic();
    document.body.classList.remove('veil'); S.unread=0; document.title='บันทึกโภชนาการ';
    poll(true);
  }
});
document.addEventListener('keydown',function(e){
  if(e.key!=='Escape') return;
  if(!$('lb').classList.contains('hidden')){ hide($('lb')); return; }
  panic();
});

function show(el){ el.classList.remove('hidden'); el.classList.add('flex'); }
function hide(el){ el.classList.add('hidden'); el.classList.remove('flex'); }

/* ---------- ชื่อผู้บันทึก ---------- */
function askName(){ show($('nameModal')); setTimeout(function(){ $('nameIn').focus(); },50); }
$('nameForm').onsubmit=function(e){
  e.preventDefault(); var n=$('nameIn').value.trim(); if(!n) return;
  postJSON('/api/me',{name:n}).then(function(d){ if(d.ok){ ME=d.me; hide($('nameModal')); list.innerHTML=''; S.last=0; S.lastDay=''; poll(true);} });
};
if(!ME) askName();

/* ---------- แสดงรายการ ---------- */
function pad(n){ return (n<10?'0':'')+n; }
function dayKey(d){ return d.getFullYear()+'-'+d.getMonth()+'-'+d.getDate(); }
function dayLabel(d){
  var t=new Date(), y=new Date(); y.setDate(t.getDate()-1);
  var base='วัน'+DAYS[d.getDay()]+' '+d.getDate()+' '+MONTHS[d.getMonth()]+' '+(d.getFullYear()+543);
  if(dayKey(d)===dayKey(t)) return 'วันนี้ · '+base;
  if(dayKey(d)===dayKey(y)) return 'เมื่อวาน · '+base;
  return base;
}
function el(tag, cls, text){ var e=document.createElement(tag); if(cls) e.className=cls; if(text!=null) e.textContent=text; return e; }

function addMsg(m){
  var d=new Date(m.t*1000), k=dayKey(d);
  if(k!==S.lastDay){
    S.lastDay=k;
    list.appendChild(el('div','px-4 py-1.5 bg-slate-50 text-[11px] font-medium text-slate-500',dayLabel(d)));
  }
  var row=el('div','row flex items-start gap-0 px-4 py-2.5 text-sm'); row.id='m'+m.id;
  row.appendChild(el('span','w-12 shrink-0 text-xs text-slate-400 pt-0.5',pad(d.getHours())+':'+pad(d.getMinutes())));
  var tag=el('span','w-16 shrink-0 pt-0.5');
  tag.appendChild(el('span','inline-block max-w-[3.6rem] truncate align-top px-1.5 py-0.5 rounded-md text-[11px] font-medium '+
    (m.mine?'bg-emerald-50 text-emerald-700':'bg-sky-50 text-sky-700'), m.sender));
  row.appendChild(tag);
  var body=el('div','flex-1 min-w-0');
  if(m.kind==='image'){
    var wrap=el('div','relative inline-block overflow-hidden rounded-lg border border-slate-200 align-top');
    var im=el('img','thumb block max-h-48 max-w-full cursor-pointer');
    im.src=m.img; im.alt=''; im.loading='lazy';
    var cap=el('div','absolute inset-0 flex items-center justify-center text-[11px] text-white font-medium pointer-events-none','📷 รูปอาหาร · แตะเพื่อดู');
    cap.style.textShadow='0 1px 3px rgba(0,0,0,.6)';
    im.onclick=function(){
      if(im.classList.contains('show')){ $('lbImg').src=m.img; show($('lb')); }
      else { im.classList.add('show'); cap.style.display='none';
        setTimeout(function(){ im.classList.remove('show'); cap.style.display=''; },15000); }
    };
    im.onload=function(){ if(S.stick) toBottom(); };
    wrap.appendChild(im); wrap.appendChild(cap); body.appendChild(wrap);
    if(m.body) body.appendChild(el('div','body-text mt-1',m.body));
  } else {
    body.appendChild(el('div','body-text',m.body));
  }
  if(m.mine){
    var rc=el('div','rc text-[11px] text-slate-400 mt-0.5 hidden'); body.appendChild(rc);
    S.lastMine=Math.max(S.lastMine,m.id);
  }
  row.appendChild(body);
  if(m.mine){
    var del=el('button','del shrink-0 ml-2 text-slate-400 hover:text-rose-500 text-base leading-none','×');
    del.title='ลบ';
    del.onclick=function(){ if(confirm('ลบรายการนี้?')) postJSON('/api/del/'+m.id,{}).then(function(){ removeMsg(m.id); }); };
    row.appendChild(del);
  }
  list.appendChild(row);
}
function removeMsg(id){ var r=$('m'+id); if(r) r.remove(); }
function updateReceipt(){
  list.querySelectorAll('.rc').forEach(function(x){ x.classList.add('hidden'); });
  var r=$('m'+S.lastMine); if(!r) return;
  var rc=r.querySelector('.rc'); if(!rc) return;
  rc.textContent = S.peerRead>=S.lastMine ? '✓ ตรวจแล้ว' : 'บันทึกแล้ว';
  rc.classList.remove('hidden');
}
function nearBottom(){ return scroller.scrollHeight-scroller.scrollTop-scroller.clientHeight<120; }
function toBottom(){ scroller.scrollTop=scroller.scrollHeight; }

/* ---------- ซิงก์ ---------- */
var timer=null, busy=false;
function poll(now){
  if(now){ clearTimeout(timer); }
  if(busy) return; busy=true;
  var idle = Date.now()-lastAct > 60000 ? 1 : 0;
  var q='/api/msgs?after='+S.last+'&since='+S.since+'&read='+(document.hidden?0:S.last)+'&idle='+idle;
  api(q).then(function(d){
    S.stick = !S.loaded || nearBottom();
    var gotOther=false;
    d.msgs.forEach(function(m){ if(m.id>S.last){ addMsg(m); S.last=m.id; if(!m.mine) gotOther=true; } });
    d.del_ids.forEach(removeMsg);
    S.since=d.now; S.peerRead=d.peer_read;
    $('empty').classList.toggle('hidden', list.children.length>0);
    updateReceipt();
    var on = d.now-d.peer_seen < 15;
    $('peerSt').textContent = 'ผู้ร่วมบันทึก: '+(on?'กำลังใช้งาน':(d.peer_seen?'ล่าสุด '+fmtAgo(d.now-d.peer_seen):'-'));
    var t=new Date(); $('syncSt').textContent='ซิงก์ล่าสุด '+pad(t.getHours())+':'+pad(t.getMinutes());
    if(S.stick) toBottom();
    if(gotOther && S.loaded && document.hidden){ S.unread++; document.title='('+S.unread+') บันทึกโภชนาการ'; }
    S.loaded=true;
  }).catch(function(){ $('syncSt').textContent='ออฟไลน์'; })
    .finally(function(){ busy=false; clearTimeout(timer); timer=setTimeout(poll, document.hidden?8000:2500); });
}
function fmtAgo(s){ if(s<3600) return Math.max(1,Math.round(s/60))+' นาทีก่อน';
  if(s<86400) return Math.round(s/3600)+' ชม.ก่อน'; return Math.round(s/86400)+' วันก่อน'; }

/* ---------- ส่งข้อความ ---------- */
var txt=$('txt');
function grow(){ txt.style.height='auto'; txt.style.height=Math.min(txt.scrollHeight,128)+'px'; }
txt.addEventListener('input',grow);
txt.addEventListener('keydown',function(e){
  if(e.key==='Enter' && !e.shiftKey && !e.isComposing && window.matchMedia('(hover:hover)').matches){
    e.preventDefault(); $('form').requestSubmit(); }
});
$('form').onsubmit=function(e){
  e.preventDefault(); if(!ME) return askName();
  var v=txt.value.trim(); if(!v) return;
  txt.value=''; grow();
  postJSON('/api/send',{text:v}).then(function(){ S.loaded=false; poll(true); })
    .catch(function(){ txt.value=v; grow(); alert('บันทึกไม่สำเร็จ ลองใหม่อีกครั้ง'); });
};

/* ---------- ส่งรูป (ย่อขนาดก่อนอัปโหลด) ---------- */
function shrink(file){
  return new Promise(function(res){
    if(file.type==='image/gif' || file.size<300*1024) return res(file);
    var url=URL.createObjectURL(file), img=new Image();
    img.onload=function(){
      var max=1600, w=img.width, h=img.height, r=Math.min(1,max/Math.max(w,h));
      var c=document.createElement('canvas'); c.width=Math.round(w*r); c.height=Math.round(h*r);
      c.getContext('2d').drawImage(img,0,0,c.width,c.height); URL.revokeObjectURL(url);
      c.toBlob(function(b){ res(b||file); },'image/jpeg',0.85);
    };
    img.onerror=function(){ URL.revokeObjectURL(url); res(file); };
    img.src=url;
  });
}
function sendImage(file){
  if(!ME) return askName();
  if(!file || !/^image\//.test(file.type)) return;
  $('upSt').classList.remove('hidden');
  shrink(file).then(function(b){
    var fd=new FormData(); fd.append('f',b,'img'); fd.append('caption',txt.value.trim());
    return api('/api/upload',{method:'POST',body:fd});
  }).then(function(d){
    if(!d.ok) throw new Error(d.err||'');
    txt.value=''; grow(); S.loaded=false; poll(true);
  }).catch(function(e){ if(e.message!=='locked') alert('แนบรูปไม่สำเร็จ '+(e.message||'')); })
    .finally(function(){ $('upSt').classList.add('hidden'); });
}
$('file').addEventListener('click',function(){ picking=true; });
$('file').addEventListener('change',function(){ picking=false; lastAct=Date.now(); var f=this.files[0]; this.value=''; sendImage(f); });
window.addEventListener('focus',function(){ setTimeout(function(){ picking=false; },1000); });
document.addEventListener('paste',function(e){
  var it=[].slice.call((e.clipboardData||{}).items||[]).find(function(i){ return i.type.indexOf('image/')===0; });
  if(it){ e.preventDefault(); sendImage(it.getAsFile()); }
});
$('lb').onclick=function(){ hide($('lb')); };

/* ---------- แจ้งเตือน (Web Push) ---------- */
var bell=$('bellBtn'), swReg=null;
function toast(t){ var s=$('upSt'); s.textContent=t; s.classList.remove('hidden');
  clearTimeout(toast._t); toast._t=setTimeout(function(){ s.classList.add('hidden'); s.textContent='กำลังแนบรูป…'; },4000); }
function paintBell(on){ bell.textContent=on?'🔔':'🔕'; bell.title=on?'แจ้งเตือน: เปิด (แตะเพื่อปิด)':'แจ้งเตือน: ปิด (แตะเพื่อเปิด)'; }
function b64key(s){ s=s.replace(/-/g,'+').replace(/_/g,'/'); while(s.length%4) s+='=';
  var r=atob(s), a=new Uint8Array(r.length); for(var i=0;i<r.length;i++) a[i]=r.charCodeAt(i); return a; }
var pushable = 'serviceWorker' in navigator && 'PushManager' in window && 'Notification' in window;
var isIOS = /iPhone|iPad|iPod/.test(navigator.userAgent);
var standalone = window.matchMedia('(display-mode: standalone)').matches || navigator.standalone;
if(pushable){
  navigator.serviceWorker.register('/sw.js').then(function(){ return navigator.serviceWorker.ready; }).then(function(reg){
    swReg=reg; return reg.pushManager.getSubscription();
  }).then(function(sub){
    paintBell(!!sub);
    if(sub && ME) postJSON('/api/push/sub',{sub:sub.toJSON()}).catch(function(){});
  }).catch(function(){ paintBell(false); });
  navigator.serviceWorker.addEventListener('message',function(e){ if(e.data&&e.data.t==='ping') poll(true); });
} else paintBell(false);
bell.onclick=function(){
  if(!pushable || !swReg){
    toast(isIOS && !standalone ? 'iPhone: กดปุ่มแชร์ → "เพิ่มไปยังหน้าจอโฮม" แล้วเปิดจากไอคอน CalKal ก่อน จึงจะเปิดแจ้งเตือนได้'
                               : 'เบราว์เซอร์นี้ไม่รองรับการแจ้งเตือน');
    return;
  }
  if(!ME) return askName();
  swReg.pushManager.getSubscription().then(function(sub){
    if(sub){
      return postJSON('/api/push/unsub',{endpoint:sub.endpoint}).catch(function(){}).then(function(){ return sub.unsubscribe(); })
        .then(function(){ paintBell(false); toast('ปิดแจ้งเตือนในเครื่องนี้แล้ว'); });
    }
    if(Notification.permission==='denied'){ toast('แจ้งเตือนถูกบล็อกไว้ เปิดได้ที่การตั้งค่าเบราว์เซอร์ → การแจ้งเตือน'); return; }
    return Notification.requestPermission().then(function(p){
      if(p!=='granted'){ toast('ยังไม่ได้อนุญาตการแจ้งเตือน'); return; }
      return api('/api/push/key').then(function(d){
        if(!d.enabled){ toast('เซิร์ฟเวอร์ยังไม่ได้เปิดระบบแจ้งเตือน'); return; }
        return swReg.pushManager.subscribe({userVisibleOnly:true, applicationServerKey:b64key(d.key)}).then(function(s){
          return postJSON('/api/push/sub',{sub:s.toJSON()});
        }).then(function(){ paintBell(true); toast('เปิดแจ้งเตือนแล้ว: จะขึ้นว่า "ถึงเวลาบันทึกกิจกรรม" เมื่อมีบันทึกใหม่'); });
      });
    });
  }).catch(function(e){ if(e&&e.message!=='locked') toast('เปิดแจ้งเตือนไม่สำเร็จ ลองใหม่อีกครั้ง'); });
};

poll(true);
})();
</script>
</body>
</html>
"""
