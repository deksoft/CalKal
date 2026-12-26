// CalKal — ส่วนเซิร์ฟเวอร์สำหรับ Cloudflare Pages Functions + D1
// binding ที่ต้องตั้งใน Cloudflare:  D1 database ชื่อตัวแปร "DB"
// ตัวแปร (Variables/Secrets):        CHAT_PIN (จำเป็น), PUSH_TITLE, PUSH_BODY, PUSH_CONTACT (ไม่บังคับ)

export const IDLE_SECONDS = 5 * 60;
const MAX_TEXT = 4000;
const MAX_IMAGE = 1_500_000; // D1 เก็บได้ไม่เกิน ~2MB ต่อแถว
const PUSH_GAP = 8;          // วินาที: กันแจ้งเตือนรัว
const enc = new TextEncoder();
export const REACTIONS = ["👍", "❤️", "😂", "😢", "😮"];
export const STICKERS = ["hi", "love", "ok", "haha", "cry", "sleepy", "hungry", "sorry", "miss", "night", "angry", "yay"];

// ---------------------------------------------------------------- helpers
export function json(obj, status = 200, headers = {}) {
  return new Response(JSON.stringify(obj), {
    status,
    headers: { "content-type": "application/json; charset=utf-8", "cache-control": "no-store", ...headers },
  });
}
const now = () => Date.now() / 1000;

export function b64u(buf) {
  const a = buf instanceof Uint8Array ? buf : new Uint8Array(buf);
  let s = "";
  for (let i = 0; i < a.length; i++) s += String.fromCharCode(a[i]);
  return btoa(s).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}
export function unb64u(str) {
  let s = String(str).replace(/-/g, "+").replace(/_/g, "/");
  while (s.length % 4) s += "=";
  const r = atob(s), a = new Uint8Array(r.length);
  for (let i = 0; i < r.length; i++) a[i] = r.charCodeAt(i);
  return a;
}
function concat(...parts) {
  const len = parts.reduce((n, p) => n + p.length, 0);
  const out = new Uint8Array(len);
  let o = 0;
  for (const p of parts) { out.set(p, o); o += p.length; }
  return out;
}
const rid = (n = 18) => b64u(crypto.getRandomValues(new Uint8Array(n)));

function cookies(req) {
  const out = {};
  (req.headers.get("cookie") || "").split(/;\s*/).forEach((p) => {
    const i = p.indexOf("=");
    if (i > 0) out[p.slice(0, i)] = decodeURIComponent(p.slice(i + 1));
  });
  return out;
}
const cookie = (name, val, maxAge) =>
  `${name}=${val}; Path=/; HttpOnly; Secure; SameSite=Lax; Max-Age=${maxAge}`;

