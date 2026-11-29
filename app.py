# -*- coding: utf-8 -*-
"""
ระบบคำนวณพลังงานจากรายการอาหารแต่ละมื้อ + การใช้พลังงานรายวันจากนาฬิกา
Single-file Flask app (app.py)

วิธีใช้:
    pip install flask
    python app.py
    เปิด http://127.0.0.1:5000
"""

import os
import sqlite3
from datetime import date, datetime, timedelta

from flask import Flask, g, redirect, render_template_string, request, url_for

APP_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(os.environ.get("DATA_DIR", APP_DIR), "energy.db")

app = Flask(__name__)

import secret_chat  # noqa: E402
secret_chat.init_app(app)

# --------------------------------------------------------------------------
# ฐานข้อมูลอาหาร (ค่าโดยประมาณ ต่อ 1 หน่วยเสิร์ฟ)
# หมวด, ชื่อ, หน่วย, kcal, โปรตีน(ก.), คาร์บ(ก.), ไขมัน(ก.)
# --------------------------------------------------------------------------
FOODS = [
    ("ข้าว/เส้น",   "ข้าวสวย",                    "1 ทัพพี (60 ก.)",   80,  1.5, 18.0, 0.2),
    ("ข้าว/เส้น",   "ข้าวเหนียว",                  "1 ทัพพี",           110, 2.0, 24.0, 0.3),
    ("ข้าว/เส้น",   "ข้าวกล้อง",                   "1 ทัพพี",           85,  2.0, 18.0, 0.7),
    ("ข้าว/เส้น",   "ข้าวผัดหมู",                  "1 จาน",             550, 20.0, 70.0, 22.0),
    ("ข้าว/เส้น",   "ข้าวมันไก่",                  "1 จาน",             590, 28.0, 72.0, 22.0),
    ("ข้าว/เส้น",   "ข้าวขาหมู",                   "1 จาน",             620, 30.0, 75.0, 24.0),
    ("ข้าว/เส้น",   "ข้าวกะเพราหมูสับ",            "1 จาน",             560, 26.0, 70.0, 22.0),
    ("ข้าว/เส้น",   "ข้าวกะเพราหมูสับ + ไข่ดาว",   "1 จาน",             700, 33.0, 71.0, 32.0),
    ("ข้าว/เส้น",   "ข้าวหมูกรอบ",                 "1 จาน",             640, 27.0, 72.0, 28.0),
    ("ข้าว/เส้น",   "ผัดไทยกุ้งสด",                "1 จาน",             480, 20.0, 65.0, 15.0),
    ("ข้าว/เส้น",   "ก๋วยเตี๋ยวน้ำหมู",            "1 ชาม",             350, 18.0, 50.0, 8.0),
    ("ข้าว/เส้น",   "ก๋วยเตี๋ยวต้มยำแห้ง",         "1 ชาม",             520, 22.0, 62.0, 20.0),
    ("ข้าว/เส้น",   "บะหมี่กึ่งสำเร็จรูป",         "1 ซอง",             380, 8.0,  52.0, 15.0),
    ("ข้าว/เส้น",   "ข้าวเหนียว + หมูปิ้ง 3 ไม้",  "1 ชุด",             480, 24.0, 55.0, 18.0),
    ("ข้าว/เส้น",   "แซนด์วิชแฮมชีส",              "1 ชิ้น",            300, 13.0, 32.0, 13.0),

    ("กับข้าว",     "อกไก่ต้ม/ย่าง",               "100 ก.",            165, 31.0, 0.0,  3.6),
    ("กับข้าว",     "ไก่ย่าง",                     "100 ก.",            190, 27.0, 0.0,  9.0),
    ("กับข้าว",     "ไก่ทอด",                      "100 ก.",            290, 24.0, 12.0, 17.0),
    ("กับข้าว",     "หมูปิ้ง",                     "1 ไม้",             90,  7.0,  3.0,  5.0),
    ("กับข้าว",     "หมูทอดกระเทียม",              "100 ก.",            290, 24.0, 4.0,  20.0),
    ("กับข้าว",     "ปลาทูทอด",                    "1 ตัว",             160, 20.0, 0.0,  9.0),
    ("กับข้าว",     "แซลมอนย่าง",                  "100 ก.",            210, 23.0, 0.0,  13.0),
    ("กับข้าว",     "กุ้งเผา",                     "100 ก.",            99,  24.0, 0.0,  0.3),
    ("กับข้าว",     "ไข่ต้ม",                      "1 ฟอง",             78,  6.3,  0.6,  5.3),
    ("กับข้าว",     "ไข่ดาว",                      "1 ฟอง",             120, 6.5,  0.5,  10.0),
    ("กับข้าว",     "ไข่เจียว",                    "1 ฟอง",             160, 7.0,  1.0,  14.0),
    ("กับข้าว",     "ต้มยำกุ้งน้ำใส",              "1 ถ้วย",            90,  12.0, 6.0,  1.5),
    ("กับข้าว",     "แกงเขียวหวานไก่",             "1 ถ้วย",            240, 14.0, 10.0, 16.0),
    ("กับข้าว",     "แกงจืดเต้าหู้หมูสับ",         "1 ถ้วย",            120, 10.0, 6.0,  6.0),
    ("กับข้าว",     "ผัดผักรวมมิตร",               "1 จาน",             130, 4.0,  12.0, 8.0),
    ("กับข้าว",     "ส้มตำไทย",                    "1 จาน",             120, 4.0,  22.0, 2.0),
    ("กับข้าว",     "ลาบหมู",                      "1 จาน",             230, 20.0, 8.0,  13.0),

    ("ผัก/ผลไม้",   "กล้วยหอม",                    "1 ผล",              105, 1.3,  27.0, 0.4),
    ("ผัก/ผลไม้",   "ส้ม",                         "1 ผล",              62,  1.2,  15.0, 0.2),
    ("ผัก/ผลไม้",   "แอปเปิล",                     "1 ผล",              95,  0.5,  25.0, 0.3),
    ("ผัก/ผลไม้",   "มะม่วงสุก",                   "1 ผล",              200, 1.4,  50.0, 0.8),
    ("ผัก/ผลไม้",   "แตงโม",                       "1 ถ้วย",            46,  0.9,  11.5, 0.2),
    ("ผัก/ผลไม้",   "ฝรั่ง",                       "1 ผล",              112, 4.2,  24.0, 1.6),
    ("ผัก/ผลไม้",   "สลัดผักน้ำใส",                "1 จาน",             120, 5.0,  12.0, 6.0),

    ("ของว่าง",     "ข้าวเหนียวมะม่วง",            "1 จาน",             400, 5.0,  75.0, 10.0),
    ("ของว่าง",     "โดนัทเคลือบน้ำตาล",           "1 ชิ้น",            250, 3.0,  31.0, 13.0),
    ("ของว่าง",     "เค้กช็อกโกแลต",               "1 ชิ้น",            350, 5.0,  45.0, 17.0),
    ("ของว่าง",     "มันฝรั่งทอดกรอบ",             "1 ถุงเล็ก",         150, 2.0,  15.0, 10.0),
    ("ของว่าง",     "ป็อปคอร์น",                   "1 ถ้วย",            90,  2.0,  12.0, 4.0),
    ("ของว่าง",     "ขนมปังปิ้งเนยน้ำตาล",         "1 แผ่น",            220, 4.0,  28.0, 10.0),
    ("ของว่าง",     "โยเกิร์ตรสธรรมชาติ",          "1 ถ้วย",            110, 9.0,  12.0, 3.0),
    ("ของว่าง",     "อัลมอนด์",                    "20 เม็ด",           140, 5.0,  5.0,  12.0),

    ("เครื่องดื่ม", "น้ำเปล่า",                    "1 แก้ว",            0,   0.0,  0.0,  0.0),
    ("เครื่องดื่ม", "อเมริกาโน่ไม่หวาน",           "1 แก้ว",            5,   0.3,  1.0,  0.0),
    ("เครื่องดื่ม", "ชาเย็น",                      "1 แก้ว",            180, 3.0,  30.0, 6.0),
    ("เครื่องดื่ม", "กาแฟเย็น",                    "1 แก้ว",            220, 4.0,  33.0, 8.0),
    ("เครื่องดื่ม", "ชานมไข่มุก",                  "1 แก้ว",            340, 4.0,  60.0, 9.0),
    ("เครื่องดื่ม", "นมสด",                        "1 กล่อง 200 มล.",   130, 6.6,  9.6,  7.0),
    ("เครื่องดื่ม", "นมถั่วเหลือง",                "1 กล่อง",           110, 6.0,  14.0, 3.5),
    ("เครื่องดื่ม", "น้ำอัดลม",                    "1 กระป๋อง",         140, 0.0,  39.0, 0.0),
    ("เครื่องดื่ม", "เบียร์",                      "1 กระป๋อง",         150, 1.6,  13.0, 0.0),
]

