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
