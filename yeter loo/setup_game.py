
import os
import json
import textwrap
import pathlib
import sys

# ==========================================
# CONFIGURATION
# ==========================================
PROJECT_NAME = "vortex-run-mvp"
BASE_DIR = pathlib.Path.cwd() / PROJECT_NAME
PUBLIC_DIR = BASE_DIR / "public"

# ==========================================
# FILE CONTENTS (Embedded)
# ==========================================

package_json_content = {
  "name": "vortex-run-mvp",
  "version": "0.3.0",
  "private": True,
  "main": "server.js",
  "scripts": {"start": "node server.js"},
  "dependencies": {"express": "^4.19.2", "socket.io": "^4.7.5"}
}

readme_content = textwrap.dedent(r"""
# Vortex Run — Multiplayer MVP

## Kurulum ve Çalıştırma
1) Klasöre gir:
   - `cd vortex-run-mvp`
2) Bağımlılıkları yükle:
   - `npm install`
3) (Opsiyonel) Admin key belirle:
   - Windows (PowerShell): `$env:ADMIN_KEY="gizli-sifre"`
   - Linux/Mac: `export ADMIN_KEY="gizli-sifre"`
4) Başlat:
   - `npm start`
5) Tarayıcıda aç:
   - Oyun: `http://localhost:3000`
   - Admin: `http://localhost:3000/admin/<ADMIN_KEY>` (Varsayılan key: `changeme`)

## Mimari Notlar
- Server Tick: 30Hz
- Client Render: 60Hz (Interpolasyonlu)
- Privacy: Görünmezlik (Invisibility) tam gizlilik sağlar, veri client'a gitmez.
""").strip() + "\n"

skills_js_content = textwrap.dedent(r"""
"use strict";

const SKILL = {
  HIDE: 0,
  TAUNT: 1,
  SHIELD: 2,
  DECOY: 3,
  STASIS: 4,
  REVEAL: 5,
  SPEED: 6,
  SWAP: 7,
};

const SKILL_DEFS = {
  [SKILL.HIDE]:   { id: SKILL.HIDE,   name: "Hide",        cdMs: 18000, desc: "3s görünmez. Vortex ignore. Cast yerinde 1s '?'." },
  [SKILL.TAUNT]:  { id: SKILL.TAUNT,  name: "Taunt",       cdMs: 12000, desc: "3s vortex seni hedefler (görünürken). '!'" },
  [SKILL.SHIELD]: { id: SKILL.SHIELD, name: "Shield",      cdMs: 30000, desc: "1s / 1 hit vortex hasarını bloklar (obstacle değil)." },
  [SKILL.DECOY]:  { id: SKILL.DECOY,  name: "Decoy",       cdMs: 30000, desc: "6s sabit kopya (1 HP). Vortex hedefleyebilir." },
  [SKILL.STASIS]: { id: SKILL.STASIS, name: "Stasis",      cdMs: 40000, desc: "4s don. Hasar almaz. İtilir." },
  [SKILL.REVEAL]: { id: SKILL.REVEAL, name: "Reveal",      cdMs: 18000, desc: "r=180 içindeki görünmezleri açığa çıkarır. Global ses." },
  [SKILL.SPEED]:  { id: SKILL.SPEED,  name: "SpeedBoost",  cdMs: 15000, desc: "3s %100 hız +15 HP (max 90)." },
  [SKILL.SWAP]:   { id: SKILL.SWAP,   name: "Swap",        cdMs: 20000, desc: "600 range en yakın oyuncu ile yer değiştirir." },
};

function ensureRuntime(p) {
  if (p.rt) return;
  p.rt = {
    cd: Object.create(null),
    invisUntil: 0,
    shieldUntil: 0,
    shieldCharges: 0,
    stasisUntil: 0,
    wasStasis: false,
    speedUntil: 0,
    obstacleIFrameUntil: 0,
  };
}

function resetRuntimeForRound(p, nowMs) {
  ensureRuntime(p);
  p.rt.cd = Object.create(null);
  p.rt.invisUntil = 0;
  p.rt.shieldUntil = 0;
  p.rt.shieldCharges = 0;
  p.rt.stasisUntil = 0;
  p.rt.wasStasis = false;
  p.rt.speedUntil = 0;
  p.rt.obstacleIFrameUntil = nowMs;
}

function isInvisible(p, nowMs) {
  ensureRuntime(p);
  return p.rt.invisUntil > nowMs;
}

function isStasis(p, nowMs) {
  ensureRuntime(p);
  return p.rt.stasisUntil > nowMs;
}

function speedMultiplier(p, nowMs) {
  ensureRuntime(p);
  return p.rt.speedUntil > nowMs ? 2.0 : 1.0;
}

function canCast(p, skillId, nowMs) {
  ensureRuntime(p);
  const readyAt = p.rt.cd[skillId] || 0;
  return nowMs >= readyAt;
}

function startCooldown(p, skillId, nowMs) {
  ensureRuntime(p);
  const def = SKILL_DEFS[skillId];
  p.rt.cd[skillId] = nowMs + (def ? def.cdMs : 0);
  return p.rt.cd[skillId];
}

function cdLeftMs(p, skillId, nowMs) {
  ensureRuntime(p);
  return Math.max(0, (p.rt.cd[skillId] || 0) - nowMs);
}

function applyReveal(room, caster, radius, nowMs) {
  const r2 = radius * radius;
  for (const other of room.players.values()) {
    if (!other.alive || other.mode !== "playing") continue;
    if (!isInvisible(other, nowMs)) continue;
    const dx = other.x - caster.x;
    const dy = other.y - caster.y;
    if (dx*dx + dy*dy <= r2) other.rt.invisUntil = 0;
  }
}

function spawnDecoy(room, owner, nowMs, playerR, publicToAll) {
  room.decoySeq = (room.decoySeq || 0) + 1;
  const id = `D${room.decoySeq}`;
  const decoy = {
    id,
    ownerId: owner.id,
    x: owner.x,
    y: owner.y,
    r: Math.max(8, playerR * 0.55),
    hp: 1,
    expiresAt: nowMs + 6000,
    createdAt: nowMs,
    public: !!publicToAll,
  };
  room.decoys.push(decoy);
  return decoy;
}

function cleanupDecoys(room, nowMs) {
  if (!room.decoys || room.decoys.length === 0) return;
  room.decoys = room.decoys.filter(d => d.hp > 0 && d.expiresAt > nowMs);
}

module.exports = {
  SKILL,
  SKILL_DEFS,
  ensureRuntime,
  resetRuntimeForRound,
  isInvisible,
  isStasis,
  speedMultiplier,
  canCast,
  startCooldown,
  cdLeftMs,
  applyReveal,
  spawnDecoy,
  cleanupDecoys,
};
""").strip() + "\n"