FOOD_CATS = []
for _f in FOODS:
    if _f[0] not in FOOD_CATS:
        FOOD_CATS.append(_f[0])

MEAL_TYPES = [
    ("breakfast", "มื้อเช้า", "🌅"),
    ("lunch", "มื้อกลางวัน", "🍚"),
    ("dinner", "มื้อเย็น", "🌙"),
    ("snack", "ของว่าง / เครื่องดื่ม", "🍩"),
]

# กิจกรรม + ค่า MET (ใช้ประมาณแคลอรี่ให้ ถ้าผู้ใช้ไม่ได้กรอกค่าจากนาฬิกา)
ACTIVITIES = [
    ("เดิน (ปกติ)", 3.5),
    ("เดินเร็ว", 4.8),
    ("วิ่งจ๊อกกิ้ง", 7.0),
    ("วิ่ง (10 กม./ชม.)", 10.0),
    ("ปั่นจักรยาน", 7.5),
    ("ว่ายน้ำ", 8.0),
    ("เวทเทรนนิ่ง / ฟิตเนส", 5.0),
    ("โยคะ", 3.0),
    ("แบดมินตัน", 5.5),
    ("ฟุตบอล", 8.0),
    ("ทำงานบ้าน", 3.0),
    ("อื่น ๆ", 4.0),
]
ACT_MET = {n: m for n, m in ACTIVITIES}

ACTIVITY_FACTORS = [
    (1.2,   "นั่งทำงานเป็นหลัก ไม่ค่อยออกกำลังกาย"),
    (1.375, "ออกกำลังกายเบา 1-3 วัน/สัปดาห์"),
    (1.55,  "ออกกำลังกายปานกลาง 3-5 วัน/สัปดาห์"),
    (1.725, "ออกกำลังกายหนัก 6-7 วัน/สัปดาห์"),
    (1.9,   "นักกีฬา / ใช้แรงงานหนัก"),
]

GOALS = [
    ("lose", "ลดน้ำหนัก (-500 kcal)", -500),
    ("keep", "คงน้ำหนัก", 0),
    ("gain", "เพิ่มน้ำหนัก (+300 kcal)", 300),
]
GOAL_ADJ = {k: v for k, _, v in GOALS}