// ---------------------------------------------------------------- schema
let schemaReady = false;
const SCHEMA = [
  `CREATE TABLE IF NOT EXISTS msg (id INTEGER PRIMARY KEY AUTOINCREMENT, sender TEXT NOT NULL,
     kind TEXT NOT NULL, body TEXT NOT NULL DEFAULT '', img TEXT, created REAL NOT NULL,
     deleted INTEGER NOT NULL DEFAULT 0, deleted_at REAL)`,
  `DROP INDEX IF EXISTS msg_del`,
  `CREATE INDEX IF NOT EXISTS msg_delat ON msg (deleted_at)`,
  `CREATE TABLE IF NOT EXISTS img (id TEXT PRIMARY KEY, type TEXT NOT NULL, data BLOB NOT NULL, created REAL NOT NULL)`,
  `CREATE TABLE IF NOT EXISTS dev (id TEXT PRIMARY KEY, name TEXT NOT NULL DEFAULT '', created REAL NOT NULL)`,
  `CREATE TABLE IF NOT EXISTS sess (tok TEXT PRIMARY KEY, dev TEXT NOT NULL, last REAL NOT NULL)`,
  `CREATE TABLE IF NOT EXISTS peer (name TEXT PRIMARY KEY, last_read INTEGER NOT NULL DEFAULT 0, last_seen REAL NOT NULL DEFAULT 0)`,
  `CREATE TABLE IF NOT EXISTS push_sub (endpoint TEXT PRIMARY KEY, dev TEXT NOT NULL, sender TEXT NOT NULL,
     sub TEXT NOT NULL, created REAL NOT NULL)`,
  `CREATE TABLE IF NOT EXISTS fails (k TEXT PRIMARY KEY, n INTEGER NOT NULL DEFAULT 0, since REAL NOT NULL DEFAULT 0, until REAL NOT NULL DEFAULT 0)`,
  `CREATE TABLE IF NOT EXISTS kv (k TEXT PRIMARY KEY, v TEXT NOT NULL)`,
  `CREATE TABLE IF NOT EXISTS active (dev TEXT PRIMARY KEY, at REAL NOT NULL)`,
  `CREATE TABLE IF NOT EXISTS react (msg_id INTEGER NOT NULL, name TEXT NOT NULL, emoji TEXT NOT NULL,
     at REAL NOT NULL, PRIMARY KEY (msg_id, name))`,
  `CREATE INDEX IF NOT EXISTS react_at ON react (at)`,
];
const SCHEMA_VERSION = "4";
export async function ensureSchema(db) {
  if (schemaReady) return;
  try {
    const v = await db.prepare("SELECT v FROM kv WHERE k='schema'").first();
    if (v && v.v === SCHEMA_VERSION) { schemaReady = true; return; }
  } catch (_) { /* ตาราง kv ยังไม่มี */ }
  await db.batch(SCHEMA.map((s) => db.prepare(s)));
  // คอลัมน์ที่เพิ่มภายหลัง (ฐานข้อมูลเดิมยังไม่มี)
  const cols = (await db.prepare("SELECT name FROM pragma_table_info('msg')").all()).results.map((r) => r.name);
  if (!cols.includes("reply_to")) {
    try { await db.prepare("ALTER TABLE msg ADD COLUMN reply_to INTEGER").run(); } catch (_) { /* มีแล้ว */ }
  }
  await db.prepare("INSERT OR REPLACE INTO kv (k, v) VALUES ('schema', ?)").bind(SCHEMA_VERSION).run();
  schemaReady = true;
}

// ---------------------------------------------------------------- PIN + lockout
async function sha(s) { return new Uint8Array(await crypto.subtle.digest("SHA-256", enc.encode(s))); }
async function pinMatches(code, pin) {
  code = String(code || "").trim();
  pin = String(pin || "").trim();
  if (!pin || !code) return false;
  const [a, b] = await Promise.all([sha("ck:" + code), sha("ck:" + pin)]);
  let d = 0;
  for (let i = 0; i < a.length; i++) d |= a[i] ^ b[i];
  return d === 0;
}
// คืนจำนวนวินาทีที่ยังถูกล็อก (0 = ไม่ล็อก)
async function lockedOut(db, ip) {
  const r = await db.prepare("SELECT until FROM fails WHERE k IN (?, 'global')").bind("ip:" + ip).all();
  const left = Math.max(0, ...r.results.map((x) => x.until - now()));
  return Math.ceil(left);
}
async function recordFail(db, ip) {
  const t = now();
  const get = (k) => db.prepare("SELECT n, since, until FROM fails WHERE k=?").bind(k).first();
  const put = (k, n, since, until) =>
    db.prepare("INSERT OR REPLACE INTO fails (k, n, since, until) VALUES (?, ?, ?, ?)").bind(k, n, since, until).run();
  const ipRow = (await get("ip:" + ip)) || { n: 0, since: t, until: 0 };
  let n = ipRow.n + 1;
  if (n >= 5) await put("ip:" + ip, 0, t, t + 15 * 60);       // ผิด 5 ครั้ง -> ล็อก IP 15 นาที
  else await put("ip:" + ip, n, ipRow.since, ipRow.until);
  const g = (await get("global")) || { n: 0, since: t, until: 0 };
  let gn = t - g.since > 3600 ? 1 : g.n + 1;
  const since = t - g.since > 3600 ? t : g.since;
  if (gn >= 20) await put("global", 0, t, t + 3600);          // ผิดรวม 20/ชม. -> ล็อกทั้งระบบ 1 ชม.
  else await put("global", gn, since, g.until);
}

