#!/usr/bin/env node
// GameTime/StandInsTermux.js — 1x real-time Discord Game Time idler (Termux / Android / Desktop)
// Zero npm dependencies (requires Node.js 22+ for built-in WebSocket and fetch).
// Direct official Discord endpoints only.

const fs = require("fs");
const os = require("os");
const path = require("path");
const crypto = require("crypto");
const readline = require("readline");
const { spawn, execSync } = require("child_process");

const STATE_DIR = process.env.GAMETIME_STATE_FILE ? path.dirname(process.env.GAMETIME_STATE_FILE) : "";

const CONFIG = {
  TOKEN: process.env.DISCORD_TOKEN || "",
  MANAGED_MODE: process.env.NOTORIOUS_MAXER_MODE === "1",
  CATALOG_CACHE_FILE: STATE_DIR ? path.join(STATE_DIR, "gametime_mobile_catalog.json") : path.join(os.homedir(), ".notorious-catalog.json"),
  STATE_FILE: process.env.GAMETIME_STATE_FILE || path.join(os.homedir(), ".notorious-gametime-mobile-state.json"),
  DEFAULT_GAMES: 3,
  DEFAULT_HOURS_PER_GAME: 10,
  STATUS: "online",                     // online | idle | dnd (avoid invisible)
  HEARTBEAT_MS: 5 * 60 * 1000,          // 5-minute running_game_heartbeat interval
  INITIAL_DELAY_MS: 15 * 1000,          // wait 15s after launch before initial heartbeat
  BADGE_POLL_MS: 25 * 60 * 1000,        // check /users/@me/badges every 25 min
  WAKE_LOCK: true,
  LOCALE: "en-US",
};

const API = "https://discord.com/api/v9";
const CLIENT_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) discord/1.0.9253 Chrome/148.0.7778.280 Electron/42.7.1 Safari/537.36";
const C = { dim: "\x1b[2m", yel: "\x1b[33m", grn: "\x1b[32m", red: "\x1b[31m", off: "\x1b[0m" };
const log = (tag, msg, col = "") => console.log(`${col}  ${new Date().toTimeString().slice(0, 8)} ${tag} · ${msg}${col ? C.off : ""}`);
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const fmtDur = (ms) => {
  const s = Math.max(0, Math.floor(ms / 1000));
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), sec = s % 60;
  return `${String(h).padStart(2, "0")}h:${String(m).padStart(2, "0")}m:${String(sec).padStart(2, "0")}s`;
};

const LAUNCH_ID = crypto.randomUUID();
const LAUNCH_SIG = crypto.randomUUID();
const HEARTBEAT_SESSION = crypto.randomUUID();

function superPropsObj() {
  return {
    os: "Windows",
    browser: "Discord Client",
    release_channel: "stable",
    client_version: "1.0.9253",
    os_version: "10.0.26200",
    os_arch: "x64",
    app_arch: "x64",
    system_locale: CONFIG.LOCALE,
    has_client_mods: false,
    browser_user_agent: CLIENT_UA,
    browser_version: "42.7.1",
    os_sdk_version: "26200",
    client_build_number: 594031,
    native_build_number: 88414,
    client_event_source: null,
    client_app_state: "focused",
    client_launch_id: LAUNCH_ID,
    launch_signature: LAUNCH_SIG,
    client_heartbeat_session_id: HEARTBEAT_SESSION,
  };
}

function makeHeaders(token) {
  const sp = superPropsObj();
  return {
    authorization: token,
    "content-type": "application/json",
    "user-agent": sp.browser_user_agent,
    "x-super-properties": Buffer.from(JSON.stringify(sp)).toString("base64"),
    "x-discord-locale": CONFIG.LOCALE,
    origin: "https://discord.com",
    referer: "https://discord.com/channels/@me",
  };
}

function makeFingerprint(uid) {
  const sha = (s) => crypto.createHash("sha256").update(s).digest();
  const buf = Buffer.alloc(146);
  buf[0] = 1;
  buf[1] = 1;
  buf.writeBigUInt64LE(65432100n, 2);
  buf.writeUInt32LE(1690000000, 10);
  sha(crypto.randomUUID() + uid).copy(buf, 18);
  sha("pe_header_" + uid).copy(buf, 50);
  sha("pe_section_" + uid).copy(buf, 82);
  sha("pe_cert_" + uid).copy(buf, 114);
  const key = sha(uid + "https://discord.com/careers");
  for (let i = 1; i < buf.length; i++) buf[i] ^= key[(i - 1) & 31];
  return buf.toString("base64");
}

