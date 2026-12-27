"use strict";
(()=>{
 const $=id=>document.getElementById(id),ctx=JSON.parse($("contexto").textContent),key="turnero-kiosco:"+ctx.sede_id+":"+ctx.operador_id;
 let pendiente=null,busy=false,operativo=true,opciones=[];
 function msg(m){$("estado").textContent=m;}
 function uuid(){const b=crypto.getRandomValues(new Uint8Array(16));b[6]=(b[6]&15)|64;b[8]=(b[8]&63)|128;const s=Array.from(b,n=>n.toString(16).padStart(2,"0")).join("");return [s.slice(0,8),s.slice(8,12),s.slice(12,16),s.slice(16,20),s.slice(20)].join("-");}
 function guardar(v){try{v?sessionStorage.setItem(key,JSON.stringify(v)):sessionStorage.removeItem(key);pendiente=v;return true;}catch(_){operativo=false;msg("Almacenamiento no disponible; emisión detenida.");return false;}}
 try{const v=sessionStorage.getItem(key);if(v){pendiente=JSON.parse(v);if(pendiente.sede_id!==ctx.sede_id)throw Error();}}catch(_){operativo=false;msg("No se pudo recuperar la solicitud anterior.");}
 async function api(url,data){
  const o={credentials:"same-origin",cache:"no-store"};
  if(data!==undefined){const t=await(await fetch("/csrf-token",o)).json();Object.assign(o,{method:"POST",headers:{"Content-Type":"application/json","X-CSRFToken":t.csrf_token},body:JSON.stringify(data)});}
  const r=await fetch(url,o),d=await r.json();if(!r.ok||!d.success){const e=Error(d.error||"Error de solicitud");e.status=r.status;throw e;}return d;
 }
 function controles(){for(const b of $("servicios").querySelectorAll("button"))b.disabled=busy||!!pendiente||!operativo||!$("recibo").hidden;$("reintentar").hidden=!pendiente;$("reintentar").disabled=busy||!operativo;$("salir").disabled=busy||!!pendiente;}
 async function emitir(){
  if(busy||!operativo||!pendiente)return;busy=true;controles();$("descartar").hidden=true;msg("Generando turno…");
  try{const d=await api("/api/turnos/anonimos",pendiente);if(!guardar(null))return;$("numero").textContent=d.numero_publico;$("destino").textContent=d.fecha_turno+" · "+(opciones.find(x=>x.area_id===d.area_inicial_id)?.area||"Área de atención");$("recibo").hidden=false;msg("Turno confirmado.");}
  catch(e){msg(e.message+"; se conserva la solicitud.");$("descartar").hidden=![400,404,409].includes(e.status);}finally{busy=false;controles();}
 }
 async function iniciar(){try{const d=await api("/api/turnos/anonimos/opciones?sede_id="+ctx.sede_id);opciones=d.opciones;for(const s of opciones){const b=document.createElement("button");b.className="primary";b.textContent=s.servicio;b.addEventListener("click",()=>{if(!busy&&!pendiente&&operativo&&guardar({sede_id:ctx.sede_id,servicio_id:s.servicio_id,area_id:s.area_id,idempotencia:uuid()}))emitir();});$("servicios").append(b);}if(!opciones.length)msg("No hay servicios disponibles.");}catch(e){msg(e.message);}controles();}
 $("reintentar").addEventListener("click",emitir);$("descartar").addEventListener("click",()=>{if(!busy&&confirm("¿Descartar solicitud rechazada?")&&guardar(null)){$("descartar").hidden=true;controles();}});
 $("imprimir").addEventListener("click",()=>window.print());$("nuevo").addEventListener("click",()=>{$("recibo").hidden=true;msg("");controles();});
 $("salir").addEventListener("click",async()=>{try{await api("/auth/logout",{});location.assign("/login");}catch(e){msg(e.message);}});
 iniciar();
})();
