/* private-wrapped, browser edition: a JavaScript port of the data collection in wrapped.py.
 *
 * Everything here runs in the visitor's browser. The only network destination is https://api.github.com,
 * and the token is held in a closure variable: it is never written to storage, a cookie, the URL or the page.
 * Keep the pure helpers (parseMessage, isAi, linesQuery, buildPayload, embed) in step with wrapped.py;
 * tests/parity.json is checked against both implementations.
 */
(function (root) {
  "use strict";

  const API = "https://api.github.com";
  const SEARCH_PAUSE = 2300;  // the search API allows 30 requests/minute
  const LINES_BATCH = 80;     // commits per GraphQL request when reading added/deleted lines

  // ---------------------------------------------------------------------------
  // Pure helpers (mirror wrapped.py)
  // ---------------------------------------------------------------------------
  const KNOWN_TYPES = new Set(["feat", "fix", "docs", "chore", "test", "style", "refactor", "build", "ci", "perf", "revert"]);
  const CONV = /^([A-Za-z]+)(?:\(([^)\n]{1,40})\))?!?:\s/;
  const COAUTHOR_SRC = "^[ \\t]*co-authored-by:[ \\t]*(.*?)[ \\t]*(?:<([^>\\n]*)>)?[ \\t]*$";
  const AI_PRODUCT = new RegExp("^(?:" + [
    "claude( (code|opus|sonnet|haiku|fable|instant)\\b.*| \\d.*)",
    "(github )?copilot( (agent|chat|swe agent))?|copilot-swe-agent",
    "cursor( agent| ai)?|devin( ai)?|chatgpt|openai codex|codex( cli)?|gemini( code assist| cli)",
    "aider( \\(.*\\))?|windsurf|cascade|codeium|tabnine",
  ].join("|") + ")$", "i");
  const AI_DOMAINS = ["anthropic.com", "openai.com", "cursor.com", "cursor.sh", "cognition.ai", "cognition-labs.com",
    "devin.ai", "codeium.com", "windsurf.com", "tabnine.com", "aider.chat"];
  const OID = /^[0-9a-f]{40}$/;

  const clip = (s, n) => Array.from(s).slice(0, n).join("");

  function isAi(name, email) {
    name = (name || "").trim();
    email = (email || "").trim().toLowerCase();
    if (name.toLowerCase().includes("[bot]") || email.includes("[bot]")) return true;
    const domain = email.includes("@") ? email.slice(email.lastIndexOf("@") + 1) : "";
    if (AI_DOMAINS.some(d => domain === d || domain.endsWith("." + d))) return true;
    if (domain === "users.noreply.github.com" && email.split("@", 1)[0].includes("copilot")) return true;
    return AI_PRODUCT.test(name);
  }

  function parseMessage(msg) {
    const text = (msg || "").trim();
    const head = text ? text.split("\n", 1)[0].trim() : "";
    let type = null, scope = null;
    const m = CONV.exec(head);
    if (m && KNOWN_TYPES.has(m[1].toLowerCase())) {
      type = m[1].toLowerCase();
      scope = (m[2] || "").trim() || null;
    }
    const people = [], seen = new Set();
    for (const hit of text.replace(/\r/g, "").matchAll(new RegExp(COAUTHOR_SRC, "gim"))) {
      const name = clip(hit[1].trim(), 60);
      if (!name || name.includes("@")) continue;
      const entry = { name, ai: isAi(name, hit[2] || "") };
      const key = JSON.stringify([name, entry.ai]);
      if (!seen.has(key)) { seen.add(key); people.push(entry); }
    }
    return { type, scope, one_char: Array.from(head).length === 1 ? head : "", coauthors: people };
  }

  function linesQuery(items) {
    const groups = new Map();
    for (const [repo, oid] of items) {
      if (!OID.test(oid || "") || ((repo || "").split("/").length - 1) !== 1) continue;
      const [owner, name] = repo.split("/");
      if (!owner || !name) continue;
      if (!groups.has(repo)) groups.set(repo, []);
      groups.get(repo).push(oid);
    }
    const parts = [], index = {};
    let ri = 0;
    for (const [repo, oids] of groups) {
      const [owner, name] = repo.split("/");
      const inner = oids.map((oid, ci) => {
        index[`r${ri}.c${ci}`] = [repo, oid];
        return `c${ci}: object(oid: "${oid}") { ... on Commit { additions deletions } }`;
      });
      parts.push(`r${ri}: repository(owner: ${JSON.stringify(owner)}, name: ${JSON.stringify(name)}) { ${inner.join(" ")} }`);
      ri++;
    }
    return { query: "query { " + parts.join(" ") + " }", index };
  }

  function buildPayload(login, name, year, commits, prs, reviewed, repos, calendar, years, newRepos) {
    const names = Object.keys(repos).sort();
    const idx = Object.fromEntries(names.map((n, i) => [n, i]));
    const types = [], scopes = [], coauthors = [];
    const tix = new Map(), six = new Map(), cix = new Map();
    const intern = (value, table, lookup) => {
      if (value === null || value === undefined) return -1;
      if (!lookup.has(value)) { lookup.set(value, table.length); table.push(value); }
      return lookup.get(value);
    };
    const outCommits = commits.map(c => {
      const info = parseMessage(c.message);
      const co = [];
      for (const person of info.coauthors) {
        const key = JSON.stringify([person.name, person.ai]);
        if (!cix.has(key)) { cix.set(key, coauthors.length); coauthors.push({ ...person }); }
        if (!co.includes(cix.get(key))) co.push(cix.get(key));
      }
      return [
        idx[c.repo], c.date,
        c.add == null ? -1 : Math.trunc(c.add), c.del == null ? -1 : Math.trunc(c.del),
        (c.parents || 0) > 1 ? 1 : 0,
        intern(info.type, types, tix), intern(info.scope, scopes, six),
        info.one_char, co,
      ];
    });
    const outPrs = prs.map(p => {
      const r = repos[p.repo] || {};
      const external = !r.owner_is_user && !(r.private === undefined ? true : r.private);
      const state = p.merged_at ? "merged" : (p.state || "closed");
      return [idx[p.repo], p.created, p.merged_at ? 1 : 0, p.merged_at || null, state,
        external ? clip(p.title || "", 140) : null];
    });
    return {
      login, name, year,
      generated: new Date().toISOString().replace(/\.\d{3}Z$/, "Z"),
      repos: names.map(n => repos[n]),
      commits: outCommits, types, scopes, coauthors, prs: outPrs, reviewed,
      calendar: calendar || null, years: years || null, newRepos: newRepos || null,
    };
  }

  /** Put the fonts, then the data, into the template (same order and escaping as wrapped.py's embed()).
   *  csp, when given, is a policy added as a <meta> so the finished page can still only talk to GitHub. */
  function embed(template, data, fontsCss, csp) {
    const payload = JSON.stringify(data).replace(/</g, "\\u003c");
    let html = template.replace("/*__FONTS__*/", () => fontsCss || "").replace("/*__DATA__*/null", () => payload);
    if (csp) html = html.replace("<head>", () => `<head><meta http-equiv="Content-Security-Policy" content="${csp}">`);
    return html;
  }

  // ---------------------------------------------------------------------------
  // Dates: whole days in UTC, so adding and comparing never drifts with the local zone
  // ---------------------------------------------------------------------------
  const DAY = 864e5;
  const iso = d => d.toISOString().slice(0, 10);
  const addDays = (d, n) => new Date(d.getTime() + n * DAY);
  const utcDay = (y, m, d) => new Date(Date.UTC(y, m - 1, d));
  const todayLocal = () => { const n = new Date(); return utcDay(n.getFullYear(), n.getMonth() + 1, n.getDate()); };

  // ---------------------------------------------------------------------------
  // GitHub access
  // ---------------------------------------------------------------------------
  class AuthError extends Error {}
  class CancelError extends Error {}

  class Client {
    /** token stays in this closure; nothing here persists it. opts: { log(msg), signal, sleep(ms) } */
    constructor(token, opts) {
      opts = opts || {};
      const t = String(token || "").trim();
      this.log = opts.log || (() => {});
      this.signal = opts.signal;
      this.lastSearch = 0;
      this._sleep = opts.sleep || (ms => new Promise(res => setTimeout(res, ms)));
      this._headers = () => ({ "Authorization": "Bearer " + t, "Accept": "application/vnd.github+json" });
      this._fetch = opts.fetch || ((...a) => root.fetch(...a));
    }

    async sleep(ms) {
      if (this.signal && this.signal.aborted) throw new CancelError("Cancelled");
      await this._sleep(ms);
      if (this.signal && this.signal.aborted) throw new CancelError("Cancelled");
    }

    async get(path, params, opts) {
      const { search = false, tries = 6, body } = opts || {};
      const qs = params ? "?" + new URLSearchParams(params).toString() : "";
      const url = API + path + qs;
      for (let attempt = 0; attempt < tries; attempt++) {
        if (search) {
          const wait = SEARCH_PAUSE - (Date.now() - this.lastSearch);
          if (wait > 0) await this.sleep(wait);
          this.lastSearch = Date.now();
        }
        const init = { method: body !== undefined ? "POST" : "GET", headers: this._headers(), signal: this.signal,
          credentials: "omit", referrerPolicy: "no-referrer", redirect: "follow", cache: "no-store" };
        if (body !== undefined) { init.body = JSON.stringify(body); init.headers["Content-Type"] = "application/json"; }
        let res;
        try {
          res = await this._fetch(url, init);
        } catch (e) {
          if (this.signal && this.signal.aborted) throw new CancelError("Cancelled");
          await this.sleep(3000 * (attempt + 1));
          continue;
        }
        if (res.ok) return res.json();
        const text = await res.text().catch(() => "");
        const retryAfter = parseInt(res.headers.get("Retry-After") || "0", 10) || 0;
        if ((res.status === 403 || res.status === 429) && (/rate limit/i.test(text) || retryAfter)) {
          const delay = retryAfter || 65;
          this.log(`  rate limited, waiting ${delay}s ...`);
          await this.sleep(delay * 1000);
          continue;
        }
        if ([502, 503, 504].includes(res.status)) { await this.sleep(3000 * (attempt + 1)); continue; }
        if (res.status === 401) throw new AuthError("GitHub rejected the token (401). Check that it is correct and has not expired.");
        if (res.status === 404) return null;
        throw new Error(`GitHub API ${res.status} for ${path}: ${text.slice(0, 300)}`);
      }
      throw new Error("GitHub API kept failing for " + path + ". Check your connection and try again.");
    }

    /** Returns the `data` object, or null when GitHub answers with errors only. */
    async graphql(query, variables) {
      const res = await this.get("/graphql", null, { body: { query, variables: variables || {} } });
      if (!res) return null;
      if (res.errors && !res.data) {
        this.log("  GraphQL: " + res.errors.map(e => String(e.message)).join("; ").slice(0, 200));
        return null;
      }
      return res.data;
    }
  }

  /** Fetch every result of a search, splitting the date range so no window exceeds the 1000-result cap. */
  async function searchWindowed(client, kind, baseQ, start, end, label) {
    const path = kind === "commits" ? "/search/commits" : "/search/issues";
    const qual = kind === "commits" ? "author-date" : "created";
    const out = [];
    const windowed = async (a, b) => {
      const q = `${baseQ} ${qual}:${iso(a)}..${iso(b)}`;
      const first = await client.get(path, { q, per_page: 1 }, { search: true });
      const total = first ? first.total_count : 0;
      if (total === 0) return;
      if (total > 1000 && a < b) {
        const mid = addDays(a, Math.floor(Math.round((b - a) / DAY) / 2));
        await windowed(a, mid);
        await windowed(addDays(mid, 1), b);
        return;
      }
      if (total > 1000) client.log(`  warning: ${iso(a)} has ${total} ${label}; only the first 1000 are fetched`);
      const pages = Math.min(Math.ceil(total / 100), 10);
      for (let page = 1; page <= pages; page++) {
        const data = await client.get(path, { q, per_page: 100, page }, { search: true });
        out.push(...((data && data.items) || []));
      }
      client.log(`  ${iso(a)} .. ${iso(b)}: ${total} ${label}`);
    };
    await windowed(start, end);
    return out;
  }

  async function fetchLines(client, commits) {
    const todo = commits.map(c => [c.repo, c.oid]);
    const got = new Map();
    for (let k = 0; k < todo.length; k += LINES_BATCH) {
      const { query, index } = linesQuery(todo.slice(k, k + LINES_BATCH));
      if (!Object.keys(index).length) continue;
      const data = (await client.graphql(query)) || {};
      for (const [alias, key] of Object.entries(index)) {
        const [r, c] = alias.split(".");
        const obj = (data[r] || {})[c] || {};
        if ("additions" in obj) got.set(JSON.stringify(key), [obj.additions, obj.deletions]);
      }
      client.log(`  lines: ${Math.min(k + LINES_BATCH, todo.length)}/${todo.length}`);
    }
    for (const c of commits) {
      const v = got.get(JSON.stringify([c.repo, c.oid]));
      c.add = v ? v[0] : null;
      c.del = v ? v[1] : null;
    }
  }

  /** GitHub's contribution calendar for `year` and the yearly totals. [null, null] if unavailable. */
  async function fetchCalendar(client, login, year) {
    const q = `query($login:String!,$from:DateTime!,$to:DateTime!){user(login:$login){
      contributionsCollection(from:$from,to:$to){contributionYears
        contributionCalendar{weeks{contributionDays{date contributionCount}}}}}}`;
    const data = await client.graphql(q, { login, from: `${year}-01-01T00:00:00Z`, to: `${year}-12-31T23:59:59Z` });
    const cc = data && data.user && data.user.contributionsCollection;
    if (!cc) return [null, null];
    const today = iso(todayLocal());
    const cal = [];
    for (const w of cc.contributionCalendar.weeks) {
      for (const d of w.contributionDays) {
        if (d.date.startsWith(String(year)) && d.date <= today) cal.push([d.date, d.contributionCount]);
      }
    }
    const yrs = (cc.contributionYears || []).map(Number).sort((a, b) => a - b);
    if (!yrs.length) return [cal, null];
    const parts = yrs.map(y => `y${y}: contributionsCollection(from:"${y}-01-01T00:00:00Z",to:"${y}-12-31T23:59:59Z"){contributionCalendar{totalContributions}}`).join(" ");
    const d2 = await client.graphql(`query($login:String!){user(login:$login){${parts}}}`, { login });
    const user = (d2 && d2.user) || {};
    const years = {};
    for (const y of yrs) if (user[`y${y}`]) years[String(y)] = user[`y${y}`].contributionCalendar.totalContributions;
    return [cal, Object.keys(years).length ? years : null];
  }

  /** [[created_at, fork, private], ...] for repos `login` owns that were created in `year` (no names). */
  async function fetchNewRepos(client, login, me, year) {
    const out = [];
    const mine = login.toLowerCase() === me.toLowerCase();
    const path = mine ? "/user/repos" : `/users/${encodeURIComponent(login)}/repos`;
    const params = mine ? { per_page: 100, affiliation: "owner" } : { per_page: 100, type: "owner" };
    for (let page = 1; page < 30; page++) {
      const items = (await client.get(path, { ...params, page })) || [];
      for (const r of items) {
        if ((r.created_at || "").startsWith(String(year))) out.push([r.created_at, r.fork ? 1 : 0, r.private ? 1 : 0]);
      }
      if (items.length < 100) break;
    }
    return out;
  }

  /** Run `fn` over `items` with at most `n` in flight. */
  async function pool(items, n, fn) {
    let next = 0;
    const worker = async () => { while (next < items.length) { const i = next++; await fn(items[i], i); } };
    await Promise.all(Array.from({ length: Math.min(n, items.length) }, worker));
  }

  async function collect(client, login, me, year, withLines) {
    const today = todayLocal();
    const start = utcDay(year, 1, 1);
    const end = new Date(Math.min(utcDay(year, 12, 31).getTime(), today.getTime()));
    if (start > today) throw new Error(`${year} has not started yet.`);
    const log = m => client.log(m);

    log(`Fetching commits by ${login} for ${year} ...`);
    const commits = [], seenC = new Set();
    for (const it of await searchWindowed(client, "commits", `author:${login}`, start, end, "commits")) {
      const repo = it.repository.full_name, key = repo + "\0" + it.sha;
      if (seenC.has(key)) continue;
      seenC.add(key);
      commits.push({ repo, oid: it.sha, date: it.commit.author.date, message: it.commit.message || "",
        parents: (it.parents || []).length });
    }
    log(`  total: ${commits.length} commits`);

    log("Fetching pull requests ...");
    const prs = [], seenP = new Set();
    for (const it of await searchWindowed(client, "issues", `author:${login} type:pr`, start, end, "PRs")) {
      const repo = it.repository_url.split("/repos/").pop(), key = repo + "\0" + it.number;
      if (seenP.has(key)) continue;
      seenP.add(key);
      prs.push({ repo, created: it.created_at, merged_at: (it.pull_request || {}).merged_at || null,
        state: it.state, title: it.title });
    }
    log(`  total: ${prs.length} PRs`);

    log("Counting reviews ...");
    const rv = await client.get("/search/issues", {
      q: `reviewed-by:${login} type:pr -author:${login} created:${iso(start)}..${iso(end)}`, per_page: 1 }, { search: true });
    const reviewed = rv ? rv.total_count : 0;

    log("Reading repo details and languages ...");
    const repos = {};
    const names = [...new Set([...commits.map(c => c.repo), ...prs.map(p => p.repo)])].sort();
    let done = 0;
    await pool(names, 4, async n => {
      const info = (await client.get(`/repos/${n}`)) || {};
      const langs = (await client.get(`/repos/${n}/languages`)) || {};
      const top = Object.fromEntries(Object.entries(langs).sort((a, b) => b[1] - a[1]).slice(0, 12));
      repos[n] = {
        name: n,
        private: info.private === undefined ? true : !!info.private,
        language: info.language === undefined ? null : info.language,
        stars: info.stargazers_count || 0,
        owner_is_user: n.split("/")[0].toLowerCase() === login.toLowerCase(),
        fork: !!info.fork,
        langs: top,
      };
      if (++done % 10 === 0 || done === names.length) log(`  repos: ${done}/${names.length}`);
    });

    if (withLines && commits.length) {
      log("Reading added/deleted lines ...");
      await fetchLines(client, commits);
    }

    log("Reading the contribution calendar ...");
    const [calendar, years] = await fetchCalendar(client, login, year);

    log("Counting new repos ...");
    let newRepos;
    try { newRepos = await fetchNewRepos(client, login, me, year); }
    catch (e) { if (e instanceof CancelError || e instanceof AuthError) throw e; log(`  skipped: ${e.message}`); newRepos = null; }
    return { commits, prs, reviewed, repos, calendar, years, newRepos };
  }

  /** Whole run: token -> data object for the template. */
  async function run(token, year, opts) {
    opts = opts || {};
    const client = new Client(token, opts);
    const me = await client.get("/user");
    if (!me) throw new Error("Could not read your GitHub profile with that token.");
    const r = await collect(client, me.login, me.login, year, opts.withLines !== false);
    if (!r.commits.length) {
      client.log("No commits found. Common reasons: wrong year, commits made with an email that is not linked to " +
        "your GitHub account, or an org that blocks this token (check Settings > Applications / SSO).");
    }
    return buildPayload(me.login, me.name || null, year, r.commits, r.prs, r.reviewed, r.repos, r.calendar, r.years, r.newRepos);
  }

  /** @font-face rules with the two bundled fonts inlined, so a downloaded page needs no font server. */
  async function fontsCss(fetchFn, base) {
    const faces = [["Bricolage Grotesque", "BricolageGrotesque-latin.woff2", "200 800"],
      ["JetBrains Mono", "JetBrainsMono-latin.woff2", "100 800"]];
    const css = [];
    for (const [family, file, weight] of faces) {
      try {
        const res = await fetchFn((base || "") + "fonts/" + file);
        if (!res.ok) continue;
        const bytes = new Uint8Array(await res.arrayBuffer());
        let bin = "";
        for (let i = 0; i < bytes.length; i += 0x8000) bin += String.fromCharCode.apply(null, bytes.subarray(i, i + 0x8000));
        css.push(`@font-face{font-family:'${family}';font-weight:${weight};font-display:swap;` +
          `src:url(data:font/woff2;base64,${btoa(bin)}) format('woff2')}`);
      } catch (e) { /* fonts are optional */ }
    }
    return css.join("");
  }

  const PW = { API, parseMessage, isAi, linesQuery, buildPayload, embed, Client, AuthError, CancelError,
    searchWindowed, collect, run, fontsCss };
  if (typeof module !== "undefined" && module.exports) module.exports = PW;
  else root.PW = PW;
})(typeof globalThis !== "undefined" ? globalThis : this);
