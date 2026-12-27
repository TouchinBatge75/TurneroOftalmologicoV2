"use strict";
(() => {
  const $ = id => document.getElementById(id);
  const ctx = JSON.parse($("contexto").textContent);
  const key = "turnero-emision:" + ctx.sede_id + ":" + ctx.operador_id;
  const query = "?sede_id=" + encodeURIComponent(ctx.sede_id);
  const states = {ESPERA:"En espera",LLAMADO:"Llamado",EN_ATENCION:"En atención",PAUSADO:"Pausado"};
  const labels = {llamar:"Llamar",iniciar:"Iniciar",omitir:"Omitir"};
  let options = [], pending = null, busy = false, receipt = false, storageOK = true, queueBusy = false;
  function message(text, error = false) {
    $("estado").textContent = text; $("estado").dataset.error = String(error);
  }
  function uuid() {
    const b = crypto.getRandomValues(new Uint8Array(16));
    b[6] = (b[6] & 15) | 64; b[8] = (b[8] & 63) | 128;
    const s = Array.from(b, n => n.toString(16).padStart(2,"0")).join("");
    return [s.slice(0,8),s.slice(8,12),s.slice(12,16),s.slice(16,20),s.slice(20)].join("-");
  }
  function store(value) {
    try {
      if (value) sessionStorage.setItem(key, JSON.stringify(value)); else sessionStorage.removeItem(key);
      pending = value; return true;
    } catch { storageOK = false; message("No se pudo conservar la solicitud. Emisión detenida.",true); return false; }
  }
  try {
    const saved = sessionStorage.getItem(key);
    if (saved) {
      pending = JSON.parse(saved);
      if (pending.sede_id !== ctx.sede_id || typeof pending.idempotencia !== "string" ||
          !Number.isInteger(pending.servicio_id) || !Number.isInteger(pending.area_id)) throw new Error();
    }
  } catch { storageOK = false; message("No se pudo recuperar la solicitud pendiente.",true); }
  async function request(url, payload) {
    const opts = {credentials:"same-origin",cache:"no-store"};
    if (payload !== undefined) {
      const csrf = await fetch("/csrf-token", opts);
      if (!csrf.ok) throw new Error("No se obtuvo token de seguridad.");
      const token = (await csrf.json()).csrf_token;
      if (typeof token !== "string") throw new Error("Token no disponible.");
      Object.assign(opts,{method:"POST",headers:{"Content-Type":"application/json","X-CSRFToken":token},body:JSON.stringify(payload)});
    }
    const res = await fetch(url,opts);
    let data;
    try { data = await res.json(); } catch { throw new Error("Respuesta no verificable."); }
    if (!res.ok || data.success !== true) {
      const e = new Error(typeof data.error === "string" ? data.error : "Solicitud rechazada: HTTP " + res.status);
      e.http = res.status; throw e;
    }
    return data;
  }
  function selected() { return options.find(x => x.servicio_id === Number($("servicio").value)); }
  function controls() {
    $("servicio").disabled = busy || Boolean(pending) || receipt || !ctx.puede_emitir || !storageOK;
    $("emitir").disabled = $("servicio").disabled || !selected();
    $("pendiente").hidden = !pending;
    $("reintentar").disabled = busy || !pending || !storageOK || !ctx.puede_emitir;
    $("salir").disabled = busy || Boolean(pending);
    if (!pending) $("descartar").hidden = true;
  }
  async function loadOptions() {
    if (!ctx.puede_emitir) { message("Tu operador no tiene permiso para emitir."); return; }
    try {
      const data = await request("/api/turnos/anonimos/opciones" + query);
      options = data.opciones; $("servicio").replaceChildren(new Option("Seleccionar servicio",""));
      for (const x of options) $("servicio").add(new Option(x.servicio,String(x.servicio_id)));
      if (pending) $("servicio").value = String(pending.servicio_id);
      $("destino").textContent = selected()?.area || "—";
      if (!options.length && !pending) message("No hay servicios internos disponibles.");
    } catch (e) { if (storageOK) message(e.message,true); }
    controls();
  }
  async function emit() {
    if (busy || !pending || !storageOK || !ctx.puede_emitir) return;
    busy = true; $("descartar").hidden = true; message("Confirmando emisión…"); controls();
    try {
      const data = await request("/api/turnos/anonimos",pending);
      if (typeof data.numero_publico !== "string" || !Number.isInteger(data.atencion_id) || data.sede_id !== ctx.sede_id) throw new Error("Respuesta no verificable.");
      if (!store(null)) return;
      receipt = true; $("recibo").hidden = false; $("numero").textContent = data.numero_publico;
      const opt = options.find(x => x.area_id === data.area_inicial_id);
      $("detalle-recibo").textContent = data.fecha_turno + " · " + (opt?.area || "Área " + data.area_inicial_id);
      message(data.repetido ? "Emisión anterior recuperada, sin duplicar turno." : "Turno confirmado.");
      await loadQueue();
    } catch (e) {
      message(e.message + " Conservamos la misma solicitud.",true);
      $("descartar").hidden = ![400,404,409].includes(e.http);
    } finally { busy = false; controls(); }
  }
  function cell(row,text) { const td = row.insertCell(); td.textContent = text; return td; }
  function actualizarMetricas(turnos) {
    const indicadores = {"stat-espera":"ESPERA","stat-llamados":"LLAMADO",
                         "stat-atencion":"EN_ATENCION","stat-pausados":"PAUSADO"};
    for (const [id, estado] of Object.entries(indicadores)) {
      $(id).textContent = turnos ? String(turnos.filter(t => t.estado === estado).length) : "—";
    }
  }
  async function loadQueue() {
    if (queueBusy) return;
    queueBusy = true;
    try {
      const data = await request("/api/turnos/anonimos/cola" + query);
      $("cola").replaceChildren(); $("cola-estado").textContent = data.turnos.length + " turnos activos";
      actualizarMetricas(data.turnos);
      for (const t of data.turnos) {
        const row = $("cola").insertRow();
        cell(row,t.numero_publico); cell(row,t.fecha_turno);
        const estado = row.insertCell();
        const badge = document.createElement("span");
        badge.className = "state-label"; badge.dataset.state = t.estado;
        badge.textContent = states[t.estado] || t.estado; estado.append(badge);
        const tools = row.insertCell();
        if (ctx.operacion) {
          const enlace=document.createElement("a");
          enlace.href="/operacion";enlace.textContent="Atender en panel";tools.append(enlace);
          continue;
        }
        for (const accion of t.acciones) {
          if (!Object.hasOwn(labels,accion) || !Number.isInteger(t.id)) continue;
          const b = document.createElement("button");
          b.type = "button"; b.className = "secondary"; b.textContent = labels[accion];
          b.addEventListener("click",async () => {
            if (b.disabled) return;
            for (const btn of tools.querySelectorAll("button")) btn.disabled = true;
            try { await request("/api/turnos/" + t.id + "/" + accion,{}); }
            catch(e) { message(e.message,true); }
            finally { await loadQueue(); }
          });
          tools.append(b);
        }
      }
    } catch(e) { $("cola-estado").textContent = "Cola no actualizada: " + e.message; $("cola").replaceChildren(); actualizarMetricas(null); }
    finally { queueBusy = false; }
  }
  $("servicio").addEventListener("change",() => { $("destino").textContent = selected()?.area || "—"; controls(); });
  $("emision").addEventListener("submit",e => {
    e.preventDefault(); const opt = selected();
    if (busy || pending || receipt || !opt || !storageOK || !ctx.puede_emitir) return;
    if (!store({sede_id:ctx.sede_id,servicio_id:opt.servicio_id,area_id:opt.area_id,idempotencia:uuid()})) return;
    emit();
  });
  $("reintentar").addEventListener("click",emit);
  $("descartar").addEventListener("click",() => {
    if (!busy && pending && !$("descartar").hidden && confirm("¿Descartar la solicitud rechazada? No se reintentará con esta clave.")) {
      if (store(null)) message("Solicitud descartada."); controls();
    }
  });
  $("otro").addEventListener("click",() => { receipt=false; $("recibo").hidden=true; $("servicio").value=""; $("destino").textContent="—"; message(""); controls(); });
  $("actualizar").addEventListener("click",loadQueue);
  $("salir").addEventListener("click",async () => {
    if (busy || pending) return;
    try { await request("/auth/logout",{}); location.assign("/login"); } catch(e) { message(e.message,true); }
  });
  controls(); loadOptions(); loadQueue(); setInterval(loadQueue,15000);
})();