let wakeProc = null;
function startWakeLock() {
  if (!CONFIG.WAKE_LOCK) return;
  if (process.platform === "win32") {
    try {
      const ps = "$sig='[DllImport(\"kernel32.dll\")] public static extern uint SetThreadExecutionState(uint esFlags);'; $k=Add-Type -MemberDefinition $sig -Name Win32Wake -Namespace GameTimeWake -PassThru; $k::SetThreadExecutionState(0x80000001)|Out-Null; [Console]::In.ReadLine()|Out-Null";
      wakeProc = spawn("powershell.exe", ["-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden", "-Command", ps], { stdio: ["pipe", "ignore", "ignore"], windowsHide: true });
      wakeProc.on("error", () => { wakeProc = null; });
    } catch {}
  } else {
    try { execSync("termux-wake-lock", { stdio: "ignore" }); } catch {}
  }
}
function stopWakeLock() {
  if (!CONFIG.WAKE_LOCK) return;
  if (process.platform === "win32") {
    if (wakeProc) { try { wakeProc.stdin.end(); } catch {} try { wakeProc.kill(); } catch {} wakeProc = null; }
  } else {
    try { execSync("termux-wake-unlock", { stdio: "ignore" }); } catch {}
  }
}

function ask(question, hidden = false) {
  if (process.stdin.readableEnded) { console.log(question); return Promise.resolve(""); }
  if (process.stdin.isTTY) process.stdin.setRawMode(false);
  const rl = readline.createInterface({ input: process.stdin, output: process.stdout });
  if (hidden && rl._writeToOutput) {
    const orig = rl._writeToOutput.bind(rl);
    let first = true;
    rl._writeToOutput = (s) => {
      if (first) { first = false; orig(s); }
    };
  }
  return new Promise((res) => {
    let answered = false;
    rl.on("SIGINT", () => {
      rl.close();
      if (process.listenerCount("SIGINT")) process.emit("SIGINT", "SIGINT");
      else { stopWakeLock(); process.exit(130); }
    });
    rl.on("close", () => { if (!answered) { answered = true; if (hidden) console.log(); res(""); } });
    rl.question(question, (ans) => { answered = true; rl.close(); if (hidden) console.log(); res(ans.trim()); });
  });
}

function loadState() {
  try {
    const d = JSON.parse(fs.readFileSync(CONFIG.STATE_FILE, "utf8"));
    return { completedIds: [], queue: [], idx: 0, elapsedMs: 0, targetMs: 0, ...d };
  } catch {
    return { completedIds: [], queue: [], idx: 0, elapsedMs: 0, targetMs: 0 };
  }
}
function saveState(st) {
  try { fs.writeFileSync(CONFIG.STATE_FILE, JSON.stringify(st, null, 2)); } catch {}
}