// ---------------------------------------------------------------- session
// คืน {dev, name} ถ้าปลดล็อกอยู่ ไม่งั้น null
export async function auth(ctx, { touch = true } = {}) {
  const db = ctx.env.DB;
  if (!db) return null;
  await ensureSchema(db);
  const tok = cookies(ctx.request).ck_s;
  if (!tok) return null;
  const row = await db
    .prepare("SELECT s.dev, s.last, d.name FROM sess s LEFT JOIN dev d ON d.id = s.dev WHERE s.tok=?")
    .bind(tok).first();
  const t = now();
  if (!row || t - row.last > IDLE_SECONDS) {
    if (row) await db.prepare("DELETE FROM sess WHERE tok=?").bind(tok).run();
    return null;
  }
  if (touch && t - row.last > 30) {
    await db.prepare("UPDATE sess SET last=? WHERE tok=?").bind(t, tok).run();
  }
  return { dev: row.dev, name: row.name || "", tok };
}

// ---------------------------------------------------------------- Web Push (VAPID + aes128gcm, RFC 8291/8292)
async function vapidKeys(db) {
  let row = await db.prepare("SELECT v FROM kv WHERE k='vapid'").first();
  if (!row) {
    const kp = await crypto.subtle.generateKey({ name: "ECDSA", namedCurve: "P-256" }, true, ["sign", "verify"]);
    const jwk = await crypto.subtle.exportKey("jwk", kp.privateKey);
    const pub = b64u(await crypto.subtle.exportKey("raw", kp.publicKey));
    await db.prepare("INSERT OR IGNORE INTO kv (k, v) VALUES ('vapid', ?)").bind(JSON.stringify({ pub, jwk })).run();
    row = await db.prepare("SELECT v FROM kv WHERE k='vapid'").first();
  }
  return JSON.parse(row.v);
}
async function hkdf(salt, ikm, info, len) {
  const key = await crypto.subtle.importKey("raw", ikm, "HKDF", false, ["deriveBits"]);
  return new Uint8Array(await crypto.subtle.deriveBits({ name: "HKDF", hash: "SHA-256", salt, info }, key, len * 8));
}
export async function encryptPush(sub, plaintext) {
  const uaPub = unb64u(sub.keys.p256dh);
  const authSecret = unb64u(sub.keys.auth);
  const uaKey = await crypto.subtle.importKey("raw", uaPub, { name: "ECDH", namedCurve: "P-256" }, false, []);
  const as = await crypto.subtle.generateKey({ name: "ECDH", namedCurve: "P-256" }, true, ["deriveBits"]);
  const asPub = new Uint8Array(await crypto.subtle.exportKey("raw", as.publicKey));
  const shared = new Uint8Array(await crypto.subtle.deriveBits({ name: "ECDH", public: uaKey }, as.privateKey, 256));
  const ikm = await hkdf(authSecret, shared, concat(enc.encode("WebPush: info\0"), uaPub, asPub), 32);
  const salt = crypto.getRandomValues(new Uint8Array(16));
  const cek = await hkdf(salt, ikm, enc.encode("Content-Encoding: aes128gcm\0"), 16);
  const nonce = await hkdf(salt, ikm, enc.encode("Content-Encoding: nonce\0"), 12);
  const key = await crypto.subtle.importKey("raw", cek, "AES-GCM", false, ["encrypt"]);
  const ct = new Uint8Array(await crypto.subtle.encrypt({ name: "AES-GCM", iv: nonce }, key,
    concat(enc.encode(plaintext), new Uint8Array([2]))));
  const head = new Uint8Array(21 + asPub.length);
  head.set(salt, 0);
  new DataView(head.buffer).setUint32(16, 4096);
  head[20] = asPub.length;
  head.set(asPub, 21);
  return concat(head, ct);
}
export async function vapidHeader(endpoint, vapid, contact) {
  const h = b64u(enc.encode(JSON.stringify({ typ: "JWT", alg: "ES256" })));
  const c = b64u(enc.encode(JSON.stringify({
    aud: new URL(endpoint).origin, exp: Math.floor(now()) + 12 * 3600, sub: contact,
  })));
  const key = await crypto.subtle.importKey("jwk", vapid.jwk, { name: "ECDSA", namedCurve: "P-256" }, false, ["sign"]);
  const sig = await crypto.subtle.sign({ name: "ECDSA", hash: "SHA-256" }, key, enc.encode(h + "." + c));
  return `vapid t=${h}.${c}.${b64u(sig)}, k=${vapid.pub}`;
}
async function notifyOthers(env, sender, origin) {
  const db = env.DB;
  const t = now();
  const last = await db.prepare("SELECT v FROM kv WHERE k=?").bind("push:" + sender).first();
  if (last && t - Number(last.v) < PUSH_GAP) return;
  await db.prepare("INSERT OR REPLACE INTO kv (k, v) VALUES (?, ?)").bind("push:" + sender, String(t)).run();
  // ข้ามเครื่องที่กำลังเปิดหน้าบันทึกอยู่บนจอ (ส่งสัญญาณมาภายใน 25 วินาที)
  const subs = (await db.prepare(
    `SELECT p.endpoint, p.sub, p.sender FROM push_sub p LEFT JOIN active a ON a.dev = p.dev
     WHERE p.sender <> ? AND (a.at IS NULL OR a.at < ?)`).bind(sender, t - 25).all()).results;
  // จำนวนบันทึกที่ผู้รับยังไม่ได้อ่าน -> ตัวเลขบนไอคอนแอป
  const unread = {};
  for (const name of new Set(subs.map((s) => s.sender))) {
    const r = await db.prepare(
      `SELECT COUNT(*) AS c FROM msg WHERE id > COALESCE((SELECT last_read FROM peer WHERE name=?), 0)
       AND +deleted=0 AND sender<>?`).bind(name, name).first();
    unread[name] = (r && r.c) || 0;
  }
  subs.forEach((s) => { s.badge = unread[s.sender] || 0; });
  await sendPush(env, subs, false, origin);
}

