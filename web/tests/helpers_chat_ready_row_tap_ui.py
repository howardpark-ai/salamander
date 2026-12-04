"""Helpers that other web test files import, moved here from the test file that first defined them."""

# the outbox and the strip's read answered in the page: a POST is queued (a busy session), a cancel waits for `__answer`, the row says what the "server" would
STUB = """(() => { window.__posts = []; window.__box = []; window.__tapped = false; window.__read = false; const real = window.fetch;
  const json = (body, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
  window.fetch = (u, o) => {
    const url = String(u);
    if (url === "api/chat") return real(u, o).then(async (r) => {
      const d = await r.json();
      d.motion = (d.motion || []).filter((m) => !(window.__read && m.text === "Ready line")).map((m) => (window.__tapped && m.text === "Ready line" ? { ...m, tapped: true } : m));
      return json(d);
    });
    if (!url.startsWith("api/outbox/")) return real(u, o);
    if (!o || o.method !== "POST") return Promise.resolve(json({ ok: true, messages: __box }));
    const body = JSON.parse(o.body);
    __posts.push({ url, body });
    if (url.endsWith("/cancel")) return new Promise((res) => { window.__answer = (status, answer) => { if (answer.messages) __box = answer.messages; window.__tapped = false; res(json(answer, status)); }; });
    const now = Date.now(), m = { id: "p" + __posts.length, cid: body.cid, text: body.text, uploads: body.uploads || [], state: "queued", reason: null, detail: "", error: "", created: now, updated: now, reply: body.reply };
    __box = [...__box, m];
    window.__tapped = true;
    return Promise.resolve(json({ ok: true, message: m, messages: __box }));
  };
  return true; })()"""