server_js_content = textwrap.dedent(r"""
"use strict";

const path = require("path");
const http = require("http");
const express = require("express");
const { Server } = require("socket.io");
const Skills = require("./skills");

/* ================== TWEAKABLE (Admin Immediate) ================== */
const GLOBAL = {
  // Movement (units/sec)
  PLAYER_BASE_SPEED: 220,
  PLAYER_SPEED_SCALAR: 1.0,
  VORTEX_SPEED_SCALAR: 1.05,
  VORTEX_STUCK_BOOST_MULT: 2.0,

  // Target yoksa hız ramp
  VORTEX_HUNT_INTERVAL_MS: 500,
  VORTEX_HUNT_INC: 0.1,
  VORTEX_HUNT_MAX: 2.0,

  // Radii
  PLAYER_RADIUS: 18,
  VORTEX_RADIUS: 30,

  // Combat
  PLAYER_MAX_HP: 90,
  VORTEX_HIT_DAMAGE: 30,
  VORTEX_HIT_INTERVAL_MS: 500,
  MELEE_EXTRA_RANGE: 6,

  // Obstacle
  OBSTACLE_DAMAGE: 30,
  OBSTACLE_IFRAME_MS: 500,

  // Pathfinding
  CELL_SIZE: 30,
  TARGET_LOCK_MS: 250,

  // Arena
  SAFE_ZONE_RADIUS: 300,
};

/* ================== STRUCTURAL (Next Round) ================== */
const STRUCTURAL_DEFAULTS = {
  collisionOn: false,
  obstacleCount: 4,                // max 4
  arenaMode: "preset",             // preset | auto
  arenaPreset: "medium",           // small | medium | large
};

function arenaSideFromPreset(preset) {
  if (preset === "small") return 1400;
  if (preset === "large") return 2200;
  return 1800;
}
function arenaSideAuto(playersInMatch) {
  const side = 1400 + Math.max(0, playersInMatch - 1) * 120;
  return Math.max(1400, Math.min(2600, side));
}

/* ================== ADMIN ================== */
const ADMIN_KEY = process.env.ADMIN_KEY || "changeme";

const ADMIN_IMMEDIATE_KEYS = new Set(Object.keys(GLOBAL));
const ADMIN_STRUCTURAL_KEYS = new Set(Object.keys(STRUCTURAL_DEFAULTS));

const pendingStructural = { version: 0, patch: {} };

/* ================== SERVER SETUP ================== */
const app = express();
app.use(express.json({ limit: "256kb" }));
app.use(express.static(path.join(__dirname, "public")));

app.get("/admin/:key", (req, res) => {
  if (req.params.key !== ADMIN_KEY) return res.status(404).send("Not found");
  res.sendFile(path.join(__dirname, "public", "admin.html"));
});

app.get("/api/admin/state", (req, res) => {
  if (req.query.key !== ADMIN_KEY) return res.status(401).json({ error: "bad_key" });
  return res.json({
    GLOBAL,
    STRUCTURAL_DEFAULTS,
    pendingStructural,
    rooms: Array.from(rooms.values()).map(r => ({
      id: r.id,
      state: r.state,
      players: r.players.size,
      hostNick: r.hostNick || "",
      appliedStructuralVersion: r.appliedStructuralVersion || 0,
      config: r.config,
    })),
  });
});

app.post("/api/admin/apply", (req, res) => {
  if (req.query.key !== ADMIN_KEY) return res.status(401).json({ error: "bad_key" });

  const patch = req.body && typeof req.body === "object" ? req.body : {};
  const immediateApplied = {};
  const structuralApplied = {};

  for (const [k, v] of Object.entries(patch)) {
    if (ADMIN_IMMEDIATE_KEYS.has(k)) {
      if (!isFiniteNumber(v)) continue;
      GLOBAL[k] = v;
      immediateApplied[k] = v;
    } else if (ADMIN_STRUCTURAL_KEYS.has(k)) {
      structuralApplied[k] = v;
    }
  }

  const sanitizedStructural = sanitizeStructural(structuralApplied);
  if (Object.keys(sanitizedStructural).length > 0) {
    pendingStructural.version += 1;
    pendingStructural.patch = { ...pendingStructural.patch, ...sanitizedStructural };
    Object.assign(STRUCTURAL_DEFAULTS, sanitizedStructural);
  }

  return res.json({
    ok: true,
    immediateApplied,
    pendingStructural: pendingStructural.patch,
    structuralVersion: pendingStructural.version,
  });
});

const server = http.createServer(app);
const io = new Server(server, {
  cors: { origin: "*" },
  transports: ["websocket", "polling"],
});

/* ================== ROOMS ================== */
const MAX_PLAYERS = 14;
const rooms = new Map();
let roomsListDebounce = null;

function scheduleRoomsListPush() {
  if (roomsListDebounce) return;
  roomsListDebounce = setTimeout(() => {
    roomsListDebounce = null;
    io.emit("rooms:list", { rooms: getPublicRoomsList() });
  }, 80);
}

function getPublicRoomsList() {
  const list = [];
  for (const room of rooms.values()) {
    if (room.state !== "lobby") continue;
    list.push({
      roomId: room.id,
      hostNick: room.hostNick || "",
      players: room.players.size,
      maxPlayers: MAX_PLAYERS,
      collisionOn: !!room.config.collisionOn,
      obstacleCount: room.config.obstacleCount,
      arenaLabel: room.config.arenaMode === "auto" ? "Auto" : `Preset:${room.config.arenaPreset}`,
    });
  }
  list.sort((a, b) => a.roomId.localeCompare(b.roomId));
  return list;
}

function makeRoom(hostPlayer) {
  const id = genRoomId();
  const room = {
    id,
    createdAt: Date.now(),
    state: "lobby",
    players: new Map(),
    hostId: hostPlayer.id,
    hostNick: hostPlayer.nick,

    config: { ...STRUCTURAL_DEFAULTS },
    appliedStructuralVersion: pendingStructural.version,

    arena: { side: arenaSideFromPreset(STRUCTURAL_DEFAULTS.arenaPreset) },
    obstacles: [],
    grid: null,

    vortex: null,

    decoys: [],
    decoySeq: 0,

    countdown: { startAtMs: 0, goAtMs: 0, overlayEndAtMs: 0 },

    postGame: { endAtMs: 0, winnerId: null },

    lastSnapshotAt: 0,
  };

  rooms.set(id, room);
  return room;
}

function applyPendingStructuralIfNeeded(room) {
  if (room.appliedStructuralVersion === pendingStructural.version) return;
  const patch = pendingStructural.patch || {};
  room.config = { ...room.config, ...sanitizeStructural(patch) };
  room.appliedStructuralVersion = pendingStructural.version;
}

function sanitizeStructural(patch) {
  const out = {};
  if ("collisionOn" in patch) out.collisionOn = !!patch.collisionOn;
  if ("obstacleCount" in patch) out.obstacleCount = clampInt(patch.obstacleCount, 0, 4);
  if ("arenaMode" in patch) out.arenaMode = (patch.arenaMode === "auto") ? "auto" : "preset";
  if ("arenaPreset" in patch) {
    const p = String(patch.arenaPreset).toLowerCase();
    out.arenaPreset = (p === "small" || p === "large") ? p : "medium";
  }
  return out;
}

function canStart(room) {
  if (room.state !== "lobby") return false;
  if (room.players.size < 1) return false;
  for (const p of room.players.values()) {
    if (p.mode !== "lobby") continue;
    if (!p.ready) return false;
  }
  return true;
}

function broadcastRoomUpdate(room) {
  const players = Array.from(room.players.values()).map(p => ({
    id: p.id,
    nick: p.nick,
    color: p.color,
    ready: !!p.ready,
    host: p.id === room.hostId,
    mode: p.mode,
    skills: p.skills,
  }));
  io.to(room.id).emit("room:update", {
    hostId: room.hostId,
    players,
    canStart: canStart(room),
    state: room.state,
    config: room.config,
  });
  scheduleRoomsListPush();
}

function pickNewHost(room) {
  let best = null;
  for (const p of room.players.values()) {
    if (!best || p.joinedAt < best.joinedAt) best = p;
  }
  room.hostId = best ? best.id : null;
  room.hostNick = best ? best.nick : "";
}

function removePlayerFromRoom(room, playerId) {
  const p = room.players.get(playerId);
  if (!p) return;
  room.players.delete(playerId);

  if (room.hostId === playerId) pickNewHost(room);

  if (room.players.size === 0) {
    rooms.delete(room.id);
    scheduleRoomsListPush();
    return;
  }

  if (room.vortex) {
    if (room.vortex.targetId === playerId) {
      room.vortex.targetId = null;
      room.vortex.nextPickAt = 0;
    }
    if (room.vortex.forcedTargetId === playerId) {
      room.vortex.forcedTargetId = null;
      room.vortex.forcedUntil = 0;
      room.vortex.nextPickAt = 0;
    }
  }

  broadcastRoomUpdate(room);
}

function getRoomBySocket(socket) {
  const roomId = socket.data.roomId;
  if (!roomId) return null;
  return rooms.get(roomId) || null;
}

/* ================== FX EMISSION (privacy) ================== */
function sendFxPublic(room, fxArr) {
  io.to(room.id).emit("fx", { fx: fxArr });
}
function sendFxToPlayer(room, playerId, fxArr) {
  const sock = io.sockets.sockets.get(playerId);
  if (sock) sock.emit("fx", { fx: fxArr });
}
function sendFx(room, caster, fxArr, { allowSoundToAll = true } = {}) {
  if (!caster) { sendFxPublic(room, fxArr); return; }
  const now = Date.now();
  const invis = Skills.isInvisible(caster, now);
  if (!invis) { sendFxPublic(room, fxArr); return; }

  // Invisible: only allow sound to all, everything else to self
  const pub = [];
  const priv = [];
  for (const f of fxArr) {
    if (allowSoundToAll && f.type === "sound") pub.push(f);
    else priv.push(f);
  }
  if (pub.length) sendFxPublic(room, pub);
  if (priv.length) sendFxToPlayer(room, caster.id, priv);
}

/* ================== SOCKET ================== */
io.on("connection", (socket) => {
  socket.data.roomId = null;
  socket.data.playerId = null;

  socket.emit("rooms:list", { rooms: getPublicRoomsList() });

  socket.on("rooms:list:request", () => {
    socket.emit("rooms:list", { rooms: getPublicRoomsList() });
  });

  socket.on("room:create", ({ nick }) => {
    const clean = sanitizeNick(nick);
    if (!clean.ok) return socket.emit("room:error", clean);

    const player = makePlayer(socket.id, clean.nick);
    const room = makeRoom(player);

    room.players.set(player.id, player);
    socket.join(room.id);
    socket.data.roomId = room.id;
    socket.data.playerId = player.id;

    broadcastRoomUpdate(room);
    socket.emit("room:joined", roomJoinedPayload(room, player.id));
  });

  socket.on("room:join", ({ roomId, nick }) => {
    const clean = sanitizeNick(nick);
    if (!clean.ok) return socket.emit("room:error", clean);
    const rid = String(roomId || "").toUpperCase().trim();
    const room = rooms.get(rid);
    if (!room) return socket.emit("room:error", { ok: false, code: "ROOM_NOT_FOUND", message: "Room not found" });
    if (room.players.size >= MAX_PLAYERS) return socket.emit("room:error", { ok: false, code: "ROOM_FULL", message: "Room full" });
    if (nickExists(room, clean.nick)) return socket.emit("room:error", { ok: false, code: "NICK_TAKEN", message: "Nick already used" });

    const player = makePlayer(socket.id, clean.nick);

    // late join => spectator
    if (room.state !== "lobby") {
      player.mode = "spectating";
      player.ready = false;
      player.alive = false;
      player.hp = 0;
      player.spectateTargetId = getFirstAliveId(room);
    }

    room.players.set(player.id, player);
    socket.join(room.id);
    socket.data.roomId = room.id;
    socket.data.playerId = player.id;

    broadcastRoomUpdate(room);
    socket.emit("room:joined", roomJoinedPayload(room, player.id));

    if (room.state !== "lobby") {
      socket.emit("game:map", { arena: room.arena, obstacles: room.obstacles, config: room.config });
      if (player.mode === "spectating") socket.emit("spectate:target", { targetId: player.spectateTargetId });
    }
  });

  socket.on("room:leave", () => {
    const room = getRoomBySocket(socket);
    if (!room) return;
    const pid = socket.data.playerId;
    socket.leave(room.id);
    socket.data.roomId = null;
    socket.data.playerId = null;
    removePlayerFromRoom(room, pid);
    socket.emit("rooms:list", { rooms: getPublicRoomsList() });
  });

  socket.on("room:returnToLobby", () => {
    const room = getRoomBySocket(socket);
    if (!room) return;
    const p = room.players.get(socket.data.playerId);
    if (!p) return;

    // If in countdown/inGame and alive => forfeit then waiting
    if ((room.state === "countdown" || room.state === "inGame") && p.mode === "playing" && p.alive) {
      killPlayer(room, p, "forfeit");
      p.mode = "waiting";
      p.ready = false;
      socket.emit("room:joined", roomJoinedPayload(room, p.id));
      broadcastRoomUpdate(room);
      return;
    }

    // spectator -> waiting
    if (p.mode === "spectating") {
      p.mode = "waiting";
      p.ready = false;
      socket.emit("room:joined", roomJoinedPayload(room, p.id));
      broadcastRoomUpdate(room);
      return;
    }

    socket.emit("room:joined", roomJoinedPayload(room, p.id));
  });

  socket.on("lobby:pickSkills", ({ skills }) => {
    const room = getRoomBySocket(socket);
    if (!room) return;
    const p = room.players.get(socket.data.playerId);
    if (!p) return;
    if (p.ready && room.state === "lobby") return; // lock in lobby
    if (room.state !== "lobby") return; // no skill change mid-match

    const picked = Array.isArray(skills) ? skills.map(n => clampInt(n, 0, 7)) : [];
    const uniq = [];
    for (const s of picked) {
      if (!Number.isInteger(s)) continue;
      if (!uniq.includes(s)) uniq.push(s);
      if (uniq.length >= 3) break;
    }
    p.skills = uniq;
    broadcastRoomUpdate(room);
  });

  socket.on("lobby:ready", ({ ready }) => {
    const room = getRoomBySocket(socket);
    if (!room) return;
    const p = room.players.get(socket.data.playerId);
    if (!p) return;

    // Lobby ready controls start
    if (room.state === "lobby") {
      if (p.mode !== "lobby") return;
      p.ready = !!ready;
      broadcastRoomUpdate(room);
      return;
    }

    // Match ongoing: waiting players can mark "Ready for Next Round"
    if (p.mode === "waiting") {
      p.ready = !!ready;
      broadcastRoomUpdate(room);
    }
  });

  socket.on("lobby:hostSettings", (payload) => {
    const room = getRoomBySocket(socket);
    if (!room) return;
    if (room.state !== "lobby") return;
    const p = room.players.get(socket.data.playerId);
    if (!p || p.id !== room.hostId) return;

    const patch = sanitizeStructural(payload || {});
    room.config = { ...room.config, ...patch };
    broadcastRoomUpdate(room);
  });

  socket.on("lobby:start", () => {
    const room = getRoomBySocket(socket);
    if (!room) return;
    if (room.state !== "lobby") return;
    const p = room.players.get(socket.data.playerId);
    if (!p || p.id !== room.hostId) return;
    if (!canStart(room)) return;
    startCountdown(room);
  });

  socket.on("input", ({ seq, ax, ay }) => {
    const room = getRoomBySocket(socket);
    if (!room) return;
    const p = room.players.get(socket.data.playerId);
    if (!p) return;
    // only store last input (server 30Hz last input)
    p.input.seq = Number(seq) || 0;
    p.input.ax = clampFloat(ax, -1, 1);
    p.input.ay = clampFloat(ay, -1, 1);
    p.input.at = Date.now();
  });

  socket.on("skill:cast", ({ slot }) => {
    const room = getRoomBySocket(socket);
    if (!room) return;
    const p = room.players.get(socket.data.playerId);
    if (!p) return;

    if (room.state !== "inGame") return;
    if (!p.alive || p.mode !== "playing") return;

    const s = clampInt(slot, 0, 2);
    const skillId = p.skills[s];
    if (!Number.isInteger(skillId)) return;

    const now = Date.now();
    Skills.ensureRuntime(p);

    if (!Skills.canCast(p, skillId, now)) {
      socket.emit("skill:result", { ok: false, skillId, reason: "COOLDOWN", cdLeftMs: Skills.cdLeftMs(p, skillId, now) });
      return;
    }

    // always start cooldown (Hide+Taunt rule = waste + cooldown ok)
    const readyAt = Skills.startCooldown(p, skillId, now);
    socket.emit("skill:cd", { skillId, readyAt });

    const fx = [];

    switch (skillId) {
      case Skills.SKILL.HIDE: {
        p.rt.invisUntil = now + 3000;
        // '?' public (single exception)
        sendFxPublic(room, [{ type: "mark", kind: "question", x: p.x, y: p.y, color: p.color, ttlMs: 1000 }]);
        // drop vortex target/taunt
        if (room.vortex) {
          if (room.vortex.forcedTargetId === p.id) {
            room.vortex.forcedTargetId = null;
            room.vortex.forcedUntil = 0;
          }
          if (room.vortex.targetId === p.id) {
            room.vortex.targetId = null;
            room.vortex.nextPickAt = 0;
          }
        }
        socket.emit("skill:result", { ok: true, skillId });
        break;
      }

      case Skills.SKILL.TAUNT: {
        // Hide aktifken reddet, cooldown harcanmış durumda
        if (Skills.isInvisible(p, now)) {
          socket.emit("skill:result", { ok: false, skillId, reason: "TAUNT_REQUIRES_VISIBLE" });
          return;
        }
        fx.push({ type: "mark", kind: "exclaim", x: p.x, y: p.y, color: "#ffffff", ttlMs: 1000 });
        if (room.vortex) {
          room.vortex.forcedTargetId = p.id;
          room.vortex.forcedUntil = now + 3000;
          room.vortex.nextPickAt = 0;
        }
        sendFx(room, p, fx);
        socket.emit("skill:result", { ok: true, skillId });
        break;
      }

      case Skills.SKILL.SHIELD: {
        p.rt.shieldUntil = now + 1000;
        p.rt.shieldCharges = 1;
        fx.push({ type: "aura", kind: "shield", id: p.id, ttlMs: 1000 });
        sendFx(room, p, fx);
        socket.emit("skill:result", { ok: true, skillId });
        break;
      }

      case Skills.SKILL.DECOY: {
        const publicToAll = !Skills.isInvisible(p, now); // invis => decoy da private
        const decoy = Skills.spawnDecoy(room, p, now, GLOBAL.PLAYER_RADIUS, publicToAll);
        fx.push({ type: "decoy", id: decoy.id, x: decoy.x, y: decoy.y, r: decoy.r, ttlMs: 6000 });
        sendFx(room, p, fx);
        socket.emit("skill:result", { ok: true, skillId });
        break;
      }

      case Skills.SKILL.STASIS: {
        p.rt.stasisUntil = now + 4000;
        fx.push({ type: "aura", kind: "stasis", id: p.id, ttlMs: 4000 });
        sendFx(room, p, fx);
        socket.emit("skill:result", { ok: true, skillId });
        break;
      }

      case Skills.SKILL.REVEAL: {
        Skills.applyReveal(room, p, 180, now);
        // sound global; pulse only if visible (privacy)
        const pulse = { type: "pulse", kind: "reveal", x: p.x, y: p.y, r: 180, ttlMs: 450 };
        const sound = { type: "sound", kind: "reveal_global" };
        sendFx(room, p, [pulse, sound], { allowSoundToAll: true });
        if (room.vortex) room.vortex.nextPickAt = 0;
        socket.emit("skill:result", { ok: true, skillId });
        break;
      }

      case Skills.SKILL.SPEED: {
        p.rt.speedUntil = now + 3000;
        p.hp = Math.min(GLOBAL.PLAYER_MAX_HP, p.hp + 15);
        fx.push({ type: "trail", kind: "speed", id: p.id, ttlMs: 3000 });
        sendFx(room, p, fx);
        socket.emit("skill:result", { ok: true, skillId });
        break;
      }

      case Skills.SKILL.SWAP: {
        const target = findNearestSwapTarget(room, p, now, 600);
        if (target) {
          const ax = p.x, ay = p.y;
          p.x = target.x; p.y = target.y;
          target.x = ax; target.y = ay;

          // swap sonrası: obstacle içindeyse anında -30 (iFrame ignore)
          applyObstacleDamageIfInside(room, p, now, true);
          applyObstacleDamageIfInside(room, target, now, true);

          fx.push({ type: "swap", kind: "swap", a: { x: p.x, y: p.y }, b: { x: target.x, y: target.y }, ttlMs: 350 });
          sendFx(room, p, fx);
        }
        socket.emit("skill:result", { ok: true, skillId });
        break;
      }

      default:
        socket.emit("skill:result", { ok: false, skillId, reason: "UNKNOWN" });
    }
  });

  socket.on("spectate:next", () => {
    const room = getRoomBySocket(socket);
    if (!room) return;
    const p = room.players.get(socket.data.playerId);
    if (!p || p.mode !== "spectating") return;
    const alive = getAliveIds(room);
    if (alive.length === 0) return;
    const idx = Math.max(0, alive.indexOf(p.spectateTargetId));
    const next = alive[(idx + 1) % alive.length];
    p.spectateTargetId = next;
    socket.emit("spectate:target", { targetId: next });
  });

  socket.on("spectate:prev", () => {
    const room = getRoomBySocket(socket);
    if (!room) return;
    const p = room.players.get(socket.data.playerId);
    if (!p || p.mode !== "spectating") return;
    const alive = getAliveIds(room);
    if (alive.length === 0) return;
    const idx = Math.max(0, alive.indexOf(p.spectateTargetId));
    const prev = alive[(idx - 1 + alive.length) % alive.length];
    p.spectateTargetId = prev;
    socket.emit("spectate:target", { targetId: prev });
  });

  socket.on("disconnect", () => {
    const room = getRoomBySocket(socket);
    if (!room) return;
    const pid = socket.data.playerId;
    removePlayerFromRoom(room, pid);
  });
});

/* ================== GAME LOOP ================== */
const SIM_HZ = 30;
const SIM_DT = 1 / SIM_HZ;

setInterval(() => {
  const now = Date.now();
  for (const room of rooms.values()) {
    if (room.state === "lobby") applyPendingStructuralIfNeeded(room);

    if (room.state === "countdown") {
      simulatePlayers(room, SIM_DT, now);
      if (now >= room.countdown.goAtMs) startInGame(room, now); // GO başında
    } else if (room.state === "inGame") {
      simulatePlayers(room, SIM_DT, now);
      Skills.cleanupDecoys(room, now);
      simulateVortex(room, SIM_DT, now);
      checkWinner(room, now);
    } else if (room.state === "postGame") {
      if (now >= room.postGame.endAtMs) backToLobby(room, now);
    }

    if (room.state !== "lobby") {
      if (now - room.lastSnapshotAt >= 50) {
        room.lastSnapshotAt = now;
        emitSnapshots(room, now);
      }
    }
  }
}, 1000 / SIM_HZ);

/* ================== ROUND START/END ================== */
function startCountdown(room) {
  const now = Date.now();
  applyPendingStructuralIfNeeded(room);

  for (const p of room.players.values()) {
    if (p.mode !== "lobby") continue;
    p.skills = fillSkillsToThree(p.skills || []);
  }

  const playersInMatch = countLobbyPlayers(room);
  const side = (room.config.arenaMode === "auto") ? arenaSideAuto(playersInMatch) : arenaSideFromPreset(room.config.arenaPreset);
  room.arena = { side };

  room.obstacles = generateObstacles(side, room.config.obstacleCount);
  room.grid = buildGrid(side, room.obstacles, GLOBAL.CELL_SIZE, GLOBAL.VORTEX_RADIUS + 2);

  resetPlayersForRound(room, now);

  room.decoys = [];
  room.decoySeq = 0;
  room.vortex = makeVortex(now);

  room.state = "countdown";
  room.countdown.startAtMs = now + 120;
  room.countdown.goAtMs = room.countdown.startAtMs + 3000;
  room.countdown.overlayEndAtMs = room.countdown.startAtMs + 4000;

  io.to(room.id).emit("game:map", { arena: room.arena, obstacles: room.obstacles, config: room.config });
  io.to(room.id).emit("game:countdown", {
    startAtMs: room.countdown.startAtMs,
    sequence: ["3", "2", "1", "GO!"],
    stepMs: 1000
  });

  broadcastRoomUpdate(room);
}

function startInGame(room, now) {
  if (room.state === "inGame") return;
  room.state = "inGame";

  room.vortex.spawned = true;
  room.vortex.x = 0;
  room.vortex.y = 0;
  room.vortex.nextPickAt = 0;
  room.vortex.targetId = null;
  room.vortex.huntScalar = 1.0;
  room.vortex.nextHuntAt = now + GLOBAL.VORTEX_HUNT_INTERVAL_MS;

  io.to(room.id).emit("game:start", { serverTimeMs: now });
  broadcastRoomUpdate(room);
}

function checkWinner(room, now) {
  const alive = [];
  for (const p of room.players.values()) {
    if (p.mode === "playing" && p.alive) alive.push(p);
  }
  if (alive.length > 1) return;

  room.state = "postGame";
  room.postGame.winnerId = alive.length === 1 ? alive[0].id : null;
  room.postGame.endAtMs = now + 3500;

  io.to(room.id).emit("game:end", { winnerId: room.postGame.winnerId });
  broadcastRoomUpdate(room);
}

function backToLobby(room, now) {
  applyPendingStructuralIfNeeded(room);

  room.state = "lobby";
  for (const p of room.players.values()) {
    p.mode = "lobby";
    p.ready = false;
    p.alive = true;
    p.hp = GLOBAL.PLAYER_MAX_HP;
    Skills.resetRuntimeForRound(p, now);
    p.spectateTargetId = null;
  }

  room.decoys = [];
  room.decoySeq = 0;
  room.vortex = null;
  room.grid = null;
  room.obstacles = [];

  broadcastRoomUpdate(room);
}

/* ================== SIM: PLAYERS ================== */
function simulatePlayers(room, dt, now) {
  const side = room.arena.side;
  const half = side / 2;

  // stasis exit detection -> obstacle check (ignore iFrame)
  for (const p of room.players.values()) {
    if (p.mode !== "playing") continue;
    Skills.ensureRuntime(p);
    const st = Skills.isStasis(p, now);
    if (p.rt.wasStasis && !st) applyObstacleDamageIfInside(room, p, now, true);
    p.rt.wasStasis = st;
  }

  for (const p of room.players.values()) {
    if (p.mode !== "playing") continue;
    if (!p.alive) continue;
    if (Skills.isStasis(p, now)) continue;

    const mul = Skills.speedMultiplier(p, now);
    const speed = GLOBAL.PLAYER_BASE_SPEED * GLOBAL.PLAYER_SPEED_SCALAR * mul;

    let ax = p.input.ax || 0;
    let ay = p.input.ay || 0;
    const len = Math.hypot(ax, ay);
    if (len > 1e-6) { ax /= len; ay /= len; }

    p.x += ax * speed * dt;
    p.y += ay * speed * dt;

    p.x = clampFloat(p.x, -half, half);
    p.y = clampFloat(p.y, -half, half);
  }

  if (room.config.collisionOn) resolvePlayerCollisions(room, side);

  // obstacle damage always evaluated (even invisible) — only blocked by stasis; uses iFrame
  for (const p of room.players.values()) {
    if (p.mode !== "playing") continue;
    if (!p.alive) continue;
    applyObstacleDamageIfInside(room, p, now, false);
  }
}

function resolvePlayerCollisions(room, side) {
  const half = side / 2;
  const r = GLOBAL.PLAYER_RADIUS;
  const arr = [];
  for (const p of room.players.values()) {
    if (p.mode !== "playing") continue;
    arr.push(p);
  }
  for (let iter = 0; iter < 2; iter++) {
    for (let i = 0; i < arr.length; i++) {
      for (let j = i + 1; j < arr.length; j++) {
        const a = arr[i], b = arr[j];
        const dx = b.x - a.x;
        const dy = b.y - a.y;
        const dist = Math.hypot(dx, dy);
        const min = r * 2;
        if (dist < 1e-6 || dist >= min) continue;
        const overlap = (min - dist) * 0.5;
        const nx = dx / dist;
        const ny = dy / dist;
        a.x -= nx * overlap; a.y -= ny * overlap;
        b.x += nx * overlap; b.y += ny * overlap;
        a.x = clampFloat(a.x, -half, half); a.y = clampFloat(a.y, -half, half);
        b.x = clampFloat(b.x, -half, half); b.y = clampFloat(b.y, -half, half);
      }
    }
  }
}

/* ================== OBSTACLES ================== */
function generateObstacles(side, countRaw) {
  const count = clampInt(countRaw, 0, 4);
  const safeR = GLOBAL.SAFE_ZONE_RADIUS;
  const minDist = 300;

  const obstacles = [];
  const triesMax = 320;
  const half = side / 2;

  for (let i = 0; i < count; i++) {
    let placed = false;
    for (let t = 0; t < triesMax; t++) {
      const thickness = randRange(18, 26);
      const length = randRange(140, 216);
      const angle = randRange(0, 180);
      const pad = 240;
      const x = randRange(-half + pad, half - pad);
      const y = randRange(-half + pad, half - pad);

      if ((x*x + y*y) < (safeR + length*0.55) ** 2) continue;

      let ok = true;
      for (const o of obstacles) {
        const dx = o.x - x, dy = o.y - y;
        if (dx*dx + dy*dy < minDist*minDist) { ok = false; break; }
      }
      if (!ok) continue;

      const cand = { x, y, w: thickness, h: length, angle };

      for (const o of obstacles) {
        if (obbOverlap(cand, o, 6)) { ok = false; break; }
      }
      if (!ok) continue;

      obstacles.push(cand);
      placed = true;
      break;
    }
    if (!placed) break;
  }
  return obstacles;
}

// ignoreIFrame=true => swap / stasis-exit gibi "anında ye" kuralları
function applyObstacleDamageIfInside(room, p, now, ignoreIFrame) {
  Skills.ensureRuntime(p);
  if (Skills.isStasis(p, now)) return;

  if (!ignoreIFrame && now < p.rt.obstacleIFrameUntil) return;

  const r = GLOBAL.PLAYER_RADIUS;
  for (const o of room.obstacles) {
    if (circleIntersectsRotRect(p.x, p.y, r, o)) {
      p.hp -= GLOBAL.OBSTACLE_DAMAGE;
      p.rt.obstacleIFrameUntil = now + GLOBAL.OBSTACLE_IFRAME_MS;

      // privacy: if invisible, don't leak hit fx
      sendFx(room, p, [{ type: "hit", kind: "obstacle", id: p.id, ttlMs: 300 }]);

      if (p.hp <= 0) killPlayer(room, p, "obstacle");
      return;
    }
  }
}

/* ================== VORTEX ================== */
function makeVortex(now) {
  return {
    spawned: false,
    x: 0, y: 0,
    r: GLOBAL.VORTEX_RADIUS,

    targetId: null,
    forcedTargetId: null,
    forcedUntil: 0,

    nextPickAt: 0,
    lastAttackAt: 0,

    avoidTargetId: null,
    avoidUntil: 0,

    buffUntil: 0,
    buffed: false,

    path: null,
    pathIdx: 0,
    nextPathAt: 0,

    huntScalar: 1.0,
    nextHuntAt: now + GLOBAL.VORTEX_HUNT_INTERVAL_MS,
  };
}

function simulateVortex(room, dt, now) {
  const v = room.vortex;
  if (!v || !v.spawned) return;

  if (v.forcedTargetId && now >= v.forcedUntil) {
    v.forcedTargetId = null;
    v.forcedUntil = 0;
    v.nextPickAt = 0;
  }

  if (v.forcedTargetId) {
    const p = room.players.get(v.forcedTargetId);
    if (!p || !p.alive || p.mode !== "playing" || Skills.isInvisible(p, now)) {
      v.forcedTargetId = null;
      v.forcedUntil = 0;
      v.nextPickAt = 0;
    }
  }

  if (now >= v.nextPickAt || !isTargetValid(room, v.targetId, now)) {
    v.targetId = pickTarget(room, now, v);
    v.nextPickAt = now + GLOBAL.TARGET_LOCK_MS;
  }

  // hunt ramp
  if (!v.targetId) {
    if (now >= v.nextHuntAt) {
      v.huntScalar = Math.min(GLOBAL.VORTEX_HUNT_MAX, v.huntScalar + GLOBAL.VORTEX_HUNT_INC);
      v.nextHuntAt = now + GLOBAL.VORTEX_HUNT_INTERVAL_MS;
    }
  } else {
    if (v.huntScalar !== 1.0) v.huntScalar = 1.0;
    v.nextHuntAt = now + GLOBAL.VORTEX_HUNT_INTERVAL_MS;
  }

  let tx = 0, ty = 0;
  if (v.targetId) {
    if (String(v.targetId).startsWith("D")) {
      const d = room.decoys.find(x => x.id === v.targetId);
      if (d) { tx = d.x; ty = d.y; }
    } else {
      const p = room.players.get(v.targetId);
      if (p) { tx = p.x; ty = p.y; }
    }
  }

  v.buffed = now < v.buffUntil;

  const baseSpeed = GLOBAL.PLAYER_BASE_SPEED * GLOBAL.VORTEX_SPEED_SCALAR;
  const speed = baseSpeed
    * (v.buffed ? GLOBAL.VORTEX_STUCK_BOOST_MULT : 1.0)
    * v.huntScalar;

  const losBlocked = !lineOfSightClear(room, v.x, v.y, tx, ty, v.r);
  const needPath = losBlocked || v.buffed;

  if (needPath && now >= v.nextPathAt) {
    v.nextPathAt = now + GLOBAL.TARGET_LOCK_MS;
    v.path = findPath(room, v.x, v.y, tx, ty);
    v.pathIdx = 0;
  }

  let dx = tx - v.x, dy = ty - v.y;

  if (needPath && v.path && v.path.length > 0) {
    while (v.pathIdx < v.path.length) {
      const wp = v.path[v.pathIdx];
      const ddx = wp.x - v.x, ddy = wp.y - v.y;
      if (ddx*ddx + ddy*ddy < 40*40) v.pathIdx++;
      else break;
    }
    const wp = v.path[Math.min(v.pathIdx, v.path.length - 1)];
    dx = wp.x - v.x; dy = wp.y - v.y;
  }

  const len = Math.hypot(dx, dy);
  if (len > 1e-6) { dx /= len; dy /= len; }

  const nx = v.x + dx * speed * dt;
  const ny = v.y + dy * speed * dt;

  const side = room.arena.side;
  const half = side / 2;

  const newX = clampFloat(nx, -half, half);
  const newY = clampFloat(ny, -half, half);

  if (collidesVortexObstacles(room, newX, newY, v.r)) {
    v.buffUntil = now + 1000;
    v.buffed = true;
    v.nextPathAt = 0;
    v.nextPickAt = 0;
  } else {
    v.x = newX; v.y = newY;
  }

  tryVortexHit(room, now);
}

function tryVortexHit(room, now) {
  const v = room.vortex;
  if (!v.targetId) return;
  if (now < v.lastAttackAt + GLOBAL.VORTEX_HIT_INTERVAL_MS) return;
  if (v.avoidTargetId && now < v.avoidUntil && v.targetId === v.avoidTargetId) return;

  let victim = null;
  let victimIsDecoy = false;

  if (String(v.targetId).startsWith("D")) {
    victimIsDecoy = true;
    victim = room.decoys.find(d => d.id === v.targetId) || null;
  } else {
    victim = room.players.get(v.targetId) || null;
  }
  if (!victim) return;

  if (victimIsDecoy) {
    if (victim.hp <= 0 || victim.expiresAt <= now) return;
  } else {
    if (!victim.alive || victim.mode !== "playing" || Skills.isInvisible(victim, now)) return;
  }

  const hitDist = v.r + GLOBAL.PLAYER_RADIUS + GLOBAL.MELEE_EXTRA_RANGE;
  const dx = victim.x - v.x, dy = victim.y - v.y;
  if (dx*dx + dy*dy > hitDist*hitDist) return;

  v.lastAttackAt = now;

  if (victimIsDecoy) {
    victim.hp = 0;
    sendFxPublic(room, [{ type: "vortexHit", victimId: victim.id, blocked: false, kind: "decoy" }]);
  } else {
    Skills.ensureRuntime(victim);
    if (Skills.isStasis(victim, now)) {
      sendFxPublic(room, [{ type: "vortexHit", victimId: victim.id, blocked: true, kind: "stasis" }]);
    } else if (victim.rt.shieldCharges > 0 && now <= victim.rt.shieldUntil) {
      victim.rt.shieldCharges = 0;
      victim.rt.shieldUntil = 0;
      sendFxPublic(room, [{ type: "vortexHit", victimId: victim.id, blocked: true, kind: "shield" }]);
    } else {
      victim.hp -= GLOBAL.VORTEX_HIT_DAMAGE;
      sendFxPublic(room, [{ type: "vortexHit", victimId: victim.id, blocked: false, kind: "hit" }]);
      if (victim.hp <= 0) killPlayer(room, victim, "vortex");
    }
  }

  // hit sonrası: en yakındaki diğer hedefe dön
  v.avoidTargetId = victimIsDecoy ? null : victim.id;
  v.avoidUntil = now + GLOBAL.TARGET_LOCK_MS;
  v.targetId = null;
  v.nextPickAt = 0;
}

function killPlayer(room, p, reason) {
  if (!p.alive) return;
  p.alive = false;
  p.hp = 0;

  if (reason !== "forfeit") p.mode = "spectating";

  if (room.vortex) {
    if (room.vortex.targetId === p.id) { room.vortex.targetId = null; room.vortex.nextPickAt = 0; }
    if (room.vortex.forcedTargetId === p.id) { room.vortex.forcedTargetId = null; room.vortex.forcedUntil = 0; room.vortex.nextPickAt = 0; }
  }

  io.to(room.id).emit("player:died", { id: p.id, reason });

  if (p.mode === "spectating") p.spectateTargetId = getFirstAliveId(room);
  broadcastRoomUpdate(room);
}

function pickTarget(room, now, v) {
  // taunt > closest
  if (v.forcedTargetId && now < v.forcedUntil) {
    const p = room.players.get(v.forcedTargetId);
    if (p && p.alive && p.mode === "playing" && !Skills.isInvisible(p, now)) return p.id;
  }

  let bestId = null;
  let bestD2 = Infinity;

  for (const p of room.players.values()) {
    if (!p.alive || p.mode !== "playing") continue;
    if (Skills.isInvisible(p, now)) continue;
    if (v.avoidTargetId && now < v.avoidUntil && p.id === v.avoidTargetId) continue;
    const dx = p.x - v.x, dy = p.y - v.y;
    const d2 = dx*dx + dy*dy;
    if (d2 < bestD2) { bestD2 = d2; bestId = p.id; }
  }

  // decoy pool
  for (const d of room.decoys) {
    if (d.hp <= 0 || d.expiresAt <= now) continue;
    if (room.grid && room.grid.isBlockedWorld(d.x, d.y)) continue; // obstacle içinde kalırsa hedeflenmez (garip ama allowed)
    const dx = d.x - v.x, dy = d.y - v.y;
    const d2 = dx*dx + dy*dy;
    if (d2 < bestD2) { bestD2 = d2; bestId = d.id; }
  }

  return bestId;
}

function isTargetValid(room, targetId, now) {
  if (!targetId) return false;
  if (String(targetId).startsWith("D")) {
    const d = room.decoys.find(x => x.id === targetId);
    if (!d) return false;
    if (d.hp <= 0 || d.expiresAt <= now) return false;
    if (room.grid && room.grid.isBlockedWorld(d.x, d.y)) return false;
    return true;
  }
  const p = room.players.get(targetId);
  if (!p) return false;
  if (!p.alive || p.mode !== "playing") return false;
  if (Skills.isInvisible(p, now)) return false;
  return true;
}

function collidesVortexObstacles(room, x, y, r) {
  for (const o of room.obstacles) {
    if (circleIntersectsRotRect(x, y, r, o)) return true;
  }
  return false;
}

/* ================== SWAP ================== */
function findNearestSwapTarget(room, p, now, range) {
  const r2 = range * range;
  let best = null, bestD2 = Infinity;
  for (const other of room.players.values()) {
    if (other.id === p.id) continue;
    if (!other.alive || other.mode !== "playing") continue;
    if (Skills.isInvisible(other, now)) continue; // invis hariç
    const dx = other.x - p.x, dy = other.y - p.y;
    const d2 = dx*dx + dy*dy;
    if (d2 <= r2 && d2 < bestD2) { bestD2 = d2; best = other; }
  }
  return best;
}

/* ================== PATHFINDING (Grid A*) ================== */
function buildGrid(side, obstacles, cellSize, expand) {
  const half = side / 2;
  const cols = Math.ceil(side / cellSize);
  const rows = cols;
  const originX = -half;
  const originY = -half;

  const blocked = new Uint8Array(cols * rows);
  function idx(c, r) { return r * cols + c; }
  function inBounds(c, r) { return c >= 0 && r >= 0 && c < cols && r < rows; }

  for (let r = 0; r < rows; r++) {
    for (let c = 0; c < cols; c++) {
      const wx = originX + (c + 0.5) * cellSize;
      const wy = originY + (r + 0.5) * cellSize;
      for (const o of obstacles) {
        if (pointInExpandedRotRect(wx, wy, o, expand)) {
          blocked[idx(c, r)] = 1;
          break;
        }
      }
    }
  }

  function worldToCell(x, y) {
    const c = Math.floor((x - originX) / cellSize);
    const r = Math.floor((y - originY) / cellSize);
    return { c, r };
  }
  function cellToWorld(c, r) {
    return { x: originX + (c + 0.5) * cellSize, y: originY + (r + 0.5) * cellSize };
  }
  function isBlockedCell(c, r) {
    if (!inBounds(c, r)) return true;
    return blocked[idx(c, r)] === 1;
  }
  function isBlockedWorld(x, y) {
    const cr = worldToCell(x, y);
    return isBlockedCell(cr.c, cr.r);
  }

  return { cols, rows, cellSize, originX, originY, worldToCell, cellToWorld, isBlockedCell, isBlockedWorld, inBounds };
}

function findPath(room, sx, sy, gx, gy) {
  const grid = room.grid;
  if (!grid) return null;
  const start = grid.worldToCell(sx, sy);
  const goal = grid.worldToCell(gx, gy);

  let gC = clampInt(goal.c, 0, grid.cols - 1);
  let gR = clampInt(goal.r, 0, grid.rows - 1);
  if (grid.isBlockedCell(gC, gR)) {
    const found = findNearestFreeCell(grid, gC, gR, 6);
    if (!found) return null;
    gC = found.c; gR = found.r;
  }

  let sC = clampInt(start.c, 0, grid.cols - 1);
  let sR = clampInt(start.r, 0, grid.rows - 1);
  if (grid.isBlockedCell(sC, sR)) {
    const found = findNearestFreeCell(grid, sC, sR, 6);
    if (!found) return null;
    sC = found.c; sR = found.r;
  }

  return aStar(grid, sC, sR, gC, gR);
}

function findNearestFreeCell(grid, c0, r0, radius) {
  for (let rad = 1; rad <= radius; rad++) {
    for (let dr = -rad; dr <= rad; dr++) {
      for (let dc = -rad; dc <= rad; dc++) {
        const c = c0 + dc, r = r0 + dr;
        if (!grid.inBounds(c, r)) continue;
        if (!grid.isBlockedCell(c, r)) return { c, r };
      }
    }
  }
  return null;
}

function aStar(grid, sC, sR, gC, gR) {
  const cols = grid.cols;
  const startKey = sR * cols + sC;
  const goalKey = gR * cols + gC;

  const open = new MinHeap();
  const came = new Int32Array(cols * grid.rows);
  came.fill(-1);
  const gScore = new Float32Array(cols * grid.rows);
  gScore.fill(Infinity);

  gScore[startKey] = 0;
  open.push({ key: startKey, f: heuristic(sC, sR, gC, gR) });

  const maxExpand = 5000;
  let expanded = 0;

  while (!open.isEmpty()) {
    const cur = open.pop();
    const key = cur.key;
    if (key === goalKey) return reconstructPath(grid, came, goalKey, startKey);
    if (++expanded > maxExpand) break;

    const c = key % cols;
    const r = Math.floor(key / cols);

    const neigh = [[c+1,r],[c-1,r],[c,r+1],[c,r-1]];
    for (const [nc,nr] of neigh) {
      if (!grid.inBounds(nc,nr)) continue;
      if (grid.isBlockedCell(nc,nr)) continue;
      const nKey = nr * cols + nc;
      const tentative = gScore[key] + 1;
      if (tentative < gScore[nKey]) {
        came[nKey] = key;
        gScore[nKey] = tentative;
        const f = tentative + heuristic(nc,nr,gC,gR);
        open.push({ key: nKey, f });
      }
    }
  }
  return null;
}

function heuristic(c,r,gc,gr){ return Math.abs(c-gc) + Math.abs(r-gr); }

function reconstructPath(grid, came, goalKey, startKey) {
  const cols = grid.cols;
  const pathCells = [];
  let cur = goalKey;
  while (cur !== -1 && cur !== startKey) {
    const c = cur % cols;
    const r = Math.floor(cur / cols);
    pathCells.push({ c, r });
    cur = came[cur];
  }
  pathCells.reverse();
  return pathCells.map(cell => grid.cellToWorld(cell.c, cell.r));
}

class MinHeap {
  constructor(){ this.a=[]; }
  isEmpty(){ return this.a.length===0; }
  push(x){ this.a.push(x); this._up(this.a.length-1); }
  pop(){
    const a=this.a;
    const top=a[0];
    const last=a.pop();
    if(a.length){ a[0]=last; this._down(0); }
    return top;
  }
  _up(i){
    const a=this.a;
    while(i>0){
      const p=(i-1)>>1;
      if(a[p].f <= a[i].f) break;
      [a[p],a[i]]=[a[i],a[p]];
      i=p;
    }
  }
  _down(i){
    const a=this.a;
    while(true){
      const l=i*2+1, r=l+1;
      let m=i;
      if(l<a.length && a[l].f < a[m].f) m=l;
      if(r<a.length && a[r].f < a[m].f) m=r;
      if(m===i) break;
      [a[m],a[i]]=[a[i],a[m]];
      i=m;
    }
  }
}

/* ================== LOS + GEOMETRY ================== */
function lineOfSightClear(room, x1, y1, x2, y2, expandRadius) {
  for (const o of room.obstacles) {
    if (segmentIntersectsExpandedRotRect(x1,y1,x2,y2,o,expandRadius)) return false;
  }
  return true;
}

function segmentIntersectsExpandedRotRect(x1,y1,x2,y2,rect,expand) {
  const ang = (-rect.angle) * Math.PI / 180;
  const c = Math.cos(ang), s = Math.sin(ang);
  const lx1 = (x1-rect.x)*c - (y1-rect.y)*s;
  const ly1 = (x1-rect.x)*s + (y1-rect.y)*c;
  const lx2 = (x2-rect.x)*c - (y2-rect.y)*s;
  const ly2 = (x2-rect.x)*s + (y2-rect.y)*c;

  const hx = rect.w/2 + expand;
  const hy = rect.h/2 + expand;

  let t0=0, t1=1;
  const dx=lx2-lx1, dy=ly2-ly1;
  const p=[-dx, dx, -dy, dy];
  const q=[lx1+hx, hx-lx1, ly1+hy, hy-ly1];

  for(let i=0;i<4;i++){
    if(Math.abs(p[i])<1e-9){
      if(q[i]<0) return false;
    } else {
      const t=q[i]/p[i];
      if(p[i]<0){ if(t>t1) return false; if(t>t0) t0=t; }
      else { if(t<t0) return false; if(t<t1) t1=t; }
    }
  }
  return true;
}

function pointInExpandedRotRect(px,py,rect,expand){
  const ang = (-rect.angle) * Math.PI / 180;
  const c=Math.cos(ang), s=Math.sin(ang);
  const lx=(px-rect.x)*c - (py-rect.y)*s;
  const ly=(px-rect.x)*s + (py-rect.y)*c;
  const hx=rect.w/2 + expand;
  const hy=rect.h/2 + expand;
  return (Math.abs(lx)<=hx && Math.abs(ly)<=hy);
}

function circleIntersectsRotRect(cx,cy,r,rect){
  const ang = (-rect.angle) * Math.PI / 180;
  const c=Math.cos(ang), s=Math.sin(ang);
  const lx=(cx-rect.x)*c - (cy-rect.y)*s;
  const ly=(cx-rect.x)*s + (cy-rect.y)*c;
  const hx=rect.w/2, hy=rect.h/2;
  const clx=clampFloat(lx,-hx,hx);
  const cly=clampFloat(ly,-hy,hy);
  const dx=lx-clx, dy=ly-cly;
  return (dx*dx + dy*dy) <= r*r;
}

// OBB overlap via SAT
function obbOverlap(a, b, pad=0) {
  const A = obbAxes(a);
  const B = obbAxes(b);
  const axes = [A.u, A.v, B.u, B.v];
  const aPts = obbCorners(a, pad);
  const bPts = obbCorners(b, pad);
  for (const axis of axes) {
    const [aMin, aMax] = project(axis, aPts);
    const [bMin, bMax] = project(axis, bPts);
    if (aMax < bMin || bMax < aMin) return false;
  }
  return true;
}
function obbAxes(r) {
  const ang = r.angle * Math.PI / 180;
  const c = Math.cos(ang), s = Math.sin(ang);
  return { u: {x:c, y:s}, v: {x:-s, y:c} };
}
function obbCorners(r, pad=0) {
  const ang = r.angle * Math.PI / 180;
  const c = Math.cos(ang), s = Math.sin(ang);
  const hx = r.w/2 + pad;
  const hy = r.h/2 + pad;
  const ptsLocal = [{x:-hx,y:-hy},{x:hx,y:-hy},{x:hx,y:hy},{x:-hx,y:hy}];
  const pts = [];
  for (const p of ptsLocal) {
    pts.push({ x: r.x + p.x*c - p.y*s, y: r.y + p.x*s + p.y*c });
  }
  return pts;
}
function project(axis, pts) {
  let mn = Infinity, mx = -Infinity;
  for (const p of pts) {
    const v = p.x*axis.x + p.y*axis.y;
    if (v < mn) mn = v;
    if (v > mx) mx = v;
  }
  return [mn, mx];
}

/* ================== SNAPSHOTS (Viewer Filtering) ================== */
function emitSnapshots(room, now) {
  for (const [id] of room.players) {
    const sock = io.sockets.sockets.get(id);
    if (!sock) continue;
    sock.emit("game:snapshot", buildSnapshotForViewer(room, now, id));
  }
}

function buildSnapshotForViewer(room, now, viewerId) {
  const viewer = room.players.get(viewerId) || null;

  const players = [];
  for (const p of room.players.values()) {
    const isSelf = p.id === viewerId;

    if (p.mode !== "playing") {
      if (!isSelf) continue;
      players.push({ id: p.id, nick: p.nick, color: p.color, x: p.x, y: p.y, hp: p.hp, alive: p.alive, mode: p.mode, buffs: selfBuffs(p, now) });
      continue;
    }

    // invis: never send to others
    if (!isSelf && p.alive && Skills.isInvisible(p, now)) continue;

    players.push({
      id: p.id,
      nick: p.nick,
      color: p.color,
      x: p.x,
      y: p.y,
      hp: p.hp,
      alive: p.alive,
      mode: p.mode,
      buffs: isSelf ? selfBuffs(p, now) : undefined,
    });
  }

  const decoys = room.decoys
    .filter(d => {
      if (d.hp <= 0 || d.expiresAt <= now) return false;
      if (d.public) return true;
      return viewer && viewer.id === d.ownerId;
    })
    .map(d => ({ id: d.id, x: d.x, y: d.y, r: d.r, expiresAt: d.expiresAt }));

  const vortex = room.vortex ? {
    x: room.vortex.x,
    y: room.vortex.y,
    r: room.vortex.r,
    buffed: room.vortex.buffed,
    huntScalar: room.vortex.huntScalar,
  } : null;

  return {
    t: now,
    state: room.state,
    arena: room.arena,
    obstacles: room.obstacles,
    players,
    decoys,
    vortex,
    youId: viewerId,
    youMode: viewer ? viewer.mode : "lobby",
    spectateTargetId: viewer ? viewer.spectateTargetId : null,
  };
}

function selfBuffs(p, now) {
  Skills.ensureRuntime(p);
  return {
    invis: Skills.isInvisible(p, now),
    stasis: Skills.isStasis(p, now),
    shield: (p.rt.shieldCharges > 0 && now <= p.rt.shieldUntil),
    speed: (now <= p.rt.speedUntil),
  };
}

/* ================== SPAWN / RESET ================== */
function resetPlayersForRound(room, now) {
  const lobbyPlayers = Array.from(room.players.values()).filter(p => p.mode === "lobby");
  const n = lobbyPlayers.length;

  const ringR = computeSpawnRingRadius(n);

  for (let i = 0; i < lobbyPlayers.length; i++) {
    const p = lobbyPlayers[i];
    p.mode = "playing";
    p.alive = true;
    p.hp = GLOBAL.PLAYER_MAX_HP;

    Skills.resetRuntimeForRound(p, now);

    // always ring spawn (collision only affects push, not spawn)
    const a = (2 * Math.PI * i) / Math.max(1, n);
    p.x = ringR * Math.cos(a);
    p.y = ringR * Math.sin(a);

    p.input = { ax: 0, ay: 0, seq: 0, at: now };
  }

  for (const p of room.players.values()) {
    if (p.mode === "waiting") { p.alive = false; p.hp = 0; }
    if (p.mode === "spectating") {
      p.alive = false;
      p.hp = 0;
      if (!p.spectateTargetId) p.spectateTargetId = getFirstAliveId(room);
    }
  }
}

function computeSpawnRingRadius(n) {
  const circumferenceNeeded = n * (GLOBAL.PLAYER_RADIUS * 2 + 8);
  const r = circumferenceNeeded / (2 * Math.PI);
  return Math.max(120, Math.min(190, r + 25));
}

function fillSkillsToThree(current) {
  const uniq = [];
  for (const s of current) {
    const id = clampInt(s, 0, 7);
    if (!uniq.includes(id)) uniq.push(id);
  }
  while (uniq.length < 3) {
    const pick = randInt(0, 7);
    if (!uniq.includes(pick)) uniq.push(pick);
  }
  return uniq.slice(0, 3);
}

function countLobbyPlayers(room) {
  let c = 0;
  for (const p of room.players.values()) if (p.mode === "lobby") c++;
  return c;
}

/* ================== PAYLOADS ================== */
function roomJoinedPayload(room, yourId) {
  const you = room.players.get(yourId);
  const players = Array.from(room.players.values()).map(p => ({
    id: p.id,
    nick: p.nick,
    color: p.color,
    ready: !!p.ready,
    host: p.id === room.hostId,
    mode: p.mode,
    skills: p.skills,
  }));

  return {
    roomId: room.id,
    yourId,
    yourMode: you ? you.mode : "lobby",
    hostId: room.hostId,
    state: room.state,
    config: room.config,
    players,
    skillDefs: Object.values(Skills.SKILL_DEFS),
    maxPlayers: MAX_PLAYERS,
  };
}

/* ================== PLAYER MODEL ================== */
const COLOR_POOL = ["#00d2d3","#ff6b6b","#feca57","#54a0ff","#b15cff","#1dd1a1","#c8d6e5","#ff9f43"];

function makePlayer(id, nick) {
  const color = COLOR_POOL[Math.floor(Math.random() * COLOR_POOL.length)];
  const p = {
    id,
    nick,
    color,
    joinedAt: Date.now(),

    mode: "lobby", // lobby | playing | spectating | waiting
    ready: false,

    x: 0, y: 0,
    hp: GLOBAL.PLAYER_MAX_HP,
    alive: true,

    skills: [],
    input: { ax: 0, ay: 0, seq: 0, at: Date.now() },

    spectateTargetId: null,
  };
  Skills.ensureRuntime(p);
  return p;
}

function getAliveIds(room) {
  const ids = [];
  for (const p of room.players.values()) {
    if (p.mode === "playing" && p.alive) ids.push(p.id);
  }
  ids.sort();
  return ids;
}
function getFirstAliveId(room) {
  const ids = getAliveIds(room);
  return ids.length ? ids[0] : null;
}

function nickExists(room, nick) {
  for (const p of room.players.values()) {
    if (p.nick.toLowerCase() === nick.toLowerCase()) return true;
  }
  return false;
}

/* ================== UTIL ================== */
function genRoomId() {
  const chars = "ABCDEFGHJKMNPQRSTUVWXYZ23456789";
  let out = "";
  for (let i = 0; i < 5; i++) out += chars[Math.floor(Math.random() * chars.length)];
  if (rooms.has(out)) return genRoomId();
  return out;
}

function sanitizeNick(raw) {
  const s = String(raw || "").trim();
  if (s.length < 3) return { ok: false, code: "NICK_SHORT", message: "Nick min 3 chars" };
  if (s.length > 12) return { ok: false, code: "NICK_LONG", message: "Nick max 12 chars" };
  if (!/^[a-zA-Z0-9_]+$/.test(s)) return { ok: false, code: "NICK_BAD", message: "Nick: a-z A-Z 0-9 _" };
  return { ok: true, nick: s };
}

function clampInt(v, a, b) {
  const n = Number(v);
  if (!Number.isFinite(n)) return a;
  return Math.max(a, Math.min(b, Math.trunc(n)));
}
function clampFloat(v, a, b) {
  const n = Number(v);
  if (!Number.isFinite(n)) return a;
  return Math.max(a, Math.min(b, n));
}
function isFiniteNumber(v) {
  return typeof v === "number" && Number.isFinite(v);
}
function randRange(a, b) { return a + Math.random() * (b - a); }
function randInt(a, b) { return Math.floor(randRange(a, b + 1)); }

/* ================== START ================== */
const PORT = Number(process.env.PORT) || 3000;
server.listen(PORT, () => {
  console.log(`Server: http://localhost:${PORT}`);
  console.log(`Admin:  http://localhost:${PORT}/admin/${ADMIN_KEY}`);
});
""").strip() + "\n"