function createGateway(token) {
  let ws = null, hbTimer = null, hbFirst = null, retry = null;
  let seq = null, sid = null, resumeUrl = null, acked = true, missedAcks = 0, want = true, tries = 0, fatalCode = 0, resumeFails = 0;
  let isReady = false, waiters = [];
  const activities = new Map();
  const send = (op, d) => { if (ws && ws.readyState === 1) ws.send(JSON.stringify({ op, d })); };
  const presence = () => ({ status: CONFIG.STATUS, since: 0, activities: [...activities.values()], afk: false });
  const stopBeat = () => { clearTimeout(hbFirst); clearInterval(hbTimer); hbFirst = hbTimer = null; };
  const settle = (v) => { const w = waiters; waiters = []; w.forEach((f) => f(v)); };

  function beat(sock) {
    if (sock !== ws) return;
    if (!acked) { missedAcks++; if (missedAcks >= 2) { drop(sock, 4000); return; } }
    acked = false;
    send(1, seq);
  }
  function connect() {
    clearTimeout(retry);
    if (ws) { try { ws.close(1000); } catch {} ws = null; }
    const resuming = Boolean(sid && seq !== null && resumeUrl);
    const sock = new WebSocket(resuming ? `${resumeUrl}/?v=9&encoding=json` : "wss://gateway.discord.gg/?v=9&encoding=json");
    sock.resuming = resuming;
    ws = sock;
    sock.onmessage = (ev) => {
      if (sock !== ws) return;
      let m; try { m = JSON.parse(ev.data); } catch { return; }
      if (m.s != null) seq = m.s;
      if (m.op === 10) {
        const iv = m.d.heartbeat_interval;
        acked = true; missedAcks = 0; stopBeat();
        hbFirst = setTimeout(() => { beat(sock); hbTimer = setInterval(() => beat(sock), iv); }, iv * Math.random());
        if (resuming) send(6, { token, session_id: sid, seq });
        else send(2, { token, capabilities: 16381, properties: superPropsObj(), presence: presence(), compress: false, client_state: { guild_versions: {} } });
      } else if (m.op === 11) { acked = true; missedAcks = 0; }
      else if (m.op === 1) send(1, seq);
      else if (m.op === 7) drop(sock, 4000);
      else if (m.op === 9) { if (!m.d) { sid = null; seq = null; resumeUrl = null; } drop(sock, 4000); }
      else if (m.op === 0 && (m.t === "READY" || m.t === "RESUMED")) {
        if (m.t === "READY") { sid = m.d.session_id; resumeUrl = m.d.resume_gateway_url; }
        tries = 0; resumeFails = 0; sock.ready = true; isReady = true; settle(true);
        if (activities.size) send(3, presence());
        log("gateway", m.t === "READY" ? "connected" : "resumed", C.grn);
      }
    };
    sock.onerror = () => {};
    sock.onclose = (ev) => closed(sock, ev.code);
  }
  function drop(sock, code) {
    try { sock.close(code); } catch {}
    closed(sock, code);
  }
  function closed(sock, code) {
    if (sock !== ws) return;
    ws = null; stopBeat(); isReady = false;
    if (!want) return;
    if ([4004, 4010, 4011, 4012, 4013, 4014].includes(code)) { want = false; fatalCode = code; settle(false); log("gateway", `closed ${code}, not retrying`, C.red); return; }
    if (sock.resuming && !sock.ready) resumeFails++;
    if ([4007, 4009].includes(code) || resumeFails >= 3) { sid = null; seq = null; resumeUrl = null; resumeFails = 0; }
    if (activities.size) log("gateway", `disconnected (code ${code}), will ${sid && seq !== null && resumeUrl ? "resume" : "reconnect"}`, C.yel);
    tries++;
    const waitMs = Math.min(30000, 2000 * tries) + Math.random() * 2000;
    if (tries === 1 || tries % 5 === 0) log("gateway", `reconnecting (attempt ${tries})...`, C.yel);
    retry = setTimeout(connect, waitMs);
  }
  connect();
  return {
    isUp: () => isReady,
    fatal: () => fatalCode,
    sid: () => sid,
    ready: (ms = 15000) => isReady ? Promise.resolve(true) : new Promise((res) => {
      const fin = (v) => { clearTimeout(t); res(v); };
      const t = setTimeout(() => { waiters = waiters.filter((w) => w !== fin); res(false); }, ms);
      waiters.push(fin);
    }),
    setGame: (game, startedAt) => {
      activities.clear();
      if (game) activities.set(game.id, { name: game.name, type: 0, application_id: game.id, timestamps: { start: startedAt } });
      send(3, presence());
    },
    stop: () => {
      want = false; clearTimeout(retry); stopBeat(); isReady = false; settle(false);
      activities.clear(); send(3, presence());
      const s = ws; ws = null;
      if (s) { try { s.close(1000); } catch {} }
    },
  };
}