// ส่งแจ้งเตือนไปยังรายการ subscription; คืน status code ของแต่ละเครื่อง (0 = ส่งไม่ได้)
// แจ้งอีกฝ่ายเมื่อมีคนใส่ PIN เข้าหน้าบันทึก (ไม่เกิน 1 ครั้งต่อ 10 นาทีต่อคน, ข้ามเครื่องที่เปิดหน้าบันทึกอยู่)
const ENTER_GAP = 10 * 60;
async function notifyEnter(env, name, origin) {
  if (!name || env.PUSH_ENTER === "0") return;
  const db = env.DB;
  const t = now();
  const last = await db.prepare("SELECT v FROM kv WHERE k=?").bind("enter:" + name).first();
  if (last && t - Number(last.v) < ENTER_GAP) return;
  await db.prepare("INSERT OR REPLACE INTO kv (k, v) VALUES (?, ?)").bind("enter:" + name, String(t)).run();
  const subs = (await db.prepare(
    `SELECT p.endpoint, p.sub, p.sender FROM push_sub p LEFT JOIN active a ON a.dev = p.dev
     WHERE p.sender <> ? AND (a.at IS NULL OR a.at < ?)`).bind(name, t - 25).all()).results;
  await sendPush(env, subs, false, origin, {
    body: env.PUSH_ENTER_BODY || "ผู้ร่วมบันทึกเริ่มอัปเดตแผนอาหารแล้ว 🥗",
    tag: "ck-enter",
  });
}

async function sendPush(env, subs, test, origin, opts = {}) {
  const db = env.DB;
  if (!subs.length) return [];
  const vapid = await vapidKeys(db);
  const payload = (s) => JSON.stringify({
    title: env.PUSH_TITLE || "CalKal",
    body: opts.body || env.PUSH_BODY || "ถึงเวลาบันทึกกิจกรรมแล้ว ⌚",
    tag: opts.tag || "ck-remind",
    test, badge: s.badge || 0,
  });
  let contact = String(env.PUSH_CONTACT || "").trim();
  if (!/^(mailto:[^@\s]+@[^@\s]+\.[a-z]{2,}|https:\/\/\S+)$/i.test(contact) || /\.invalid$/i.test(contact)) contact = origin;
  return Promise.all(subs.map(async (s) => {
    try {
      const sub = JSON.parse(s.sub);
      const body = await encryptPush(sub, payload(s));
      const res = await fetch(sub.endpoint, {
        method: "POST", body,
        headers: {
          "Content-Encoding": "aes128gcm", "Content-Type": "application/octet-stream",
          TTL: "3600", // ไม่ส่ง Topic/Urgency: Apple ตอบ 400 กับบางรูปแบบ
          Authorization: await vapidHeader(sub.endpoint, vapid, contact),
        },
      });
      if (res.status === 404 || res.status === 410) {
        await db.prepare("DELETE FROM push_sub WHERE endpoint=?").bind(s.endpoint).run();
      }
      if (!res.ok) {
        let why = "";
        try { why = (await res.text()).slice(0, 120); } catch (_) {}
        return res.status + (why ? " " + why.replace(/\s+/g, " ") : "");
      }
      return res.status;
    } catch (e) { return 0; }
  }));
}