index_html_content = textwrap.dedent(r"""
<!doctype html>
<html lang="tr">
<head>
  <meta charset="utf-8"/>
  <meta name="viewport" content="width=device-width,initial-scale=1"/>
  <title>Vortex Run</title>
  <link rel="stylesheet" href="/style.css"/>
</head>
<body>
  <canvas id="game"></canvas>

  <div id="ui">
    <div id="screen-main" class="screen">
      <div class="panel big">
        <div class="title">
          <div class="logo">VORTEX RUN</div>
          <div class="subtitle">Escape the purple vortex</div>
        </div>

        <label class="label">Nickname</label>
        <input id="nick" class="input" maxlength="12" placeholder="3-12, a-z0-9_"/>

        <div class="row">
          <button id="btn-create" class="btn primary">Create Lobby</button>
          <div class="sep"></div>
          <input id="roomcode" class="input small" maxlength="5" placeholder="CODE"/>
          <button id="btn-join" class="btn">Join</button>
        </div>

        <div class="row space-between">
          <div class="muteline">
            <button id="btn-mute" class="btn mini">Mute</button>
            <span id="net" class="mutetext">connecting...</span>
          </div>
          <button id="btn-refresh" class="btn mini">Refresh List</button>
        </div>
      </div>

      <div class="panel list">
        <div class="panel-head">
          <div class="panel-title">Public Lobbies</div>
          <div class="panel-sub">Only waiting rooms (LOBBY)</div>
        </div>
        <div id="rooms" class="rooms"></div>
      </div>
    </div>

    <div id="screen-lobby" class="screen hidden">
      <div class="topbar">
        <div class="pill">Room: <span id="roomId"></span></div>
        <button id="btn-copy" class="btn mini primary">Copy Invite Link</button>
        <button id="btn-leave" class="btn mini">Leave</button>
        <button id="btn-mute2" class="btn mini">Mute</button>
      </div>

      <div class="grid2">
        <div class="panel">
          <div class="panel-head">
            <div class="panel-title">Players</div>
            <div class="panel-sub">✓ Ready • WAITING = next round</div>
          </div>
          <div id="players" class="players"></div>

          <div class="row">
            <button id="btn-ready" class="btn primary">Ready</button>
            <button id="btn-unready" class="btn">Unready</button>
            <div class="sep"></div>
            <button id="btn-start" class="btn primary" disabled>Host: Start</button>
          </div>

          <div id="lobby-note" class="note"></div>
        </div>

        <div class="panel">
          <div class="panel-head">
            <div class="panel-title">Pick 3 Skills</div>
            <div class="panel-sub">Hold = description (LOBBY only)</div>
          </div>

          <div id="skills" class="skills"></div>
          <div id="skillTip" class="tooltip hidden"></div>

          <div class="panel-head" style="margin-top:14px;">
            <div class="panel-title">Host Settings</div>
            <div class="panel-sub">Obstacle max: 4</div>
          </div>

          <div class="hostgrid">
            <div class="hostrow">
              <div class="hostlabel">Collision</div>
              <button id="toggle-collision" class="btn mini">OFF</button>
            </div>
            <div class="hostrow">
              <div class="hostlabel">Obstacles</div>
              <button id="obs-minus" class="btn mini">−</button>
              <div id="obs-count" class="pill mini">4</div>
              <button id="obs-plus" class="btn mini">+</button>
            </div>
            <div class="hostrow">
              <div class="hostlabel">Arena</div>
              <button id="arena-small" class="btn mini">Small</button>
              <button id="arena-medium" class="btn mini primary">Medium</button>
              <button id="arena-large" class="btn mini">Large</button>
              <button id="arena-auto" class="btn mini">Auto</button>
            </div>
          </div>
        </div>
      </div>
    </div>

    <div id="screen-game" class="screen hidden">
      <div class="hud-top">
        <div class="hud-left">
          <div class="hud-hp">
            <div class="hud-label">HP</div>
            <div class="hud-bar"><div id="hpFill" class="hud-bar-fill"></div></div>
            <div id="hpText" class="hud-text">90/90</div>
            <div id="buffs" class="buffs"></div>
          </div>
        </div>
        <button id="btn-mute3" class="btn mini">Mute</button>
      </div>

      <div id="countdown" class="countdown hidden"></div>

      <div class="hud-bottom">
        <div id="skillbar" class="skillbar"></div>

        <div class="spectate">
          <div class="spectitle">Spectate</div>
          <div class="specrow">← prev • → next</div>
        </div>

        <button id="btn-return" class="return">
          <div class="icon">⎋</div>
          <div class="txt">Lobby</div>
        </button>
      </div>
    </div>

    <div id="toast" class="toast hidden"></div>
  </div>

  <script src="/socket.io/socket.io.js"></script>
  <script src="/client.js"></script>
</body>
</html>
""").strip() + "\n"

