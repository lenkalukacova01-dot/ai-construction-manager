/** Náhrada Supabase Auth iba pre lokálne testy obrazoviek: heslové prihlásenie dvoch ukážkových používateľov. */
import { createHmac } from "node:crypto";
import { createServer } from "node:http";

const SECRET = process.env.ACM_SUPABASE_JWT_SECRET;
const ISSUER = process.env.ACM_JWT_ISSUER ?? "http://localhost:9999/auth/v1";
if (!SECRET) throw new Error("Chýba ACM_SUPABASE_JWT_SECRET.");
export const PASSWORD = "Ukazka-heslo-2026";
const USERS = {
  "demo@example.sk": ["11111111-1111-4111-8111-111111111111", "Lenka Ukážková"],
  "robotnik@example.sk": ["22222222-2222-4222-8222-222222222222", "Peter Murár"],
};
const b64 = (v) => Buffer.from(JSON.stringify(v)).toString("base64url");
const user = (email) => ({
  id: USERS[email][0], aud: "authenticated", role: "authenticated", email, email_confirmed_at: "2026-01-01T00:00:00Z",
  app_metadata: { provider: "email" }, user_metadata: { full_name: USERS[email][1] }, identities: [], factors: [], created_at: "2026-01-01T00:00:00Z",
});
function session(email) {
  const now = Math.floor(Date.now() / 1000);
  const body = `${b64({ alg: "HS256", typ: "JWT" })}.${b64({
    iss: ISSUER, sub: USERS[email][0], aud: "authenticated", role: "authenticated", email, aal: "aal1", amr: [{ method: "password", timestamp: now }],
    session_id: "33333333-3333-4333-8333-333333333333", iat: now, exp: now + 3600, user_metadata: { full_name: USERS[email][1] },
  })}`;
  const token = `${body}.${createHmac("sha256", SECRET).update(body).digest("base64url")}`;
  return { access_token: token, token_type: "bearer", expires_in: 3600, expires_at: now + 3600, refresh_token: Buffer.from(email).toString("base64url"), user: user(email) };
}

export function startAuth(port = 9999) {
  const server = createServer(async (req, res) => {
    let raw = "";
    for await (const c of req) raw += c;
    const send = (code, v) => { res.writeHead(code, { "content-type": "application/json" }); res.end(v === undefined ? "" : JSON.stringify(v)); };
    const url = new URL(req.url, ISSUER);
    if (url.pathname.endsWith("/token")) {
      const b = JSON.parse(raw || "{}");
      const email = b.refresh_token ? Buffer.from(b.refresh_token, "base64url").toString() : b.email;
      if (!USERS[email] || (!b.refresh_token && b.password !== PASSWORD)) return send(400, { code: 400, error_code: "invalid_credentials", msg: "Invalid login credentials" });
      return send(200, session(email));
    }
    if (url.pathname.endsWith("/user")) {
      try {
        return send(200, user(JSON.parse(Buffer.from(req.headers.authorization.split(".")[1], "base64url")).email));
      } catch { return send(401, { msg: "invalid token" }); }
    }
    if (url.pathname.endsWith("/logout")) return send(204);
    if (url.pathname.endsWith("/jwks.json")) return send(200, { keys: [] });
    send(404, { msg: "not found" });
  });
  return new Promise((resolve) => server.listen(port, () => resolve(server)));
}
if (import.meta.url === `file://${process.argv[1]}`) { await startAuth(); console.log("Testovacie prihlásenie beží na porte 9999."); }