// ---------------------------------------------------------------- API router
function sniff(a) {
  if (a[0] === 0xff && a[1] === 0xd8 && a[2] === 0xff) return "image/jpeg";
  if (a[0] === 0x89 && a[1] === 0x50 && a[2] === 0x4e && a[3] === 0x47) return "image/png";
  if (a[0] === 0x47 && a[1] === 0x49 && a[2] === 0x46) return "image/gif";
  if (a[0] === 0x52 && a[1] === 0x49 && a[2] === 0x46 && a[3] === 0x46 &&
      a[8] === 0x57 && a[9] === 0x45 && a[10] === 0x42 && a[11] === 0x50) return "image/webp";
  return null;
}
async function validReply(db, v) {
  const id = parseInt(v, 10);
  if (!id) return null;
  const r = await db.prepare("SELECT id FROM msg WHERE id=? AND deleted=0").bind(id).first();
  return r ? id : null;
}
async function body(req) { try { return await req.json(); } catch { return {}; } }

// นับจำนวนแถวที่ D1 อ่าน (เปิดด้วยตัวแปร DEBUG_ROWS=1) -> ส่งกลับใน header X-Rows-Read
function countingDb(db, tally) {
  const wrapStmt = (st) => new Proxy(st, {
    get(t, k) {
      const v = t[k];
      if (k === "bind") return (...a) => wrapStmt(t.bind(...a));
      if (["first", "all", "run", "raw"].includes(k)) {
        return async (...a) => {
          if (k === "first") { const r = await t.all(); tally.n += (r.meta && r.meta.rows_read) || 0; const row = r.results[0] ?? null; return a[0] ? (row ? row[a[0]] : null) : row; }
          const r = await t[k](...a); tally.n += (r && r.meta && r.meta.rows_read) || 0; return r;
        };
      }
      return typeof v === "function" ? v.bind(t) : v;
    },
  });
  return new Proxy(db, {
    get(t, k) {
      if (k === "prepare") return (sql) => wrapStmt(t.prepare(sql));
      if (k === "batch") return async (sts) => { const rs = await t.batch(sts.map((x) => x)); rs.forEach((r) => { tally.n += (r.meta && r.meta.rows_read) || 0; }); return rs; };
      const v = t[k]; return typeof v === "function" ? v.bind(t) : v;
    },
  });
}