style_css_content = textwrap.dedent(r"""
:root{
  --bg:#070a12;
  --panel: rgba(255,255,255,0.06);
  --line: rgba(255,255,255,0.14);
  --text: rgba(255,255,255,0.92);
  --muted: rgba(255,255,255,0.68);
  --accent:#b15cff;
}

*{box-sizing:border-box}
html,body{margin:0;height:100%;background:var(--bg);color:var(--text);font-family:ui-sans-serif,system-ui,Segoe UI,Roboto,Arial}
#game{position:fixed;inset:0;width:100%;height:100%;display:block}

#ui{position:fixed;inset:0;pointer-events:none}
.screen{position:absolute;inset:0;display:flex;gap:18px;align-items:flex-start;justify-content:center;padding:26px;pointer-events:none}
.hidden{display:none}

.panel{
  pointer-events:auto;
  background:linear-gradient(180deg, rgba(255,255,255,0.08), rgba(255,255,255,0.05));
  border:1px solid var(--line);
  border-radius:18px;
  box-shadow:0 18px 40px rgba(0,0,0,0.45);
  backdrop-filter: blur(10px);
  padding:16px;
}
.panel.big,.panel.list{width:min(720px, 92vw)}

.title{display:flex;flex-direction:column;gap:6px;margin-bottom:14px}
.logo{font-weight:900;letter-spacing:0.8px;font-size:28px}
.subtitle{color:var(--muted);font-size:13px}

.label{color:var(--muted);font-size:12px;margin-top:10px;display:block}
.input{
  width:100%;
  background:rgba(0,0,0,0.30);
  border:1px solid rgba(255,255,255,0.18);
  border-radius:14px;
  color:var(--text);
  padding:12px 12px;
  outline:none;
}
.input.small{width:120px}

.row{display:flex;align-items:center;gap:10px;margin-top:12px}
.space-between{justify-content:space-between}
.sep{flex:1}

.btn{
  cursor:pointer;
  pointer-events:auto;
  background:rgba(0,0,0,0.22);
  color:var(--text);
  border:1px solid rgba(255,255,255,0.18);
  border-radius:14px;
  padding:10px 12px;
  font-weight:700;
}
.btn:hover{border-color:rgba(255,255,255,0.36)}
.btn:disabled{opacity:0.45;cursor:not-allowed}
.btn.primary{
  border-color:rgba(177,92,255,0.75);
  box-shadow: 0 0 0 1px rgba(177,92,255,0.15) inset, 0 0 22px rgba(177,92,255,0.10);
}
.btn.mini{padding:8px 10px;border-radius:12px;font-size:12px}

.muteline{display:flex;align-items:center;gap:10px}
.mutetext{color:var(--muted);font-size:12px}

.panel-head{display:flex;align-items:baseline;justify-content:space-between;margin-bottom:10px}
.panel-title{font-weight:900}
.panel-sub{color:var(--muted);font-size:12px}

.rooms{display:flex;flex-direction:column;gap:10px;max-height:320px;overflow:auto;padding-right:6px}
.room{
  display:flex;align-items:center;justify-content:space-between;gap:10px;
  border:1px solid rgba(255,255,255,0.14);
  border-radius:14px;
  padding:10px 12px;
  background:rgba(0,0,0,0.18);
}
.room:hover{border-color:rgba(177,92,255,0.6)}
.room .meta{color:var(--muted);font-size:12px}
.room .left{display:flex;flex-direction:column;gap:2px}
.room .right{display:flex;gap:10px;align-items:center}
.pill{
  display:inline-flex;align-items:center;justify-content:center;
  border:1px solid rgba(255,255,255,0.18);
  border-radius:999px;
  padding:8px 12px;
  background:rgba(0,0,0,0.22);
  font-weight:800;
}
.pill.mini{padding:6px 10px;font-size:12px}

.topbar{
  position:absolute;left:26px;right:26px;top:18px;
  display:flex;gap:10px;align-items:center;
  pointer-events:auto;
}
.grid2{margin-top:60px;display:grid;grid-template-columns: 1fr 1fr;gap:18px; width:min(1200px, 96vw)}
.players{display:flex;flex-direction:column;gap:10px;max-height:380px;overflow:auto;padding-right:6px}
.playerRow{
  display:flex;align-items:center;justify-content:space-between;gap:10px;
  border:1px solid rgba(255,255,255,0.14);
  border-radius:14px;
  padding:10px 12px;
  background:rgba(0,0,0,0.18);
}
.playerLeft{display:flex;flex-direction:column;gap:2px;min-width:0}
.playerName{font-weight:900;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:360px}
.playerSkills{color:var(--muted);font-size:12px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:420px}
.badges{display:flex;gap:8px;align-items:center}
.badge{
  font-size:11px;font-weight:900;
  border:1px solid rgba(255,255,255,0.18);
  border-radius:999px;padding:5px 8px;background:rgba(0,0,0,0.22);
}
.badge.host{border-color:rgba(177,92,255,0.8)}
.badge.wait{border-color:rgba(255,255,255,0.28);opacity:0.85}
.badge.next{border-color:rgba(177,92,255,0.55)}

.note{margin-top:10px;color:var(--muted);font-size:12px;min-height:18px}

.skills{display:grid;grid-template-columns:repeat(4, 1fr);gap:10px}
.skillCard{
  border:1px solid rgba(255,255,255,0.14);
  border-radius:16px;
  padding:12px;
  background:rgba(0,0,0,0.18);
  cursor:pointer;
  user-select:none;
}
.skillCard:hover{border-color:rgba(177,92,255,0.65)}
.skillCard.selected{border-color:rgba(177,92,255,0.95); box-shadow:0 0 0 1px rgba(177,92,255,0.18) inset}
.skillName{font-weight:900}
.skillCd{color:var(--muted);font-size:12px;margin-top:6px}

.hostgrid{display:flex;flex-direction:column;gap:10px;margin-top:10px}
.hostrow{display:flex;align-items:center;gap:10px}
.hostlabel{width:90px;color:var(--muted);font-size:12px;font-weight:900}

.tooltip{
  position:absolute;
  max-width:360px;
  background:rgba(10,12,18,0.92);
  border:1px solid rgba(177,92,255,0.6);
  border-radius:14px;
  padding:10px 12px;
  color:var(--text);
  box-shadow:0 16px 36px rgba(0,0,0,0.6);
  pointer-events:none;
  z-index:50;
}
.toast{
  position:absolute;left:50%;bottom:22px;transform:translateX(-50%);
  background:rgba(10,12,18,0.92);
  border:1px solid rgba(255,255,255,0.18);
  border-radius:14px;
  padding:10px 12px;
  color:var(--text);
  pointer-events:none;
}
.toast.hidden{display:none}

/* HUD */
.hud-top{
  position:absolute;left:22px;right:22px;top:16px;
  display:flex;justify-content:space-between;align-items:flex-start;
  pointer-events:none;
}
.hud-left{pointer-events:none}
.hud-hp{
  pointer-events:none;
  display:flex;align-items:center;gap:10px;
  background:rgba(0,0,0,0.22);
  border:1px solid rgba(255,255,255,0.16);
  border-radius:16px;
  padding:10px 12px;
}
.hud-label{font-weight:900;color:var(--muted);font-size:12px}
.hud-bar{width:170px;height:10px;border:1px solid rgba(255,255,255,0.22);border-radius:999px;overflow:hidden}
.hud-bar-fill{height:100%;width:100%;background:rgba(177,92,255,0.55)}
.hud-text{font-weight:900;font-size:12px}
.buffs{display:flex;gap:8px;margin-left:8px}
.buff{
  width:28px;height:22px;
  display:flex;align-items:center;justify-content:center;
  border-radius:10px;
  border:1px solid rgba(255,255,255,0.18);
  background:rgba(0,0,0,0.22);
  font-weight:900;font-size:11px;color:rgba(255,255,255,0.9);
}
.buff.on{border-color:rgba(177,92,255,0.9)}

.countdown{
  position:absolute;left:0;right:0;top:42%;
  display:flex;flex-direction:column;align-items:center;gap:10px;
  pointer-events:none;
}
.countdown .big{
  font-weight:1000;
  letter-spacing:1px;
  font-size:92px;
  text-shadow: 0 0 22px rgba(177,92,255,0.25), 0 0 64px rgba(177,92,255,0.12);
}
.countdown.hidden{display:none}

.hud-bottom{
  position:absolute;left:22px;right:22px;bottom:16px;
  display:flex;align-items:flex-end;justify-content:space-between;
  pointer-events:none;
}

.skillbar{
  pointer-events:none;
  display:flex;gap:10px;
  background:rgba(0,0,0,0.22);
  border:1px solid rgba(255,255,255,0.16);
  border-radius:16px;
  padding:10px 12px;
}
.skillSlot{
  width:120px;height:56px;
  border:1px solid rgba(255,255,255,0.16);
  border-radius:14px;
  background:rgba(0,0,0,0.16);
  position:relative;
  display:flex;flex-direction:column;justify-content:center;align-items:center;
}
.skillSlot .k{font-weight:1000;font-size:12px;color:var(--muted)}
.skillSlot .n{font-weight:900;font-size:13px}
.skillSlot .cd{
  position:absolute;inset:0;
  border-radius:14px;
  background:rgba(0,0,0,0.45);
  display:none;
  align-items:center;justify-content:center;
  font-weight:1000;
}
.skillSlot.oncd .cd{display:flex}

.spectate{
  pointer-events:none;
  background:rgba(0,0,0,0.22);
  border:1px solid rgba(255,255,255,0.16);
  border-radius:16px;
  padding:10px 12px;
  width:180px;
}
.spectitle{font-weight:1000}
.specrow{color:var(--muted);font-weight:900;font-size:12px;margin-top:4px}

.return{
  pointer-events:auto;
  width:70px;height:70px;
  border-radius:20px;
  border:1px solid rgba(255,255,255,0.18);
  background:rgba(0,0,0,0.22);
  display:flex;flex-direction:column;align-items:center;justify-content:center;
  gap:2px;
  cursor:pointer;
}
.return:hover{border-color:rgba(177,92,255,0.7)}
.return .icon{font-size:20px}
.return .txt{font-size:10px;color:var(--muted);font-weight:900}
""").strip() + "\n"

