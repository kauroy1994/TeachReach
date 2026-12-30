import { inbox } from "./board.mjs";
// Counts and voice tickets use distinct private instances. No audio is persisted.
export class TutorBudget {
  constructor(ctx, env) {
    this.storage = ctx.storage;
    this.sql = ctx.storage.sql;
    this.limit = Number(env.DAILY_QUESTIONS || 100);
    this.sql.exec("CREATE TABLE IF NOT EXISTS usage (day TEXT PRIMARY KEY, n INTEGER NOT NULL)");
  }

  async alarm() {
    this.sql.exec("DELETE FROM tickets WHERE expires <= ?", Date.now());
    const next = this.sql.exec("SELECT min(expires) AS time FROM tickets").toArray()[0]?.time;
    if (next) await this.storage.setAlarm(next);
  }

  async fetch(request) {
    const path = request && new URL(request.url).pathname;
    if (path === "/board") return inbox(this.sql,request,this.storage);
    if (path === "/issue" || path === "/redeem") {
      this.sql.exec("CREATE TABLE IF NOT EXISTS tickets (id TEXT PRIMARY KEY, answer TEXT NOT NULL, expires INTEGER NOT NULL)");
      if (path === "/issue") {
        const {ticket,text} = await request.json();
        const expires = Date.now() + 600000;
        this.sql.exec("INSERT INTO tickets VALUES (?,?,?)",ticket,text,expires);
        if (!(await this.storage.getAlarm())) await this.storage.setAlarm(expires);
        return new Response(null,{status:204});
      }
      const rows = this.sql.exec("DELETE FROM tickets WHERE id = ? AND expires > ? RETURNING answer",await request.text(),Date.now()).toArray();
      return rows.length ? new Response(rows[0].answer) : new Response(null,{status:410});
    }
    if (!Number.isInteger(this.limit) || this.limit < 1 || this.limit > 10000) {
      return new Response(null, {status: 503});
    }
    const day = new Date().toISOString().slice(0, 10);
    this.sql.exec("DELETE FROM usage WHERE day < ?", day);
    const rows = this.sql.exec(
      "INSERT INTO usage(day, n) VALUES (?, 1) ON CONFLICT(day) DO UPDATE SET n = n + 1 WHERE n < ? RETURNING n",
      day, this.limit
    ).toArray();
    return new Response(null, {status: rows.length ? 204 : 429});
  }
}