WEEKDAY_TH = ["จ", "อ", "พ", "พฤ", "ศ", "ส", "อา"]


# --------------------------------------------------------------------------
# ฐานข้อมูล
# --------------------------------------------------------------------------
def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(DB_PATH)
        g.db.row_factory = sqlite3.Row
    return g.db


@app.teardown_appcontext
def close_db(exc):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db():
    db = sqlite3.connect(DB_PATH)
    db.executescript(
        """
        CREATE TABLE IF NOT EXISTS profile (
            id       INTEGER PRIMARY KEY CHECK (id = 1),
            name     TEXT    DEFAULT '',
            sex      TEXT    DEFAULT 'male',
            age      INTEGER DEFAULT 30,
            weight   REAL    DEFAULT 65,
            height   REAL    DEFAULT 170,
            factor   REAL    DEFAULT 1.375,
            goal     TEXT    DEFAULT 'keep'
        );
        CREATE TABLE IF NOT EXISTS meal (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            log_date   TEXT NOT NULL,
            meal_type  TEXT NOT NULL,
            name       TEXT NOT NULL,
            unit       TEXT DEFAULT '',
            qty        REAL DEFAULT 1,
            kcal       REAL DEFAULT 0,
            protein    REAL DEFAULT 0,
            carb       REAL DEFAULT 0,
            fat        REAL DEFAULT 0,
            created_at TEXT
        );
        CREATE TABLE IF NOT EXISTS activity (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            log_date   TEXT NOT NULL,
            name       TEXT NOT NULL,
            minutes    REAL DEFAULT 0,
            steps      INTEGER DEFAULT 0,
            kcal       REAL DEFAULT 0,
            note       TEXT DEFAULT '',
            created_at TEXT
        );
        CREATE INDEX IF NOT EXISTS idx_meal_date ON meal (log_date);
        CREATE INDEX IF NOT EXISTS idx_act_date ON activity (log_date);
        """
    )
    db.execute("INSERT OR IGNORE INTO profile (id) VALUES (1)")
    db.commit()
    db.close()


def get_profile():
    return dict(get_db().execute("SELECT * FROM profile WHERE id = 1").fetchone())


# --------------------------------------------------------------------------
# สูตรคำนวณพลังงาน
# --------------------------------------------------------------------------
def calc_bmr(p):
    """BMR ด้วยสูตร Mifflin-St Jeor"""
    base = 10 * p["weight"] + 6.25 * p["height"] - 5 * p["age"]
    return base + 5 if p["sex"] == "male" else base - 161


def energy_summary(p, meals, acts):
    intake = sum(m["kcal"] for m in meals)
    burned_act = sum(a["kcal"] for a in acts)
    bmr = calc_bmr(p)
    tdee = bmr * p["factor"]
    target = tdee + GOAL_ADJ.get(p["goal"], 0)
    burned_total = bmr + burned_act
    return {
        "intake": intake,
        "burned_act": burned_act,
        "burned_total": burned_total,
        "steps": sum((a["steps"] or 0) for a in acts),
        "minutes": sum((a["minutes"] or 0) for a in acts),
        "bmr": bmr,
        "tdee": tdee,
        "target": target,
        "net": intake - burned_total,
        "left": target - intake,
        "pct": min(100.0, intake / target * 100.0) if target > 0 else 0.0,
        "protein": sum(m["protein"] for m in meals),
        "carb": sum(m["carb"] for m in meals),
        "fat": sum(m["fat"] for m in meals),
    }


def fnum(v, default=0.0):
    try:
        return float(str(v).strip())
    except (TypeError, ValueError, AttributeError):
        return default


