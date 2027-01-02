// Streamer/Streamer.js
const fs = require("fs");
const path = require("path");
const crypto = require("crypto");
const readline = require("readline");
const { spawn, execFile, execFileSync } = require("child_process");
const { format } = require("util");

const ON_PHONE = process.platform === "android" || !!process.env.TERMUX_VERSION || fs.existsSync("/data/data/com.termux");

const CONFIG = {
  tokenFile: path.join(__dirname, "streamertoken2.json"),
  handoffFile: path.join(__dirname, "streamertoken_handoff.json"),
  statsFile: path.join(__dirname, "streamer_stats.json"),
  debugLog: path.join(__dirname, "streamer_debug.log"),
  ffmpeg: process.env.FFMPEG_PATH || "ffmpeg",
  videoFile: path.join(__dirname, "assets", "video.mp4"),
  width: 320,
  height: 180,
  fps: 5,
  stampOnly: true,
  bitrateKbps: 120,
  maxBitrateKbps: 160,
  withAudio: true,
  autoRestart: true,
  restartDelayMs: 4000,
  settleMs: 30000,
  joinTimeoutMs: 60000,
  joinTries: 5,
  preFeedMs: 5000,
  endWaitMs: 12000,
  statusEverySec: 10,
  onlyCountWithViewers: true,
  science: true,
  preview: true,
  previewEveryMs: 300000,
  op4Flags: 2,
  op41: true,
  op22: true,
  op16: false,
  qos: false,
  qosEveryMs: 41000,
  debug: false,
  extraEvents: true,
  userPremiumTier: "auto",
  startSciWithViewer: true,
  viewerGraceMs: 3000,
  checkConsent: true,
  grantConsent: false,
  maxSessionHours: 10,
  modes: [
    { capHours: 1, breakMin: 15 },
    { capHours: 2, breakMin: 15 },
    { capHours: 10, breakMin: 30 },
  ],
  capBreakMin: 60,
  minRunSec: 120,
  badgePollMs: 3600000,
  ledgerCheckpointSec: 20,
  watchdog: true,
  netTargets: [
    { url: "https://discord.com/api/v9/gateway", expect: '"url"' },
  ],
  netProbeMs: ON_PHONE ? 8000 : 2000, netProbeDownMs: 1000, netProbeTimeoutMs: 4000,
  netFailsToDown: 3,
  netFailsHardToDown: 2,
  netStallLagMs: 250,
  netGatewayFreshMs: 10000,
  netFlapWindowMs: 300000, netFlapLimit: 3, netStableProbes: 3,
  gatewayDownMs: 20000,
  gatewayGiveUpMs: 1800000,
  freezeMs: 12000,
  firstFrameMs: 30000,
  streamLostMs: 5000,
  socketSilentMs: 90000,
  countFrameFreshMs: 4000,
  requireSciAck: true,
  abortGraceMs: 4000,
  rejoinBackoffMaxMs: 30000,
};

const sleep = ms => new Promise(r => setTimeout(r, ms));
const uuid = () => crypto.randomUUID();
const causeOf = e => String((e && e.cause && (e.cause.code || e.cause.message)) || (e && e.message) || e);
const pretty = !!process.stdout.isTTY && !process.env.NO_COLOR;
const paint = (c, s) => (pretty && c ? `\x1b[${c}m${s}\x1b[0m` : s);

