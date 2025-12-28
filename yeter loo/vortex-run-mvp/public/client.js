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
    
    // Clear & Reset
    ctx.clearRect(0,0,w,h);
    ctx.shadowBlur = 0; 
    ctx.shadowColor = 'transparent';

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
    ctx.save();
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
    ctx.restore();
  }

  function worldToScreen(wx, wy, cam, zoom){
    const sx = (wx - cam.x) * zoom + window.innerWidth/2;
    const sy = (wy - cam.y) * zoom + window.innerHeight/2;
    return { x:sx, y:sy };
  }

  function drawArena(view, cam, zoom, w, h){
    // Lobby'de arenayı çizme (büyük mor artifacti önler)
    if (roomState === "lobby") return;

    ctx.save();
    const side = (view.arena?.side) || 1800;
    const half = side/2;
    const tl = worldToScreen(-half, -half, cam, zoom);
    const br = worldToScreen(half, half, cam, zoom);
    ctx.strokeStyle = "rgba(177,92,255,0.55)";
    ctx.lineWidth = 2;
    ctx.shadowColor = "rgba(177,92,255,0.35)";
    ctx.shadowBlur = 12;
    ctx.strokeRect(tl.x, tl.y, br.x - tl.x, br.y - tl.y);
    ctx.restore();
  }

  function drawObstacles(view, cam, zoom){
    if (roomState === "lobby") return;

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

      if (isMe && fadeInUntil > performance.now()) {
        const t = 1 - (fadeInUntil - performance.now()) / 180;
        alpha = Math.max(alpha, Math.min(1, t));
      }

      ctx.save();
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

      ctx.restore();
      drawNameHp(p, pos.x, pos.y - r - 18, 70, 6);
    }
  }

  function drawNameHp(p, x, y, w, h){
    ctx.save();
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
    ctx.restore();
  }

  function drawDecoys(view, cam, zoom){
    const ds = view.decoys || [];
    for(const d of ds){
      const pos = worldToScreen(d.x, d.y, cam, zoom);
      ctx.save();
      ctx.beginPath();
      ctx.fillStyle = "rgba(255,255,255,0.12)";
      ctx.arc(pos.x, pos.y, d.r || 10, 0, Math.PI*2);
      ctx.fill();
      ctx.lineWidth = 2;
      ctx.strokeStyle = "rgba(255,255,255,0.20)";
      ctx.stroke();
      ctx.restore();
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
    }
    ctx.restore();
  }

  function drawFx(cam, zoom){
    const now = performance.now();
    fx = fx.filter(f => now - f._t0 < (f.ttlMs || 500));

    for(const f of fx){
      ctx.save();
      const age = now - f._t0;
      const t = 1 - (age / (f.ttlMs || 500));
      if (f.type === "mark") {
        const p = worldToScreen(f.x, f.y, cam, zoom);
        ctx.globalAlpha = Math.max(0, t);
        ctx.fillStyle = f.color || "rgba(255,255,255,0.9)";
        ctx.font = "1000 28px ui-sans-serif";
        ctx.textAlign = "center";
        ctx.fillText(f.kind === "question" ? "?" : "!", p.x, p.y - 8);
      } else if (f.type === "pulse") {
        const p = worldToScreen(f.x, f.y, cam, zoom);
        const r = (f.r || 120) * (1 + (1-t)*0.15);
        ctx.globalAlpha = 0.35 * t;
        ctx.strokeStyle = "rgba(177,92,255,0.75)";
        ctx.lineWidth = 3;
        ctx.beginPath();
        ctx.arc(p.x, p.y, r, 0, Math.PI*2);
        ctx.stroke();
      } else if (f.type === "swap") {
        ctx.globalAlpha = 0.45 * t;
        ctx.strokeStyle = "rgba(177,92,255,0.85)";
        ctx.lineWidth = 3;
        const a = worldToScreen(f.a.x, f.a.y, cam, zoom);
        const b = worldToScreen(f.b.x, f.b.y, cam, zoom);
        ctx.beginPath(); ctx.moveTo(a.x,a.y); ctx.lineTo(b.x,b.y); ctx.stroke();
      } else if (f.type === "hit" && f.kind === "obstacle") {
        const p = resolvePlayerPos(f.id);
        if (p) {
          const s = worldToScreen(p.x, p.y, cam, zoom);
          ctx.globalAlpha = 0.35 * t;
          ctx.fillStyle = "rgba(255,107,107,0.9)";
          ctx.beginPath(); ctx.arc(s.x, s.y, 26*(1-t*0.4), 0, Math.PI*2); ctx.fill();
        }
      } else if (f.type === "vortexHit") {
        if (!f.blocked) audio.hit();
        else audio.hitSoft();
      } else if (f.type === "sound" && f.kind === "reveal_global") {
        audio.reveal();
      }
      ctx.restore();
    }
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