client_js_content = textwrap.dedent(r"""
(() => {
  const socket = io();

  /* ================== CANVAS ================== */
  const canvas = document.getElementById("game");
  const ctx = canvas.getContext("2d");

  function resize() {
    const dpr = Math.max(1, Math.min(2, window.devicePixelRatio || 1));
    canvas.width = Math.floor(window.innerWidth * dpr);
    canvas.height = Math.floor(window.innerHeight * dpr);
    canvas.style.width = window.innerWidth + "px";
    canvas.style.height = window.innerHeight + "px";
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  }
  window.addEventListener("resize", resize);
  resize();

  /* ================== DOM ================== */
  const screenMain = document.getElementById("screen-main");
  const screenLobby = document.getElementById("screen-lobby");
  const screenGame = document.getElementById("screen-game");

  const nickEl = document.getElementById("nick");
  const roomcodeEl = document.getElementById("roomcode");
  const roomsEl = document.getElementById("rooms");
  const netEl = document.getElementById("net");

  const roomIdEl = document.getElementById("roomId");
  const playersEl = document.getElementById("players");
  const skillsEl = document.getElementById("skills");
  const tipEl = document.getElementById("skillTip");
  const lobbyNoteEl = document.getElementById("lobby-note");
  const toastEl = document.getElementById("toast");

  const btnCreate = document.getElementById("btn-create");
  const btnJoin = document.getElementById("btn-join");
  const btnRefresh = document.getElementById("btn-refresh");

  const btnCopy = document.getElementById("btn-copy");
  const btnLeave = document.getElementById("btn-leave");
  const btnReady = document.getElementById("btn-ready");
  const btnUnready = document.getElementById("btn-unready");
  const btnStart = document.getElementById("btn-start");

  const btnMute1 = document.getElementById("btn-mute");
  const btnMute2 = document.getElementById("btn-mute2");
  const btnMute3 = document.getElementById("btn-mute3");

  const toggleCollision = document.getElementById("toggle-collision");
  const obsMinus = document.getElementById("obs-minus");
  const obsPlus = document.getElementById("obs-plus");
  const obsCountEl = document.getElementById("obs-count");
  const arenaSmall = document.getElementById("arena-small");
  const arenaMedium = document.getElementById("arena-medium");
  const arenaLarge = document.getElementById("arena-large");
  const arenaAuto = document.getElementById("arena-auto");

  const countdownEl = document.getElementById("countdown");
  const hpFill = document.getElementById("hpFill");
  const hpText = document.getElementById("hpText");
  const buffsEl = document.getElementById("buffs");
  const skillbarEl = document.getElementById("skillbar");
  const btnReturn = document.getElementById("btn-return");

  /* ================== STATE ================== */
  let myId = null;
  let myMode = "menu"; // lobby | playing | spectating | waiting
  let roomId = null;
  let hostId = null;
  let roomState = "menu"; // lobby | countdown | inGame | postGame
  let config = null;

  let skillDefs = [];
  let selectedSkills = [];
  let lobbyPlayers = [];
  let canStart = false;

  let snaps = [];
  let fx = [];

  let arena = { side: 1800 };
  let obstacles = [];
  let lastMapHash = "";

  let spectateTargetId = null;

  const cdReadyAt = new Map();

  // input
  const keys = { up:false, down:false, left:false, right:false };
  const mouse = { x:0, y:0, has:false, lastAt:0 };
  let inputSeq = 0;
  let lastInputSentAt = 0;
  const INPUT_SEND_MS = 40; // ~25Hz

  // audio
  let muted = (localStorage.getItem("mute") === "1");
  const audio = makeAudio();
  audio.setMuted(muted);
  setMuteUI();

  // fade-in on re-appear (client FX)
  let lastInvis = false;
  let fadeInUntil = 0;

  /* ================== UI ================== */
  function setScreen(which){
    screenMain.classList.add("hidden");
    screenLobby.classList.add("hidden");
    screenGame.classList.add("hidden");
    if(which==="main") screenMain.classList.remove("hidden");
    if(which==="lobby") screenLobby.classList.remove("hidden");
    if(which==="game") screenGame.classList.remove("hidden");
  }
  function showToast(msg, ms=1200){
    toastEl.textContent = msg;
    toastEl.classList.remove("hidden");
    setTimeout(()=>toastEl.classList.add("hidden"), ms);
  }
  function setMuteUI(){
    const label = muted ? "Unmute" : "Mute";
    btnMute1.textContent = label;
    btnMute2.textContent = label;
    btnMute3.textContent = label;
  }
  function toggleMute(){
    muted = !muted;
    localStorage.setItem("mute", muted ? "1" : "0");
    audio.setMuted(muted);
    setMuteUI();
    audio.click();
  }
  btnMute1.onclick = toggleMute;
  btnMute2.onclick = toggleMute;
  btnMute3.onclick = toggleMute;

  const urlParams = new URLSearchParams(location.search);
  const urlRoom = (urlParams.get("room") || "").toUpperCase().trim();
  if(urlRoom) roomcodeEl.value = urlRoom;

  btnRefresh.onclick = () => { audio.click(); socket.emit("rooms:list:request"); };
  btnCreate.onclick = () => { audio.click(); socket.emit("room:create", { nick: nickEl.value.trim() }); };
  btnJoin.onclick = () => { audio.click(); socket.emit("room:join", { roomId: roomcodeEl.value.trim().toUpperCase(), nick: nickEl.value.trim() }); };

  btnLeave.onclick = () => { audio.click(); socket.emit("room:leave"); resetToMenu(); };
  btnReturn.onclick = () => { audio.click(); socket.emit("room:returnToLobby"); };

  btnCopy.onclick = async () => {
    audio.click();
    if(!roomId) return;
    const link = `${location.origin}/?room=${encodeURIComponent(roomId)}`;
    try{
      await navigator.clipboard.writeText(link);
      showToast("Invite link copied");
    }catch{
      showToast(link, 2400);
    }
  };

  btnReady.onclick = () => { audio.click(); socket.emit("lobby:ready", { ready:true }); };
  btnUnready.onclick = () => { audio.click(); socket.emit("lobby:ready", { ready:false }); };
  btnStart.onclick = () => { audio.click(); socket.emit("lobby:start"); };

  function hostPatch(patch){
    if(myId !== hostId) return;
    socket.emit("lobby:hostSettings", patch);
  }

  toggleCollision.onclick = () => { audio.click(); hostPatch({ collisionOn: !(config?.collisionOn) }); };
  obsMinus.onclick = () => { audio.click(); hostPatch({ obstacleCount: Math.max(0, (config?.obstacleCount||0) - 1) }); };
  obsPlus.onclick = () => { audio.click(); hostPatch({ obstacleCount: Math.min(4, (config?.obstacleCount||0) + 1) }); };

  arenaSmall.onclick = () => { audio.click(); hostPatch({ arenaMode:"preset", arenaPreset:"small" }); setArenaButtons("small"); };
  arenaMedium.onclick = () => { audio.click(); hostPatch({ arenaMode:"preset", arenaPreset:"medium" }); setArenaButtons("medium"); };
  arenaLarge.onclick = () => { audio.click(); hostPatch({ arenaMode:"preset", arenaPreset:"large" }); setArenaButtons("large"); };
  arenaAuto.onclick = () => { audio.click(); hostPatch({ arenaMode:"auto" }); setArenaButtons("auto"); };

  function setArenaButtons(mode){
    arenaSmall.classList.remove("primary");
    arenaMedium.classList.remove("primary");
    arenaLarge.classList.remove("primary");
    arenaAuto.classList.remove("primary");
    if(mode==="small") arenaSmall.classList.add("primary");
    else if(mode==="medium") arenaMedium.classList.add("primary");
    else if(mode==="large") arenaLarge.classList.add("primary");
    else arenaAuto.classList.add("primary");
  }

  function resetToMenu(){
    myId=null; myMode="menu";
    roomId=null; hostId=null; roomState="menu"; config=null;
    skillDefs=[]; selectedSkills=[]; lobbyPlayers=[]; canStart=false;
    snaps=[]; fx=[]; arena={side:1800}; obstacles=[]; lastMapHash="";
    setScreen("main");
  }

  /* ================== SOCKET ================== */
  socket.on("connect", () => netEl.textContent = "online");
  socket.on("disconnect", () => netEl.textContent = "offline");

  socket.on("rooms:list", ({ rooms }) => renderRooms(rooms || []));
  socket.on("room:error", (e) => showToast(e.code || "ERR"));

  socket.on("room:joined", (payload) => {
    myId = payload.yourId;
    myMode = payload.yourMode || "lobby";
    roomId = payload.roomId;
    hostId = payload.hostId;
    roomState = payload.state === "lobby" ? "lobby" : "inGame";
    config = payload.config;
    skillDefs = payload.skillDefs || [];
    lobbyPlayers = payload.players || [];
    selectedSkills = (lobbyPlayers.find(p=>p.id===myId)?.skills) || [];

    roomIdEl.textContent = roomId;

    const params = new URLSearchParams(location.search);
    params.set("room", roomId);
    history.replaceState({}, "", `${location.pathname}?${params.toString()}`);

    if(payload.state === "lobby" || myMode === "waiting"){
      setScreen("lobby");
      renderLobby();
    } else {
      setScreen("game");
      renderSkillbar();
    }
  });

  socket.on("room:update", (u) => {
    hostId = u.hostId;
    canStart = !!u.canStart;
    roomState = u.state || roomState;
    config = u.config || config;
    lobbyPlayers = u.players || lobbyPlayers;
    myMode = (lobbyPlayers.find(p=>p.id===myId)?.mode) || myMode;

    btnStart.disabled = !(myId === hostId && canStart);

    if(roomState === "lobby" || myMode === "waiting"){
      setScreen("lobby");
      renderLobby();
    } else {
      setScreen("game");
    }
  });

  socket.on("game:map", ({ arena: a, obstacles: obs, config: c }) => {
    arena = a || arena;
    obstacles = obs || obstacles;
    config = c || config;
  });

  socket.on("game:countdown", ({ startAtMs, sequence, stepMs }) => {
    setScreen("game");
    roomState = "countdown";
    runCountdown(startAtMs, sequence || ["3","2","1","GO!"], stepMs || 1000);
    audio.beep();
  });

  socket.on("game:start", () => { roomState = "inGame"; audio.start(); });

  socket.on("game:end", ({ winnerId }) => {
    roomState = "postGame";
    if(winnerId) showToast(`Winner: ${nameOf(winnerId)}`, 2200);
    else showToast("No winner", 1600);
  });

  socket.on("game:snapshot", (snap) => {
    if (snap.arena) arena = snap.arena;
    if (snap.obstacles) {
      const h = JSON.stringify(snap.obstacles).length + "|" + (snap.arena?.side||"");
      if (h !== lastMapHash) { obstacles = snap.obstacles; lastMapHash = h; }
    }
    myMode = snap.youMode || myMode;
    spectateTargetId = snap.spectateTargetId || spectateTargetId;

    snaps.push(snap);
    while (snaps.length > 3) snaps.shift();

    const me = (snap.players || []).find(p => p.id === myId);
    if (me && me.buffs) {
      updateHud(me.hp ?? 0, 90, me.buffs);

      // re-appear fade-in
      const now = performance.now();
      if (lastInvis && !me.buffs.invis) fadeInUntil = now + 180;
      lastInvis = !!me.buffs.invis;
    }
  });

  socket.on("fx", ({ fx: arr }) => {
    if(!Array.isArray(arr)) return;
    const now = performance.now();
    for(const f of arr) fx.push({ ...f, _t0: now });
  });

  socket.on("skill:cd", ({ skillId, readyAt }) => cdReadyAt.set(skillId, readyAt));
  socket.on("spectate:target", ({ targetId }) => { spectateTargetId = targetId; });

  socket.on("player:died", ({ id }) => { if(id === myId) showToast("You died", 1200); });

  /* ================== ROOMS LIST UI ================== */
  function renderRooms(rooms){
    roomsEl.innerHTML = "";
    if(rooms.length === 0){
      roomsEl.innerHTML = `<div class="room"><div class="left"><div><b>No rooms</b></div><div class="meta">Create one</div></div></div>`;
      return;
    }
    for(const r of rooms){
      const div = document.createElement("div");
      div.className = "room";
      const left = document.createElement("div");
      left.className = "left";
      left.innerHTML = `<div><b>${r.roomId}</b> <span class="meta">Host: ${escapeHtml(r.hostNick||"")}</span></div>
                        <div class="meta">${r.players}/${r.maxPlayers} • Col:${r.collisionOn?"On":"Off"} • Obs:${r.obstacleCount} • ${r.arenaLabel}</div>`;
      const right = document.createElement("div");
      right.className = "right";
      const btn = document.createElement("button");
      btn.className = "btn mini primary";
      btn.textContent = "Join";
      btn.onclick = () => {
        audio.click();
        roomcodeEl.value = r.roomId;
        socket.emit("room:join", { roomId: r.roomId, nick: nickEl.value.trim() });
      };
      right.appendChild(btn);
      div.appendChild(left);
      div.appendChild(right);
      roomsEl.appendChild(div);
    }
  }

  /* ================== LOBBY UI ================== */
  let holdTimer = null;
  function renderLobby(){
    if(!roomId) return;

    const isHost = (myId === hostId);
    toggleCollision.disabled = !isHost;
    obsMinus.disabled = !isHost;
    obsPlus.disabled = !isHost;
    arenaSmall.disabled = !isHost;
    arenaMedium.disabled = !isHost;
    arenaLarge.disabled = !isHost;
    arenaAuto.disabled = !isHost;

    toggleCollision.textContent = (config?.collisionOn) ? "ON" : "OFF";
    obsCountEl.textContent = String(config?.obstacleCount ?? 0);
    if(config?.arenaMode === "auto") setArenaButtons("auto");
    else setArenaButtons(config?.arenaPreset || "medium");

    btnStart.disabled = !(isHost && canStart);

    const me = lobbyPlayers.find(p=>p.id===myId);
    if(roomState !== "lobby" && myMode === "waiting"){
      const readyTxt = me?.ready ? "✓ Ready for Next Round" : "Not ready for next round";
      lobbyNoteEl.textContent = `Match ongoing. You are WAITING. ${readyTxt}`;
    } else lobbyNoteEl.textContent = "";

    playersEl.innerHTML = "";
    for(const p of lobbyPlayers){
      const row = document.createElement("div");
      row.className = "playerRow";

      const left = document.createElement("div");
      left.className = "playerLeft";

      const ready = p.ready ? "✓" : " ";
      const nm = `${ready} ${p.nick}`;
      const skillsTxt = (p.skills && p.skills.length) ? p.skills.map(id=>skillName(id)).join(" / ") : "—";

      left.innerHTML = `<div class="playerName">${escapeHtml(nm)}</div>
                        <div class="playerSkills">${escapeHtml(skillsTxt)}</div>`;

      const badges = document.createElement("div");
      badges.className = "badges";
      if(p.host) badges.innerHTML += `<div class="badge host">HOST</div>`;
      if(p.mode === "waiting") badges.innerHTML += `<div class="badge wait">WAITING</div>`;
      if(p.mode === "waiting" && p.ready) badges.innerHTML += `<div class="badge next">NEXT ✓</div>`;

      row.appendChild(left);
      row.appendChild(badges);
      playersEl.appendChild(row);
    }

    skillsEl.innerHTML = "";
    if(roomState === "lobby"){
      for(const def of skillDefs){
        const card = document.createElement("div");
        card.className = "skillCard" + (selectedSkills.includes(def.id) ? " selected" : "");
        card.innerHTML = `<div class="skillName">${escapeHtml(def.name)}</div><div class="skillCd">CD: ${Math.round(def.cdMs/1000)}s</div>`;

        card.onpointerdown = (ev) => {
          ev.preventDefault();
          audio.click();
          const id = def.id;

          if(selectedSkills.includes(id)){
            selectedSkills = selectedSkills.filter(x => x !== id);
          } else {
            if(selectedSkills.length >= 3) return;
            selectedSkills = [...selectedSkills, id];
          }

          socket.emit("lobby:pickSkills", { skills: selectedSkills });
          renderLobby();

          clearTimeout(holdTimer);
          holdTimer = setTimeout(() => {
            showTip(def.desc, ev.clientX, ev.clientY);
          }, 360);
        };
        card.onpointerup = () => { clearTimeout(holdTimer); hideTip(); };
        card.onpointerleave = () => { clearTimeout(holdTimer); hideTip(); };

        skillsEl.appendChild(card);
      }
    } else {
      const msg = document.createElement("div");
      msg.className = "note";
      msg.textContent = "Skill pick locked (match ongoing)";
      skillsEl.appendChild(msg);
    }
  }

  function showTip(text, x, y){
    tipEl.textContent = text;
    tipEl.style.left = Math.min(window.innerWidth - 380, x + 12) + "px";
    tipEl.style.top = Math.min(window.innerHeight - 120, y + 12) + "px";
    tipEl.classList.remove("hidden");
  }
  function hideTip(){ tipEl.classList.add("hidden"); }

  /* ================== HUD ================== */
  function updateHud(hp, max, buffs){
    const ratio = Math.max(0, Math.min(1, hp / max));
    hpFill.style.width = (ratio * 100) + "%";
    hpText.textContent = `${Math.max(0, Math.floor(hp))}/${max}`;
    renderBuffs(buffs);
    renderSkillbar();
  }

  function renderBuffs(b){
    const items = [
      ["H", b.invis, "Hide"],
      ["S", b.shield, "Shield"],
      ["T", b.stasis, "Stasis"],
      ["+", b.speed, "Speed"],
    ];
    buffsEl.innerHTML = "";
    for(const [ch,on,title] of items){
      const d = document.createElement("div");
      d.className = "buff" + (on ? " on" : "");
      d.title = title;
      d.textContent = ch;
      buffsEl.appendChild(d);
    }
  }

  function renderSkillbar(){
    skillbarEl.innerHTML = "";
    const me = lobbyPlayers.find(p=>p.id===myId);
    const skills = (me && me.skills && me.skills.length) ? me.skills : selectedSkills;
    for(let i=0;i<3;i++){
      const id = skills[i];
      const def = skillDefs.find(s=>s.id===id);
      const name = def ? def.name : "—";
      const slot = document.createElement("div");
      slot.className = "skillSlot";
      slot.innerHTML = `<div class="k">${i+1}</div><div class="n">${escapeHtml(name)}</div><div class="cd"></div>`;

      if(def){
        const readyAt = cdReadyAt.get(def.id) || 0;
        const now = Date.now();
        const left = Math.max(0, readyAt - now);
        if(left > 0){
          slot.classList.add("oncd");
          slot.querySelector(".cd").textContent = (left/1000).toFixed(1);
        }
      }
      skillbarEl.appendChild(slot);
    }
  }

  /* ================== COUNTDOWN ================== */
  function runCountdown(startAtMs, seq, stepMs){
    countdownEl.classList.remove("hidden");
    countdownEl.innerHTML = `<div class="big">3</div>`;
    const tick = () => {
      const now = Date.now();
      const t = now - startAtMs;
      if (t < 0) { requestAnimationFrame(tick); return; }
      const idx = Math.floor(t / stepMs);
      if (idx >= 0 && idx < seq.length) {
        countdownEl.innerHTML = `<div class="big">${seq[idx]}</div>`;
      }
      if (idx >= seq.length) {
        countdownEl.classList.add("hidden");
        return;
      }
      requestAnimationFrame(tick);
    };
    requestAnimationFrame(tick);
  }

  /* ================== INPUT ================== */
  window.addEventListener("keydown", (e) => {
    if (e.repeat) return;
    const k = e.key.toLowerCase();
    if (k === "w" || e.key === "ArrowUp") keys.up = true;
    if (k === "s" || e.key === "ArrowDown") keys.down = true;
    if (k === "a" || e.key === "ArrowLeft") keys.left = true;
    if (k === "d" || e.key === "ArrowRight") keys.right = true;

    if (roomState === "inGame" && myMode === "playing") {
      if (k === "1") { socket.emit("skill:cast", { slot: 0 }); audio.click(); }
      if (k === "2") { socket.emit("skill:cast", { slot: 1 }); audio.click(); }
      if (k === "3") { socket.emit("skill:cast", { slot: 2 }); audio.click(); }
    }

    if (myMode === "spectating") {
      if (e.key === "ArrowRight") socket.emit("spectate:next");
      if (e.key === "ArrowLeft") socket.emit("spectate:prev");
    }
  });

  window.addEventListener("keyup", (e) => {
    const k = e.key.toLowerCase();
    if (k === "w" || e.key === "ArrowUp") keys.up = false;
    if (k === "s" || e.key === "ArrowDown") keys.down = false;
    if (k === "a" || e.key === "ArrowLeft") keys.left = false;
    if (k === "d" || e.key === "ArrowRight") keys.right = false;
  });

  window.addEventListener("mousemove", (e) => {
    mouse.x = e.clientX;
    mouse.y = e.clientY;
    mouse.has = true;
    mouse.lastAt = performance.now();
  });

  function computeInput(){
    const now = performance.now();
    const useMouse = mouse.has && (now - mouse.lastAt < 1000);
    let ax=0, ay=0;

    if(useMouse){
      const cx = window.innerWidth / 2;
      const cy = window.innerHeight / 2;
      ax = mouse.x - cx;
      ay = mouse.y - cy;
      const len = Math.hypot(ax, ay);
      if (len > 8) { ax /= len; ay /= len; } else { ax = 0; ay = 0; }
    } else {
      ax = (keys.right ? 1 : 0) - (keys.left ? 1 : 0);
      ay = (keys.down ? 1 : 0) - (keys.up ? 1 : 0);
      const len = Math.hypot(ax, ay);
      if (len > 1e-6) { ax /= len; ay /= len; }
    }
    return { ax, ay };
  }

  function sendInputIfNeeded(){
    if (!myId || myMode !== "playing") return;
    if (roomState !== "countdown" && roomState !== "inGame") return;
    const now = performance.now();
    if (now - lastInputSentAt < INPUT_SEND_MS) return;
    lastInputSentAt = now;
    const v = computeInput();
    inputSeq++;
    socket.emit("input", { seq: inputSeq, ax: v.ax, ay: v.ay });
  }

  /* ================== RENDER LOOP ================== */
  function loop(){
    sendInputIfNeeded();
    render();
    requestAnimationFrame(loop);
  }
  requestAnimationFrame(loop);

  function render(){
    const w = window.innerWidth, h = window.innerHeight;
    ctx.clearRect(0,0,w,h);
    drawBackground(w,h);
    const view = interpolateView();
    const cam = computeCamera(view);
    const zoom = 1.0;

    drawArena(view, cam, zoom, w, h);
    drawObstacles(view, cam, zoom);
    drawDecoys(view, cam, zoom);
    drawPlayers(view, cam, zoom);
    drawVortex(view, cam, zoom);
    drawFx(cam, zoom);
  }

  function interpolateView(){
    if (snaps.length === 0) return { players:[], decoys:[], vortex:null, arena, obstacles };
    if (snaps.length === 1) return snaps[0];
    const a = snaps[snaps.length - 2];
    const b = snaps[snaps.length - 1];
    const now = Date.now();
    const span = Math.max(1, b.t - a.t);
    const t = Math.max(0, Math.min(1, (now - b.t + 60) / span));
    const map = new Map();
    for (const p of a.players || []) map.set(p.id, { a:p, b:null });
    for (const p of b.players || []) {
      const m = map.get(p.id);
      if (m) m.b = p;
      else map.set(p.id, { a:null, b:p });
    }
    const players = [];
    for (const [id, pair] of map.entries()) {
      const pa = pair.a, pb = pair.b;
      if (!pa) { players.push(pb); continue; }
      if (!pb) { players.push(pa); continue; }
      players.push({ ...pb, x: lerp(pa.x, pb.x, t), y: lerp(pa.y, pb.y, t), hp: pb.hp, buffs: pb.buffs });
    }
    const decoys = (b.decoys || []).map(d => d);
    const vortex = b.vortex ? { ...b.vortex } : null;
    return { ...b, players, decoys, vortex, arena: b.arena || arena, obstacles: b.obstacles || obstacles };
  }

  function computeCamera(view){
    let target = null;
    if (myMode === "playing") target = (view.players||[]).find(p=>p.id===myId) || null;
    else if (myMode === "spectating" && spectateTargetId) target = (view.players||[]).find(p=>p.id===spectateTargetId) || null;
    const x = target ? target.x : 0;
    const y = target ? target.y : 0;
    return { x, y };
  }

  function drawBackground(w,h){
    const g = ctx.createRadialGradient(w/2,h/2, 80, w/2,h/2, Math.max(w,h)*0.65);
    g.addColorStop(0, "rgba(0,0,0,0.0)");
    g.addColorStop(1, "rgba(0,0,0,0.55)");
    ctx.fillStyle = "#050711";
    ctx.fillRect(0,0,w,h);
    ctx.fillStyle = g;
    ctx.fillRect(0,0,w,h);

    ctx.globalAlpha = 0.15;
    ctx.strokeStyle = "rgba(255,255,255,0.12)";
    const step = 60;
    ctx.beginPath();
    for(let x=0;x<=w;x+=step){ ctx.moveTo(x,0); ctx.lineTo(x,h); }
    for(let y=0;y<=h;y+=step){ ctx.moveTo(0,y); ctx.lineTo(w,y); }
    ctx.stroke();
    ctx.globalAlpha = 1;
  }

  function worldToScreen(wx, wy, cam, zoom){
    const sx = (wx - cam.x) * zoom + window.innerWidth/2;
    const sy = (wy - cam.y) * zoom + window.innerHeight/2;
    return { x:sx, y:sy };
  }

  function drawArena(view, cam, zoom, w, h){
    const side = (view.arena?.side) || 1800;
    const half = side/2;
    const tl = worldToScreen(-half, -half, cam, zoom);
    const br = worldToScreen(half, half, cam, zoom);
    ctx.strokeStyle = "rgba(177,92,255,0.55)";
    ctx.lineWidth = 2;
    ctx.shadowColor = "rgba(177,92,255,0.35)";
    ctx.shadowBlur = 12;
    ctx.strokeRect(tl.x, tl.y, br.x - tl.x, br.y - tl.y);
    ctx.shadowBlur = 0;
  }

  function drawObstacles(view, cam, zoom){
    const obs = view.obstacles || obstacles;
    for(const o of obs){
      const p = worldToScreen(o.x, o.y, cam, zoom);
      ctx.save();
      ctx.translate(p.x, p.y);
      ctx.rotate((o.angle||0) * Math.PI / 180);
      ctx.fillStyle = "rgba(0,0,0,0.22)";
      ctx.strokeStyle = "rgba(255,255,255,0.16)";
      ctx.lineWidth = 2;
      ctx.shadowColor = "rgba(255,255,255,0.10)";
      ctx.shadowBlur = 10;
      ctx.beginPath();
      ctx.rect(-o.w/2, -o.h/2, o.w, o.h);
      ctx.fill();
      ctx.stroke();
      ctx.restore();
    }
  }

  function drawPlayers(view, cam, zoom){
    const players = view.players || [];
    for(const p of players){
      if (p.mode !== "playing") continue;
      const isMe = p.id === myId;
      const pos = worldToScreen(p.x, p.y, cam, zoom);
      const r = 18;

      let alpha = 1;
      if(isMe && p.buffs && p.buffs.invis) alpha = 0.28;

      // re-appear fade-in
      if (isMe && fadeInUntil > performance.now()) {
        const t = 1 - (fadeInUntil - performance.now()) / 180;
        alpha = Math.max(alpha, Math.min(1, t));
      }

      ctx.globalAlpha = alpha;

      ctx.beginPath();
      ctx.fillStyle = p.color || "#00d2d3";
      ctx.arc(pos.x, pos.y, r, 0, Math.PI*2);
      ctx.fill();

      const grad = ctx.createRadialGradient(pos.x - r*0.3, pos.y - r*0.3, 2, pos.x, pos.y, r);
      grad.addColorStop(0, "rgba(255,255,255,0.55)");
      grad.addColorStop(1, "rgba(255,255,255,0.0)");
      ctx.fillStyle = grad;
      ctx.beginPath(); ctx.arc(pos.x, pos.y, r, 0, Math.PI*2); ctx.fill();

      ctx.lineWidth = 2;
      ctx.strokeStyle = "rgba(255,255,255,0.18)";
      ctx.beginPath(); ctx.arc(pos.x, pos.y, r, 0, Math.PI*2); ctx.stroke();

      ctx.globalAlpha = 1;
      drawNameHp(p, pos.x, pos.y - r - 18, 70, 6);
    }
    ctx.globalAlpha = 1;
  }

  function drawNameHp(p, x, y, w, h){
    ctx.font = "900 12px ui-sans-serif, system-ui";
    ctx.fillStyle = "rgba(255,255,255,0.92)";
    ctx.textAlign = "center";
    ctx.fillText(p.nick || "", x, y);

    const max = 90;
    const hp = Math.max(0, Math.min(max, p.hp || 0));
    const ratio = hp / max;
    const bx = x - w/2;
    const by = y + 6;

    ctx.fillStyle = "rgba(0,0,0,0.35)";
    roundRect(bx, by, w, h, 999);
    ctx.fill();

    ctx.fillStyle = "rgba(177,92,255,0.55)";
    roundRect(bx, by, w*ratio, h, 999);
    ctx.fill();
  }

  function drawDecoys(view, cam, zoom){
    const ds = view.decoys || [];
    for(const d of ds){
      const pos = worldToScreen(d.x, d.y, cam, zoom);
      ctx.beginPath();
      ctx.fillStyle = "rgba(255,255,255,0.12)";
      ctx.arc(pos.x, pos.y, d.r || 10, 0, Math.PI*2);
      ctx.fill();
      ctx.lineWidth = 2;
      ctx.strokeStyle = "rgba(255,255,255,0.20)";
      ctx.stroke();
    }
  }

  function drawVortex(view, cam, zoom){
    const v = view.vortex;
    if(!v) return;
    const pos = worldToScreen(v.x, v.y, cam, zoom);
    const r = v.r || 30;
    const t = performance.now() * 0.006;

    const baseCol = v.buffed ? "rgba(0,210,211,0.95)" : "rgba(177,92,255,0.95)";
    const glowCol = v.buffed ? "rgba(0,210,211,0.35)" : "rgba(177,92,255,0.35)";

    ctx.save();
    ctx.translate(pos.x, pos.y);
    ctx.rotate(t);
    ctx.shadowColor = glowCol;
    ctx.shadowBlur = 26;

    ctx.strokeStyle = baseCol;
    ctx.lineWidth = 5;
    ctx.beginPath();
    ctx.arc(0, 0, r, 0, Math.PI*2);
    ctx.stroke();

    ctx.shadowBlur = 10;
    ctx.strokeStyle = "rgba(255,255,255,0.10)";
    ctx.lineWidth = 3;
    ctx.beginPath();
    ctx.arc(0, 0, r-8, 0, Math.PI*2);
    ctx.stroke();

    ctx.shadowBlur = 0;
    ctx.strokeStyle = baseCol;
    ctx.lineWidth = 2;
    for(let i=0;i<8;i++){
      const a = t + i*(Math.PI*2/8);
      const x1 = Math.cos(a) * (r-2);
      const y1 = Math.sin(a) * (r-2);
      const x2 = Math.cos(a + 0.2) * (r+10);
      const y2 = Math.sin(a + 0.2) * (r+10);
      ctx.beginPath();
      ctx.moveTo(x1,y1);
      ctx.lineTo(x2,y2);
      ctx.stroke();
    }

    if (v.huntScalar && v.huntScalar > 1.01) {
      ctx.globalAlpha = 0.85;
      ctx.fillStyle = "rgba(255,255,255,0.08)";
      ctx.font = "900 11px ui-sans-serif";
      ctx.textAlign = "center";
      ctx.fillText(`x${v.huntScalar.toFixed(1)}`, 0, r + 22);
      ctx.globalAlpha = 1;
    }

    ctx.restore();
  }

  function drawFx(cam, zoom){
    const now = performance.now();
    fx = fx.filter(f => now - f._t0 < (f.ttlMs || 500));

    for(const f of fx){
      const age = now - f._t0;
      const t = 1 - (age / (f.ttlMs || 500));
      if (f.type === "mark") {
        const p = worldToScreen(f.x, f.y, cam, zoom);
        ctx.globalAlpha = Math.max(0, t);
        ctx.fillStyle = f.color || "rgba(255,255,255,0.9)";
        ctx.font = "1000 28px ui-sans-serif";
        ctx.textAlign = "center";
        ctx.fillText(f.kind === "question" ? "?" : "!", p.x, p.y - 8);
        ctx.globalAlpha = 1;
      } else if (f.type === "pulse") {
        const p = worldToScreen(f.x, f.y, cam, zoom);
        const r = (f.r || 120) * (1 + (1-t)*0.15);
        ctx.globalAlpha = 0.35 * t;
        ctx.strokeStyle = "rgba(177,92,255,0.75)";
        ctx.lineWidth = 3;
        ctx.beginPath();
        ctx.arc(p.x, p.y, r, 0, Math.PI*2);
        ctx.stroke();
        ctx.globalAlpha = 1;
      } else if (f.type === "swap") {
        ctx.globalAlpha = 0.45 * t;
        ctx.strokeStyle = "rgba(177,92,255,0.85)";
        ctx.lineWidth = 3;
        const a = worldToScreen(f.a.x, f.a.y, cam, zoom);
        const b = worldToScreen(f.b.x, f.b.y, cam, zoom);
        ctx.beginPath(); ctx.moveTo(a.x,a.y); ctx.lineTo(b.x,b.y); ctx.stroke();
        ctx.globalAlpha = 1;
      } else if (f.type === "hit" && f.kind === "obstacle") {
        const p = resolvePlayerPos(f.id);
        if (p) {
          const s = worldToScreen(p.x, p.y, cam, zoom);
          ctx.globalAlpha = 0.35 * t;
          ctx.fillStyle = "rgba(255,107,107,0.9)";
          ctx.beginPath(); ctx.arc(s.x, s.y, 26*(1-t*0.4), 0, Math.PI*2); ctx.fill();
          ctx.globalAlpha = 1;
        }
      } else if (f.type === "vortexHit") {
        if (!f.blocked) audio.hit();
        else audio.hitSoft();
      } else if (f.type === "sound" && f.kind === "reveal_global") {
        audio.reveal();
      }
    }
    ctx.globalAlpha = 1;
  }

  function resolvePlayerPos(id){
    if (snaps.length === 0) return null;
    const s = snaps[snaps.length-1];
    return (s.players||[]).find(p=>p.id===id) || null;
  }

  function roundRect(x,y,w,h,r){
    ctx.beginPath();
    ctx.moveTo(x+r, y);
    ctx.arcTo(x+w, y, x+w, y+h, r);
    ctx.arcTo(x+w, y+h, x, y+h, r);
    ctx.arcTo(x, y+h, x, y, r);
    ctx.arcTo(x, y, x+w, y, r);
    ctx.closePath();
  }

  function lerp(a,b,t){ return a + (b-a)*t; }
  function escapeHtml(s){ return String(s).replace(/[&<>"']/g, m => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[m])); }

  function skillName(id){
    const d = skillDefs.find(x=>x.id===id);
    return d ? d.name : "—";
  }
  function nameOf(id){
    const p = lobbyPlayers.find(x=>x.id===id);
    return p ? p.nick : id;
  }

  /* ================== AUDIO ================== */
  function makeAudio(){
    const ac = new (window.AudioContext || window.webkitAudioContext)();
    let isMuted = false;
    function beep(freq, dur, gain=0.05){
      if(isMuted) return;
      const o = ac.createOscillator();
      const g = ac.createGain();
      o.type = "sine";
      o.frequency.value = freq;
      g.gain.value = gain;
      o.connect(g); g.connect(ac.destination);
      o.start();
      o.stop(ac.currentTime + dur);
    }
    return {
      setMuted(v){ isMuted = !!v; },
      click(){ beep(440, 0.035, 0.03); },
      beep(){ beep(880, 0.07, 0.04); },
      start(){ beep(660, 0.09, 0.05); },
      reveal(){ beep(520, 0.12, 0.05); },
      hit(){ beep(140, 0.08, 0.06); },
      hitSoft(){ beep(220, 0.06, 0.03); },
    };
  }
})();
""").strip() + "\n"