let logFd = null, logSize = 0;
const hide = s => String(s).replace(/("token"\s*:\s*")[^"]*/gi, "$1…").replace(/(\btoken[:=]\s*)[^\s,"'}\x1b]+/gi, "$1…")
  .replace(/[A-Za-z0-9_-]{16,}\.[A-Za-z0-9_-]{4,}\.[A-Za-z0-9_-]{20,}/g, "…");
const toFile = text => {
  if (logFd === false) return;
  try {
    if (logFd === null || logSize > 5e6) {
      if (logFd !== null) fs.closeSync(logFd);
      try { if (fs.statSync(CONFIG.debugLog).size > 5e6) fs.renameSync(CONFIG.debugLog, CONFIG.debugLog + ".1"); } catch {}
      logFd = fs.openSync(CONFIG.debugLog, "a", 0o600);
      logSize = 0;
    }
    const stamp = new Date(Date.now() - new Date().getTimezoneOffset() * 60000).toISOString().replace("T", " ").slice(0, 23);
    text = hide(String(text).replace(/\x1b\[[0-9;]*m/g, ""));
    logSize += fs.writeSync(logFd, `${stamp} ${text.trimStart()}\n`);
  } catch (e) {
    logFd = false;
    console.log(logLine("hint", `could not write ${path.basename(CONFIG.debugLog)} (${e.code || e.message}), going on without it`));
  }
};
const show = (line, plain, debug) => { toFile(plain); if (!debug || CONFIG.debug) console.log(debug ? hide(line) : line); };
const say = (c, ...a) => { const s = format(...a); show(paint(c, s), s); };
const sayDebug = (...a) => { const s = format(...a); show(paint(90, s), s, true); };
const TAG_COLOR = { stream: 80, feed: 80, preview: 80, ffmpeg: 80, science: 141, ledger: 43, stats: 43, badge: 43,
  net: 75, gateway: 75, voice: 75, premium: 75, consent: 75 };
const BAD = /\b(failed|error|could not|cannot|giving up|rejected|not count(ed)?)\b|connection lost/i;
const GOOD = /^(live:|LIVE \(\d+ viewers?\)|joined|recovered|internet back)/;
const logLine = (tag, msg) => {
  const time = new Date().toTimeString().slice(0, 8);
  if (!pretty) return `  ${time} ${tag} · ${msg}`;
  const c = tag === "hint" ? 33 : tag === "error" || (tag === "watchdog" && !/^(cap|stopping)\b/.test(msg)) || BAD.test(msg) ? 31 : GOOD.test(msg) ? 32 : 0;
  return `  ${paint(90, time)}  ${paint(c || (TAG_COLOR[tag] && "38;5;" + TAG_COLOR[tag]), tag.padEnd(8))} · ${paint(c, msg)}`;
};
const log = (tag, msg) => show(logLine(tag, msg), `${tag.padEnd(8)} · ${msg}`);
const logDebug = (tag, msg) => show(logLine(tag, msg), `${tag.padEnd(8)} · ${msg}`, true);
const libLog = { write: s => {
  for (const l of String(s).split("\n")) {
    const lvl = (/^\s*([A-Z]+) /.exec(l) || [])[1], bad = /^(WARN|ERROR|FATAL)$/.test(lvl);
    if (l.trim()) show(paint(lvl === "WARN" ? 33 : bad ? 31 : 90, l), l, !bad);
  }
  return true;
} };

const fmtTimer = s => {
  s = Math.max(0, Math.floor(s));
  const p = n => String(n).padStart(2, "0");
  return `${p(Math.floor(s / 3600))}h:${p(Math.floor((s % 3600) / 60))}m:${p(s % 60)}s`;
};
const hostOf = ep => String(ep || "").replace(/^[a-z]+:\/\//, "").replace(/\/.*$/, "").replace(/:\d+$/, "");
const regionOf = host => {
  const h = String(host || "").split(".")[0];
  const m = h.match(/^((?:c-)?[a-z]+)\d/);
  return m ? m[1] : (h.replace(/\d+$/, "").replace(/-+$/, "") || null);
};
const rhythm = m => `${m.capHours} hour${m.capHours === 1 ? "" : "s"} on, ${m.breakMin} min break, repeat`;
const rnd = (a, b) => a + Math.floor(Math.random() * (b - a + 1));

const VOICE_BACKEND = "0.22.4";
const STREAM_BACKEND = "0.22.4+shauno.link.protocol.awareness-e5c426be5";
const RTC_WORKER = "1.7.10";
const backendFor = host => (String(host || "").startsWith("c-") ? STREAM_BACKEND : VOICE_BACKEND);

const parseChannelRef = raw => {
  raw = String(raw || "").trim();
  if (!raw) return null;
  const m = raw.match(/channels\/(\d+|@me)\/(\d{17,21})/);
  if (m) return { guildId: /^\d+$/.test(m[1]) ? m[1] : null, channelId: m[2] };
  const all = raw.match(/\d{17,21}/g);
  return all ? { guildId: null, channelId: all[all.length - 1] } : null;
};

const UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) discord/1.0.9253 Chrome/148.0.7778.280 Electron/42.7.1 Safari/537.36";
const localProps = () => ({
  os: "Windows", browser: "Discord Client", release_channel: "stable", client_version: "1.0.9253",
  os_version: "10.0.26200", os_arch: "x64", app_arch: "x64", system_locale: "en-US", has_client_mods: false,
  browser_user_agent: UA, browser_version: "42.7.1", os_sdk_version: "26200",
  client_build_number: 594031, native_build_number: 88414, client_event_source: null, client_app_state: "focused",
});

async function makeIdentity() {
  const props = localProps();
  const ids = { launchId: uuid(), launchSignature: uuid(), heartbeatSession: uuid() };
  props.client_launch_id = ids.launchId;
  props.launch_signature = ids.launchSignature;
  props.client_heartbeat_session_id = ids.heartbeatSession;
  return { ...ids, launchTs: Date.now(), props, superProps: Buffer.from(JSON.stringify(props)).toString("base64") };
}

function makeScience(token, ident) {
  let analytics = null;
  let seq = rnd(15, 34);
  const uuidBase = Buffer.concat([crypto.randomBytes(16), crypto.randomBytes(2), Buffer.from([0, 0])]);
  const clientUuid = n => { const b = Buffer.alloc(24); uuidBase.copy(b); b.writeUInt32LE(Math.max(n, 0) >>> 0, 20); return b.toString("base64"); };
  const getAnalytics = async () => {
    if (analytics) return analytics;
    try {
      const r = await fetch("https://discord.com/api/v9/users/@me?with_analytics_token=true", {
        headers: { authorization: token, "user-agent": UA, "x-super-properties": ident.superProps },
        signal: AbortSignal.timeout(10000),
      });
      if (r.ok) analytics = (await r.json()).analytics_token || null;
    } catch (e) { log("science", "analytics token fetch failed: " + causeOf(e)); }
    return analytics;
  };
  const post = async events => {
    let tok = await getAnalytics();
    for (let i = 0; !tok && i < 2; i++) { await sleep(4000); tok = await getAnalytics(); }
    if (!tok) return [false, "no analytics token"];
    const now = Date.now();
    const body = {
      token: tok,
      events: events.map(([type, props, ago = 0]) => {
        const n = ++seq;
        const track = now - ago;
        return {
          type,
          properties: {
            client_track_timestamp: track,
            client_heartbeat_session_id: ident.heartbeatSession,
            event_sequence_number: n,
            ...props,
            client_performance_memory: 0,
            accessibility_features: 524544,
            rendered_locale: "en-US",
            uptime_app: Math.max(0, Math.floor((track - ident.launchTs) / 1000)),
            launch_signature: ident.launchSignature,
            client_rtc_state: "RTC_CONNECTED",
            client_app_state: "focused",
            client_viewport_width: 1100,
            client_viewport_height: 720,
            ...props,
            client_uuid: clientUuid(n - 3),
            client_send_timestamp: now,
          },
        };
      }),
    };
    try {
      const r = await fetch("https://discord.com/api/v9/science", {
        method: "POST",
        headers: {
          authorization: token, "content-type": "application/json", origin: "https://discord.com",
          referer: "https://discord.com/channels/@me", "user-agent": UA, "x-super-properties": ident.superProps,
        },
        body: JSON.stringify(body),
        signal: AbortSignal.timeout(10000),
      });
      return [r.status === 204, String(r.status)];
    } catch (e) {
      return [false, String((e && e.cause && e.cause.code) || (e && e.message) || e)];
    }
  };
  return { post };
}

async function consentCheck(token, ident, grant) {
  const headers = {
    authorization: token, "content-type": "application/json", origin: "https://discord.com",
    referer: "https://discord.com/channels/@me", "user-agent": UA, "x-super-properties": ident.superProps,
  };
  const url = "https://discord.com/api/v9/users/@me/consent";
  try {
    const r = await fetch(url, { headers, signal: AbortSignal.timeout(10000) });
    if (!r.ok) { log("consent", `read failed: HTTP ${r.status}`); return; }
    const j = await r.json();
    const off = ["personalization", "usage_statistics"].filter(k => !(j[k] && j[k].consented));
    if (!off.length) { logDebug("consent", "personalization and usage_statistics are both on"); return; }
    log("consent", `OFF: ${off.join(", ")} (streaming badge progress will not count)`);
    const NAMES = { personalization: "Use data to personalize my Discord experience", usage_statistics: "Use data to improve Discord" };
    if (!grant) { log("consent", `turn on User Settings > Data & Privacy > ${off.map(k => NAMES[k] || k).join(" and ")}, then start again`); return; }
    const p = await fetch(url, { method: "POST", headers, body: JSON.stringify({ grant: off, revoke: [] }), signal: AbortSignal.timeout(10000) });
    log("consent", `grant ${off.join(", ")} -> HTTP ${p.status}`);
  } catch (e) { log("consent", "check failed: " + causeOf(e)); }
}

const GUILD_TIER = { NONE: 0, TIER_1: 1, TIER_2: 2, TIER_3: 3 };

const connEvents = (c, o) => {
  const part = o.ctx === "stream" ? { participant_type: "streamer" } : {};
  const aw = rnd(100, 400), au = rnd(60, 250), cn = rnd(500, 900), ice = rnd(80, 300), rc = rnd(100, 320);
  const total = aw + au + cn + ice + rc + rnd(0, 12);
  return [
    ["voice_connection_connecting", {
      input_device: "Default", input_device_count: 1, output_device: "Default", output_device_count: 1,
      camera_device: "Default", camera_device_count: 1, guild_id: c.guildId, channel_id: c.channelId,
      rtc_connection_id: o.rtc, hostname: o.host || null, connect_count: 1, context: o.ctx, channel_type: 2,
      ...part, is_muted: true, join_voice_id: o.joinId, connection_serial: o.serial, client_rtc_state: o.state,
    }, o.ago[0]],
    ["voice_connection_success", {
      guild_id: c.guildId, channel_id: c.channelId, channel_type: 2, rtc_connection_id: o.rtc, context: o.ctx,
      voice_backend_version: o.backend, rtc_worker_backend_version: RTC_WORKER, hostname: o.host || null,
      port: 19302, protocol: "webrtc", cloudflare_best_region: null, connect_time: total, connect_count: 1,
      audio_subsystem: "standard", audio_layer: "", automatic_audio_subsystem: true, media_session_id: o.msid,
      ...part, join_voice_id: o.joinId, is_camera_enabled: false, video_supported: true,
      state_awaiting_endpoint_ms: aw, state_authenticating_ms: au, state_connecting_ms: cn, state_disconnected_ms: 0,
      state_ice_checking_ms: ice, state_no_route_ms: 0, state_rtc_connecting_ms: rc, state_rtc_disconnected_ms: 0,
    }, o.ago[1]],
    ["voice_connection_ttc_collected", {
      rtc_connection_id: o.rtc, hostname: o.host || null, time_1_creation_to_connect: aw, time_2_media_engine_connect: rnd(5, 20),
      time_5_scheduling_connected_callback: null, time_6_state_connected_to_end_measure: null, connect_count: 1,
      rtc_connecting_native_connect: null, rtc_connecting_native_codecs: null, rtc_connecting_native_crypto_modes: null,
      select_protocol_duration_ms: rnd(70, 180),
    }, o.ago[2]],
  ];
};

const buildDaveEvent = (c, roster, sinceMs) => ["secure_frames_transition", {
  guild_id: c.guildId, channel_id: c.channelId, channel_type: 2, rtc_connection_id: c.srtc, context: "stream",
  voice_backend_version: backendFor(c.streamHost), rtc_worker_backend_version: RTC_WORKER,
  media_session_id: c.streamMsid, parent_media_session_id: c.voiceMsid, sender_user_id: c.userId,
  transition_id: 0, protocol_version: 1, start_to_init_duration: rnd(600, 1200), init_duration: rnd(8, 25),
  last_proposals_duration: rnd(15, 45), total_proposals_size: 250 * roster, total_commit_welcome_size: 580 * roster,
  commit_wait_duration: rnd(25, 70), commit_duration: rnd(2, 8), commit_size: 100 * roster + 3, commit_error: false,
  active_transition_count: 1, time_since_creation: sinceMs, users_added_count: roster, users_removed_count: 0,
  roster_size_after: roster, alone_wait_duration: 0, time_to_dave_group_excluding_wait: sinceMs + rnd(800, 1300),
  client_app_state: "unfocused",
}];

const buildStartedEvents = c => {
  const base = { guild_id: c.guildId, channel_id: c.channelId, channel_type: 2 };
  const vrtc = uuid();
  const joinId = uuid();
  c.srtc = uuid();
  const vback = backendFor(c.voiceHost), sback = backendFor(c.streamHost);
  const vsc = c.voiceStates || 1;
  const x = CONFIG.extraEvents;
  const ut = CONFIG.userPremiumTier;
  const vconn = x ? connEvents(c, { rtc: vrtc, ctx: "default", host: c.voiceHost, msid: c.voiceMsid, joinId, serial: 0, backend: vback, state: "AWAITING_ENDPOINT", ago: [8818, 7304, 7304] }) : [];
  const sconn = x ? connEvents(c, { rtc: c.srtc, ctx: "stream", host: c.streamHost, msid: c.streamMsid, joinId: null, serial: 1, backend: sback, state: "RTC_CONNECTED", ago: [1055, 0, 0] }) : [];
  const settings = ago => ["stream_settings_update", {
    user_premium_tier: ut, guild_premium_tier: c.guildTier || 0, stream_quality_user_premium_tier: ut ? 1 : 0,
    stream_quality_guild_premium_tier: 2, stream_quality_preset: 3, stream_quality_resolution: c.height,
    stream_quality_frame_rate: c.fps, soundshare_enabled: !!c.withAudio, stream_drawing_enabled: true,
  }, ago];
  return [
    ["join_voice_channel", {
      location: null, channel_id: c.channelId, channel_type: 2, channel_bitrate: c.bitrate || 64000,
      guild_id: c.guildId, game_name: "", game_platform: null, was_moved: false,
      join_voice_id: joinId, custom_status_count: 0, voice_state_count: vsc, video_stream_count: 0, video_enabled: false,
      client_rtc_state: "DISCONNECTED",
    }, 9264],
    ...vconn.slice(0, 1),
    ["media_session_joined", {
      ...base, rtc_connection_id: vrtc, context: "default", voice_backend_version: vback,
      rtc_worker_backend_version: RTC_WORKER, media_session_id: c.voiceMsid, client_rtc_state: "RTC_CONNECTING",
    }, 7594],
    ...vconn.slice(1),
    ...(x ? [settings(4528), settings(1732)] : []),
    ["video_input_toggled", {
      video_input_type: "screen", video_toggle_source: "app", enabled_inputs: ["screen"], preview_enabled: true,
      video_input_resolution: c.height, video_input_frame_rate: c.fps,
      soundshare_session: null, share_game_name: null, share_game_id: null, quality_preset: 3,
      game_platform: null, game_name: null, game_exe_name: null, game_id: null,
      channel_id: c.channelId, channel_type: 2, guild_id: c.guildId,
      media_session_id: c.voiceMsid, voice_state_count: vsc, video_stream_count: 0, video_enabled: false,
    }, 1689],
    ...(x ? [["video_layout_toggled", {
      video_layout: "pip", channel_id: c.channelId, channel_type: 2, guild_id: c.guildId,
      media_session_id: c.voiceMsid, voice_state_count: vsc, video_stream_count: 0, video_enabled: false,
      game_name: null, game_id: null,
    }, 1689]] : []),
    ...sconn.slice(0, 1),
    ["media_session_joined", {
      ...base, rtc_connection_id: c.srtc, context: "stream", voice_backend_version: sback,
      rtc_worker_backend_version: RTC_WORKER, media_session_id: c.streamMsid, parent_media_session_id: c.voiceMsid,
    }, 117],
    ["video_stream_started", {
      channel_id: c.channelId, rtc_connection_id: c.srtc,
      media_session_id: c.streamMsid, parent_media_session_id: c.voiceMsid, sender_user_id: c.userId,
      context: "stream", guild_id: c.guildId, stream_region: c.streamRegion || regionOf(c.streamHost) || regionOf(c.voiceHost),
      stream_source_type: "window", guild_region: regionOf(c.voiceHost),
      participant_type: "streamer", video_layout: "theatre", client_event_source: "APP",
      voice_backend_version: sback, rtc_worker_backend_version: RTC_WORKER,
      video_input_resolution: c.height, video_input_frame_rate: c.fps,
      soundshare_session: null, share_game_name: null, share_game_id: null, quality_preset: 3,
      connection_type: "unknown", effective_connection_speed: "unknown", source_location_stack: ["rtc panel"],
    }, 106],
    ...sconn.slice(1),
  ];
};

const zeros = names => Object.fromEntries(names.map(n => [n, 0]));
const nulls = names => Object.fromEntries(names.map(n => [n, null]));
const withPct = (pre, ps) => ps.map(p => pre + p);

const buildEndedEvent = (c, seconds) => {
  const dur = Math.max(1, Math.round(seconds));
  const enc = Math.max(dur - 1, 0);
  const slow = Math.max(dur - 5, 0);
  const f = c.fps;
  const jit = (x, lo, hi) => +(x * (lo + Math.random() * (hi - lo))).toFixed(3);
  const underF = n => (n > f ? slow : n === f ? Math.round(slow * 0.8) : 0);
  const major = c.width, minor = c.height;
  const tgt = c.bitrateTarget, tmax = c.bitrateMax;
  const frames = Math.max(0, Math.round(f * enc * 0.998));
  return ["video_stream_ended", {
    codec_asymmetric_session: false,
    codec_h264_encode_duration_sec: enc,
    ...zeros(["codec_h265_encode_duration_sec", "codec_vp8_encode_duration_sec", "codec_vp9_encode_duration_sec", "codec_av1_encode_duration_sec", "codec_unknown_encode_duration_sec",
      "duration_connection_type_wifi", "duration_connection_type_cellular", "duration_connection_type_ethernet", "duration_connection_type_bluetooth", "duration_connection_type_other"]),
    duration_connection_type_unknown: enc,
    duration_connection_type_none: 0,
    ...zeros(["duration_effective_connection_speed_2g", "duration_effective_connection_speed_3g", "duration_effective_connection_speed_4g", "duration_effective_connection_speed_5g"]),
    duration_effective_connection_speed_unknown: enc,
    num_layout_changes: 0, duration_layout_fullscreen: 0, duration_layout_theatre: dur + 2,
    ...zeros(["duration_layout_pip", "duration_layout_popout", "duration_layout_portrait", "duration_layout_landscape", "duration_layout_minimized"]),
    target_fps: f, target_resolution_height: c.height, stream_settings_changed: false, num_auto_quality_changes: 0,
    duration: dur, duration_aggregation: enc, duration_stopped_receiving: 0,
    duration_stream_under_8mbps: slow, duration_stream_under_7mbps: slow, duration_stream_under_6mbps: slow, duration_stream_under_5mbps: slow,
    duration_stream_under_4mbps: slow, duration_stream_under_3mbps: slow, duration_stream_under_2mbps: slow, duration_stream_under_1_5mbps: slow,
    duration_stream_under_1mbps: slow, duration_stream_under_0_5mbps: slow, duration_stream_at_0mbps: slow,
    duration_fps_under_60: underF(60), duration_fps_under_55: underF(55), duration_fps_under_50: underF(50), duration_fps_under_45: underF(45),
    duration_fps_under_40: underF(40), duration_fps_under_35: underF(35), duration_fps_under_30: underF(30), duration_fps_under_25: underF(25),
    duration_fps_under_20: underF(20), duration_fps_under_15: underF(15), duration_fps_under_10: underF(10), duration_fps_under_5: underF(5), duration_fps_at_0: 0,
    avg_resolution: minor, avg_minor_resolution: minor, avg_major_resolution: major, min_resolution_width: null, min_resolution_height: null,
    duration_resolution_under_720: minor < 720 ? slow : 0, duration_resolution_under_480: minor < 480 ? slow : 0, duration_resolution_under_360: minor < 360 ? slow : 0,
    num_pauses: 0, duration_paused: 0, duration_zero_receivers: c.zeroRecvSec || 0, duration_video_stopped: 0,
    ...zeros(["duration_hq_simulcast_stream_watched", "duration_lq_simulcast_stream_watched", "duration_hq_simulcast_stream_eligible", "duration_lq_simulcast_stream_eligible",
      "num_quality_changes", "duration_window_occluded", "duration_incoming_video_stopped_for_occlusion", "num_window_occlusion_changes"]),
    fps_percentile1: jit(f, 0.97, 0.985), fps_percentile5: jit(f, 0.978, 0.99), fps_percentile10: jit(f, 0.98, 0.992),
    fps_percentile25: jit(f, 0.99, 0.996), fps_percentile50: jit(f, 0.996, 0.999), fps_percentile75: jit(f, 0.997, 1),
    ...zeros(withPct("bitrate_percentile", [1, 5, 10, 25, 50, 75, 99])),
    ...Object.fromEntries(withPct("resolution_percentile", [1, 5, 10, 25, 50, 75]).map(k => [k, minor])),
    ...zeros(withPct("inbound_bitrate_estimate_percentile", [1, 5, 10, 25, 50, 75, 99])),
    ...zeros(withPct("local_want_percentile", [1, 5, 10, 25, 50, 75, 90, 95])),
    average_local_want: 0, duration_video_effect: 0, cryptor_max_attempts: 0,
    ...zeros(["ffmpeg", "dav1d", "vp8_libvpx", "electron", "videotoolbox", "uncategorized", "unknown", "exynos", "webrtc", "qualcomm", "mediatek", "d3d11videodecoder", "android"].map(n => "duration_decoder_" + n)),
    ...zeros(withPct("client_performance_cpu_percentile", [25, 50, 75, 90, 95]).concat(["client_performance_cpu_mean"])),
    ...zeros(withPct("client_performance_memory_percentile", [25, 50, 75, 90, 95]).concat(["client_performance_memory_min", "client_performance_memory_max", "client_performance_memory_mean"])),
    ...zeros(["sender_freeze_count", "sender_total_freezes_duration", "sender_total_frames_duration", "consecutive_static_color_frames_max"]),
    avg_bitrate: 0, avg_fps: f, num_bytes: 0, num_packets_lost: 0, num_packets: 0, num_frames: frames,
    ...zeros(["", "_no_output", "_timeout", "_generic", "_fallback", "_parameter", "_other"].map(n => "num_frames_codec_error" + n)),
    time_to_first_frame_ms: rnd(900, 1400), num_frames_dropped: 0, num_nacks: 0, num_plis: 0, qp_sum: null, num_keyframes: 1,
    cryptor_passthrough_count: 0, cryptor_success_count: 0, cryptor_failure_count: 0, cryptor_duration: 0, cryptor_attempts: 0,
    cryptor_missing_key_count: 0, cryptor_invalid_nonce_count: 0, cryptor_failure_after_success_count: 0,
    ...zeros(["decode_errors", "decoder_reboots", "score_errors", "frame_drops", "size_mismatches"].map(n => "encoder_quality_" + n)),
    unique_captured_fps: jit(f, 0.99, 0.999),
    target_bitrate_network: tgt, ...Object.fromEntries(withPct("target_bitrate_network_percentile", [1, 5, 10, 25, 50, 75, 99]).map(k => [k, tgt])),
    target_bitrate_max: tmax, outbound_bandwidth_estimate: 0,
    ...Object.fromEntries(withPct("outbound_bandwidth_surplus_percentile", [1, 5, 10, 25, 50, 75, 99]).map(k => [k, -tgt])),
    ...zeros(["nvidia_cuda", "nvidia_direct3d", "nvidia_vulkan", "openh264", "videotoolbox", "amd_direct3d", "amd_vaapi", "intel", "intel_direct3d", "intel_vaapi", "vp8_libvpx", "uncategorized"].map(n => "duration_encoder_" + n)),
    ...zeros(["wmf_chrome", "exynos", "qualcomm", "mediatek", "wmf_sw", "wmf_hw", "wmf_direct3d"].map(n => "duration_encoder_" + n)),
    duration_encoder_unknown: enc,
    average_encode_time_ms: (rnd(20, 70) / 10).toFixed(1),
    ...nulls(["average_encoder_vmaf_score", ...withPct("encoder_vmaf_score_percentile", [1, 5, 10, 25, 50, 75]), "average_encoder_psnr_db", ...withPct("encoder_psnr_db_percentile", [1, 5, 10, 25, 50, 75])]),
    average_outbound_want: 100,
    ...nulls(["frames_dropped_rate_limiter", "frames_dropped_encoder_queue", "frames_dropped_congestion_window", "frames_dropped_encoder"]),
    ...zeros(["duration_hq_simulcast_stream_encoded", "duration_lq_simulcast_stream_encoded", "duration_both_simulcast_streams_encoded", "duration_fps_bandwidth_limited", "duration_resolution_bandwidth_limited"]),
    ...nulls(withPct("video_entropy_percentile", [1, 5, 10, 25, 50, 75, 99])),
    ...zeros(["attach_requested_count", "capturing_count", "capture_stopped_count", "hooked_count", "recv_connect_count", "recv_disconnect_count", "recv_started_count", "recv_stopped_count",
      "recv_failed_count", "recv_format_count", "send_announce_count", "send_start_count", "send_stop_count", "malformed_trace_count", "audio_detected_count",
      "state_transition_detached_count", "state_transition_waiting_count", "state_transition_attached_count", "state_transition_started_count", "state_transition_playing_count",
      "state_transition_silence_count", "unknown_event_count", "first_pid", "last_pid", "unique_pids"].map(n => "soundshare_" + n)),
    soundshare_first_session: null, soundshare_last_session: null,
    channel_id: c.channelId, rtc_connection_id: c.srtc || null, media_session_id: c.streamMsid, parent_media_session_id: c.voiceMsid,
    sender_user_id: c.userId, context: "stream", guild_id: c.guildId,
    stream_region: c.streamRegion || regionOf(c.streamHost) || regionOf(c.voiceHost), stream_source_type: "window", guild_region: "",
    participant_type: "streamer", video_layout: "theatre", client_event_source: "APP",
    voice_backend_version: backendFor(c.streamHost), rtc_worker_backend_version: RTC_WORKER,
    clips_enabled: false, clips_buffer_length: 30000, bandwidth_estimation_experiment: null, app_hardware_acceleration_enabled: true,
    channel_type: 2, max_viewers: c.maxViewers || 0, hostname: c.streamHost || null, hardware_enabled: true, device_performance_class: null,
    soundshare_experimental: false, quality_preset: 3, discord_is_elevated: null, reason: "stream-end",
    sfu_migration: false, sfu_gap_ms: 0, num_sfu_migrations: 0, sfu_address: c.sfuAddress || null,
    client_rtc_state: "DISCONNECTED",
  }];
};

let streamCard = "", ffmpegFilters = "";

function buildStreamCard(alone) {
  const W = CONFIG.width, H = CONFIG.height;
  const font = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/TTF/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/dejavu-sans-fonts/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/DejaVuSans-Bold.ttf",
    "/data/data/com.termux/files/usr/share/fonts/TTF/DejaVuSans-Bold.ttf",
    (process.env.WINDIR || "C:/Windows") + "/Fonts/arialbd.ttf",
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
  ].find(f => fs.existsSync(f));
  if (!font) { log("feed", "stream card skipped: no bold font found (Debian/Ubuntu: apt install fonts-dejavu-core)"); return ""; }
  if (!/ drawtext /.test(ffmpegFilters)) { log("feed", "stream card skipped: this ffmpeg has no drawtext filter"); return ""; }
  const fp = font.replace(/\\/g, "/").replace(/:/g, "\\:");
  const fit = (txt, frac) => Math.max(8, Math.min(Math.round(H * frac), Math.floor((W * 0.84) / (txt.length * 0.64))));
  const line = (txt, frac, yFrac, color, extra = "") =>
    "drawtext=fontfile='" + fp + "':text='" + txt + "':fontsize=" + fit(txt, frac) + ":fontcolor=" + color +
    ":x=(w-text_w)/2:y=" + Math.round(H * yFrac) + extra;
  const box = "x=iw*0.06:y=ih*0.12:w=iw*0.88:h=ih*0.76";
  const plus = "drawtext=fontfile='" + fp + "':text='+':fontsize=" + Math.round(H * 0.32) + ":fontcolor=0xF5C542:x='(w-text_w)*(1-abs(mod(t/7,2)-1))':y='(h-text_h)*(1-abs(mod(t/7,2)-1))'";
  return [
    ...(alone ? [plus] : []),
    "drawbox=" + box + ":color=black@0.62:t=fill",
    "drawbox=" + box + ":color=0xF5C542@0.95:t=2",
    line("NOTORIOUS MAXER", 0.13, 0.24, "white", ":alpha='0.82+0.18*sin(2*PI*t)'"),
    line("Private Go Live Session", 0.08, 0.46, "0xC8C8D8"),
    line("Local Utility · Direct Discord Only", 0.07, 0.62, "0xF5C542"),
  ].join(",");
}

const stampSource = () => `color=c=0x16161d:s=${CONFIG.width}x${CONFIG.height}:r=${CONFIG.fps}`;

function grabFrame(videoFile) {
  const stampOnly = !videoFile && CONFIG.stampOnly && streamCard;
  const input = stampOnly ? ["-f", "lavfi", "-i", stampSource()]
    : videoFile ? ["-ss", "1", "-i", videoFile]
    : ["-f", "lavfi", "-i", `testsrc2=size=${CONFIG.width}x${CONFIG.height}:rate=1`];
  const vf = stampOnly ? `setpts=PTS+${(Math.random() * 14).toFixed(2)}/TB,${streamCard},scale=320:-2`
    : streamCard ? `scale=${CONFIG.width}:${CONFIG.height},${streamCard},scale=320:-2` : "scale=320:-2";
  const args = ["-hide_banner", "-loglevel", "error", ...input, "-frames:v", "1", "-vf", vf, "-f", "image2", "-c:v", "mjpeg", "pipe:1"];
  return new Promise(res => {
    execFile(CONFIG.ffmpeg, args, { encoding: "buffer", maxBuffer: 8 * 1024 * 1024, timeout: 30000 }, (err, stdout) => res(err ? null : stdout));
  });
}

function checkFfmpeg() {
  const list = what => String(execFileSync(CONFIG.ffmpeg, ["-hide_banner", what], { encoding: "utf8", timeout: 30000, windowsHide: true, stdio: ["ignore", "pipe", "ignore"] }));
  let encoders, filters;
  try { encoders = list("-encoders"); filters = ffmpegFilters = list("-filters"); }
  catch (e) { return `ffmpeg could not be started (${CONFIG.ffmpeg}: ${e.code || e.message}). Install ffmpeg, or point FFMPEG_PATH to it, then start again`; }
  if (!/ libx264 /.test(encoders)) return "this ffmpeg has no libx264 encoder, the stream needs it. Install a full ffmpeg build (Fedora: ffmpeg from RPM Fusion instead of ffmpeg-free, openSUSE: ffmpeg from Packman), then start again";
  if (CONFIG.withAudio && !(/ azmq /.test(filters) && / libopus /.test(encoders))) {
    CONFIG.withAudio = false;
    log("ffmpeg", "this ffmpeg is built without libzmq (no azmq filter) or libopus, streaming without sound");
  }
  if (CONFIG.withAudio && process.platform === "darwin") {
    CONFIG.withAudio = false;
    log("ffmpeg", "streaming without sound on macOS");
  }
  return "";
}

async function previewLoop(token, ident, streamKey, videoFile, alive) {
  const url = "https://discord.com/api/v9/streams/" + encodeURIComponent(streamKey) + "/preview";
  const headers = {
    authorization: token, "user-agent": UA, "x-super-properties": ident.superProps,
    origin: "https://discord.com", referer: "https://discord.com/channels/@me",
  };
  for (let i = 0; i < 8; i++) { if (!alive()) return; await sleep(1000); }
  let n = 0, misses = 0;
  while (alive()) {
    n++;
    const jpg = await grabFrame(videoFile);
    if (!jpg || !jpg.length) {
      if (++misses >= 3) { log("preview", "frame grab returned nothing 3 times in a row (is ffmpeg installed?)"); return; }
      for (let i = 0; i < 30; i++) { if (!alive()) return; await sleep(1000); }
      continue;
    }
    misses = 0;
    const thumb = "data:image/jpeg;base64," + jpg.toString("base64");
    let up, back;
    try {
      up = (await fetch(url, { method: "POST", headers: { ...headers, "content-type": "application/json" }, body: JSON.stringify({ thumbnail: thumb }), signal: AbortSignal.timeout(15000) })).status;
    } catch (e) { up = causeOf(e); }
    try {
      back = (await fetch(url + "?version=" + Date.now(), { headers, signal: AbortSignal.timeout(15000) })).status;
    } catch (e) { back = causeOf(e); }
    logDebug("preview", `upload #${n} -> ${up}, read back -> ${back}`);
    for (let i = 0; i < CONFIG.previewEveryMs / 1000; i++) { if (!alive()) return; await sleep(1000); }
  }
}

function countViewers(client, channel, streamViewerIds) {
  const ids = new Set(streamViewerIds);
  try { for (const m of channel.members.values()) ids.add(m.id); } catch {}
  ids.delete(client.user.id);
  return ids.size;
}

function handleVoiceMessage(kind, ws, msg, state) {
  const d = msg.d || {};
  if (msg.op === 2) {
    if (CONFIG.op16 && !state.op16Sent.has(ws)) {
      state.op16Sent.add(ws);
      try { ws.send(JSON.stringify({ op: 16, d: {} })); } catch {}
    }
  } else if (msg.op === 4 && d.media_session_id) {
    state.msid[kind] = String(d.media_session_id);
  } else if (msg.op === 15) {
    const total = Object.values(d.pixelCounts || {}).reduce((a, b) => a + Number(b || 0), 0);
    if (state.pixels[kind] !== total) {
      state.pixels[kind] = total;
      logDebug(kind, `server reports viewer pixel demand: ${total} (any=${d.any})`);
    }
  }
}

function patchVoiceSockets(state, Base) {
  const kindOf = host => host && host === state.streamHost ? "stream"
    : host && host === state.voiceHost ? "voice"
    : (state.msid.voice ? "stream" : "voice");
  const feed = (sock, url, msg) => {
    if (!state.hookSaid) { state.hookSaid = true; logDebug("hook", "voice socket messages are being read"); }
    handleVoiceMessage(kindOf(hostOf(url)), sock, msg, state);
  };
  const errs = new Map();
  const errDone = key => {
    const e = errs.get(key);
    if (e && e.n) log(e.tag, `${e.msg} · repeated ${e.n === 1 ? "once" : e.n + " times"}`);
    if (e) e.n = 0;
  };
  const sayError = (key, tag, msg, ops) => {
    const e = errs.get(key);
    if (e) { e.n++; e.msg = msg; return toFile(`${tag.padEnd(8)} · ${msg}${ops}`); }
    log(tag, msg + ops);
    errs.set(key, { tag, msg, n: 0 });
    setTimeout(() => { errDone(key); errs.delete(key); }, 10000).unref();
  };
  let n = 0;
  const NW = globalThis.WebSocket;
  if (typeof NW === "function" && !NW.__tokerWs) {
    const failed = new Map(), dc = require("diagnostics_channel");
    const media = r => { const h = hostOf(r && r.origin); return /discord\.media/.test(h) ? h : ""; };
    dc.subscribe("undici:request:headers", m => { const h = media(m.request); if (h && m.response.statusCode !== 101) failed.set(h, `HTTP ${m.response.statusCode}`); });
    dc.subscribe("undici:request:error", m => { const h = media(m.request); if (h) failed.set(h, (m.error && m.error.code) || causeOf(m.error)); });
    const consoleError = console.error;
    console.error = (...a) => {
      const ev = a[0];
      if (a.length !== 1 || !(ev instanceof Event) || ev.type !== "error") return consoleError.apply(console, a);
      if (typeof ev.__say === "function") ev.__say(); else toFile(format(ev));
    };
    class W extends NW {
      constructor(...a) {
        super(...a);
        try {
          const url = String(a[0]), host = hostOf(url), ops = [];
          if (!/discord\.media/.test(url)) return;
          let opened = false;
          failed.delete(host);
          this.__op = op => { ops.push(op); if (ops.length > 8) ops.shift(); };
          this.__host = host;
          this.__heardAt = performance.now();
          const last = () => (ops.length ? ` · last ops ${ops.join(" ")}` : "");
          this.addEventListener("open", () => { opened = true; });
          this.addEventListener("message", ev => {
            this.__heardAt = performance.now();
            try {
              if (typeof ev.data !== "string") return this.__op("<b" + new Uint8Array(ev.data)[2]);
              const msg = JSON.parse(ev.data);
              if (msg.op !== 6) this.__op("<" + msg.op);
              feed(this, url, msg);
            } catch {}
          });
          this.addEventListener("error", ev => {
            const why = failed.get(host) || (this.__byUs ? "closed here before it was open" : opened ? "the connection dropped" : "could not connect");
            failed.delete(host);
            ev.__say = () => sayError(this.__conn || kindOf(host), kindOf(host), `connection error (${host}: ${why})`, last());
          });
          this.addEventListener("close", ev => (this.__byUs || !opened ? logDebug : log)(kindOf(host), `socket closed: code ${ev.code}${ev.reason ? ` "${ev.reason}"` : ""}${this.__byUs ? " (closed here)" : last()}`));
        } catch {}
      }
      send(data) {
        try {
          const bin = typeof data !== "string", op = bin ? data[0] : JSON.parse(data).op;
          if (this.__op && op !== 3) this.__op((bin ? ">b" : ">") + op);
          if (this.__op && !bin && op === 31) logDebug(kindOf(this.__host), "dave: the library could not use a commit or welcome from the server and asked for a new one");
        } catch {}
        return super.send(data);
      }
      close(...a) { this.__byUs = true; return super.close(...a); }
    }
    W.__tokerWs = true;
    globalThis.WebSocket = W;
    n++;
  }
  if (Base && Base.prototype && typeof Base.prototype.start === "function" && !Base.prototype.__tokerStart) {
    const start = Base.prototype.start;
    const kindOfConn = conn => ("streamKey" in conn ? "stream" : "voice");
    const run = conn => {
      if (!conn.server && conn.status.hasToken) return logDebug(kindOfConn(conn), "no server address from discord, waiting for the next one");
      const prev = conn.ws;
      start.call(conn);
      const ws = conn.ws;
      if (!ws || ws === prev) return;
      ws.__conn = conn;
      const ok = ev => {
        try { if (typeof ev.data !== "string" || ![2, 9].includes(JSON.parse(ev.data).op)) return; } catch { return; }
        ws.removeEventListener("message", ok);
        ws.__ok = true;
        conn.__fails = 0;
        errDone(conn);
      };
      ws.addEventListener("message", ok);
    };
    Base.prototype.start = function () {
      if (this._closed) return;
      const prev = this.ws;
      if (this.__wait) { clearTimeout(this.__wait); this.__wait = null; }
      else if (this.status.resuming && !this.status.started && prev && prev.readyState === 3 && !prev.__retried) {
        prev.__retried = true;
        this.__fails = prev.__ok ? 0 : (this.__fails || 0) + 1;
        if (this.__fails >= 5) {
          const kind = kindOfConn(this);
          this.status.resuming = false;
          this._closed = true;
          try { this._webRtcWrapper.close(); } catch {}
          errDone(this);
          return log(kind, `${kind} connection to ${hostOf(prev.url)} failed ${this.__fails} times in a row, giving up on it`);
        }
        if (this.__fails) {
          this.__wait = setTimeout(() => { this.__wait = null; if (!this._closed) run(this); }, 1000 * 2 ** (this.__fails - 1));
          return;
        }
      }
      run(this);
    };
    Base.prototype.__tokerStart = true;
  }
  if (Base && Base.prototype && typeof Base.prototype.setSession === "function" && !Base.prototype.__tokerSession) {
    const setSession = Base.prototype.setSession;
    Base.prototype.setSession = function (id) {
      if (this.session_id && id && id !== this.session_id) return logDebug("voice", "ignored the voice session of another device");
      return setSession.call(this, id);
    };
    Base.prototype.__tokerSession = true;
  }
  logDebug("hook", n ? "voice socket hooks installed (" + n + ")" : "no websocket class found to hook");
}

function patchGateway(client) {
  const ws = client.ws;
  if (!ws || typeof ws.broadcast !== "function" || ws.__tokerPatched) return;
  const orig = ws.broadcast.bind(ws);
  let said = false;
  ws.broadcast = packet => {
    try {
      if (CONFIG.op4Flags && packet && packet.op === 4 && packet.d && packet.d.flags === undefined) {
        packet = { ...packet, d: { ...packet.d, flags: CONFIG.op4Flags } };
        if (!said) { said = true; logDebug("gateway", `voice-state message sent with flags ${CONFIG.op4Flags}`); }
      }
    } catch {}
    return orig(packet);
  };
  ws.__tokerPatched = true;
}

function patchMessageComponents(MessageActionRow) {
  try {
    const BaseMsgComp = Object.getPrototypeOf(MessageActionRow);
    if (!BaseMsgComp || typeof BaseMsgComp.create !== "function" || BaseMsgComp.__nmPatched) return;
    const origCreate = BaseMsgComp.create;
    BaseMsgComp.create = function (data, client) {
      if (!data || typeof data !== "object") return null;
      try {
        const out = origCreate.call(this, data, client);
        return out === undefined ? { type: data.type ?? null, id: data.id ?? null, data, toJSON: () => data } : out;
      } catch (e) {
        if (e && (e.code === "INVALID_TYPE" || /MessageComponentType/i.test(String(e.message)))) {
          if (client && typeof client.emit === "function") {
            try { client.emit("debug", `[BaseMessageComponent] Ignored unknown component type: ${data.type}`); } catch {}
          }
          return { type: data.type ?? null, id: data.id ?? null, data, toJSON: () => data };
        }
        throw e;
      }
    };
    BaseMsgComp.__nmPatched = true;
  } catch {}
}

const hrs = s => (s / 3600).toFixed(2);
const capSec = () => CONFIG.maxSessionHours * 3600;

async function readBadge(token, ident) {
  const r = await fetch("https://discord.com/api/v9/users/@me/badges", {
    headers: { authorization: token, "user-agent": UA, "x-super-properties": ident.superProps },
    signal: AbortSignal.timeout(15000),
  });
  if (!r.ok) throw new Error("HTTP " + r.status);
  const data = await r.json();
  for (const b of (data && data.badges) || []) {
    if (b && (b.badge_id === 19 || b.name === "Streaming")) {
      const raw = b.progress && b.progress[0] && b.progress[0].current;
      const cur = raw === null || raw === undefined || raw === "" ? NaN : Number(raw);
      if (!Number.isFinite(cur)) throw new Error("Streaming badge has no numeric progress");
      return { current: cur };
    }
  }
  throw new Error("no Streaming badge in the response");
}

const newLedger = saved => ({ countedSec: 0, inflightSec: 0, lastBadge: null, ...(saved || {}) });
const commitLive = (L, sec) => { if (sec > 0) { const c = Math.min(sec, L.carrySec || 0); L.carrySec = (L.carrySec || 0) - c; L.countedSec += sec - c; } L.inflightSec = 0; };
const budgetSec = L => capSec() - L.countedSec;
function badgeSeen(L, cur) {
  if (!Number.isFinite(cur)) return false;
  const changed = L.lastBadge !== null && cur !== L.lastBadge;
  L.lastBadge = cur;
  return changed;
}
function releaseHold(L) { L.countedSec = 0; L.inflightSec = 0; L.breakUntil = 0; }

const https = require("https");
const HARD_ERR = /^err (ENETUNREACH|EHOSTUNREACH|ENETDOWN|EAI_AGAIN|ENOTFOUND)$/;
function probeUrl(tg) {
  return new Promise(res => {
    let done = false, req = null, t = null;
    const t0 = Date.now();
    const fin = r => { if (done) return; done = true; clearTimeout(t); try { req && req.destroy(); } catch {} res(r); };
    const late = () => Date.now() - t0 > CONFIG.netProbeTimeoutMs + 400;
    const bad = e => fin(late() ? "stall" : "err " + ((e && e.code) || "?"));
    t = setTimeout(() => fin(late() ? "stall" : "timeout"), CONFIG.netProbeTimeoutMs);
    try {
      req = https.get(tg.url, { agent: false, family: 4, headers: { "user-agent": UA, "cache-control": "no-cache" } }, r => {
        let body = "";
        r.setEncoding("utf8");
        r.on("data", d => { if (body.length < 4000) body += d; });
        r.on("end", () => fin((r.statusCode === 200 && body.includes(tg.expect)) || r.statusCode === 429 ? "ok" : "bad " + r.statusCode));
        r.on("error", bad);
      });
      req.on("error", bad);
    } catch (e) { bad(e); }
  });
}
function makeLink() {
  const S = { up: true, suspect: false, fails: 0, oks: 0, downSince: 0, drops: [], stopped: false, why: "" };
  const waiters = new Set();
  let wake = null;
  let lagMax = 0, lagLast = Date.now();
  const lagTimer = setInterval(() => { const n = Date.now(); lagMax = Math.max(lagMax, n - lagLast - 100); lagLast = n; }, 100);
  if (lagTimer.unref) lagTimer.unref();
  const round = () => new Promise(res => {
    let left = CONFIG.netTargets.length, hit = false, stall = false;
    const why = [];
    if (!left) return res({ ok: true });
    for (const tg of CONFIG.netTargets) probeUrl(tg).then(v => {
      if (v === "ok" && !hit) { hit = true; res({ ok: true }); }
      if (v === "stall") stall = true;
      why.push(new URL(tg.url).hostname + " " + v);
      if (--left === 0 && !hit) res({ ok: false, stall, hard: why.every(x => HARD_ERR.test(x.split(" ").slice(1).join(" "))), why: why.join(", ") });
    });
  });
  const needOks = () => (S.drops.filter(x => Date.now() - x < CONFIG.netFlapWindowMs).length >= CONFIG.netFlapLimit ? CONFIG.netStableProbes : 1);
  const pause = ms => new Promise(r => { const t = setTimeout(done, ms); wake = done; function done() { clearTimeout(t); wake = null; r(); } });
  const api = {
    onDown: () => {}, onUp: () => {}, onSuppress: () => {}, corroborate: () => false,
    isUp: () => S.up,
    isSuspect: () => S.suspect,
    why: () => S.why,
    downFor: () => (S.up ? 0 : Date.now() - S.downSince),
    kick: () => { if (wake) wake(); },
    stop: () => { S.stopped = true; clearInterval(lagTimer); if (wake) wake(); },
    nextDown: () => { let w; const p = new Promise(r => waiters.add(w = r)); p.drop = () => waiters.delete(w); return p; },
    start: async () => {
      while (!S.stopped) {
        let r = { ok: false, why: "probe error" };
        lagMax = 0;
        try { r = await round(); } catch {}
        if (S.stopped) break;
        if (!r.ok && lagMax > CONFIG.netStallLagMs) r.stall = true;
        if (!r.ok && r.stall) { await pause(CONFIG.netProbeDownMs); continue; }
        if (r.ok) {
          S.fails = 0; S.suspect = false; S.oks++;
          if (!S.up && S.oks >= needOks()) { const ms = Date.now() - S.downSince; S.up = true; S.oks = 0; try { api.onUp(ms); } catch {} }
        } else {
          S.oks = 0; S.fails++; S.suspect = true; S.why = r.why || "";
          const need = r.hard ? CONFIG.netFailsHardToDown : CONFIG.netFailsToDown;
          if (S.up && S.fails >= need && api.corroborate()) { S.fails = need - 1; api.onSuppress(S.why); }
          else if (S.up && S.fails >= need) {
            S.up = false; S.downSince = Date.now(); S.drops.push(S.downSince); S.drops = S.drops.slice(-20);
            const woken = [...waiters]; waiters.clear(); woken.forEach(r => r());
            try { api.onDown(); } catch {}
          }
        }
        await pause(S.up && !S.suspect ? CONFIG.netProbeMs : CONFIG.netProbeDownMs);
      }
    },
  };
  return api;
}

const loadToken = () => {
  try { return JSON.parse(fs.readFileSync(CONFIG.tokenFile, "utf8")).token || null; } catch { return null; }
};
const saveToken = t => {
  fs.writeFileSync(CONFIG.tokenFile, "", { mode: 0o600 });
  const { USERNAME: user, USERDOMAIN: domain } = process.env;
  if (process.platform === "win32" && user) {
    try {
      execFileSync("icacls", [CONFIG.tokenFile, "/inheritance:r", "/grant:r", `${domain ? domain + "\\" : ""}${user}:F`], { windowsHide: true, stdio: "ignore", timeout: 15000 });
    } catch { say(31, "could not restrict streamertoken2.json to your Windows user"); }
  }
  fs.writeFileSync(CONFIG.tokenFile, JSON.stringify({ token: t }, null, 2), { mode: 0o600 });
  try { fs.chmodSync(CONFIG.tokenFile, 0o600); } catch {}
};
const loadStats = () => {
  try { return JSON.parse(fs.readFileSync(CONFIG.statsFile, "utf8")); } catch {
    try { if (fs.existsSync(CONFIG.statsFile)) { fs.copyFileSync(CONFIG.statsFile, CONFIG.statsFile + ".bad"); log("stats", "stats file was unreadable, copy kept as .bad, starting clean"); } } catch {}
    return { totalHours: 0, sessions: 0 };
  }
};
let statBase = null;
const saveStats = s => {
  const out = { ...s }, tmp = CONFIG.statsFile + "." + process.pid + ".tmp";
  try {
    if (statBase) {
      let cur = null;
      try { cur = JSON.parse(fs.readFileSync(CONFIG.statsFile, "utf8")); } catch {}
      if (cur) {
        out.totalHours = (cur.totalHours || 0) + ((s.totalHours || 0) - statBase.hours);
        out.sessions = (cur.sessions || 0) + ((s.sessions || 0) - statBase.sessions);
        for (const k of Object.keys(out)) if (/^ledger/.test(k) && k !== statBase.key) delete out[k];
        for (const k of Object.keys(cur)) if (/^ledger/.test(k) && k !== statBase.key && k !== statBase.took) out[k] = cur[k];
      }
    }
    fs.writeFileSync(tmp, JSON.stringify(out, null, 2));
    fs.renameSync(tmp, CONFIG.statsFile);
    if (statBase) { s.totalHours = out.totalHours; s.sessions = out.sessions; statBase = { ...statBase, hours: out.totalHours || 0, sessions: out.sessions || 0 }; }
  } catch { try { fs.unlinkSync(tmp); } catch {} }
};
const running = pid => { try { return pid !== process.pid && process.kill(pid, 0); } catch (e) { return e.code === "EPERM"; } };
let clipHinted = false;
function readClipboard() {
  const tries = process.platform === "win32" ? [["powershell", ["-NoProfile", "-Command", "Get-Clipboard"]]]
    : process.platform === "darwin" ? [["pbpaste", []]]
    : [["termux-clipboard-get", []], ["wl-paste", ["-n"]], ["xclip", ["-o", "-selection", "clipboard"]], ["xsel", ["-b", "-o"]],
      ["gdbus", ["call", "--session", "--dest", "org.kde.klipper", "--object-path", "/klipper", "--method", "org.kde.klipper.klipper.getClipboardContents"]],
      ["powershell.exe", ["-NoProfile", "-Command", "Get-Clipboard"]]];
  for (const [c, args] of tries) {
    try {
      let out = String(execFileSync(c, args, { encoding: "utf8", timeout: /^powershell/.test(c) ? 10000 : 2500, windowsHide: true, stdio: ["ignore", "pipe", "ignore"] }));
      if (c === "gdbus") {
        const m = /^\('(.*)',\)$/s.exec(out.trim());
        if (!m) continue;
        out = m[1].replace(/\\(.)/g, (_, ch) => ({ n: "\n", t: "\t", r: "\r" })[ch] ?? ch);
      }
      return out.split(/\r?\n/)[0].replace(/[\x00-\x1f\x7f]/g, "").trim().slice(0, 4000);
    } catch {}
  }
  return null;
}
const takeHandoff = () => {
  try { return JSON.parse(fs.readFileSync(CONFIG.handoffFile, "utf8")).token || null; } catch { return null; }
  finally { try { fs.unlinkSync(CONFIG.handoffFile); } catch {} }
};
let hangup = false, forceKill = null, closing = null;
const pinLast = text => {
  let shown = true;
  const wrap = s => {
    const write = s.write.bind(s);
    if (s.isTTY) s.write = (chunk, ...rest) => {
      if (shown) write("\r\x1b[2K");
      const r = write(chunk, ...rest), end = chunk[chunk.length - 1];
      if (end !== undefined) shown = end === "\n" || end === 10;
      if (shown) write(text);
      return r;
    };
    return write;
  };
  const out = wrap(process.stdout);
  wrap(process.stderr);
  out(text);
  process.on("exit", () => { if (shown) out("\r\x1b[2K"); });
};
const waitForEnter = () => closing || (closing = new Promise(res => {
  clearTimeout(forceKill);
  if (hangup || !process.stdin.isTTY || process.stdin.readableEnded) return res();
  process.removeAllListeners("SIGINT");
  process.once("SIGINT", res);
  readline.createInterface({ input: process.stdin }).once("line", res).once("close", res);
  if (process.stdout.isTTY) pinLast("  press enter to close this window");
  else console.log("  press enter to close this window");
}));
const early = e => { console.error(e); toFile(format(e)); waitForEnter().then(() => process.exit(1)); };
const quit = async msg => { say(31, msg); await waitForEnter(); process.exit(1); };

const asHours = a => { const n = Number(a.replace(/\s*h(ours?)?$/i, "")); return a !== "" && n >= 0.25 && n <= 10 ? n : null; };
const asBreak = a => { const n = Number(a.replace(/\s*(mins?|m)$/i, "")); return a !== "" && Number.isFinite(n) && n >= 15 && n <= 525600 ? n : null; };
const asMinutes = a => { a = a.replace(/[\s,_]/g, ""); const n = Number(a); return a !== "" && Number.isFinite(n) && n >= 0 && n <= 525600 ? n : null; };
const OWN = CONFIG.modes.length + 2;
const USAGE = `usage: node Streamer.js [--mode 1-${OWN}] [--minutes N] [--break M] [--hours H] [--channel id|link] [--reset] [--debug]`;
function readArgs() {
  const o = {}, a = process.argv.slice(2), takes = { mode: 1, minutes: 1, break: 1, hours: 1, channel: 1, expect: 1, reset: 0, debug: 0 };
  for (let i = 0; i < a.length; i++) {
    const m = /^--([a-z]+)(?:=(.*))?$/.exec(a[i]);
    if (!m || !(m[1] in takes)) return { error: m ? `unknown option --${m[1]}` : `unexpected argument "${a[i].length > 20 ? a[i].slice(0, 12) + "…" : a[i]}"` };
    const v = !takes[m[1]] || (m[2] !== undefined ? m[2] : a[++i] || "").trim();
    if (v === "" || /^--/.test(v)) return { error: `--${m[1]} needs a value` };
    o[m[1]] = v;
  }
  const r = { reset: !!o.reset, debug: !!o.debug, expect: o.expect || "", mode: 0, minutes: null, brk: null, hours: null, channel: null };
  const bad = error => ({ error });
  if (r.expect && !/^\d+$/.test(r.expect)) return bad("--expect: use the numeric id of the account");
  if (o.mode !== undefined && !(Number.isInteger(r.mode = Number(o.mode)) && r.mode >= 1 && r.mode <= OWN)) return bad(`--mode: use a number from 1 to ${OWN}`);
  if (o.minutes !== undefined && r.mode !== 1) return bad("--minutes only works with --mode 1");
  if (o.hours !== undefined && r.mode !== OWN) return bad(`--hours only works with --mode ${OWN}`);
  if (o.break !== undefined && r.mode !== 1 && r.mode !== OWN) return bad(`--break only works with --mode 1 or ${OWN}`);
  if (o.minutes !== undefined && (r.minutes = asMinutes(o.minutes)) === null) return bad("--minutes: enter a number of minutes like 90 or 1200, 0 = until stopped");
  if (o.hours !== undefined && (r.hours = asHours(o.hours)) === null) return bad("--hours: enter a number from 0.25 to 10");
  if (o.break !== undefined && (r.brk = asBreak(o.break)) === null) return bad("--break: enter a number from 15 to 525600");
  if (r.mode === OWN && (r.hours === null || r.brk === null)) return bad(`--mode ${OWN} needs --hours (0.25 to 10) and --break (minutes, 15 to 525600)`);
  if (o.channel !== undefined && !/^auto$/i.test(o.channel) && !(r.channel = parseChannelRef(o.channel))) return bad("--channel: use a voice channel id or link");
  return r;
}
const ARGS = readArgs();
if (ARGS.debug) CONFIG.debug = true;

async function main() {
  toFile(`start · node ${process.version} on ${process.platform} · ${process.argv.slice(2).join(" ")}`);
  process.on("uncaughtException", early).on("unhandledRejection", early);
  if (ARGS.error) { say(31, ARGS.error); console.log(USAGE); await waitForEnter(); process.exit(2); }
  if (ARGS.reset) { try { fs.unlinkSync(CONFIG.tokenFile); } catch {} }
  const ffProblem = checkFfmpeg();
  if (ffProblem) { say(31, ffProblem); await waitForEnter(); process.exit(1); }

  const rl = readline.createInterface({ input: process.stdin, output: process.stdout, historySize: 0 });
  rl.on("SIGINT", () => { console.log(); process.exit(0); });
  let muted = false, starN = 0;
  const sink = new (require("stream").Writable)({ write(c, e, cb) { cb(); } });
  const origWrite = rl._writeToOutput;
  rl._writeToOutput = function (s) { if (!muted) origWrite.call(rl, s); };
  let rlOpen = true, asking = false;
  const inputGone = () => { console.log("\ninput closed, quitting"); process.exit(0); };
  rl.on("close", () => { rlOpen = false; if (asking) inputGone(); });
  process.stdin.on("keypress", (s, key) => {
    if (!rlOpen) return;
    if (key && key.ctrl && !key.shift && key.name === "v") {
      const text = readClipboard();
      if (text) { rl.write(text); if (muted) { process.stdout.write("*".repeat(text.length)); starN += text.length; } }
      else if (text === null && !clipHinted) {
        clipHinted = true;
        process.stdout.write("\nctrl+v needs a clipboard tool (Termux: pkg install termux-api + the Termux:API app, Linux: xclip or wl-clipboard). long-press paste and Ctrl+Shift+V still work\n" + rl.getPrompt() + (muted ? "*".repeat(starN) : rl.line));
      }
      return;
    }
    if (!muted || !key) return;
    if (key.name === "backspace") { if (starN > 0) { starN--; process.stdout.write("\b \b"); } }
    else if (key.name !== "return" && key.name !== "enter" && !key.ctrl && !key.meta && s && s.length === 1 && s >= " ") { starN++; process.stdout.write("*"); }
  });
  const askToken = ARGS.mode && process.stdin.isTTY;
  const TOKEN_Q = "token of the account that streams: ";
  const ask = (q, hidden = false) => new Promise(res => {
    if (ARGS.mode && !(askToken && q === TOKEN_Q)) return quit(`started with --mode, so the streamer does not ask "${q.trim()}"`);
    if (!rlOpen) return inputGone();
    rl.question(q, a => { asking = false; muted = false; rl.output = process.stdout; if (hidden) process.stdout.write("\n"); res(a.trim()); });
    asking = true; muted = hidden; starN = 0; if (hidden) rl.output = sink;
  });
  const arrowPick = (title, label, items, fmt, def, all) => new Promise(res => {
    const inp = process.stdin, out = process.stdout, err = process.stderr, ow = out.write, ew = err.write;
    const keep = inp.listeners("keypress"), raw = inp.isRaw, n = items.length;
    let sel = def ? def - 1 : 0, off = 0, drawn = 0;
    const render = () => {
      const room = Math.max(1, (out.rows || 24) - 2);
      if (sel < off) off = sel;
      let h = all.slice(off, sel + 1).reduce((a, r) => a + r.length, 0), end = sel + 1;
      while (h > room && off < sel) h -= all[off++].length;
      while (end < n && h + all[end].length <= room) h += all[end++].length;
      const hint = `↑/↓ move · enter select${off || end < n ? ` · ${sel + 1}/${n}` : ""}`;
      const lines = [title + (title.length + hint.length + 2 < out.columns ? "  " + paint(90, hint) : "")];
      for (let i = off; i < end; i++) lines.push(...(i === sel ? all[i].map((l, j) => paint("1;38;5;80", j ? l : "› " + l.slice(2))) : all[i]));
      ow.call(out, (drawn ? `\x1b[${drawn}A` : "") + lines.map(l => `\r\x1b[2K${l}\n`).join("") + "\x1b[J");
      drawn = lines.length;
    };
    const hold = w => function (...a) { ow.call(out, `\x1b[${drawn}A\r\x1b[J`); drawn = 0; const r = w.apply(this, a); render(); return r; };
    const showCursor = () => ow.call(out, "\x1b[?25h");
    const finish = chosen => {
      inp.off("keypress", onKey);
      for (const l of keep) inp.on("keypress", l);
      if (!raw) inp.setRawMode(false);
      out.write = ow; err.write = ew; rl.output = out;
      process.off("exit", showCursor);
      asking = false;
      if (chosen) ow.call(out, `\x1b[${drawn}A\r\x1b[J`);
      showCursor();
    };
    const onKey = (s, key = {}) => {
      if (key.ctrl) { if (key.name === "c") { finish(false); rl.emit("SIGINT"); } return; }
      if (key.name === "up" || s === "k") sel = (sel + n - 1) % n;
      else if (key.name === "down" || s === "j") sel = (sel + 1) % n;
      else if (/^[1-9]$/.test(s) && s <= n) sel = s - 1;
      else if (key.name === "return" || key.name === "enter") { finish(true); console.log(`${label.replace(/ #$/, "")}: ${fmt(items[sel])}`); return res(items[sel]); }
      else return;
      render();
    };
    console.log();
    ow.call(out, "\x1b[?25l");
    process.on("exit", showCursor);
    render();
    out.write = hold(ow); err.write = hold(ew); rl.output = sink;
    inp.on("keypress", onKey);
    for (const l of keep) inp.off("keypress", l);
    if (!raw) inp.setRawMode(true);
    asking = true;
  });
  const pick = async (title, label, items, fmt, def) => {
    const cols = process.stdout.columns || 0;
    const rows = (it, i) => {
      const head = `  [${i + 1}] `, text = fmt(it), done = [];
      if (!cols || head.length + text.length < cols) return [head + text];
      let line = head, used = false;
      for (const w of text.split(" ")) {
        if (used && line.length + w.length + 1 > cols - 1) { done.push(line); line = " ".repeat(head.length); used = false; }
        line += (used ? " " : "") + w;
        used = true;
      }
      return [...done, line];
    };
    if (!ARGS.mode && rlOpen && process.stdin.isTTY && process.stdout.isTTY) return arrowPick(title, label, items, fmt, def, items.map(rows));
    console.log("\n" + title);
    items.forEach((it, i) => rows(it, i).forEach(l => console.log(l)));
    for (;;) {
      const a = await ask(def ? `${label} [${def}]: ` : `${label}: `), n = a === "" && def ? def : parseInt(a, 10);
      if (n >= 1 && n <= items.length) return items[n - 1];
      console.log("invalid pick");
    }
  };

  let Client, MessageActionRow, Streamer, prepareStream, playStream, Utils, Encoders, BaseMediaConnection;
  try {
    ({ Client, MessageActionRow } = require("@lng2004/discord.js-selfbot-v13"));
    patchMessageComponents(MessageActionRow);
    process.env.FFMPEG_PATH = CONFIG.ffmpeg;
    ({ Streamer, prepareStream, playStream, Utils, Encoders, BaseMediaConnection } = await import("@dank074/discord-video-stream"));
  } catch (e) {
    if (!/MODULE_NOT_FOUND/.test(e && e.code)) throw e;
    return quit(`the streamer's packages are missing, run npm install in ${__dirname} (Streaming in Notorious maxer does it for you)`);
  }
  try { (await import("debug-level")).Log.options({ stream: libLog, colors: false, sonic: false }); } catch {}

  const expectId = ARGS.expect;
  let client = new Client();
  const link = makeLink();
  const sendGw = payload => { try { client.ws.broadcast(payload); return true; } catch { return false; } };

  let handed = takeHandoff();
  let token = handed || loadToken(), saved = !handed && !!token, loginFails = 0;
  for (;;) {
    while (!token) {
      if (ARGS.mode && !askToken) await quit("no working token, and with --mode the streamer does not ask for one. log in again in Notorious maxer and start Streaming there, or run node Streamer.js without --mode");
      token = (await ask(TOKEN_Q, true)).replace(/^["'`]+|["'`]+$/g, "");
      saved = false;
    }
    let slow, stuck, reached = false;
    const opened = m => { if (/\[CONNECTED\]/.test(String(m))) reached = true; };
    client.on("debug", opened);
    try {
      slow = setTimeout(() => console.log("still connecting to discord... (ctrl+c quits)"), 15000);
      const t0 = Date.now();
      await Promise.race([client.login(token), new Promise((_, rej) => {
        stuck = setInterval(() => {
          if (Date.now() - t0 > (reached ? 300000 : 120000)) rej(Object.assign(new Error(reached ? "discord did not finish the login within 5 minutes" : "no connection to discord within 2 minutes"), { code: "LOGIN_TIMEOUT" }));
        }, 1000);
      })]);
      if (handed) { handed = null; break; }
      if (expectId && client.user.id !== expectId) {
        console.log(`this ${saved ? "saved " : ""}token belongs to @${client.user.username}, Notorious maxer uses another account`);
        if (!ARGS.mode || askToken) console.log("enter the token of the account Notorious maxer is logged in with");
        try { fs.unlinkSync(CONFIG.tokenFile); } catch {}
        try { client.destroy(); } catch {}
        client = new Client();
        token = null;
        continue;
      }
      saveToken(token);
      break;
    } catch (e) {
      say(31, "login failed:", e.message || e);
      if (/invalid|unauthor|401/i.test(String(e.message || e))) {
        if (handed) console.log(ARGS.mode && !askToken ? "Notorious maxer's token was rejected" : "Notorious maxer's token was rejected, enter the token here");
        if (saved) { try { fs.unlinkSync(CONFIG.tokenFile); } catch {} }
        handed = null;
        token = null;
        client = new Client();
      } else if (e.code === "LOGIN_TIMEOUT" || ++loginFails >= 5) {
        say(31, "giving up. check the internet connection, then open discord in a browser and check this account (locked, needs a verification, rate limited)");
        try { client.destroy(); } catch {}
        await waitForEnter();
        process.exit(1);
      } else {
        console.log("not a token problem, keeping saved token, retrying in 5s");
        client = new Client();
        await sleep(5000);
      }
    } finally { clearTimeout(slow); clearInterval(stuck); client.off("debug", opened); }
  }
  console.log(`logged in as ${client.user.username}`);
  const streamer = new Streamer(client);
  patchGateway(client);
  let fixedMode = ARGS.mode ? [null, ...CONFIG.modes, "custom"][ARGS.mode - 1] : (await pick("modes:", "mode #", [
    { fixed: null, name: "Stream for a set time, or until you stop it" },
    ...CONFIG.modes.map(m => ({ fixed: m, name: rhythm(m) })),
    { fixed: "custom", name: "Own rhythm (you pick the hours and the break)" },
  ], m => m.name, OWN - 1)).fixed;
  if (fixedMode === "custom") {
    let capH = ARGS.hours, brk = ARGS.brk;
    while (capH === null && (capH = asHours(await ask("hours per round (0.25 to 10): "))) === null) console.log("enter a number from 0.25 to 10");
    while (brk === null && (brk = asBreak(await ask("break length in minutes (15 to 525600): "))) === null) console.log("enter a number from 15 to 525600");
    fixedMode = { capHours: capH, breakMin: brk };
  }
  const quickMode = !!fixedMode;
  if (fixedMode) { CONFIG.maxSessionHours = fixedMode.capHours; CONFIG.capBreakMin = fixedMode.breakMin; }
  log("mode", quickMode ? `${rhythm(fixedMode)} · commands: end` : "stream for a set time, or until you stop it · commands: end, duration, release");

  const ident = await makeIdentity();
  const science = CONFIG.science ? makeScience(token, ident) : null;
  if (CONFIG.checkConsent) await consentCheck(token, ident, CONFIG.grantConsent);
  if (CONFIG.userPremiumTier === "auto") {
    let pt = 0;
    try {
      const r = await fetch("https://discord.com/api/v9/users/@me", {
        headers: { authorization: token, "user-agent": UA, "x-super-properties": ident.superProps },
        signal: AbortSignal.timeout(10000),
      });
      if (r.ok) pt = Number((await r.json()).premium_type) || 0;
      else log("premium", `lookup failed: HTTP ${r.status}, using 0`);
    } catch (e) { log("premium", "lookup failed: " + causeOf(e) + ", using 0"); }
    CONFIG.userPremiumTier = pt;
    logDebug("premium", `account premium_type ${pt}`);
  }
  const initTs = Date.now();
  if (CONFIG.op41) {
    const sendInit = () => {
      if (sendGw({ op: 41, d: { initialization_timestamp: initTs, session_id: ident.heartbeatSession, client_launch_id: ident.launchId } })) {
        logDebug("gateway", "client-init message (op 41) sent");
      }
    };
    if (client.isReady && client.isReady()) sendInit(); else client.once("ready", sendInit);
  }

  const stats = loadStats();
  const oldKey = quickMode ? "ledgerQuick" : "ledger", ledgerKey = `${oldKey}_${client.user.id}`;
  statBase = { hours: stats.totalHours || 0, sessions: stats.sessions || 0, key: ledgerKey };
  if (stats[oldKey] && !stats[ledgerKey]) {
    const lock = CONFIG.statsFile + ".lock", takeLock = () => fs.writeFileSync(lock, String(process.pid), { flag: "wx" });
    try {
      try { takeLock(); } catch (e) {
        const age = Date.now() - fs.statSync(lock).mtimeMs, pid = Number(fs.readFileSync(lock, "utf8"));
        if (e.code !== "EEXIST" || (age < 60000 && (!pid || running(pid)))) throw e;
        fs.unlinkSync(lock);
        takeLock();
        logDebug("ledger", "removed a stale lock of the ledger takeover");
      }
      try {
        const cur = JSON.parse(fs.readFileSync(CONFIG.statsFile, "utf8"));
        if (cur[oldKey] && !cur[ledgerKey]) {
          stats[ledgerKey] = cur[oldKey];
          delete stats[oldKey];
          statBase.took = oldKey;
          saveStats(stats);
          log("ledger", `took over the ledger saved before the update for @${client.user.username}`);
        }
      } finally { fs.unlinkSync(lock); }
    } catch {}
  }
  const ledger = stats[ledgerKey] = newLedger(stats[ledgerKey]);
  if (!Number.isFinite(ledger.breakUntil)) ledger.breakUntil = 0;
  const staleMs = 3 * CONFIG.ledgerCheckpointSec * 1000;
  if (ledger.inflightSec > 0 && Date.now() - (ledger.inflightAt || 0) < staleMs && running(ledger.inflightPid)) {
    const seen = ledger.inflightAt;
    log("ledger", "another streamer window may be streaming this account, checking for up to a minute");
    await sleep(Math.min(staleMs, seen + staleMs - Date.now()));
    let cur = null;
    try { cur = JSON.parse(fs.readFileSync(CONFIG.statsFile, "utf8"))[ledgerKey]; } catch {}
    if (!cur || !(cur.inflightSec > 0) || cur.inflightAt !== seen) {
      log("ledger", "another streamer window is streaming this account, its hours are not counted here");
      ledger.inflightSec = 0;
    }
  }
  if (ledger.inflightSec > 0) {
    log("ledger", `recovered ${fmtTimer(ledger.inflightSec)} from a run that did not shut down cleanly`);
    ledger.countedSec += ledger.inflightSec;
    stats.totalHours = (stats.totalHours || 0) + ledger.inflightSec / 3600;
    ledger.inflightSec = 0;
  }
  if (ledger.carrySec > 0) { ledger.countedSec = Math.max(0, ledger.countedSec - ledger.carrySec); ledger.carrySec = 0; }
  if (quickMode) { ledger.countedSec = 0; ledger.inflightSec = 0; ledger.carrySec = 0; }
  let badgeBusy = false, badgeLogged = null;
  const pollBadge = async () => {
    if (badgeBusy) return false;
    badgeBusy = true;
    try {
      const b = await readBadge(token, ident);
      const prev = ledger.lastBadge;
      const changed = badgeSeen(ledger, b.current);
      if (!Number.isInteger(b.current)) ledger.sawFrac = true;
      if (b.current !== badgeLogged) {
        log("badge", `streaming hours: ${b.current}`);
        badgeLogged = b.current;
      }
      if (changed && !quickMode && b.current > prev && (ledger.countedSec > 0 || ledger.inflightSec > 0)) {
        const rise = (b.current - prev) * 3600, before = ledger.countedSec;
        const take = Math.min(before, rise);
        ledger.countedSec = before - take;
        const room = Math.max(0, ledger.inflightSec - (ledger.carrySec || 0));
        ledger.carrySec = (ledger.carrySec || 0) + Math.min(rise - take, room);
        if (ledger.countedSec < (ledger.sawFrac ? 300 : 3600)) ledger.countedSec = 0;
        log("ledger", `badge rose ${prev} -> ${b.current} (+${hrs(rise)}h): stored ${hrs(before)}h -> ${hrs(ledger.countedSec)}h${ledger.carrySec > 0 ? `, ${hrs(ledger.carrySec)}h of the running session already shows` : ""}`);
      } else if (changed) {
        log("badge", "badge number changed");
      }
      saveStats(stats);
      return true;
    } catch (e) { log("badge", "poll error: " + causeOf(e)); return false; }
    finally { badgeBusy = false; }
  };
  let gotBadge = false;
  for (let i = 1; i <= 6 && !gotBadge; i++) { gotBadge = await pollBadge(); if (!gotBadge && i < 6) await sleep(5000); }
  if (!gotBadge && ledger.lastBadge === null && !quickMode) { say(31, "cannot read the badge progress, so there is no baseline. check the token and the network, or pick one of the fixed modes, they do not need it"); await waitForEnter(); process.exit(1); }
  if (!gotBadge) log("badge", ledger.lastBadge === null ? "no reading, the fixed modes go on without it" : "no fresh reading, going on with the last saved one");
  log("ledger", `counted this round ${hrs(ledger.countedSec)}h of ${CONFIG.maxSessionHours}h · badge ${ledger.lastBadge}`);

  const isVoice = c => c && (c.type === "GUILD_VOICE" || c.type === "GUILD_STAGE_VOICE");
  if ([...client.guilds.cache.values()].some(g => !g.name)) {
    try { for (const o of (await client.guilds.fetch()).values()) { const g = client.guilds.cache.get(o.id); if (g && !g.name) g.name = o.name; } } catch {}
  }
  const ourSession = () => {
    const vc = streamer.voiceConnection;
    if (vc && vc.session_id) return vc.session_id;
    try { return client.ws.shards.first().sessionId || ""; } catch { return ""; }
  };
  const elsewhereIn = g => {
    const vs = g && g.voiceStates && g.voiceStates.cache && g.voiceStates.cache.get(client.user.id);
    return vs && vs.channelId && vs.sessionId !== ourSession() ? vs.channelId : "";
  };
  const byId = async id => {
    let c = client.channels.cache.get(id);
    if (!c) { try { c = await client.channels.fetch(id); } catch {} }
    return isVoice(c) && c.guild ? c : null;
  };
  let channel = ARGS.channel ? await byId(ARGS.channel.channelId) : null;
  if (!channel) {
    if (ARGS.mode) await quit(ARGS.channel ? `--channel: ${ARGS.channel.channelId} is not a voice channel this account can see, set another one in Notorious maxer under Streaming` : "no voice channel selected, pick one in Notorious maxer under Streaming");
    if (ARGS.channel) console.log("that is not a voice channel I can see");
    const ref = parseChannelRef(await ask("voice channel id or link (blank = pick from your servers): "));
    if (ref && !(channel = await byId(ref.channelId))) console.log("that is not a voice channel I can see, using the list instead");
  }
  if (!channel) {
    const guilds = [...client.guilds.cache.values()].sort((x, y) => String(x.name || x.id).localeCompare(String(y.name || y.id)));
    if (!guilds.length) { say(31, "this account is not in any server, join one with a voice channel and start again"); await waitForEnter(); process.exit(1); }
    while (!channel) {
      const g = await pick("servers:", "server #", guilds, x => x.name || `${x.id} (not available right now)`);
      let vcs = [...g.channels.cache.values()].filter(isVoice);
      if (!vcs.length && !g.available) { try { vcs = [...(await g.channels.fetch()).values()].filter(isVoice); } catch {} }
      if (!vcs.length) { console.log(g.available ? "no voice channels in that server, pick another one" : "discord does not send this server right now, pick another one"); continue; }
      channel = await pick("voice channels:", "channel #", vcs, c => c.name);
    }
  }
  let guild = channel.guild;

  let durationMin = ARGS.minutes || 0;
  while (!quickMode && !ARGS.mode) {
    const durIn = await ask("duration in minutes that count for the badge (blank or 0 = until Ctrl+C): ");
    if (!durIn.replace(/[\s,_]/g, "")) break;
    const n = asMinutes(durIn);
    if (n !== null) { durationMin = n; break; }
    console.log("invalid duration, enter a number of minutes like 90 or 1200");
  }
  if (!quickMode) {
    const capH = CONFIG.maxSessionHours, fh = x => String(Math.round(x * 100) / 100) + "h";
    const stored = ledger.countedSec / 3600;
    let left = durationMin / 60, room = capH - stored;
    const full = room < CONFIG.minRunSec / 3600;
    if (full) room = capH;
    const parts = [];
    while (left > 1e-9) { const t = Math.min(left, room); parts.push(t); left -= t; room = capH; }
    if (ARGS.brk !== null) CONFIG.capBreakMin = ARGS.brk;
    else if (!ARGS.mode && (!durationMin || full || parts.length > 1)) {
      let n;
      while ((n = asBreak(await ask(`break length in minutes after ${CONFIG.maxSessionHours}h counted (15 to 525600): `))) === null) console.log("enter a number from 15 to 525600");
      CONFIG.capBreakMin = n;
    }
    if (parts.length > 1) {
      const names = parts.map(fh);
      const list = parts.length > 3 ? `${parts.length} sessions of up to ${fh(capH)}` : names.slice(0, -1).join(", ") + " and " + names[names.length - 1] + " sessions";
      console.log(`${fh(durationMin / 60)} will be divided into ${list}, with ${CONFIG.capBreakMin} min breaks in between${parts[0] < capH - 1e-9 ? ` (the first one is shorter because ${fh(stored)} are already stored)` : ""}`);
    }
  }
  ledger.breakUntil = Math.min(ledger.breakUntil, Date.now() + CONFIG.capBreakMin * 60000);
  rl.close();

  const controller = new AbortController();
  let durationSec = durationMin * 60;

  const haveFile = !!(CONFIG.videoFile && fs.existsSync(CONFIG.videoFile));
  streamCard = buildStreamCard(CONFIG.stampOnly && !haveFile);
  const stampOnly = CONFIG.stampOnly && !haveFile && !!streamCard;
  logDebug("feed", stampOnly ? "card only: the stream renders the local Notorious maxer card" : haveFile ? `looping ${CONFIG.videoFile}${streamCard ? " with the stream card" : ""}` : "no video file, using the animated test pattern");
  const state = {
    op16Sent: new WeakSet(), msid: {}, pixels: {},
    voiceHost: "", streamHost: "", streamKey: "", viewerIds: new Set(),
    live: false, playing: false, playStart: 0, liveSince: 0, counted: 0, cycleId: 0, ctx: null, lastUnpause: 0, everLive: false,
    streamRegion: "", maxViewers: 0, zeroRecv: 0, sciActive: false, sciEver: false, sciSince: 0, presentSince: 0,
    runCounted: 0, sciOk: false, sciBusy: false, cycle: null, gwDownSince: 0, badStreak: 0, feedFails: [], deadStarts: 0, inVoice: false, holdLogAt: 0, leftAt: 0, streamDownSince: 0,
    elsewhere: elsewhereIn(channel.guild),
  };
  const viewers = () => countViewers(client, channel, state.viewerIds);
  patchVoiceSockets(state, BaseMediaConnection);
  let stopping = false;
  let liveTimer = null, tickTimer = null, statusTimer = null, qosTimer = null, wdTimer = null, badgeTimer = null;

  const nap = ms => new Promise(r => {
    if (controller.signal.aborted) return r();
    const t = setTimeout(done, ms);
    controller.signal.addEventListener("abort", done, { once: true });
    function done() { clearTimeout(t); controller.signal.removeEventListener("abort", done); r(); }
  });
  const gatewayReady = () => {
    try { const sh = client.ws.shards && client.ws.shards.first && client.ws.shards.first(); return sh ? sh.status === 0 : client.ws.status === 0; } catch { return false; }
  };
  const failCycle = (cyc, kind, detail) => {
    if (!cyc || cyc.reason) return;
    cyc.reason = kind;
    log("watchdog", kind + (detail ? " · " + detail : ""));
    try { cyc.ctl.abort(); } catch {}
  };
  const leaveVoice = () => {
    state.leftAt = Date.now();
    if (state.elsewhere) streamer.signalLeaveVoice = () => {};
    try { streamer.leaveVoice(); } catch {}
    delete streamer.signalLeaveVoice;
  };
  const leaveNow = () => {
    state.inVoice = false;
    state.msid.voice = "";
    try { streamer.stopStream(); } catch {}
    leaveVoice();
  };

  const markLive = async () => {
    if (state.live) return;
    state.live = true;
    state.everLive = true;
    state.liveSince = performance.now();
    const cycle = ++state.cycleId;
    log("stream", `live: ${guild.name} / ${channel.name} · key ${state.streamKey || "not seen yet"}`);
    state.presentSince = 0;
    if (CONFIG.preview && state.streamKey) {
      previewLoop(token, ident, state.streamKey, haveFile ? CONFIG.videoFile : null,
        () => state.live && state.cycleId === cycle && !stopping).catch(() => {});
    }
  };
  const startScience = async () => {
    if (!science || state.sciActive || !state.live) return;
    state.sciActive = true;
    state.sciEver = true;
    state.sciSince = performance.now();
    const ctx0 = state.ctx = {
      guildId: guild.id, channelId: channel.id, userId: client.user.id,
      voiceMsid: state.msid.voice || "", streamMsid: state.msid.stream || "",
      voiceHost: state.voiceHost, streamHost: state.streamHost,
      fps: CONFIG.fps, height: CONFIG.height, bitrate: channel.bitrate,
      voiceStates: channel.members ? channel.members.size : 1,
      streamRegion: state.streamRegion, withAudio: CONFIG.withAudio, width: CONFIG.width,
      bitrateTarget: CONFIG.bitrateKbps * 1000, bitrateMax: CONFIG.maxBitrateKbps * 1000,
      guildTier: GUILD_TIER[String(guild.premiumTier)] || 0,
    };
    state.maxViewers = 0;
    state.zeroRecv = 0;
    try { ctx0.sfuAddress = (await require("dns").promises.lookup(state.streamHost)).address; } catch {}
    if (state.ctx !== ctx0) return;
    if (!ctx0.voiceMsid || !ctx0.streamMsid) logDebug("science", "media session ids not captured (socket hook missed), sending without them");
    state.sciOk = false;
    state.sciBusy = true;
    let ok = false, info = "";
    try { [ok, info] = await science.post(buildStartedEvents(ctx0)); } finally { state.sciBusy = false; }
    if (state.sciActive && state.ctx === ctx0) state.sciOk = ok;
    logDebug("science", `stream started events (${ctx0.voiceStates} in channel) -> ${info}`);
    if (CONFIG.extraEvents) {
      const since = state.sciSince;
      setTimeout(async () => {
        if (stopping || !state.sciActive || state.sciSince !== since || !state.ctx) return;
        const roster = Math.max(2, viewers() + 1);
        const [, i2] = await science.post([buildDaveEvent(state.ctx, roster, performance.now() - since)]);
        logDebug("science", `secure_frames_transition (roster ${roster}) -> ${i2}`);
      }, rnd(8500, 10500));
    }
  };
  const outbox = [];
  const flushOutbox = async () => {
    if (!science || !outbox.length || !link.isUp()) return;
    const batch = outbox.splice(0);
    const [ok, info] = await science.post(batch.map(([ty, p, at]) => [ty, p, Date.now() - at]));
    if (ok) logDebug("science", `sent ${batch.length} queued stream ended event(s) -> ${info}`);
    else if (!/^\d+$/.test(info)) outbox.unshift(...batch);
    else log("science", `queued ended event rejected: ${info}`);
  };
  const commitCounted = () => {
    const secs = state.counted;
    state.counted = 0;
    if (secs > 0) { commitLive(ledger, secs); stats.totalHours = (stats.totalHours || 0) + secs / 3600; }
    ledger.inflightSec = 0;
    saveStats(stats);
  };
  const endCycle = () => {
    const wasLive = state.live;
    state.live = false;
    commitCounted();
    const c = state.ctx;
    state.ctx = null;
    const since = state.sciSince;
    state.sciActive = false;
    state.sciOk = false;
    state.presentSince = 0;
    if (!wasLive || !science) return Promise.resolve();
    if (!c) { logDebug("science", "no science events were sent for this cycle (nobody else was in the channel)"); return Promise.resolve(); }
    c.maxViewers = state.maxViewers;
    c.zeroRecvSec = Math.round(state.zeroRecv);
    const ev = buildEndedEvent(c, (performance.now() - since) / 1000);
    const queue = () => { if (outbox.length < 5) outbox.push([ev[0], ev[1], Date.now()]); };
    if (!link.isUp()) { queue(); logDebug("science", "network is down, stream ended event queued"); return Promise.resolve(); }
    return science.post([ev]).then(([ok, info]) => {
      if (!ok && !/^\d+$/.test(info)) { queue(); logDebug("science", `stream ended event queued (${info})`); }
      else logDebug("science", `stream ended event -> ${info}`);
    });
  };

  const shutdown = async (code = 0) => {
    if (stopping) return;
    stopping = true;
    controller.abort();
    [tickTimer, statusTimer, liveTimer, wdTimer, badgeTimer].forEach(t => t && clearInterval(t));
    if (qosTimer) clearTimeout(qosTimer);
    link.stop();
    const pending = [endCycle(), flushOutbox().catch(() => {})];
    if (state.streamKey) sendGw({ op: 19, d: { stream_key: state.streamKey } });
    try { streamer.stopStream(); } catch {}
    leaveVoice();
    const secs = state.runCounted;
    if (secs >= 10) {
      stats.sessions = (stats.sessions || 0) + 1;
      saveStats(stats);
      log("stream", `ended · ${fmtTimer(secs)} (${hrs(secs)}h) counted streaming hours this run`);
      log("stream", `total claimed ${(stats.totalHours || 0).toFixed(2)}h over ${stats.sessions} sessions · round counter ${hrs(ledger.countedSec)}h of ${CONFIG.maxSessionHours}h · badge progression typically syncs within 24-48 hours`);
    } else if (secs > 0) {
      log("stream", `ended · ${fmtTimer(secs)} counted streaming time this run`);
    } else if (state.everLive && science && !state.sciEver) {
      log("stream", "ended · nothing counted, nobody else joined the voice channel");
      log("hint", "use Start Watcher in Notorious maxer, or have a friend join the voice channel, so someone watches the stream");
    } else if (state.everLive) {
      log("stream", "ended · 0.00h counted (0 viewers were present, so hours were paused)");
      log("hint", "have an alt or friend sit in the voice channel so hours count");
    } else {
      log("stream", "session ended");
    }
    await Promise.race([Promise.all(pending), sleep(CONFIG.endWaitMs)]);
    saveStats(stats);
    try { client.destroy(); } catch {}
    await waitForEnter();
    process.exit(code);
  };

  let hits = 0;
  process.on("SIGINT", () => {
    if (++hits > 1) process.kill(process.pid, "SIGKILL");
    console.log("stopping... (Ctrl+C again to force)");
    forceKill = setTimeout(() => process.kill(process.pid, "SIGKILL"), CONFIG.endWaitMs + 3000).unref();
    shutdown();
  });
  process.on("SIGTERM", () => { hangup = true; shutdown(); });
  process.on("SIGHUP", () => {
    hangup = true;
    for (const s of [process.stdout, process.stderr]) s.on("error", () => {});
    shutdown();
  });
  const NET_ERR = /ECONNRESET|ETIMEDOUT|ENOTFOUND|EAI_AGAIN|ENETUNREACH|ENETDOWN|EHOSTUNREACH|ECONNREFUSED|EPIPE|EADDRNOTAVAIL|socket hang up|WebSocket was closed|network socket disconnected/i;
  process.off("uncaughtException", early).off("unhandledRejection", early);
  process.on("uncaughtException", e => {
    const msg = String((e && e.code) || "") + " " + String((e && e.message) || e);
    if (/Track is not open/i.test(msg)) return sayDebug("[warn] track not open yet, ignoring frame");
    if (CONFIG.watchdog && NET_ERR.test(msg)) { log("net", "network error ignored: " + msg.trim().slice(0, 100)); link.kick(); return; }
    if (/ERR_STREAM|write after end|Cannot read propert/i.test(msg)) { log("error", `non-fatal uncaught exception (continuing): ${msg.trim()}`); return; }
    console.error(e);
    toFile(format(e));
    shutdown(1);
  });
  process.on("unhandledRejection", e => log("error", String((e && e.message) || e)));
  const cmd = readline.createInterface({ input: process.stdin });
  cmd.on("line", l => {
    const w = l.trim().toLowerCase();
    if (w === "end") { log("stream", "end typed, stopping"); shutdown(); }
    else if (quickMode && /^(duration|release)\b/.test(w)) {
      log("stream", "duration and release only work when streaming for a set time, in this mode only end works");
    }
    else if (/^duration\b/.test(w)) {
      const arg = w.replace(/^duration\s*/, "");
      const num = parseFloat(arg.replace("+", ""));
      if (!arg || !Number.isFinite(num) || num < 0) log("stream", `duration is ${durationMin ? durationMin + " min" : "unlimited"} · counted ${(state.runCounted / 60).toFixed(1)} min · usage: duration 90 | duration +30 | duration 0`);
      else {
        durationMin = arg.startsWith("+") ? Math.round(((durationMin || state.runCounted / 60) + num) * 10) / 10 : num;
        durationSec = durationMin * 60;
        log("stream", `duration now ${durationMin ? durationMin + " min" : "unlimited"} · counted ${(state.runCounted / 60).toFixed(1)} min so far`);
      }
    }
    else if (w === "release") { commitCounted(); releaseHold(ledger); saveStats(stats); log("ledger", "released: counter back to zero, new session"); }
  });
  log("stream", quickMode
    ? `${rhythm(fixedMode)} · type end to stop (the other commands only work when streaming for a set time) · ctrl+c also works`
    : "type end to stop · duration 90 / +30 / 0 · release zeroes the counter · ctrl+c also works");

  const mine = k => String(k || "").endsWith(":" + client.user.id);
  client.on("raw", p => {
    if (!p || !p.t) return;
    const d = p.d || {};
    const own = p.t === "VOICE_STATE_UPDATE" && d.user_id === client.user.id && (!d.guild_id || d.guild_id === channel.guild.id);
    const other = own && !!d.session_id && !!ourSession() && d.session_id !== ourSession();
    if (other) {
      const was = state.elsewhere;
      state.elsewhere = d.channel_id || "";
      if (state.elsewhere && !was) {
        state.holdLogAt = Date.now();
        log("voice", "your account joined a voice channel of this server on another device, the stream waits until it leaves (one voice channel per server)");
        failCycle(state.cycle, "voice-elsewhere");
      } else if (!state.elsewhere && was) log("voice", "your account left the voice channel on the other device");
    }
    if (p.t === "VOICE_SERVER_UPDATE") state.voiceHost = hostOf(d.endpoint);
    else if (p.t === "STREAM_SERVER_UPDATE" && mine(d.stream_key)) state.streamHost = hostOf(d.endpoint);
    else if ((p.t === "STREAM_CREATE" || p.t === "STREAM_UPDATE") && mine(d.stream_key)) {
      state.streamKey = d.stream_key;
      if (d.region) state.streamRegion = String(d.region);
      state.viewerIds = new Set((d.viewer_ids || []).map(String));
      if (CONFIG.op22 && (p.t === "STREAM_CREATE" || d.paused === true) && Date.now() - state.lastUnpause > 2000) {
        state.lastUnpause = Date.now();
        sendGw({ op: 22, d: { stream_key: d.stream_key, paused: false } });
        logDebug("stream", "stream marked unpaused (op 22 paused=false)");
      }
    } else if (own && !other && !d.channel_id && state.playing && Date.now() - state.leftAt > 5000) {
      state.inVoice = false;
      failCycle(state.cycle, "voice-dropped", "VOICE_STATE_UPDATE channel_id null");
    } else if (own && !other && d.channel_id && d.channel_id !== channel.id && state.inVoice) {
      const to = d.channel_id !== guild.afkChannelId && guild.channels.cache.get(d.channel_id);
      log("voice", isVoice(to) ? `moved to ${guild.name} / ${to.name}, staying there` : `moved out of ${guild.name} / ${channel.name}, going back`);
      if (isVoice(to)) { channel = to; state.deadStarts = 0; }
      state.inVoice = false;
      failCycle(state.cycle, "moved");
    } else if (p.t === "STREAM_DELETE" && mine(d.stream_key)) {
      state.streamKey = "";
      failCycle(state.cycle, "stream-deleted", d.reason ? `reason: ${d.reason}` : "no reason given");
    }
    if (p.t === "VOICE_SERVER_UPDATE") sayDebug("[raw]", p.t, hostOf(d.endpoint));
    else if (p.t === "VOICE_STATE_UPDATE" && d.user_id === client.user.id) sayDebug("[raw]", p.t, "channel", d.channel_id);
    if (/^STREAM_/.test(p.t)) sayDebug("[stream]", p.t, d.stream_key || "", d.endpoint ? hostOf(d.endpoint) : "");
  });
  const t0 = Date.now();
  client.on("debug", m => { m = String(m); if (/VOICE|acknowledged|zombie|\[CLOSE\]/.test(m)) sayDebug("[+" + (Date.now() - t0) + "ms]", m.slice(0, 140)); });

  for (const ev of ["shardDisconnect", "shardError", "shardReconnecting"]) client.on(ev, () => link.kick());
  const gatewayGone = why => { if (stopping) return; log("gateway", why); shutdown(1); };
  client.on("shardDisconnect", ev => gatewayGone(ev && ev.code === 4004
    ? `discord does not accept the token any more (code 4004), stopping. ${ARGS.mode ? "log in again in Notorious maxer and start Streaming there" : "start the streamer again and enter a new token"}`
    : `discord closed the gateway connection for good (code ${ev && ev.code}), stopping`));
  client.on("invalidated", () => gatewayGone("discord ended the session and it cannot be resumed, stopping"));
  state.gwAt = 0;
  client.on("raw", () => { state.gwAt = Date.now(); });
  client.on("debug", m => { if (typeof m === "string" && /Heartbeat acknowledged/.test(m)) state.gwAt = Date.now(); });
  let suppressLogAt = 0;
  link.corroborate = () => Date.now() - state.gwAt < CONFIG.netGatewayFreshMs;
  link.onSuppress = why => { if (Date.now() - suppressLogAt > 60000) { suppressLogAt = Date.now(); log("net", `checks failing (${why}) but the gateway is still talking, staying in voice`); } };

  liveTimer = setInterval(() => {
    if (state.live || !state.playing || controller.signal.aborted) return;
    const sc = streamer.voiceConnection && streamer.voiceConnection.streamConnection;
    if (!sc || sc._closed) return;
    if (state.msid.stream || (state.streamKey && Date.now() - state.playStart > 25000)) markLive().catch(() => {});
  }, 500);
  if (CONFIG.qos) {
    const qos = () => {
      const shard = client.ws.shards && client.ws.shards.first && client.ws.shards.first();
      const reasons = ["foregrounded"].concat(streamer.voiceConnection ? ["rtc_connected"] : []);
      sendGw({ op: 40, d: { seq: (shard && shard.sequence) || 0, qos: { active: true, ver: 31, reasons } } });
      qosTimer = setTimeout(qos, CONFIG.qosEveryMs + Math.floor(Math.random() * 1500));
    };
    qosTimer = setTimeout(qos, CONFIG.qosEveryMs);
  }
  const watchdog = () => {
    const cyc = state.cycle;
    if (!cyc || cyc.reason || !state.playing || stopping || !link.isUp()) return;
    const now = performance.now();
    const base = state.live ? Math.max(cyc.frameAt, state.liveSince) : cyc.frameAt;
    const idle = now - base;
    const sc = streamer.voiceConnection && streamer.voiceConnection.streamConnection;
    const down = sc ? sc._closed || (state.live && sc.ws && sc.ws.readyState > 1) : state.live;
    if (!down) state.streamDownSince = 0;
    else if (!state.streamDownSince) state.streamDownSince = now;
    else if (now - state.streamDownSince > CONFIG.streamLostMs) {
      state.streamDownSince = 0;
      return failCycle(cyc, "stream-lost", sc && sc._closed ? "the stream connection was closed" : "no stream connection");
    }
    if (idle > (state.live ? CONFIG.freezeMs : CONFIG.firstFrameMs)) return failCycle(cyc, "frozen", `frame ${cyc.frame}, no new frame for ${Math.round(idle / 1000)}s`);
    const vc = streamer.voiceConnection;
    if ((!vc || vc._closed) && now - cyc.spawnAt > 8000) return failCycle(cyc, "voice-lost", vc ? "the voice connection was closed" : "voice connection is gone");
    for (const [kind, conn] of [["voice", vc], ["stream", sc]]) {
      const ws = conn && !conn._closed && conn.ws, quiet = ws && ws.__heardAt && ws.readyState <= 1 ? now - ws.__heardAt : 0;
      if (quiet > CONFIG.socketSilentMs) return failCycle(cyc, `${kind}-silent`, `nothing from ${hostOf(ws.url)} for ${Math.round(quiet / 1000)}s`);
    }
    if (!gatewayReady()) {
      if (!state.gwDownSince) state.gwDownSince = now;
      if (now - state.gwDownSince > CONFIG.gatewayDownMs) { state.gwDownSince = 0; failCycle(cyc, "gateway-down", `gateway not ready for ${CONFIG.gatewayDownMs / 1000}s`); }
    } else state.gwDownSince = 0;
  };
  link.onDown = () => {
    log("net", `connection lost (${link.why()}), leaving voice now`);
    failCycle(state.cycle, "net-down");
    leaveNow();
  };
  link.onUp = ms => {
    log("net", `internet back after ${Math.round(ms / 1000)}s (https check passed), rejoining once the gateway is ready`);
    flushOutbox().catch(() => {});
    pollBadge();
  };
  if (CONFIG.watchdog) { link.start().catch(() => {}); wdTimer = setInterval(watchdog, 1000); }
  badgeTimer = setInterval(() => { if (link.isUp()) pollBadge(); }, CONFIG.badgePollMs);

  let lastTick = performance.now(), lastCk = lastTick;
  tickTimer = setInterval(() => {
    const now = Date.now(), mono = performance.now();
    const dt = (mono - lastTick) / 1000;
    lastTick = mono;
    const gap = dt > 3;
    const cyc = state.cycle;
    const counting = !gap && state.live && cyc && !cyc.reason && streamer.voiceConnection && link.isUp() && !link.isSuspect() && gatewayReady()
      && mono - cyc.frameAt < CONFIG.countFrameFreshMs && !state.streamDownSince
      && (!science || !CONFIG.requireSciAck || state.sciOk)
      && (!CONFIG.onlyCountWithViewers || viewers() > 0);
    if (counting) { state.counted += dt; state.runCounted += dt; }
    if (state.sciActive) {
      const w = state.viewerIds.size;
      if (w > state.maxViewers) state.maxViewers = w;
      if (w === 0 && !gap) state.zeroRecv += dt;
      if (!state.sciOk && !state.sciBusy && mono - state.sciSince > 30000) { state.sciActive = false; state.presentSince = 0; log("science", "started events were not accepted, trying again"); }
    }
    if (state.live && science && !state.sciActive && link.isUp()) {
      if (!CONFIG.startSciWithViewer || viewers() > 0) {
        if (!state.presentSince) state.presentSince = now;
        if (now - state.presentSince >= (CONFIG.startSciWithViewer ? CONFIG.viewerGraceMs : 0)) startScience().catch(e => log("science", causeOf(e)));
      } else state.presentSince = 0;
    }
    if (state.live && cyc && !cyc.reason && ledger.countedSec + state.counted - (ledger.carrySec || 0) >= capSec()) failCycle(cyc, "cap", `${CONFIG.maxSessionHours}h counted`);
    if (durationSec > 0 && state.runCounted >= durationSec && !controller.signal.aborted) { log("stream", `${durationMin} counted min done`); controller.abort(); }
    if (state.counted > 0 && mono - lastCk >= CONFIG.ledgerCheckpointSec * 1000) { lastCk = mono; ledger.inflightSec = state.counted; ledger.inflightPid = process.pid; ledger.inflightAt = Date.now(); saveStats(stats); }
  }, 1000);
  statusTimer = setInterval(() => {
    const n = viewers();
    const t = `${fmtTimer(state.counted)} counted`;
    const lim = ` · round ${hrs(ledger.countedSec + state.counted - (ledger.carrySec || 0))}/${CONFIG.maxSessionHours}h`;
    const sci = science ? ` · science ${state.sciActive ? (state.sciOk ? "on" : "sending") : "waiting"} · watching ${state.viewerIds.size}` : "";
    if (ledger.breakUntil > Date.now() && !state.live && !state.inVoice) {
      if (Date.now() - state.holdLogAt > 300000) { state.holdLogAt = Date.now(); log("stream", `break · back in ${Math.ceil((ledger.breakUntil - Date.now()) / 60000)} min`); }
    }
    else if (!link.isUp()) log("net", `down ${Math.round(link.downFor() / 1000)}s · left voice, rejoining when it is back · ${t}${lim}`);
    else if (state.elsewhere) {
      if (state.holdLogAt && Date.now() - state.holdLogAt > 300000) { state.holdLogAt = Date.now(); log("voice", "still waiting until your account leaves the voice channel on the other device"); }
    }
    else if (state.live && n > 0) log("stream", `LIVE (${n} viewer${n === 1 ? "" : "s"}) · ${t}${lim}${sci}`);
    else if (state.live) log("stream", `LIVE (0 viewers, hours paused) · ${t}${lim} · waiting for a viewer${sci}`);
    else if (streamer.voiceConnection) log("stream", `starting stream · ${t}${lim}`);
    else if (!state.settling) log("stream", `reconnecting · ${t}${lim}`);
  }, CONFIG.statusEverySec * 1000);

  const spawnFeed = cyc => {
    const out = ["-c:v", "libx264", "-preset", "ultrafast", "-tune", "zerolatency", "-pix_fmt", "yuv420p"];
    const args = haveFile
      ? ["-re", "-stream_loop", "-1", "-i", CONFIG.videoFile, "-map", "0:v:0", ...(CONFIG.withAudio ? ["-map", "0:a:0?"] : []),
        "-vf", `scale=${CONFIG.width}:${CONFIG.height}${streamCard ? "," + streamCard : ""}`, "-r", String(CONFIG.fps), ...out,
        ...(CONFIG.withAudio ? ["-c:a", "libopus"] : ["-an"]), "-f", "matroska", "pipe:1"]
      : ["-re", "-f", "lavfi", "-i", stampOnly ? stampSource() : `testsrc2=size=${CONFIG.width}:${CONFIG.height}:rate=${CONFIG.fps}`,
        ...(CONFIG.withAudio ? ["-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000"] : []), ...(streamCard ? ["-vf", streamCard] : []), ...out,
        ...(CONFIG.withAudio ? ["-af", "volume=0.001", "-c:a", "libopus"] : ["-an"]), "-f", "matroska", "pipe:1"];
    const ff = process.platform === "win32"
      ? spawn(CONFIG.ffmpeg, args, { stdio: ["ignore", "pipe", "pipe"], windowsHide: true })
      : spawn("nice", ["-n", "15", CONFIG.ffmpeg, ...args], { stdio: ["ignore", "pipe", "pipe"] });
    cyc.ctl.signal.addEventListener("abort", () => ff.kill("SIGKILL"), { once: true });
    ff.on("error", e => { log("ffmpeg", "spawn error: " + (e.message || e)); failCycle(cyc, "ffmpeg-error"); });
    ff.on("close", (code, sig) => { if (!cyc.reason) failCycle(cyc, "ffmpeg-exit", code === 127 ? `code 127, ${CONFIG.ffmpeg} could not be started` : `code ${code} ${sig || ""}`.trim()); });
    ff.stdout.on("error", () => {});
    let last = 0, buf = "";
    ff.stderr.on("data", d => {
      const t = String(d);
      buf = (buf + t).slice(-300);
      let n = -1;
      for (const m of buf.matchAll(/frame=\s*(\d+)/g)) n = Number(m[1]);
      if (n > cyc.frame) { cyc.frame = n; cyc.frameAt = performance.now(); }
      if (n >= 0 && Date.now() - last > 10000) { last = Date.now(); sayDebug("[ffmpeg] frame", n); }
      else if (/error|invalid/i.test(t)) say(31, "[ffmpeg]", t.slice(0, 160));
    });
    return ff;
  };
  const afterAbort = (signal, ms) => new Promise(r => { const go = () => setTimeout(r, ms); if (signal.aborted) go(); else signal.addEventListener("abort", go, { once: true }); });
  const withTimeout = (p, ms, msg) => { let t; return Promise.race([p, new Promise((_, rej) => { t = setTimeout(() => rej(new Error(msg)), ms); })]).finally(() => clearTimeout(t)); };

  const runCycle = async () => {
    const ctl = new AbortController();
    const cyc = { ctl, ff: null, spawnAt: performance.now(), frame: 0, frameAt: performance.now(), reason: "" };
    const onStop = () => failCycle(cyc, "stopping");
    controller.signal.addEventListener("abort", onStop, { once: true });
    state.cycle = cyc;
    state.streamDownSince = 0;
    state.gwDownSince = 0;
    state.msid.stream = "";
    state.streamKey = "";
    state.viewerIds = new Set();
    state.maxViewers = 0;
    state.zeroRecv = 0;
    cyc.ff = spawnFeed(cyc);
    try {
      const { command, output } = prepareStream(cyc.ff.stdout, {
        width: CONFIG.width,
        height: CONFIG.height,
        frameRate: CONFIG.fps,
        bitrateVideo: CONFIG.bitrateKbps,
        bitrateVideoMax: CONFIG.maxBitrateKbps,
        videoCodec: Utils.normalizeVideoCodec("H264"),
        encoder: Encoders.software({ x264: { preset: "ultrafast" }, x265: { preset: "ultrafast" } }),
        includeAudio: CONFIG.withAudio,
        customFfmpegFlags: CONFIG.withAudio ? ["-tag:a", "Opus"] : [],
      }, ctl.signal);
      if (command && command.on) command.on("error", e => {
        if (ctl.signal.aborted) return;
        const bad = [].concat(e.stderr || []).filter(l => /\berror\b|invalid|no such|not found|unknown (encoder|decoder|option)|unrecognized/i.test(l));
        for (const l of bad.length ? bad.slice(-3) : [String(e.shortMessage || e.message || e).split("\n")[0]]) say(31, "[ffmpeg]", l.slice(0, 160));
      });
      if (!cyc.reason) {
        state.playing = true;
        state.playStart = Date.now();
        const playing = playStream(output, streamer, { type: "go-live" }, ctl.signal);
        playing.catch(() => {});
        await Promise.race([playing, afterAbort(ctl.signal, CONFIG.abortGraceMs)]);
      }
    } catch (e) {
      if (!cyc.reason) { cyc.reason = "error"; log("stream", "stream error: " + (e.message || e)); }
    }
    state.playing = false;
    try { cyc.ff.kill("SIGKILL"); } catch {}
    controller.signal.removeEventListener("abort", onStop);
    if (!cyc.reason) cyc.reason = "ended";
    state.cycle = null;
    return cyc.reason;
  };

  const waitOnline = async () => {
    let told = false, since = 0;
    while (!controller.signal.aborted) {
      if (link.isUp() && gatewayReady()) return true;
      if (link.isUp() && !told) { told = true; log("net", "internet is up, waiting for the discord gateway to reconnect"); }
      if (!link.isUp()) since = 0;
      else if (!since) since = Date.now();
      else if (Date.now() - since > CONFIG.gatewayGiveUpMs) {
        log("gateway", `the discord gateway did not come back in ${CONFIG.gatewayGiveUpMs / 60000} min although the internet works, stopping. open discord in a browser and check this account (locked, needs a verification)`);
        shutdown(1);
        return false;
      }
      await nap(250);
    }
    return false;
  };
  const ensureVoice = async firstJoin => {
    let fails = 0;
    for (let attempt = 1; !controller.signal.aborted; attempt++) {
      if (!(await waitOnline())) return false;
      log("voice", firstJoin && attempt === 1 ? "joining..." : "joining again...");
      const down = link.nextDown();
      try {
        await Promise.race([
          withTimeout(streamer.joinVoice(guild.id, channel.id), CONFIG.joinTimeoutMs, `joinVoice timed out after ${CONFIG.joinTimeoutMs / 1000}s`),
          down.then(() => { throw new Error("network went down during the join"); }),
        ]);
        state.inVoice = true;
        return true;
      } catch (e) {
        log("voice", `join attempt ${attempt} failed: ${e.message || e}`);
        leaveVoice();
        if (link.isUp() && CONFIG.joinTries > 0 && ++fails % CONFIG.joinTries === 0) {
          if (firstJoin) { log("voice", `giving up after ${CONFIG.joinTries} attempts`); shutdown(1); return false; }
          log("voice", `could not join ${guild.name} / ${channel.name} ${fails} times in a row, still trying. check that the channel still exists and this account may join it`);
        }
        await nap(Math.min(CONFIG.rejoinBackoffMaxMs, 3000 * attempt));
      } finally { down.drop(); }
    }
    return false;
  };

  const startBreak = () => {
    ledger.countedSec = 0;
    ledger.breakUntil = Date.now() + CONFIG.capBreakMin * 60000;
    saveStats(stats);
    log("ledger", `${CONFIG.maxSessionHours}h counted, leaving voice. back at ${new Date(ledger.breakUntil).toTimeString().slice(0, 8)} (${CONFIG.capBreakMin} min break), next round starts from 0`);
  };
  const onBreak = () => Number(ledger.breakUntil) > Date.now();
  const budgetGate = async () => {
    if (!onBreak() && budgetSec(ledger) < CONFIG.minRunSec) startBreak();
    if (!onBreak()) return true;
    leaveNow();
    while (onBreak() && !controller.signal.aborted) await nap(Math.min(1000, Number(ledger.breakUntil) - Date.now()));
    if (controller.signal.aborted) return false;
    log("ledger", "break over, rejoining");
    return true;
  };

  const FEED_FAILS = ["ffmpeg-exit", "ffmpeg-error", "frozen", "stream-lost", "error", "ended"];
  log("stream", `settling ${CONFIG.settleMs / 1000}s...`);
  state.settling = true;
  await nap(CONFIG.settleMs);
  state.settling = false;
  let firstJoin = true, rounds = 0;
  while (!controller.signal.aborted) {
    if (!(await budgetGate())) break;
    if (state.elsewhere) {
      if (state.inVoice || streamer.voiceConnection) leaveNow();
      if (Date.now() - state.holdLogAt > 5000) log("voice", `your account is in a voice channel of ${guild.name} on another device, the stream starts when it leaves (one voice channel per server)`);
      state.holdLogAt = Date.now();
      while (state.elsewhere && !controller.signal.aborted) await nap(1000);
      continue;
    }
    const head = `  ── stream ${++rounds} · ${new Date().toTimeString().slice(0, 8)} `;
    say(90, head + "─".repeat(Math.max(3, Math.min(60, (process.stdout.columns || 61) - 1) - head.length)));
    if (!state.inVoice || !streamer.voiceConnection || streamer.voiceConnection._closed) {
      if (streamer.voiceConnection) leaveNow();
      if (!(await ensureVoice(firstJoin))) break;
      if (firstJoin) say(32, `joined ${guild.name} / ${channel.name}, going live${durationMin ? ` for ${durationMin} counted min` : ""}`);
      else log("voice", "joined again");
      firstJoin = false;
      await nap(CONFIG.preFeedMs);
      if (controller.signal.aborted) break;
      if (!state.inVoice || state.elsewhere) continue;
    }
    const started = performance.now(), liveCount = state.cycleId;
    const reason = await runCycle();
    endCycle().catch(() => {});
    try { streamer.stopStream(); } catch {}
    const lived = performance.now() - started;
    state.badStreak = lived < 60000 && !["cap", "net-down", "stopping", "voice-elsewhere", "moved"].includes(reason) ? state.badStreak + 1 : 0;
    const feedFail = lived < 60000 && FEED_FAILS.includes(reason);
    if (lived >= 60000) state.feedFails = []; else if (feedFail) state.feedFails.push(reason);
    if (state.cycleId === liveCount) state.deadStarts++; else state.deadStarts = 0;
    log("stream", `cycle ended (${reason}) after ${Math.round(lived / 1000)}s · round ${hrs(ledger.countedSec)}/${CONFIG.maxSessionHours}h`);
    if (controller.signal.aborted || !CONFIG.autoRestart) break;
    if (reason === "cap") { startBreak(); continue; }
    if (reason === "net-down") continue;
    if (reason === "voice-elsewhere" || reason === "moved") { leaveNow(); continue; }
    const why = [...new Set(state.feedFails)].join(", ");
    const hint = state.feedFails.every(r => r === "stream-lost")
      ? "discord keeps closing the stream connection, check the network and try again later"
      : "check the [ffmpeg] lines above, and that `ffmpeg -version` shows a release (not a build starting with N-)";
    if (feedFail && state.feedFails.length >= 5) {
      log("stream", `the stream failed within a minute 5 times in a row (${why}), stopping`);
      log("hint", hint);
      shutdown(1);
      break;
    }
    const leave = ["gateway-down", "voice-lost", "voice-silent", "voice-dropped"].includes(reason) || (state.badStreak >= 3 && state.badStreak % 3 === 0);
    if (feedFail && state.feedFails.length === 3) log("hint", `the stream keeps failing within a minute (${why}), ${hint}`);
    const wait = reason === "stream-lost" || reason === "stream-silent" ? CONFIG.restartDelayMs : Math.min(30000, CONFIG.restartDelayMs * (1 + state.badStreak));
    console.log(`stream ended, restarting in ${wait / 1000}s`);
    await nap(wait);
    if (leave) { leaveNow(); await nap(1500); }
  }

  if (!stopping) say("38;5;43", "done");
  await shutdown();
}

main().catch(async e => { console.error(e); toFile(format(e)); await waitForEnter(); process.exit(1); });
