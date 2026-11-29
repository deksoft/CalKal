import { auth } from "../lib/core.js";

// ทุกคำขอผ่านที่นี่: กันหน้า /j (หน้าบันทึก) ถ้ายังไม่ปลดล็อก + ใส่ security headers
export async function onRequest(ctx) {
  const url = new URL(ctx.request.url);
  const secret = url.pathname === "/j" || url.pathname.startsWith("/j/");
  if (secret && !(await auth(ctx))) {
    return Response.redirect(url.origin + "/", 302);
  }
  const res = await ctx.next();
  const r = new Response(res.body, res);
  r.headers.set("X-Robots-Tag", "noindex, nofollow");
  r.headers.set("Referrer-Policy", "no-referrer");
  r.headers.set("X-Frame-Options", "DENY");
  r.headers.set("X-Content-Type-Options", "nosniff");
  if (secret || url.pathname.startsWith("/api/")) r.headers.set("Cache-Control", "no-store, private");
  if (url.pathname === "/sw.js") r.headers.set("Cache-Control", "no-cache");
  return r;
}