admin_html_content = textwrap.dedent(r"""
<!doctype html>
<html lang="tr">
<head>
  <meta charset="utf-8"/>
  <meta name="viewport" content="width=device-width,initial-scale=1"/>
  <title>Vortex Run Admin</title>
  <link rel="stylesheet" href="/style.css"/>
  <style>
    body{padding:26px}
    .wrap{max-width:1100px;margin:0 auto;display:flex;flex-direction:column;gap:16px}
    .grid{display:grid;grid-template-columns: 1fr 1fr; gap:16px}
    .field{display:flex;align-items:center;justify-content:space-between;gap:10px;margin:8px 0}
    .field label{color:var(--muted);font-weight:900;font-size:12px}
    .field input{width:140px}
    .smallnote{color:var(--muted);font-size:12px}
    .pending{border:1px solid rgba(177,92,255,0.6); border-radius:12px; padding:10px 12px; background:rgba(0,0,0,0.18)}
    table{width:100%;border-collapse:collapse}
    th,td{border-bottom:1px solid rgba(255,255,255,0.10);padding:10px 8px;text-align:left;font-size:12px}
    th{color:var(--muted)}
  </style>
</head>
<body>
  <div class="wrap">
    <div class="panel">
      <div class="panel-head">
        <div class="panel-title">Admin Panel</div>
        <div class="panel-sub">Apply = Immediate + Pending (next round)</div>
      </div>
      <div class="row">
        <button id="btn-refresh" class="btn mini">Refresh</button>
        <button id="btn-apply" class="btn mini primary">Apply</button>
        <div class="sep"></div>
        <div id="status" class="smallnote"></div>
      </div>
    </div>

    <div class="grid">
      <div class="panel">
        <div class="panel-head">
          <div class="panel-title">Immediate (live)</div>
          <div class="panel-sub">Sim parametreleri anında etkiler</div>
        </div>
        <div id="immediate"></div>
      </div>

      <div class="panel">
        <div class="panel-head">
          <div class="panel-title">Next Round (pending)</div>
          <div class="panel-sub">Maç bitince / next countdown</div>
        </div>
        <div class="pending">
          <div id="pendingText" class="smallnote"></div>
        </div>
        <div id="structural"></div>
      </div>
    </div>

    <div class="panel">
      <div class="panel-head">
        <div class="panel-title">Rooms</div>
        <div class="panel-sub">Durum + config</div>
      </div>
      <div id="rooms"></div>
    </div>
  </div>

  <script src="/admin.js"></script>
</body>
</html>
""").strip() + "\n"

