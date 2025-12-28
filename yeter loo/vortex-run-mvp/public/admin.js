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
