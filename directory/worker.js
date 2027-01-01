// The list of public stations. A station only says "I'm here": everything else is fetched from the station itself, so nobody can list
// one that didn't ask for it, or say things in its name. It drops off when it stops saying so.

import { DurableObject } from "cloudflare:workers";

const ADDRESS = /^https:\/\/(?!api\.)[a-z0-9]+(?:-[a-z0-9]+)+\.trycloudflare\.com$/, ID = /^[a-f0-9]{16,64}$/;
const GONE_MS = 150_000, FULL = 200, DOUBTS = 3, KEPT_MS = 90 * 86400_000;  // silent this long is off the air; this many people reporting it hide it
const RUDE = /\b(?:n[i1]gg\w*|f[a@]gg?[o0]t\w*|k[i1]ke\w*|ch[i1]nk\w*|sp[i1]c|tr[a@]nn(?:y|ies)|ret[a@]rd\w*|fuck\w*|shit\w*|cunt\w*|porn\w*|hitler|nazi\w*|rape\w*)\b/i;
const OPEN = { "Access-Control-Allow-Origin": "*", "Access-Control-Allow-Headers": "content-type", "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff" };
const say = (what, status = 200) => Response.json(what, { status, headers: OPEN });

const text = (raw, most) => typeof raw === "string" ? raw.normalize("NFKC").replace(/[\p{C}\p{Zl}\p{Zp}]/gu, " ").replace(/\p{M}{3,}/gu, "").replace(/\s+/g, " ").trim().slice(0, most) : "";
const words = (raw, count, most) => (Array.isArray(raw) ? raw : []).map(x => text(x, most)).filter(Boolean).slice(0, count);

/** What a station says about itself, and nothing that doesn't belong there. Null if it isn't a public one. */
export function card(raw) {
  if (!raw || raw.listed !== true || !ID.test(raw.id)) return null;
  const name = text(raw.name, 40), about = text(raw.about, 120);
  if (!name || RUDE.test(name) || RUDE.test(about)) return null;
  return { id: raw.id, name, about, genres: words(raw.genres, 5, 40), moods: words(raw.moods, 5, 30), title: RUDE.test(text(raw.title, 100)) ? "" : text(raw.title, 100), song: /^[\w.-]{1,120}$/.test(raw.song) ? raw.song : "",
    hosts: words(raw.hosts, 2, 30), singing: raw.singing !== false, clean: raw.clean === true, paused: raw.paused === true, listeners: Math.max(0, Math.min(999, Math.trunc(Number(raw.listeners)) || 0)) };
}

async function ask(address) {
  try {
    const r = await fetch(`${address}/card`, { redirect: "manual", signal: AbortSignal.timeout(8000), headers: { "User-Agent": "FeedbackFM-list" } });
    if (r.status !== 200 || Number(r.headers.get("content-length") ?? 0) > 8000) return null;
    const body = await r.text();
    return body.length > 8000 ? null : card(JSON.parse(body));
  } catch { return null; }
}

/** People are told apart by a scrambled address, which can't be turned back without the key. */
async function person(request, env) {
  const key = await crypto.subtle.importKey("raw", new TextEncoder().encode(env.OWNER_KEY || "none"), { name: "HMAC", hash: "SHA-256" }, false, ["sign"]);
  const sum = await crypto.subtle.sign("HMAC", key, new TextEncoder().encode(request.headers.get("cf-connecting-ip") ?? ""));
  return [...new Uint8Array(sum)].slice(0, 12).map(b => b.toString(16).padStart(2, "0")).join("");
}

async function owner(request, env) {
  const given = request.headers.get("authorization")?.replace(/^Bearer /, "") ?? "";
  if (!env.OWNER_KEY || env.OWNER_KEY.length < 20) return false;
  const [a, b] = await Promise.all([given, env.OWNER_KEY].map(x => crypto.subtle.digest("SHA-256", new TextEncoder().encode(x))));
  return crypto.subtle.timingSafeEqual(a, b);
}

export default {
  async fetch(request, env) {
    const path = new URL(request.url).pathname, list = env.LIST.get(env.LIST.idFromName("all"));
    if (request.method === "OPTIONS") return new Response(null, { headers: OPEN });
    if (path === "/api/stations" && request.method === "GET") return say({ stations: await list.onAir() });
    if (path === "/api/owner") {
      if (!await owner(request, env)) return say({ error: "That isn't the key" }, 403);
      if (request.method === "GET") return say(await list.forOwner());
    }
    if (request.method !== "POST") return say({ error: "not here" }, 404);
    if (Number(request.headers.get("content-length") ?? 0) > 1000) return say({ error: "too long" }, 413);
    let said;
    try { const body = await request.text(); said = body.length < 1000 ? JSON.parse(body) : null; } catch { said = null; }
    if (!said || typeof said !== "object") return say({ error: "not understood" }, 400);
    if (path === "/api/owner") return ID.test(said.id) && ["remove", "clear"].includes(said.what) ? say(await list.decide(said.id, said.what)) : say({ error: "not understood" }, 400);
    const who = await person(request, env);
    if (path === "/api/here") {
      if (!ADDRESS.test(said.address)) return say({ error: "not a station" }, 400);
      return say(await list.here(said.address, await ask(said.address), who));
    }
    if (path === "/api/report") return ID.test(said.id) ? say(await list.report(said.id, who)) : say({ error: "not understood" }, 400);
    return say({ error: "not here" }, 404);
  },
};