export async function handleApi(ctx) {
  if (ctx.env.DEBUG_ROWS === "1" && ctx.env.DB && !ctx.env.__counted) {
    const tally = { n: 0 };
    const env = Object.assign({}, ctx.env, { DB: countingDb(ctx.env.DB, tally), __counted: true });
    const res = await handleApi(Object.assign({}, ctx, { env }));
    const r = new Response(res.body, res); r.headers.set("X-Rows-Read", String(tally.n)); return r;
  }
  const { request: req, env } = ctx;
  const db = env.DB;
  if (!db) return json({ ok: false, err: "ยังไม่ได้ผูกฐานข้อมูล D1 (ชื่อตัวแปร DB)" }, 500);
  await ensureSchema(db);
  const url = new URL(req.url);
  const path = url.pathname.replace(/^\/api\/?/, "").replace(/\/+$/, "");
  const POST = req.method === "POST";
  const ip = req.headers.get("cf-connecting-ip") || "0";

  if (POST && path !== "lock" && req.headers.get("x-cw") !== "1") return json({ ok: false }, 403); // กัน CSRF

  // ---- ไม่ต้องปลดล็อก
  if (path === "unlock" && POST) {
    const code = String((await body(req)).code || "").slice(0, 32);
    // e: "E1" = ยังไม่ได้ตั้ง CHAT_PIN, "E2" = ถูกล็อกชั่วคราว (wait = วินาที) — ไม่บอกว่า PIN ถูกหรือผิด
    if (!String(env.CHAT_PIN || "").trim()) return json({ ok: false, e: "E1" });
    const wait = await lockedOut(db, ip);
    if (wait) return json({ ok: false, e: "E2", wait });
    if (!(await pinMatches(code, env.CHAT_PIN))) { await recordFail(db, ip); return json({ ok: false }); }
    await db.prepare("DELETE FROM fails WHERE k=?").bind("ip:" + ip).run();
    const c = cookies(req);
    let dev = c.ck_dev && /^[A-Za-z0-9_-]{10,40}$/.test(c.ck_dev) ? c.ck_dev : rid();
    await db.prepare("INSERT OR IGNORE INTO dev (id, created) VALUES (?, ?)").bind(dev, now()).run();
    if (c.ck_s) await db.prepare("DELETE FROM sess WHERE tok=?").bind(c.ck_s).run();
    const tok = rid(24);
    await db.prepare("DELETE FROM sess WHERE last < ?").bind(now() - IDLE_SECONDS).run();
    await db.prepare("INSERT INTO sess (tok, dev, last) VALUES (?, ?, ?)").bind(tok, dev, now()).run();
    const who = await db.prepare("SELECT name FROM dev WHERE id=?").bind(dev).first();
    if (who && who.name && ctx.waitUntil) ctx.waitUntil(notifyEnter(env, who.name, url.origin).catch(() => {}));
    const h = new Headers({ "content-type": "application/json", "cache-control": "no-store" });
    h.append("set-cookie", cookie("ck_dev", dev, 400 * 86400));
    h.append("set-cookie", cookie("ck_s", tok, 86400));
    return new Response(JSON.stringify({ ok: true }), { headers: h });
  }
  if (path === "lock" && POST) {
    const tok = cookies(req).ck_s;
    if (tok) await db.prepare("DELETE FROM sess WHERE tok=?").bind(tok).run();
    return new Response(null, { status: 204, headers: { "set-cookie": cookie("ck_s", "", 0) } });
  }

  // ---- ต้องปลดล็อก
  const idlePoll = path === "msgs" && url.searchParams.get("idle") === "1";
  const a = await auth(ctx, { touch: !idlePoll });
  if (!a) return json({ ok: false }, 401);
  const me = a.name;

  if (path === "me" && POST) {
    const name = String((await body(req)).name || "").trim().slice(0, 20);
    if (!name) return json({ ok: false }, 400);
    const old = a.name;
    await db.prepare("UPDATE dev SET name=? WHERE id=?").bind(name, a.dev).run();
    await db.prepare("UPDATE push_sub SET sender=? WHERE dev=?").bind(name, a.dev).run();
    let moved = 0;
    if (old && old !== name) {
      // ถ้าไม่มีเครื่องอื่นใช้ชื่อเดิมแล้ว ย้ายบันทึกเก่าของชื่อเดิมมาเป็นชื่อใหม่ (เช่น รวม P กับ B เป็นคนเดียวกัน)
      const still = await db.prepare("SELECT COUNT(*) AS c FROM dev WHERE name=?").bind(old).first();
      if (!still || !still.c) {
        const r = await db.prepare("UPDATE msg SET sender=? WHERE sender=?").bind(name, old).run();
        moved = (r.meta && r.meta.changes) || 0;
        await db.batch([
          db.prepare("UPDATE OR IGNORE react SET name=? WHERE name=?").bind(name, old),
          db.prepare("DELETE FROM react WHERE name=?").bind(old),
          db.prepare("INSERT OR IGNORE INTO peer (name, last_read, last_seen) SELECT ?, last_read, last_seen FROM peer WHERE name=?").bind(name, old),
          db.prepare("UPDATE peer SET last_read=MAX(last_read, (SELECT last_read FROM peer WHERE name=?)) WHERE name=?").bind(old, name),
          db.prepare("DELETE FROM peer WHERE name=?").bind(old),
        ]);
      }
    }
    return json({ ok: true, me: name, moved });
  }

  if (path === "msgs" && !POST) {
    const t = now();
    const after = parseInt(url.searchParams.get("after") || "0", 10) || 0;
    const since = parseFloat(url.searchParams.get("since") || "0") || 0;
    const read = parseInt(url.searchParams.get("read") || "0", 10) || 0;
    if (url.searchParams.get("v") === "1") {
      // หน้าบันทึกเปิดอยู่บนจอเครื่องนี้ -> ไม่ต้องส่งแจ้งเตือนมาเครื่องนี้
      await db.prepare(`INSERT INTO active (dev, at) VALUES (?, ?)
        ON CONFLICT(dev) DO UPDATE SET at=excluded.at WHERE excluded.at - active.at > 8`).bind(a.dev, t).run();
    }
    if (me) {
      const p = await db.prepare("SELECT last_read, last_seen FROM peer WHERE name=?").bind(me).first();
      if (!p) await db.prepare("INSERT OR IGNORE INTO peer (name, last_read, last_seen) VALUES (?, ?, ?)").bind(me, read, t).run();
      else if (read > p.last_read || (!idlePoll && t - p.last_seen > 20)) {
        await db.prepare("UPDATE peer SET last_read=MAX(last_read, ?), last_seen=? WHERE name=?")
          .bind(read, idlePoll ? p.last_seen : t, me).run();
      }
    }
    const rows = after <= 0
      ? (await db.prepare(`SELECT * FROM (SELECT m.id, m.sender, m.kind, m.body, m.img, m.created, m.reply_to,
                  r.sender AS r_sender, r.kind AS r_kind, r.body AS r_body, r.deleted AS r_del
           FROM msg m LEFT JOIN msg r ON r.id = m.reply_to WHERE +m.deleted=0 ORDER BY m.id DESC LIMIT 300) ORDER BY id`).all()).results
      : (await db.prepare(`SELECT m.id, m.sender, m.kind, m.body, m.img, m.created, m.reply_to,
                  r.sender AS r_sender, r.kind AS r_kind, r.body AS r_body, r.deleted AS r_del
           FROM msg m LEFT JOIN msg r ON r.id = m.reply_to WHERE m.id>? AND +m.deleted=0 ORDER BY m.id LIMIT 500`).bind(after).all()).results;
    const del = since
      ? (await db.prepare("SELECT id FROM msg WHERE deleted_at > ?").bind(since).all()).results.map((r) => r.id)
      : [];
    const peer = await db.prepare("SELECT MAX(last_read) AS r, MAX(last_seen) AS s FROM peer WHERE name<>?").bind(me).first();
    // reaction: โหลดครั้งแรกส่งทั้งหมดของรายการที่แสดง, ครั้งต่อไปส่งเฉพาะที่เปลี่ยน (emoji "" = เอาออก)
    const reacts = since
      ? (await db.prepare("SELECT msg_id, name, emoji FROM react WHERE at > ?").bind(since).all()).results
      : (await db.prepare("SELECT msg_id, name, emoji FROM react WHERE emoji <> '' AND msg_id >= ?")
          .bind(rows.length ? rows[0].id : 0).all()).results;
    // อีกฝ่ายเปิดหน้าบันทึกอยู่บนจอล่าสุดเมื่อไร (ใช้แสดงออนไลน์ / ออกไปล่าสุด)
    const act = await db.prepare(
      "SELECT MAX(a.at) AS at FROM active a JOIN dev d ON d.id = a.dev WHERE d.name <> '' AND d.name <> ?").bind(me).first();
    return json({
      ok: true, me, now: t, del_ids: del, peer_read: (peer && peer.r) || 0, peer_seen: (peer && peer.s) || 0,
      peer_active: (act && act.at) || 0,
      reacts: reacts.map((x) => ({ id: x.msg_id, by: x.name, e: x.emoji })),
      msgs: rows.map((r) => ({
        id: r.id, sender: r.sender, mine: r.sender === me, kind: r.kind, body: r.body, t: r.created,
        img: r.img ? "/api/img/" + r.img : null,
        reply: r.reply_to ? {
          id: r.reply_to, sender: r.r_sender || "", kind: r.r_kind || "text",
          body: r.r_del ? "" : String(r.r_body || "").slice(0, 120), deleted: !r.r_sender || !!r.r_del,
        } : null,
      })),
    });
  }

  if (path === "send" && POST) {
    const b = await body(req);
    const sticker = b.sticker ? String(b.sticker) : "";
    if (sticker && !STICKERS.includes(sticker)) return json({ ok: false }, 400);
    const text = sticker || String(b.text || "").trim().slice(0, MAX_TEXT);
    if (!me || !text) return json({ ok: false }, 400);
    const replyTo = await validReply(db, b.reply_to);
    const r = await db.prepare("INSERT INTO msg (sender, kind, body, created, reply_to) VALUES (?, ?, ?, ?, ?)")
      .bind(me, sticker ? "sticker" : "text", text, now(), replyTo).run();
    ctx.waitUntil(notifyOthers(env, me, url.origin));
    return json({ ok: true, id: r.meta.last_row_id });
  }

  if (path === "upload" && POST) {
    if (!me) return json({ ok: false }, 400);
    const form = await req.formData();
    const f = form.get("f");
    if (!f || typeof f === "string") return json({ ok: false }, 400);
    const data = new Uint8Array(await f.arrayBuffer());
    const type = sniff(data);
    if (!type || data.length > MAX_IMAGE) return json({ ok: false, err: "ไฟล์ต้องเป็นรูป ขนาดไม่เกิน 1.5MB" }, 400);
    const id = rid(18);
    const caption = String(form.get("caption") || "").trim().slice(0, MAX_TEXT);
    await db.batch([
      db.prepare("INSERT INTO img (id, type, data, created) VALUES (?, ?, ?, ?)").bind(id, type, data, now()),
      db.prepare("INSERT INTO msg (sender, kind, body, img, created, reply_to) VALUES (?, 'image', ?, ?, ?, ?)")
        .bind(me, caption, id, now(), await validReply(db, form.get("reply_to"))),
    ]);
    ctx.waitUntil(notifyOthers(env, me, url.origin));
    return json({ ok: true });
  }

  if (path === "react" && POST) {
    const b = await body(req);
    const id = parseInt(b.id, 10);
    const e = String(b.e || "");
    if (!me || !id || (e && !REACTIONS.includes(e))) return json({ ok: false }, 400);
    const exists = await db.prepare("SELECT 1 FROM msg WHERE id=? AND deleted=0").bind(id).first();
    if (!exists) return json({ ok: false }, 404);
    await db.prepare("INSERT OR REPLACE INTO react (msg_id, name, emoji, at) VALUES (?, ?, ?, ?)").bind(id, me, e, now()).run();
    return json({ ok: true });
  }

  let m;
  if ((m = path.match(/^del\/(\d+)$/)) && POST) {
    const r = await db.prepare("SELECT img FROM msg WHERE id=? AND sender=? AND deleted=0").bind(+m[1], me).first();
    if (!r) return json({ ok: false }, 404);
    const st = [db.prepare("UPDATE msg SET deleted=1, deleted_at=?, body='', img=NULL WHERE id=?").bind(now(), +m[1])];
    if (r.img) st.push(db.prepare("DELETE FROM img WHERE id=?").bind(r.img));
    await db.batch(st);
    return json({ ok: true });
  }

  if ((m = path.match(/^img\/([A-Za-z0-9_-]{10,40})$/)) && !POST) {
    const r = await db.prepare("SELECT type, data FROM img WHERE id=?").bind(m[1]).first();
    if (!r) return new Response("not found", { status: 404 });
    const bytes = r.data instanceof ArrayBuffer ? new Uint8Array(r.data) : new Uint8Array(r.data);
    return new Response(bytes, { headers: { "content-type": r.type, "cache-control": "private, max-age=3600" } });
  }

  if (path === "push/key" && !POST) {
    return json({ ok: true, enabled: true, key: (await vapidKeys(db)).pub });
  }
  if (path === "push/sub" && POST) {
    const sub = (await body(req)).sub || {};
    const endpoint = String(sub.endpoint || "");
    const keys = sub.keys || {};
    if (!me || !endpoint.startsWith("https://") || !keys.p256dh || !keys.auth) return json({ ok: false }, 400);
    const clean = { endpoint: endpoint.slice(0, 1000), keys: { p256dh: String(keys.p256dh).slice(0, 200), auth: String(keys.auth).slice(0, 100) } };
    await db.prepare("INSERT OR REPLACE INTO push_sub (endpoint, dev, sender, sub, created) VALUES (?, ?, ?, ?, ?)")
      .bind(clean.endpoint, a.dev, me, JSON.stringify(clean), now()).run();
    return json({ ok: true });
  }
  if (path === "push/test" && POST) {
    const subs = (await db.prepare("SELECT endpoint, sub FROM push_sub WHERE dev=?").bind(a.dev).all()).results;
    const codes = await sendPush(env, subs, true, url.origin);
    return json({ ok: codes.some((c) => typeof c === "number" && c >= 200 && c < 300), codes });
  }
  if (path === "push/unsub" && POST) {
    const endpoint = String((await body(req)).endpoint || "");
    await db.prepare("DELETE FROM push_sub WHERE endpoint=?").bind(endpoint).run();
    return json({ ok: true });
  }

  return json({ ok: false }, 404);
}
