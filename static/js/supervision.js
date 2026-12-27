"use strict";
(()=>{
 const $=id=>document.getElementById(id),hoy=new Intl.DateTimeFormat("en-CA",{timeZone:"America/Mexico_City",year:"numeric",month:"2-digit",day:"2-digit"}).formatToParts(new Date());
 const p=Object.fromEntries(hoy.map(x=>[x.type,x.value]));$("desde").value=$("hasta").value=[p.year,p.month,p.day].join("-");
 let seq=0,uid=0;
 async function cargar(otraSede=false){
   const n=++seq,q=new URLSearchParams({sede_id:$("sede").value,desde:$("desde").value,hasta:$("hasta").value});
   if(!otraSede&&$("area").value)q.set("area_id",$("area").value);
   try{const r=await fetch("/api/supervision/indicadores?"+q,{cache:"no-store"}),d=await r.json();if(n!==seq)return;if(!r.ok||!d.success)throw Error(d.error||"Consulta rechazada");
     const old=otraSede?"":$("area").value;$("area").replaceChildren(new Option("Todas las autorizadas",""));for(const a of d.areas)$("area").add(new Option(a.nombre,String(a.id)));$("area").value=old;
     for(const k of ["visitas","activas","finalizadas"])$(k).textContent=d[k];$("espera").textContent=d.por_area.reduce((s,x)=>s+x.espera,0);
     $("datos").replaceChildren();const max=Math.max(0,...d.por_area.map(x=>x.espera));
     for(const a of d.por_area){const tr=$("datos").insertRow();for(const k of ["area","espera","llamados","atencion","pausados","finalizados","omisiones","espera_media","atencion_media"]){const td=tr.insertCell();td.textContent=a[k]??"—";if(k==="espera"&&max>0&&a.espera===max){td.style.fontWeight="bold";td.style.color="var(--danger)";}}}
     $("pantallas").replaceChildren();for(const p of d.pantallas){const li=document.createElement("li");li.textContent=p.nombre+" · "+p.estado;$("pantallas").append(li);}
     $("mensaje").dataset.error="false";$("mensaje").textContent=d.criterio;
   }catch(e){if(n===seq){for(const k of ["visitas","activas","finalizadas","espera"])$(k).textContent="—";$("datos").replaceChildren();$("pantallas").replaceChildren();$("mensaje").dataset.error="true";$("mensaje").textContent=e.message;}}
 }
 $("filtros").addEventListener("submit",e=>{e.preventDefault();cargar();});$("sede").addEventListener("change",()=>cargar(true));
 $("salir").addEventListener("click",async()=>{try{const csrf=await(await fetch("/csrf-token",{cache:"no-store"})).json();const r=await fetch("/auth/logout",{method:"POST",headers:{"X-CSRFToken":csrf.csrf_token}});if(r.ok)location.assign("/login");}catch(_){}});
 cargar();setInterval(()=>cargar(),30000);
})();