admin_js_content = textwrap.dedent(r"""
(() => {
  const key = location.pathname.split("/").pop();
  const statusEl = document.getElementById("status");
  const immediateEl = document.getElementById("immediate");
  const structuralEl = document.getElementById("structural");
  const pendingTextEl = document.getElementById("pendingText");
  const roomsEl = document.getElementById("rooms");

  document.getElementById("btn-refresh").onclick = () => load();
  document.getElementById("btn-apply").onclick = () => apply();

  let state = null;

  async function load(){
    status("loading...");
    const res = await fetch(`/api/admin/state?key=${encodeURIComponent(key)}`);
    if(!res.ok){ status("bad_key"); return; }
    state = await res.json();
    render();
    status("ok");
  }

  function status(t){ statusEl.textContent = t; }

  function render(){
    immediateEl.innerHTML = "";
    structuralEl.innerHTML = "";

    for(const k of Object.keys(state.GLOBAL)){
      immediateEl.appendChild(fieldNumber(k, k, state.GLOBAL[k]));
    }

    for(const k of Object.keys(state.STRUCTURAL_DEFAULTS)){
      const cur = (state.STRUCTURAL_DEFAULTS||{})[k];
      if(typeof cur === "boolean"){
        structuralEl.appendChild(fieldBool(k, k, cur));
      } else {
        structuralEl.appendChild(fieldText(k, k, cur));
      }
    }

    pendingTextEl.textContent = `Pending (next round) v=${state.pendingStructural.version} patch=${JSON.stringify(state.pendingStructural.patch)}`;
    roomsEl.innerHTML = renderRoomsTable(state.rooms || []);
  }

  function fieldNumber(keyName, label, val){
    const wrap = document.createElement("div");
    wrap.className = "field";
    wrap.innerHTML = `<label>${label}</label>`;
    const input = document.createElement("input");
    input.className = "input";
    input.type = "number";
    input.step = "any";
    input.value = (val ?? "");
    input.dataset.key = keyName;
    wrap.appendChild(input);
    return wrap;
  }
  function fieldText(keyName, label, val){
    const wrap = document.createElement("div");
    wrap.className = "field";
    wrap.innerHTML = `<label>${label}</label>`;
    const input = document.createElement("input");
    input.className = "input";
    input.type = "text";
    input.value = (val ?? "");
    input.dataset.key = keyName;
    wrap.appendChild(input);
    return wrap;
  }
  function fieldBool(keyName, label, val){
    const wrap = document.createElement("div");
    wrap.className = "field";
    wrap.innerHTML = `<label>${label}</label>`;
    const input = document.createElement("input");
    input.type = "checkbox";
    input.checked = !!val;
    input.dataset.key = keyName;
    wrap.appendChild(input);
    return wrap;
  }

  async function apply(){
    if(!state) return;
    const patch = {};
    for(const el of document.querySelectorAll("input[data-key]")){
      const k = el.dataset.key;
      if(el.type === "checkbox") patch[k] = el.checked;
      else if(el.type === "number") patch[k] = Number(el.value);
      else patch[k] = String(el.value).trim();
    }

    status("applying...");
    const res = await fetch(`/api/admin/apply?key=${encodeURIComponent(key)}`, {
      method: "POST",
      headers: { "content-type":"application/json" },
      body: JSON.stringify(patch),
    });
    if(!res.ok){ status("apply_failed"); return; }
    const out = await res.json();
    status(`applied: immediate=${Object.keys(out.immediateApplied||{}).length}, pendingV=${out.structuralVersion}`);
    await load();
  }

  function renderRoomsTable(rooms){
    if(!rooms.length) return `<div class="smallnote">No rooms</div>`;
    let html = `<table><thead><tr><th>ID</th><th>State</th><th>Players</th><th>Host</th><th>Config</th><th>StructVer</th></tr></thead><tbody>`;
    for(const r of rooms){
      html += `<tr>
        <td><b>${escapeHtml(r.id)}</b></td>
        <td>${escapeHtml(r.state)}</td>
        <td>${r.players}</td>
        <td>${escapeHtml(r.hostNick||"")}</td>
        <td>${escapeHtml(JSON.stringify(r.config))}</td>
        <td>${r.appliedStructuralVersion||0}</td>
      </tr>`;
    }
    html += `</tbody></table>`;
    return html;
  }

  function escapeHtml(s){
    return String(s).replace(/[&<>"']/g, m => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[m]));
  }

  load();
})();
""").strip() + "\n"

