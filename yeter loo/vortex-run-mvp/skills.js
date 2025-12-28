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
