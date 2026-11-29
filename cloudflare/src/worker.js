// จุดเริ่มต้นเมื่อ deploy เป็น Cloudflare Worker (npx wrangler deploy)
import { auth, handleApi } from "../lib/core.js";

function secure(res) {
  const r = new Response(res.body, res);
  r.headers.set("Cache-Control", "no-store, private");
  r.headers.set("X-Robots-Tag", "noindex, nofollow");
  r.headers.set("Referrer-Policy", "no-referrer");
  r.headers.set("X-Frame-Options", "DENY");
  r.headers.set("X-Content-Type-Options", "nosniff");
  return r;
}

export default {
  async fetch(request, env, ctx) {
    const url = new URL(request.url);
    const c = { request, env, waitUntil: (p) => ctx.waitUntil(p) };
    if (url.pathname.startsWith("/api/")) return secure(await handleApi(c));
    if (url.pathname === "/j" || url.pathname.startsWith("/j/")) {
      if (!(await auth(c))) return Response.redirect(url.origin + "/", 302);
      return secure(await env.ASSETS.fetch(request));
    }
    return env.ASSETS.fetch(request);
  },
};