# ==========================================
# WRITE FILES
# ==========================================

def write_file(path, content):
    """Writes content to the specified path, creating directories if needed."""
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(content)
        print(f"[OK] Created: {path}")
    except Exception as e:
        print(f"[ERR] Failed to write {path}: {e}")

if __name__ == "__main__":
    print(f"--- Bootstrapping Vortex Run MVP in: {BASE_DIR} ---")

    # Define file mapping
    files = {
        BASE_DIR / "package.json": json.dumps(package_json_content, indent=2),
        BASE_DIR / "README.md": readme_content,
        BASE_DIR / "server.js": server_js_content,
        BASE_DIR / "skills.js": skills_js_content,
        
        PUBLIC_DIR / "index.html": index_html_content,
        PUBLIC_DIR / "style.css": style_css_content,
        PUBLIC_DIR / "client.js": client_js_content,
        PUBLIC_DIR / "admin.html": admin_html_content,
        PUBLIC_DIR / "admin.js": admin_js_content,
    }

    # Execute creation
    for file_path, file_content in files.items():
        write_file(file_path, file_content)

    print("\n--- DONE! ---")
    print(f"Project created at: {BASE_DIR.absolute()}")
    print("\nNext steps:")
    print(f"  1) cd {PROJECT_NAME}")
    print("  2) npm install")
    print("  3) npm start")
    print("\nEnjoy!")