def parse_date(s):
    try:
        return datetime.strptime(s, "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return date.today()


# --------------------------------------------------------------------------
# Routes
# --------------------------------------------------------------------------
@app.route("/")
def index():
    d = parse_date(request.args.get("d"))
    ds = d.isoformat()
    db = get_db()
    p = get_profile()

    meals = [dict(r) for r in db.execute(
        "SELECT * FROM meal WHERE log_date = ? ORDER BY id", (ds,))]
    acts = [dict(r) for r in db.execute(
        "SELECT * FROM activity WHERE log_date = ? ORDER BY id", (ds,))]

    by_meal = {k: [] for k, _, _ in MEAL_TYPES}
    for m in meals:
        by_meal.setdefault(m["meal_type"], []).append(m)

    s = energy_summary(p, meals, acts)

    # ข้อมูลย้อนหลัง 7 วัน สำหรับกราฟ
    history = []
    for i in range(6, -1, -1):
        day = d - timedelta(days=i)
        k = day.isoformat()
        inn = db.execute(
            "SELECT COALESCE(SUM(kcal), 0) AS v FROM meal WHERE log_date = ?", (k,)
        ).fetchone()["v"]
        out = db.execute(
            "SELECT COALESCE(SUM(kcal), 0) AS v FROM activity WHERE log_date = ?", (k,)
        ).fetchone()["v"]
        history.append({
            "date": k,
            "label": WEEKDAY_TH[day.weekday()],
            "day": day.day,
            "intake": inn,
            "burn": out + s["bmr"],
            "is_current": k == ds,
        })
    hmax = max([h["intake"] for h in history] + [h["burn"] for h in history] + [1])

    return render_template_string(
        PAGE,
        p=p, ds=ds, d=d,
        today=date.today().isoformat(),
        prev_d=(d - timedelta(days=1)).isoformat(),
        next_d=(d + timedelta(days=1)).isoformat(),
        date_th=f"{d.day} {THAI_MONTHS[d.month - 1]} {d.year + 543}",
        meal_types=MEAL_TYPES, by_meal=by_meal,
        acts=acts, s=s,
        foods=FOODS, food_cats=FOOD_CATS,
        activities=ACTIVITIES,
        factors=ACTIVITY_FACTORS, goals=GOALS,
        history=history, hmax=hmax,
    )


@app.post("/profile")
def save_profile():
    f = request.form
    db = get_db()
    db.execute(
        "UPDATE profile SET name=?, sex=?, age=?, weight=?, height=?, factor=?, goal=? WHERE id = 1",
        (
            f.get("name", "").strip(),
            "female" if f.get("sex") == "female" else "male",
            int(fnum(f.get("age"), 30)),
            max(1.0, fnum(f.get("weight"), 65)),
            max(1.0, fnum(f.get("height"), 170)),
            fnum(f.get("factor"), 1.375),
            f.get("goal", "keep"),
        ),
    )
    db.commit()
    return redirect(url_for("index", d=f.get("d")))


@app.post("/meal/add")
def add_meal():
    f = request.form
    ds = f.get("d") or date.today().isoformat()
    qty = max(0.0, fnum(f.get("qty"), 1))
    key = f.get("food_key", "custom")

    if key == "custom":
        name = f.get("c_name", "").strip() or "อาหารอื่น ๆ"
        unit = f.get("c_unit", "").strip() or "1 หน่วย"
        kcal = fnum(f.get("c_kcal"))
        pro, carb, fat = fnum(f.get("c_protein")), fnum(f.get("c_carb")), fnum(f.get("c_fat"))
    else:
        try:
            _, name, unit, kcal, pro, carb, fat = FOODS[int(key)]
        except (ValueError, IndexError):
            return redirect(url_for("index", d=ds))

    db = get_db()
    db.execute(
        """INSERT INTO meal
           (log_date, meal_type, name, unit, qty, kcal, protein, carb, fat, created_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (ds, f.get("meal_type", "lunch"), name, unit, qty,
         kcal * qty, pro * qty, carb * qty, fat * qty,
         datetime.now().strftime("%H:%M")),
    )
    db.commit()
    return redirect(url_for("index", d=ds) + "#meals")


@app.post("/meal/<int:mid>/delete")
def del_meal(mid):
    db = get_db()
    db.execute("DELETE FROM meal WHERE id = ?", (mid,))
    db.commit()
    return redirect(url_for("index", d=request.form.get("d")) + "#meals")


@app.post("/activity/add")
def add_activity():
    f = request.form
    ds = f.get("d") or date.today().isoformat()
    p = get_profile()
    name = f.get("name", "อื่น ๆ")
    minutes = max(0.0, fnum(f.get("minutes")))
    steps = int(fnum(f.get("steps")))
    kcal = fnum(f.get("kcal"))

    # ถ้าไม่ได้กรอกแคลอรี่จากนาฬิกา -> ประมาณจากค่า MET หรือจำนวนก้าว
    if kcal <= 0:
        if minutes > 0:
            kcal = ACT_MET.get(name, 4.0) * p["weight"] * (minutes / 60.0)
        elif steps > 0:
            kcal = steps * 0.0005 * p["weight"]

    db = get_db()
    db.execute(
        """INSERT INTO activity (log_date, name, minutes, steps, kcal, note, created_at)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        (ds, name, minutes, steps, round(kcal, 1),
         f.get("note", "").strip(), datetime.now().strftime("%H:%M")),
    )
    db.commit()
    return redirect(url_for("index", d=ds) + "#watch")


@app.post("/activity/<int:aid>/delete")
def del_activity(aid):
    db = get_db()
    db.execute("DELETE FROM activity WHERE id = ?", (aid,))
    db.commit()
    return redirect(url_for("index", d=request.form.get("d")) + "#watch")


THAI_MONTHS = ["ม.ค.", "ก.พ.", "มี.ค.", "เม.ย.", "พ.ค.", "มิ.ย.",
               "ก.ค.", "ส.ค.", "ก.ย.", "ต.ค.", "พ.ย.", "ธ.ค."]


@app.template_filter("k")
def fmt_k(v):
    return f"{v:,.0f}"


@app.template_filter("g1")
def fmt_g1(v):
    return f"{v:,.1f}"


# --------------------------------------------------------------------------
# หน้าเว็บ (Tailwind CSS)
# --------------------------------------------------------------------------
PAGE = r"""<!DOCTYPE html>
<html lang="th">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>CalKal</title>
<link rel="manifest" href="/manifest.webmanifest">
<meta name="theme-color" content="#059669">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-title" content="CalKal">
<link rel="apple-touch-icon" href="/static/apple-touch-icon.png">
<link rel="icon" href="/static/icon-192.png">
<link rel="stylesheet" href="/static/app.css">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Noto+Sans+Thai:wght@300;400;500;600;700&display=swap" rel="stylesheet">
<style>
  body { font-family: 'Noto Sans Thai', ui-sans-serif, system-ui; }
  input[type=number]::-webkit-outer-spin-button,
  input[type=number]::-webkit-inner-spin-button { -webkit-appearance: none; margin: 0; }
  input[type=number] { -moz-appearance: textfield; }
  .fld { width: 100%; border-radius: 0.75rem; border: 1px solid #e2e8f0; background: #fff;
         padding: 0.5rem 0.75rem; font-size: 0.875rem; outline: none; }
  .fld:focus { border-color: #10b981; box-shadow: 0 0 0 3px rgba(16,185,129,.15); }
  .lbl { display: block; font-size: 0.75rem; font-weight: 500; color: #64748b; margin-bottom: 0.25rem; }
  .card { background: #fff; border: 1px solid #e2e8f0; border-radius: 1rem; box-shadow: 0 1px 2px rgba(15,23,42,.04); }
</style>
</head>
<body class="bg-slate-100 text-slate-800">

<!-- ======================= HEADER ======================= -->
<header class="bg-gradient-to-r from-emerald-600 to-teal-500 text-white shadow-lg">
  <div class="max-w-6xl mx-auto px-4 py-5 flex flex-wrap items-center justify-between gap-4">
    <div>
      <h1 class="text-2xl font-bold flex items-center gap-2">🔥 ระบบคำนวณพลังงานรายวัน</h1>
      <p class="text-emerald-50 text-sm mt-1">บันทึกอาหารแต่ละมื้อ + พลังงานที่ใช้จากนาฬิกา แล้วดูสมดุลแคลอรี่ของคุณ</p>
    </div>
    <div class="flex items-center gap-2 bg-white/15 rounded-xl p-1.5 backdrop-blur">
      <a href="/?d={{ prev_d }}" class="px-3 py-1.5 rounded-lg hover:bg-white/20 text-lg leading-none">‹</a>
      <form method="get" action="/" class="flex items-center gap-2">
        <input type="date" name="d" value="{{ ds }}" onchange="this.form.submit()"
               class="bg-white/90 text-slate-800 rounded-lg px-2 py-1.5 text-sm font-medium">
      </form>
      <a href="/?d={{ next_d }}" class="px-3 py-1.5 rounded-lg hover:bg-white/20 text-lg leading-none">›</a>
      <a href="/?d={{ today }}" class="px-3 py-1.5 rounded-lg bg-white/20 hover:bg-white/30 text-xs font-medium">วันนี้</a>
    </div>
  </div>
</header>

<main class="max-w-6xl mx-auto px-4 py-6 space-y-6">

  <p class="text-sm text-slate-500">
    ข้อมูลของวันที่ <span class="font-semibold text-slate-700">{{ date_th }}</span>
    {% if p.name %}· <span class="font-semibold text-slate-700">{{ p.name }}</span>{% endif %}
  </p>

  <!-- ======================= สรุปพลังงาน ======================= -->
  <section class="card p-5">
    <div class="grid md:grid-cols-[auto_1fr] gap-6 items-center">

      <!-- วงแหวนสรุป -->
      <div class="flex justify-center">
        <div class="relative w-44 h-44">
          <svg viewBox="0 0 120 120" class="w-44 h-44 -rotate-90">
            <circle cx="60" cy="60" r="52" fill="none" stroke="#e2e8f0" stroke-width="12"></circle>
            <circle cx="60" cy="60" r="52" fill="none" stroke-width="12" stroke-linecap="round"
                    stroke="{% if s.left < 0 %}#ef4444{% else %}#10b981{% endif %}"
                    stroke-dasharray="326.7"
                    stroke-dashoffset="{{ 326.7 - (326.7 * s.pct / 100) }}"></circle>
          </svg>
          <div class="absolute inset-0 flex flex-col items-center justify-center">
            <span class="text-3xl font-bold {% if s.left < 0 %}text-red-500{% else %}text-emerald-600{% endif %}">{{ s.left|abs|k }}</span>
            <span class="text-xs text-slate-500">kcal {% if s.left < 0 %}เกินเป้าหมาย{% else %}กินได้อีก{% endif %}</span>
            <span class="text-[11px] text-slate-400 mt-1">เป้าหมาย {{ s.target|k }} kcal</span>
          </div>
        </div>
      </div>

      <!-- ตัวเลขสรุป -->
      <div class="grid grid-cols-2 lg:grid-cols-4 gap-3">
        <div class="rounded-xl bg-amber-50 border border-amber-100 p-4">
          <p class="text-xs text-amber-700 font-medium">🍽️ พลังงานที่ได้รับ</p>
          <p class="text-2xl font-bold text-amber-600 mt-1">{{ s.intake|k }}</p>
          <p class="text-[11px] text-amber-700/70">kcal จากอาหาร</p>
        </div>
        <div class="rounded-xl bg-sky-50 border border-sky-100 p-4">
          <p class="text-xs text-sky-700 font-medium">⌚ เผาผลาญจากกิจกรรม</p>
          <p class="text-2xl font-bold text-sky-600 mt-1">{{ s.burned_act|k }}</p>
          <p class="text-[11px] text-sky-700/70">{{ s.steps|k }} ก้าว · {{ s.minutes|k }} นาที</p>
        </div>
        <div class="rounded-xl bg-violet-50 border border-violet-100 p-4">
          <p class="text-xs text-violet-700 font-medium">🛌 เผาผลาญรวม (BMR + กิจกรรม)</p>
          <p class="text-2xl font-bold text-violet-600 mt-1">{{ s.burned_total|k }}</p>
          <p class="text-[11px] text-violet-700/70">BMR {{ s.bmr|k }} kcal</p>
        </div>
        <div class="rounded-xl {% if s.net > 0 %}bg-rose-50 border-rose-100{% else %}bg-emerald-50 border-emerald-100{% endif %} border p-4">
          <p class="text-xs font-medium {% if s.net > 0 %}text-rose-700{% else %}text-emerald-700{% endif %}">⚖️ สมดุลพลังงาน</p>
          <p class="text-2xl font-bold mt-1 {% if s.net > 0 %}text-rose-600{% else %}text-emerald-600{% endif %}">
            {% if s.net > 0 %}+{% endif %}{{ s.net|k }}
          </p>
          <p class="text-[11px] {% if s.net > 0 %}text-rose-700/70{% else %}text-emerald-700/70{% endif %}">
            {% if s.net > 0 %}พลังงานเกิน{% else %}พลังงานขาด (ลดน้ำหนัก){% endif %}
          </p>
        </div>

        <!-- แถบความคืบหน้า + สารอาหาร -->
        <div class="col-span-2 lg:col-span-4 space-y-3">
          <div>
            <div class="flex justify-between text-xs text-slate-500 mb-1">
              <span>ความคืบหน้าเทียบเป้าหมาย</span>
              <span class="font-semibold text-slate-700">{{ s.intake|k }} / {{ s.target|k }} kcal</span>
            </div>
            <div class="h-3 w-full bg-slate-200 rounded-full overflow-hidden">
              <div class="h-full rounded-full {% if s.left < 0 %}bg-red-500{% else %}bg-emerald-500{% endif %}"
                   style="width: {{ s.pct }}%"></div>
            </div>
          </div>
          <div class="grid grid-cols-3 gap-3">
            <div class="rounded-lg bg-slate-50 border border-slate-200 px-3 py-2 text-center">
              <p class="text-[11px] text-slate-500">โปรตีน</p>
              <p class="font-semibold text-rose-500">{{ s.protein|g1 }} ก.</p>
            </div>
            <div class="rounded-lg bg-slate-50 border border-slate-200 px-3 py-2 text-center">
              <p class="text-[11px] text-slate-500">คาร์โบไฮเดรต</p>
              <p class="font-semibold text-amber-500">{{ s.carb|g1 }} ก.</p>
            </div>
            <div class="rounded-lg bg-slate-50 border border-slate-200 px-3 py-2 text-center">
              <p class="text-[11px] text-slate-500">ไขมัน</p>
              <p class="font-semibold text-sky-500">{{ s.fat|g1 }} ก.</p>
            </div>
          </div>
        </div>
      </div>
    </div>
  </section>

  <div class="grid lg:grid-cols-3 gap-6 items-start">

    <!-- ======================= คอลัมน์ซ้าย ======================= -->
    <div class="space-y-6">

      <!-- โปรไฟล์ -->
      <section class="card p-5">
        <h2 class="font-bold text-slate-700 mb-3 flex items-center gap-2">👤 ข้อมูลส่วนตัว</h2>
        <form method="post" action="/profile" class="space-y-3">
          <input type="hidden" name="d" value="{{ ds }}">
          <div>
            <label class="lbl">ชื่อ</label>
            <input class="fld" name="name" value="{{ p.name }}" placeholder="ชื่อของคุณ">
          </div>
          <div class="grid grid-cols-2 gap-3">
            <div>
              <label class="lbl">เพศ</label>
              <select class="fld" name="sex">
                <option value="male" {% if p.sex == 'male' %}selected{% endif %}>ชาย</option>
                <option value="female" {% if p.sex == 'female' %}selected{% endif %}>หญิง</option>
              </select>
            </div>
            <div>
              <label class="lbl">อายุ (ปี)</label>
              <input class="fld" type="number" name="age" min="1" max="120" value="{{ p.age }}">
            </div>
            <div>
              <label class="lbl">น้ำหนัก (กก.)</label>
              <input class="fld" type="number" step="0.1" name="weight" value="{{ p.weight }}">
            </div>
            <div>
              <label class="lbl">ส่วนสูง (ซม.)</label>
              <input class="fld" type="number" step="0.1" name="height" value="{{ p.height }}">
            </div>
          </div>
          <div>
            <label class="lbl">ระดับกิจกรรมประจำวัน</label>
            <select class="fld" name="factor">
              {% for v, txt in factors %}
              <option value="{{ v }}" {% if p.factor == v %}selected{% endif %}>{{ txt }}</option>
              {% endfor %}
            </select>
          </div>
          <div>
            <label class="lbl">เป้าหมาย</label>
            <select class="fld" name="goal">
              {% for key, txt, adj in goals %}
              <option value="{{ key }}" {% if p.goal == key %}selected{% endif %}>{{ txt }}</option>
              {% endfor %}
            </select>
          </div>
          <button class="w-full bg-slate-800 hover:bg-slate-900 text-white rounded-xl py-2.5 text-sm font-semibold">
            บันทึกข้อมูล
          </button>
          <div class="text-xs text-slate-500 bg-slate-50 rounded-lg p-3 leading-relaxed">
            BMR = <span class="font-semibold text-slate-700">{{ s.bmr|k }}</span> kcal ·
            TDEE = <span class="font-semibold text-slate-700">{{ s.tdee|k }}</span> kcal<br>
            เป้าหมายพลังงานต่อวัน = <span class="font-semibold text-emerald-600">{{ s.target|k }}</span> kcal
          </div>
        </form>
      </section>

      <!-- นาฬิกา / กิจกรรม -->
      <section id="watch" class="card p-5">
        <h2 class="font-bold text-slate-700 mb-1 flex items-center gap-2">⌚ พลังงานที่ใช้ (จากนาฬิกา)</h2>
        <p class="text-xs text-slate-500 mb-3">กรอกค่าแคลอรี่จากสมาร์ตวอตช์ได้เลย หรือเว้นว่างไว้ให้ระบบประมาณจากเวลา/จำนวนก้าว</p>

        <form method="post" action="/activity/add" class="space-y-3">
          <input type="hidden" name="d" value="{{ ds }}">
          <div>
            <label class="lbl">ประเภทกิจกรรม</label>
            <select class="fld" name="name">
              {% for name, met in activities %}
              <option value="{{ name }}">{{ name }}</option>
              {% endfor %}
            </select>
          </div>
          <div class="grid grid-cols-2 gap-3">
            <div>
              <label class="lbl">เวลา (นาที)</label>
              <input class="fld" type="number" step="1" min="0" name="minutes" placeholder="เช่น 45">
            </div>
            <div>
              <label class="lbl">จำนวนก้าว</label>
              <input class="fld" type="number" step="1" min="0" name="steps" placeholder="เช่น 8500">
            </div>
          </div>
          <div>
            <label class="lbl">แคลอรี่ที่เผาผลาญจากนาฬิกา (kcal)</label>
            <input class="fld" type="number" step="1" min="0" name="kcal" placeholder="เว้นว่าง = คำนวณให้อัตโนมัติ">
          </div>
          <div>
            <label class="lbl">บันทึกเพิ่มเติม</label>
            <input class="fld" name="note" placeholder="เช่น วิ่งสวนสาธารณะ">
          </div>
          <button class="w-full bg-sky-600 hover:bg-sky-700 text-white rounded-xl py-2.5 text-sm font-semibold">
            + เพิ่มการใช้พลังงาน
          </button>
        </form>

        <div class="mt-4 space-y-2">
          {% if not acts %}
            <p class="text-sm text-slate-400 text-center py-4">ยังไม่มีข้อมูลกิจกรรมของวันนี้</p>
          {% endif %}
          {% for a in acts %}
          <div class="flex items-center justify-between gap-2 rounded-xl border border-slate-200 px-3 py-2">
            <div class="min-w-0">
              <p class="text-sm font-medium text-slate-700 truncate">{{ a.name }}</p>
              <p class="text-[11px] text-slate-500">
                {% if a.minutes %}{{ a.minutes|k }} นาที{% endif %}
                {% if a.steps %}· {{ a.steps|k }} ก้าว{% endif %}
                {% if a.note %}· {{ a.note }}{% endif %}
                · {{ a.created_at }}
              </p>
            </div>
            <div class="flex items-center gap-2 shrink-0">
              <span class="text-sm font-bold text-sky-600">-{{ a.kcal|k }}</span>
              <form method="post" action="/activity/{{ a.id }}/delete">
                <input type="hidden" name="d" value="{{ ds }}">
                <button class="text-slate-300 hover:text-red-500 text-lg leading-none" title="ลบ">×</button>
              </form>
            </div>
          </div>
          {% endfor %}
        </div>
      </section>
    </div>

    <!-- ======================= คอลัมน์ขวา : อาหาร ======================= -->
    <div class="lg:col-span-2 space-y-6" id="meals">

      <section class="card p-5">
        <h2 class="font-bold text-slate-700 mb-3 flex items-center gap-2">🍽️ เพิ่มรายการอาหาร</h2>
        <form method="post" action="/meal/add" class="space-y-3">
          <input type="hidden" name="d" value="{{ ds }}">
          <div class="grid md:grid-cols-4 gap-3">
            <div>
              <label class="lbl">มื้ออาหาร</label>
              <select class="fld" name="meal_type">
                {% for key, label, icon in meal_types %}
                <option value="{{ key }}">{{ icon }} {{ label }}</option>
                {% endfor %}
              </select>
            </div>
            <div class="md:col-span-2">
              <label class="lbl">รายการอาหาร</label>
              <select class="fld" name="food_key" id="foodSelect" onchange="onFoodChange()">
                {% for cat in food_cats %}
                <optgroup label="{{ cat }}">
                  {% for i in range(foods|length) %}{% if foods[i][0] == cat %}
                  <option value="{{ i }}" data-kcal="{{ foods[i][3] }}">{{ foods[i][1] }} — {{ foods[i][3] }} kcal / {{ foods[i][2] }}</option>
                  {% endif %}{% endfor %}
                </optgroup>
                {% endfor %}
                <option value="custom">➕ กรอกเอง (ไม่มีในรายการ)</option>
              </select>
            </div>
            <div>
              <label class="lbl">จำนวน (เสิร์ฟ)</label>
              <input class="fld" type="number" step="0.25" min="0" value="1" name="qty" id="qty" oninput="updatePreview()">
            </div>
          </div>

          <!-- ช่องกรอกเอง -->
          <div id="customBox" class="hidden grid md:grid-cols-5 gap-3 bg-slate-50 rounded-xl p-3 border border-slate-200">
            <div class="md:col-span-2">
              <label class="lbl">ชื่ออาหาร</label>
              <input class="fld" name="c_name" placeholder="เช่น ข้าวหมูแดง">
            </div>
            <div>
              <label class="lbl">พลังงาน (kcal)</label>
              <input class="fld" type="number" step="1" min="0" name="c_kcal" id="cKcal" value="0" oninput="updatePreview()">
            </div>
            <div>
              <label class="lbl">โปรตีน (ก.)</label>
              <input class="fld" type="number" step="0.1" min="0" name="c_protein" value="0">
            </div>
            <div class="grid grid-cols-2 gap-2">
              <div>
                <label class="lbl">คาร์บ (ก.)</label>
                <input class="fld" type="number" step="0.1" min="0" name="c_carb" value="0">
              </div>
              <div>
                <label class="lbl">ไขมัน (ก.)</label>
                <input class="fld" type="number" step="0.1" min="0" name="c_fat" value="0">
              </div>
            </div>
            <div class="md:col-span-5">
              <label class="lbl">หน่วยเสิร์ฟ</label>
              <input class="fld" name="c_unit" placeholder="เช่น 1 จาน">
            </div>
          </div>

          <div class="flex flex-wrap items-center justify-between gap-3">
            <p class="text-sm text-slate-500">
              รวมรายการนี้ <span id="preview" class="text-lg font-bold text-emerald-600">0</span> kcal
            </p>
            <button class="bg-emerald-600 hover:bg-emerald-700 text-white rounded-xl px-6 py-2.5 text-sm font-semibold">
              + เพิ่มลงในมื้ออาหาร
            </button>
          </div>
        </form>
      </section>

      <!-- รายการอาหารแยกตามมื้อ -->
      <div class="grid md:grid-cols-2 gap-6">
        {% for key, label, icon in meal_types %}
        {% set items = by_meal.get(key, []) %}
        {% set total = items|sum(attribute='kcal') %}
        <section class="card p-5">
          <div class="flex items-center justify-between mb-3">
            <h3 class="font-bold text-slate-700">{{ icon }} {{ label }}</h3>
            <span class="text-sm font-bold text-emerald-600">{{ total|k }} kcal</span>
          </div>
          {% if not items %}
            <p class="text-sm text-slate-400 text-center py-6 border border-dashed border-slate-200 rounded-xl">
              ยังไม่มีรายการอาหาร
            </p>
          {% endif %}
          <ul class="divide-y divide-slate-100">
            {% for m in items %}
            <li class="py-2 flex items-center justify-between gap-2">
              <div class="min-w-0">
                <p class="text-sm font-medium text-slate-700 truncate">{{ m.name }}</p>
                <p class="text-[11px] text-slate-500">
                  {{ m.qty|g1 }} × {{ m.unit }} ·
                  P {{ m.protein|g1 }} / C {{ m.carb|g1 }} / F {{ m.fat|g1 }} ก.
                </p>
              </div>
              <div class="flex items-center gap-2 shrink-0">
                <span class="text-sm font-semibold text-amber-600">{{ m.kcal|k }}</span>
                <form method="post" action="/meal/{{ m.id }}/delete">
                  <input type="hidden" name="d" value="{{ ds }}">
                  <button class="text-slate-300 hover:text-red-500 text-lg leading-none" title="ลบ">×</button>
                </form>
              </div>
            </li>
            {% endfor %}
          </ul>
        </section>
        {% endfor %}
      </div>

      <!-- กราฟ 7 วัน -->
      <section class="card p-5">
        <div class="flex items-center justify-between mb-4">
          <h2 class="font-bold text-slate-700">📊 ย้อนหลัง 7 วัน</h2>
          <div class="flex items-center gap-3 text-xs text-slate-500">
            <span class="flex items-center gap-1"><span class="w-3 h-3 rounded bg-amber-400 inline-block"></span> ได้รับ</span>
            <span class="flex items-center gap-1"><span class="w-3 h-3 rounded bg-sky-400 inline-block"></span> เผาผลาญ</span>
          </div>
        </div>
        <div class="flex items-end justify-between gap-2 h-40 border-b border-slate-200 pb-1">
          {% for h in history %}
          <a href="/?d={{ h.date }}" class="flex-1 flex flex-col justify-end items-center gap-1 h-full group">
            <div class="flex items-end justify-center gap-1 w-full h-full">
              <div class="w-1/3 rounded-t bg-amber-400 group-hover:bg-amber-500 transition-all"
                   style="height: {{ (h.intake / hmax * 100)|round(1) }}%" title="ได้รับ {{ h.intake|k }} kcal"></div>
              <div class="w-1/3 rounded-t bg-sky-400 group-hover:bg-sky-500 transition-all"
                   style="height: {{ (h.burn / hmax * 100)|round(1) }}%" title="เผาผลาญ {{ h.burn|k }} kcal"></div>
            </div>
          </a>
          {% endfor %}
        </div>
        <div class="flex justify-between gap-2 mt-2">
          {% for h in history %}
          <div class="flex-1 text-center text-[11px] {% if h.is_current %}text-emerald-600 font-bold{% else %}text-slate-400{% endif %}">
            {{ h.label }} {{ h.day }}
          </div>
          {% endfor %}
        </div>
      </section>
    </div>
  </div>

  <p class="text-center text-xs text-slate-400 pb-6">
    ค่าพลังงานเป็นค่าประมาณเพื่อการติดตามเบื้องต้น ไม่ใช่คำแนะนำทางการแพทย์ ·
    BMR คำนวณด้วยสูตร Mifflin-St Jeor
  </p>
</main>

<script>
function onFoodChange() {
  var sel = document.getElementById('foodSelect');
  var box = document.getElementById('customBox');
  var isCustom = sel.value === 'custom';
  box.classList.toggle('hidden', !isCustom);
  box.classList.toggle('grid', isCustom);
  updatePreview();
}

function updatePreview() {
  var sel = document.getElementById('foodSelect');
  var qty = parseFloat(document.getElementById('qty').value) || 0;
  var kcal = 0;
  if (sel.value === 'custom') {
    kcal = parseFloat(document.getElementById('cKcal').value) || 0;
  } else {
    kcal = parseFloat(sel.options[sel.selectedIndex].dataset.kcal) || 0;
  }
  document.getElementById('preview').textContent = Math.round(kcal * qty).toLocaleString();
}

updatePreview();
</script>
{{ cw_snippet }}
</body>
</html>
"""


init_db()


if __name__ == "__main__":
    print("=" * 62)
    print("  ระบบคำนวณพลังงานรายวัน  ->  http://127.0.0.1:5001")
    print("  ฐานข้อมูล:", DB_PATH)
    print("=" * 62)
    app.run(debug=True, port=5001)