export class StationList extends DurableObject {
  constructor(ctx, env) {
    super(ctx, env);
    this.sql = ctx.storage.sql;
    this.sql.exec(`CREATE TABLE IF NOT EXISTS stations (address TEXT PRIMARY KEY, id TEXT, place INTEGER, card TEXT, seen INTEGER, since INTEGER, who TEXT);
      CREATE TABLE IF NOT EXISTS doubts (id TEXT, who TEXT, at INTEGER, name TEXT, PRIMARY KEY (id, who));
      CREATE TABLE IF NOT EXISTS verdicts (id TEXT PRIMARY KEY, what TEXT, who TEXT, name TEXT, at INTEGER)`);
  }
  #rows(sql, ...args) { return this.sql.exec(sql, ...args).toArray(); }

  /** Its place on the dial: from 87.5 to 107.9, and the same one every time if it's free. */
  #place(id) {
    const taken = new Set(this.#rows("SELECT place FROM stations").map(r => r.place)), first = parseInt(id.slice(0, 8), 16) % 205;
    for (let i = 0; i < 205; i++) if (!taken.has((first + i * 7) % 205)) return (first + i * 7) % 205;
    return first;
  }

  here(address, card, who) {
    const now = Date.now();
    this.sql.exec("DELETE FROM stations WHERE seen < ?", now - GONE_MS);
    if (!card) { this.sql.exec("DELETE FROM stations WHERE address = ?", address); return { listed: false, why: "" }; }
    const [old] = this.#rows("SELECT * FROM stations WHERE address = ?", address);
    // Anybody can say that a station is here, so who says it only counts for a new one
    if (this.#rows("SELECT 1 FROM verdicts WHERE what = 'remove' AND (id = ? OR who = ?)", card.id, old?.who ?? who).length) { this.sql.exec("DELETE FROM stations WHERE address = ?", address); return { listed: false, why: "This station was taken off the list" }; }
    if (old && now - old.seen < 2000) return { listed: true, place: old.place };
    if (!old) {
      this.sql.exec("DELETE FROM stations WHERE id = ? AND who = ?", card.id, who);  // the same station, with a new address
      const [{ n, mine }] = this.#rows("SELECT count(*) AS n, coalesce(sum(who = ?), 0) AS mine FROM stations", who);
      if (n >= FULL || mine >= 4) return { listed: false, why: "The list is full right now" };
      if (this.#rows("SELECT 1 FROM stations WHERE id = ?", card.id).length) return { listed: false, why: "That station is on the list already" };
    }
    const place = old?.place ?? this.#place(card.id);
    this.sql.exec("INSERT OR REPLACE INTO stations VALUES (?, ?, ?, ?, ?, ?, ?)", address, card.id, place, JSON.stringify(card), now, old?.since ?? now, old?.who ?? who);
    return { listed: true, place };
  }

  /** Reported by enough different people, and nobody has looked at it yet. */
  #hidden() {
    return new Set(this.#rows("SELECT id FROM doubts WHERE id NOT IN (SELECT id FROM verdicts) GROUP BY id HAVING count(*) >= ?", DOUBTS).map(r => r.id));
  }
  onAir() {
    const hidden = this.#hidden();
    return this.#rows("SELECT * FROM stations WHERE seen > ? ORDER BY place", Date.now() - GONE_MS).filter(r => !hidden.has(r.id))
      .map(r => ({ ...JSON.parse(r.card), address: r.address, frequency: (875 + r.place) / 10, since: r.since }));
  }
  report(id, who) {
    const [station] = this.#rows("SELECT card FROM stations WHERE id = ?", id), now = Date.now();
    this.sql.exec("DELETE FROM doubts WHERE at < ?", now - KEPT_MS);
    if (station && this.#rows("SELECT count(*) AS n FROM doubts WHERE who = ? AND at > ?", who, now - 3600_000)[0].n < 5) this.sql.exec("INSERT OR IGNORE INTO doubts VALUES (?, ?, ?, ?)", id, who, now, JSON.parse(station.card).name);
    return { ok: true };
  }

  // ---- for whoever runs the list ----

  forOwner() {
    const hidden = this.#hidden();
    return { stations: this.#rows("SELECT * FROM stations ORDER BY place").map(r => ({ ...JSON.parse(r.card), address: r.address, seen: r.seen, hidden: hidden.has(r.id) })),
      reports: this.#rows("SELECT id, max(name) AS name, count(*) AS people, max(at) AS at FROM doubts GROUP BY id ORDER BY people DESC LIMIT 100"), verdicts: this.#rows("SELECT id, what, name, at FROM verdicts ORDER BY at DESC LIMIT 200") };
  }
  /** "remove" keeps it off for good, from that connection too. "clear" says it's fine, whatever people report. */
  decide(id, what) {
    const [station] = this.#rows("SELECT card, who FROM stations WHERE id = ?", id), [old] = this.#rows("SELECT * FROM verdicts WHERE id = ?", id), [doubt] = this.#rows("SELECT name FROM doubts WHERE id = ?", id);
    this.sql.exec("INSERT OR REPLACE INTO verdicts VALUES (?, ?, ?, ?, ?)", id, what, station?.who ?? old?.who ?? "", station ? JSON.parse(station.card).name : old?.name || doubt?.name || "", Date.now());
    this.sql.exec("DELETE FROM doubts WHERE id = ?", id);
    if (what === "remove") this.sql.exec("DELETE FROM stations WHERE id = ?", id);
    return { ok: true };
  }
}