async function main() {
  if (typeof WebSocket === "undefined") {
    console.error("Node.js 22+ is required for built-in WebSocket support.");
    process.exit(1);
  }
  startWakeLock();
  const quitEarly = () => { stopWakeLock(); process.exit(130); };
  process.on("SIGINT", quitEarly);

  if (CONFIG.MANAGED_MODE) {
    console.log(`${C.yel}  ────────────────────────────────────────────────────────────${C.off}`);
    console.log(`${C.yel}  Notorious maxer · Mobile Stand-ins${C.off} ${C.dim}(1x real-time · 24h/day cap)${C.off}`);
    console.log(`${C.yel}  ────────────────────────────────────────────────────────────${C.off}`);
  }
  let token = CONFIG.TOKEN.trim();
  if (!CONFIG.MANAGED_MODE && !token) {
    token = (await ask("Discord account token (hidden): ", true)).replace(/^["'`]+|["'`]+$/g, "");
  }
  if (!token) {
    log("auth", "no token provided, launch via Notorious maxer or set DISCORD_TOKEN", C.red);
    stopWakeLock();
    process.exit(2);
  }

  let me = null;
  while (!me) {
    let r;
    try {
      r = await fetch(`${API}/users/@me?with_analytics_token=true`, { headers: makeHeaders(token), signal: AbortSignal.timeout(10000) });
    } catch (e) {
      log("auth", `could not reach Discord (${e.message}), retrying in 15s`, C.yel);
      await sleep(15000);
      continue;
    }
    if (!r.ok && r.status !== 401 && r.status !== 403) {
      log("auth", `Discord answered HTTP ${r.status}, retrying in 15s`, C.yel);
      await sleep(15000);
      continue;
    }
    if (r.ok) {
      me = await r.json();
    } else {
      log("auth", `token rejected (HTTP ${r.status})`, C.red);
      stopWakeLock();
      process.exit(2);
    }
  }
  let analyticsToken = me.analytics_token;
  let analyticsAt = Date.now();
  log("auth", `logged in as ${me.global_name || me.username}`, C.grn);

  try {
    const cr = await fetch(`${API}/users/@me/consent`, { headers: makeHeaders(token), signal: AbortSignal.timeout(10000) });
    if (cr.ok) {
      const cj = await cr.json();
      const off = ["personalization", "usage_statistics"].filter((k) => !(cj[k] && cj[k].consented));
      if (off.length) log("consent", `OFF: ${off.join(", ")} — enable Data & Privacy personalization or Game Time won't count!`, C.red);
      else log("consent", "personalization & usage_statistics are ON", C.grn);
    }
  } catch {}

  const pollBadges = async () => {
    try {
      const br = await fetch(`${API}/users/@me/badges`, { headers: makeHeaders(token), signal: AbortSignal.timeout(10000) });
      if (!br.ok) return;
      const bd = await br.json();
      const gt = (bd.badges || []).find((b) => b && b.name === "Game Time");
      const gv = (bd.badges || []).find((b) => b && b.name === "Game Variety");
      const gtCur = gt && gt.progress && gt.progress[0] ? gt.progress[0].current : "?";
      const gvCur = gv && gv.progress && gv.progress[0] ? gv.progress[0].current : "?";
      log("badge", `Game Time: ${gtCur}h (${(gt && gt.info_label) || "n/a"}) · Game Variety: ${gvCur}`);
    } catch {}
  };
  await pollBadges();

  let rawGames = null;
  try {
    const cc = JSON.parse(fs.readFileSync(CONFIG.CATALOG_CACHE_FILE, "utf8"));
    if (Array.isArray(cc.games) && Date.now() - cc.at < 24 * 3600000) {
      rawGames = cc.games;
      log("catalog", `${rawGames.length} verified Windows titles loaded (cached)`, C.grn);
    }
  } catch {}
  if (!rawGames) {
    log("catalog", "loading detectable Windows games...");
    const catRes = await fetch(`${API}/applications/detectable`, { headers: makeHeaders(token), signal: AbortSignal.timeout(60000) });
    if (!catRes.ok) throw new Error(`Failed to load detectable games: HTTP ${catRes.status}`);
    rawGames = await catRes.json();
    try {
      const slim = rawGames.filter((g) => g && g.id && g.name && Array.isArray(g.executables) && g.executables.some((e) => e && e.os === "win32" && e.name))
        .map((g) => ({ id: g.id, name: g.name, executables: g.executables.filter((e) => e && e.os === "win32" && e.name).slice(0, 1) }));
      fs.writeFileSync(CONFIG.CATALOG_CACHE_FILE, JSON.stringify({ at: Date.now(), games: slim }));
    } catch {}
    log("catalog", `${rawGames.length} titles loaded`, C.grn);
  }
  const winGames = rawGames
    .filter((g) => g && g.id && g.name && Array.isArray(g.executables) && g.executables.some((e) => e && e.os === "win32" && e.name))
    .map((g) => ({ id: String(g.id), name: g.name, exeName: path.basename(g.executables.find((e) => e.os === "win32" && e.name).name) }));
  if (!winGames.length) throw new Error("No detectable Windows games found");

  let state = loadState();
  const hasSaved = Array.isArray(state.queue) && state.queue.length > 0 && state.idx < state.queue.length;
  let resume = false;
  if (hasSaved) {
    const cur = state.queue[state.idx];
    const ans = await ask(`\nResume saved run? [${state.idx + 1}/${state.queue.length}: ${cur.name}, ${fmtDur(state.elapsedMs)} / ${state.targetMs ? fmtDur(state.targetMs) : "∞"}] (Y/n): `);
    resume = !/^n/i.test(ans);
  }

  if (!resume) {
    const nIn = await ask(`\nHow many games? [${CONFIG.DEFAULT_GAMES}] (0 = unlimited): `);
    const count = nIn === "" ? CONFIG.DEFAULT_GAMES : Math.max(0, parseInt(nIn, 10) || 0);
    const hIn = await ask(`Hours per game? [${CONFIG.DEFAULT_HOURS_PER_GAME}] (0 = unlimited): `);
    const hours = hIn === "" ? CONFIG.DEFAULT_HOURS_PER_GAME : Math.max(0, parseFloat(hIn) || 0);
    const qIn = await ask("Search a game name or press Enter for random unplayed games: ");

    const doneSet = new Set(state.completedIds || []);
    let pool = winGames.filter((g) => !doneSet.has(g.id));
    if (!pool.length) pool = [...winGames];

    const picked = [];
    if (qIn) {
      const ql = qIn.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
      const matches = winGames.filter((g) => g.name.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase().includes(ql)).slice(0, 10);
      if (matches.length) {
        matches.forEach((g, i) => console.log(`  [${i + 1}] ${g.name}`));
        const pickIdx = parseInt(await ask("Pick # [1]: "), 10) || 1;
        const chosen = matches[Math.max(0, Math.min(matches.length - 1, pickIdx - 1))];
        if (chosen) picked.push(chosen);
      } else {
        console.log("  No match found, using random games instead.");
      }
    }
    const need = count === 0 ? 1 : count;
    const avail = pool.filter((g) => !picked.some((p) => p.id === g.id));
    for (let i = avail.length - 1; i > 0; i--) {
      const j = Math.floor(Math.random() * (i + 1));
      [avail[i], avail[j]] = [avail[j], avail[i]];
    }
    while (picked.length < need && avail.length) picked.push(avail.shift());

    state = {
      completedIds: state.completedIds || [],
      queue: picked,
      idx: 0,
      elapsedMs: 0,
      targetMs: hours > 0 ? hours * 3600000 : 0,
      unlimitedCount: count === 0,
    };
    saveState(state);
  }

  let seq = 10 + Math.floor(Math.random() * 20);
  const fingerprint = makeFingerprint(String(me.id));
  const refreshAnalytics = async () => {
    if (analyticsToken && Date.now() - analyticsAt < 12 * 3600000) return analyticsToken;
    const r = await fetch(`${API}/users/@me?with_analytics_token=true`, { headers: makeHeaders(token), signal: AbortSignal.timeout(10000) });
    if (r.ok) {
      const d = await r.json();
      if (d.analytics_token) { analyticsToken = d.analytics_token; analyticsAt = Date.now(); }
    }
    return analyticsToken;
  };

  const postScience = async (events) => {
    let tok = await refreshAnalytics();
    if (!tok) return false;
    const doPost = (t) => fetch(`${API}/science`, {
      method: "POST",
      headers: makeHeaders(token),
      body: JSON.stringify({ token: t, events }),
      signal: AbortSignal.timeout(30000),
    });
    let r = await doPost(tok);
    if (r.status === 401 || r.status === 403) {
      log("auth", `/science HTTP ${r.status}, refreshing analytics_token...`, C.yel);
      analyticsAt = 0;
      tok = await refreshAnalytics();
      if (!tok) return false;
      r = await doPost(tok);
    }
    return r.status === 204 || r.ok;
  };

  const buildLaunch = (game) => ({
    type: "launch_game",
    properties: {
      client_track_timestamp: Date.now(),
      client_heartbeat_session_id: HEARTBEAT_SESSION,
      event_sequence_number: ++seq,
      game: game.name,
      game_id: game.id,
      verified: true,
      elevated: false,
      is_launcher: false,
      game_platform: "desktop",
      detection_method: "verified_game",
      is_overlay_enabled: false,
      is_overlay_game_enabled: true,
      is_overlay_game_source: "OOP_DEFAULT_DATABASE",
      fullscreen_type: "UNKNOWN",
      hardware_display_count: 1,
      overlay_method: "Disabled",
      activity_status_enabled: true,
      activity_status_shared_guilds: [],
      current_user_status: CONFIG.STATUS,
      game_detection_enabled: true,
      executable_path: game.exeName,
      voice_channel_id: null, voice_channel_type: null, voice_channel_bitrate: null, voice_channel_guild_id: null,
      hidden_by_distributor: false, game_metadata: null,
      client_performance_cpu: null, client_performance_memory: null, cpu_core_count: null,
      accessibility_features: 0,
      rendered_locale: CONFIG.LOCALE,
      launch_signature: LAUNCH_SIG,
      client_rtc_state: null,
      client_app_state: "focused",
      client_send_timestamp: Date.now(),
      executable_fingerprint: fingerprint,
    },
  });

  const buildBeat = (game, sessionId, durationMs, initial, final) => ({
    type: "running_game_heartbeat",
    properties: {
      client_track_timestamp: Date.now(),
      client_heartbeat_session_id: HEARTBEAT_SESSION,
      event_sequence_number: ++seq,
      game_id: game.id,
      game_name: game.name,
      game_metadata: null,
      game_executable: game.exeName,
      game_detection_enabled: true,
      initial_heartbeat: initial,
      final_heartbeat: final,
      game_session_id: sessionId,
      duration_tracked_ms: Math.max(0, Math.round(durationMs)),
      rtc_connection_id: null,
      media_session_id: null,
      launch_signature: LAUNCH_SIG,
      client_app_state: "focused",
      client_send_timestamp: Date.now(),
    },
  });

  const gw = createGateway(token);
  await gw.ready();

  let stopping = false, actToken = null, inflight = null, flushing = null, wasDown = false, downAt = 0;
  let sessionId = crypto.randomUUID(), startedAt = Date.now(), lastBeatAt = Date.now(), actBeatAt = Date.now(), initialSent = false, initialSciOk = false, initialActOk = false, initialNextTryAt = 0, initialTries = 0, nextBeatTryAt = 0;
  const postActivity = async (game, durationSec, closed) => {
    try {
      const body = { application_id: game.id, share_activity: true };
      if (actToken) body.token = actToken;
      if (durationSec > 0) body.duration = Math.min(1800, Math.round(durationSec));
      if (closed) body.closed = true;
      const r = await fetch(`${API}/activities`, {
        method: "POST", headers: makeHeaders(token), body: JSON.stringify(body), signal: AbortSignal.timeout(15000),
      });
      if (!r.ok) {
        const errTxt = await r.text().catch(() => "");
        if (r.status === 400 && errTxt.includes("40014") && actToken) {
          log("activity", "activity token expired (40014), starting a fresh session...", C.yel);
          actToken = null;
          if (!closed) return await postActivity(game, durationSec, false);
        }
        log("activity", `POST /activities -> HTTP ${r.status} ${errTxt.slice(0, 200)}`, C.red);
        return false;
      }
      const d = await r.json();
      if (d && d.token) actToken = d.token;
      return true;
    } catch (e) { log("activity", `POST /activities failed (${e.message})`, C.red); return false; }
  };
  let lastBadgeAt = Date.now();
  const totalRunStart = Date.now();

  const startCurrentGame = () => {
    const game = state.queue[state.idx];
    actToken = null;
    sessionId = crypto.randomUUID();
    startedAt = Date.now();
    lastBeatAt = startedAt;
    actBeatAt = startedAt;
    initialSent = false; initialSciOk = false; initialActOk = false; initialNextTryAt = 0; initialTries = 0; nextBeatTryAt = 0;
    gw.setGame(game, startedAt);
    const label = state.unlimitedCount ? `${state.idx + 1}` : `${state.idx + 1}/${state.queue.length}`;
    const goal = state.targetMs ? fmtDur(state.targetMs) : "unlimited";
    log("stand-in", `[${label}] playing ${game.name} (${fmtDur(state.elapsedMs)} / ${goal})`, C.yel);
  };

  const flushFinal = () => flushing || (flushing = (async () => {
    const game = state.queue[state.idx];
    gw.setGame(null, 0);
    const sciOpen = initialSent, actOpen = initialSent || initialActOk;
    initialSent = false; initialActOk = false;
    if (!game || !actOpen) return;
    const end = wasDown && downAt ? downAt : Date.now();
    const actOk = await postActivity(game, Math.max(1, (end - actBeatAt) / 1000), true);
    actToken = null;
    log("activity", `closed session (${game.name}) -> ${actOk ? "OK" : "failed"}`);
    if (!sciOpen) return;
    const elapsed = end - lastBeatAt;
    if (elapsed >= 60000) {
      const ok = await postScience([buildBeat(game, sessionId, elapsed, false, true)]).catch(() => false);
      if (ok) { state.elapsedMs += elapsed; saveState(state); }
      log("science", `final heartbeat (${game.name}) -> ${ok ? "204 OK" : "failed"}`);
    } else {
      log("science", `final heartbeat skipped (${Math.round(elapsed / 1000)}s since last beat < 60s)`, C.dim);
    }
  })().finally(() => { flushing = null; }));

  const shutdown = async () => {
    if (stopping) return;
    stopping = true;
    wakeSleep();
    console.log();
    log("stand-in", `stopping after ${fmtDur(Date.now() - totalRunStart)}...`, C.yel);
    if (inflight) await inflight.catch(() => {});
    await flushFinal();
    gw.stop();
    stopWakeLock();
    process.exit(0);
  };

  process.off("SIGINT", quitEarly);
  process.on("SIGINT", shutdown);
  process.on("SIGTERM", shutdown);
  process.on("SIGHUP", shutdown);
  let changeRequested = false;
  let wakeLoop = null;
  const wakeSleep = () => { const f = wakeLoop; wakeLoop = null; if (f) f(); };
  const waitLoop = (ms) => new Promise((res) => {
    const t = setTimeout(() => { if (wakeLoop === done) wakeLoop = null; res(); }, ms);
    const done = () => { clearTimeout(t); res(); };
    wakeLoop = done;
  });
  let cmdRl = null;
  const startCmdListener = () => {
    if (cmdRl) { try { cmdRl.close(); } catch {} cmdRl = null; }
    cmdRl = readline.createInterface({ input: process.stdin });
    cmdRl.on("line", (line) => {
      const cmd = line.trim().toLowerCase();
      if (cmd === "change") {
        changeRequested = true;
        log("stand-in", "ending current session to pick a new game...", C.yel);
        wakeSleep();
      }
    });
  };
  const stopCmdListener = () => {
    if (cmdRl) { try { cmdRl.close(); } catch {} cmdRl = null; }
  };
  startCmdListener();
  console.log(`${C.dim}  Type "change" + Enter to switch game/hours · Ctrl+C to stop & save (24h/day cap).${C.off}`);

  startCurrentGame();

  while (!stopping) {
    if (changeRequested) {
      changeRequested = false;
      stopCmdListener();
      await flushFinal();
      const newCountAns = await ask("\nHow many games? [3] (0 = unlimited): ");
      const newCount = newCountAns === "" ? 3 : Math.max(0, parseInt(newCountAns, 10) || 0);
      const newHoursAns = await ask("Hours per game? [10] (0 = unlimited): ");
      const newHours = newHoursAns === "" ? 10 : Math.max(0, parseFloat(newHoursAns) || 0);
      const newPicked = [];
      while (true) {
        const qIn2 = await ask("Search a game name or press Enter for random unplayed games: ");
        if (!qIn2) break;
        const ql2 = qIn2.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
        const m2 = winGames.filter((g) => g.name.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase().includes(ql2)).slice(0, 10);
        if (m2.length) {
          m2.forEach((g, i) => console.log(`  [${i + 1}] ${g.name}`));
          const pIdx = parseInt(await ask("Pick # [1]: "), 10) || 1;
          const ch = m2[Math.max(0, Math.min(m2.length - 1, pIdx - 1))];
          if (ch) newPicked.push(ch);
          break;
        } else {
          console.log("  No match found. Try another search (or press Enter for random unplayed games).");
        }
      }
      const need2 = newCount === 0 ? 1 : newCount;
      const doneSet2 = new Set(state.completedIds || []);
      let avail2 = winGames.filter((g) => !doneSet2.has(g.id) && !newPicked.some((p) => p.id === g.id));
      if (!avail2.length) avail2 = winGames.filter((g) => !newPicked.some((p) => p.id === g.id));
      for (let i = avail2.length - 1; i > 0; i--) {
        const j = Math.floor(Math.random() * (i + 1));
        [avail2[i], avail2[j]] = [avail2[j], avail2[i]];
      }
      state.queue = [...newPicked, ...avail2].slice(0, need2);
      state.idx = 0;
      state.elapsedMs = 0;
      state.targetMs = newHours > 0 ? Math.round(newHours * 3600000) : 0;
      state.unlimitedCount = newCount === 0;
      saveState(state);
      startCurrentGame();
      startCmdListener();
      continue;
    }
    await waitLoop(5000);
    if (stopping) break;
    const now = Date.now();
    const game = state.queue[state.idx];
    if (!gw.isUp()) {
      if (gw.fatal()) {
        log("gateway", gw.fatal() === 4004 ? "Discord rejected the token, log in again" : `Discord closed the connection for good (code ${gw.fatal()})`, C.red);
        stopping = true;
        gw.stop();
        stopWakeLock();
        process.exit(gw.fatal() === 4004 ? 2 : 4);
      }
      if (!wasDown) { wasDown = true; downAt = now; log("net", "gateway/network down, pausing until reconnected...", C.yel); }
      continue;
    }
    if (wasDown) {
      wasDown = false;
      if (downAt) { lastBeatAt += (now - downAt); actBeatAt += (now - downAt); downAt = 0; }
      gw.setGame(game, startedAt);
      log("net", "reconnected, restored Playing status & resumed", C.grn);
    }

    if (!initialSent && now - startedAt >= CONFIG.INITIAL_DELAY_MS && now >= initialNextTryAt) {
      inflight = Promise.all([
        initialSciOk ? true : postScience([buildLaunch(game), buildBeat(game, sessionId, 0, true, false)]).catch(() => false),
        initialActOk ? true : postActivity(game, 0, false),
      ]);
      const [ok, actOk] = await inflight;
      inflight = null;
      if (actOk && !initialActOk) actBeatAt = now;
      initialSciOk = initialSciOk || ok; initialActOk = initialActOk || actOk;
      let note = "";
      if (initialSciOk && initialActOk) {
        initialSent = true;
        lastBeatAt = now;
      } else {
        initialTries++;
        if (initialTries >= 5) {
          initialSent = true;
          lastBeatAt = now;
          note = " (giving up after 5 tries, continuing with heartbeats)";
        } else {
          initialNextTryAt = now + 30000;
          note = ` (retrying in 30s, ${initialTries}/5)`;
        }
      }
      log("science", `initial launch + heartbeat -> ${ok ? "204 OK" : "failed"} · activity -> ${actOk ? "OK" : "failed"}${note}`, note ? C.yel : C.grn);
    }

    const elapsed = now - lastBeatAt, actElapsed = now - actBeatAt;
    if (initialSent && elapsed >= CONFIG.HEARTBEAT_MS && now >= nextBeatTryAt) {
      inflight = Promise.all([
        postScience([buildBeat(game, sessionId, elapsed, false, false)]).catch(() => false),
        actElapsed >= 60000 ? postActivity(game, actElapsed / 1000, false) : null,
      ]);
      const [ok, actOk] = await inflight;
      inflight = null;
      if (actOk) actBeatAt = now;
      if (ok) {
        lastBeatAt = now;
        nextBeatTryAt = 0;
        state.elapsedMs += elapsed;
        saveState(state);
        const goal = state.targetMs ? fmtDur(state.targetMs) : "∞";
        log("heartbeat", `${game.name} · ${fmtDur(state.elapsedMs)} / ${goal} (+${Math.round(elapsed / 60000)}m credited)`, C.grn);
      } else {
        log("heartbeat", "science post failed, retrying in 30s", C.red);
        nextBeatTryAt = now + 30000;
      }
    }

    if (stopping) break;

    if (state.targetMs > 0 && state.elapsedMs >= state.targetMs) {
      await flushFinal();
      if (!state.completedIds.includes(game.id)) state.completedIds.push(game.id);
      log("stand-in", `finished ${game.name} (${fmtDur(state.elapsedMs)})`, C.grn);
      state.idx++;
      state.elapsedMs = 0;
      if (state.unlimitedCount) {
        const doneSet = new Set(state.completedIds);
        const nextPool = winGames.filter((g) => !doneSet.has(g.id));
        const nextGame = (nextPool.length ? nextPool : winGames)[Math.floor(Math.random() * (nextPool.length || winGames.length))];
        state.queue.push(nextGame);
      }
      saveState(state);
      if (state.idx >= state.queue.length) {
        log("stand-in", "all stand-in games completed! (badge syncs within 24-48h)", C.grn);
        gw.stop();
        stopWakeLock();
        process.exit(0);
      }
      startCurrentGame();
    }

    if (now - lastBadgeAt >= CONFIG.BADGE_POLL_MS) {
      lastBadgeAt = now;
      await pollBadges();
    }
  }
}

main().catch((e) => { log("error", e && e.message ? e.message : String(e), C.red); stopWakeLock(); process.exit(1); });
