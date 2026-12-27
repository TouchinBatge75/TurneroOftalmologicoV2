"use strict";
(()=>{
 const $=id=>document.getElementById(id),labels={llamar:"Llamar",rellamar:"Volver a llamar",iniciar:"Iniciar",omitir:"Omitir",pausar:"Pausar",reanudar:"Reanudar",avanzar:"Enviar",finalizar:"Finalizar",asignar_medico:"Asignar médico"};
 const estados={ESPERA:"En espera",LLAMADO:"Llamado",EN_ATENCION:"En atención",PAUSADO:"Pausado",FINALIZADO:"Finalizado"};
 let seleccionado=null,busy=false,loading=false,seq=0,pendingRecall=null;
 function msg(t,e=false){$("mensaje").textContent=t;$("mensaje").dataset.error=String(e);}
 function el(tag,t){const x=document.createElement(tag);x.textContent=t;return x;}
 async function api(url,data){
   const o={credentials:"same-origin",cache:"no-store"};
   if(data!==undefined){const r=await fetch("/csrf-token",o);if(!r.ok)throw Error("No se obtuvo seguridad");Object.assign(o,{method:"POST",headers:{"X-CSRFToken":(await r.json()).csrf_token,"Content-Type":"application/json"},body:JSON.stringify(data)});}
   const r=await fetch(url,o),d=await r.json();if(!r.ok||!d.success){const e=Error(d.error||"Solicitud rechazada");e.status=r.status;throw e;}return d;
 }
 function uuid(){const b=crypto.getRandomValues(new Uint8Array(16));b[6]=(b[6]&15)|64;b[8]=(b[8]&63)|128;const s=Array.from(b,n=>n.toString(16).padStart(2,"0")).join("");return [s.slice(0,8),s.slice(8,12),s.slice(12,16),s.slice(16,20),s.slice(20)].join("-");}
 function btn(text,fn,primary=false){const b=el("button",text);b.className=primary?"primary":"secondary";b.type="button";b.addEventListener("click",fn);b.disabled=busy;return b;}
 function elegir(lista,placeholder){const s=document.createElement("select");s.add(new Option(placeholder,""));for(const x of lista)s.add(new Option(x.nombre,String(x.id)));return s;}
 async function cargar(){
   if(loading||busy)return;loading=true;const aid=$("area").value;
   try{
     const d=await api("/api/operacion/cola?area_id="+encodeURIComponent(aid));
     if(aid!==$("area").value)return;
     for(const [k,v] of Object.entries(d.conteos))$(k).textContent=v;
     const prev=$("punto").value;$("punto").replaceChildren(new Option("Selección automática / área",""));
     for(const p of d.puntos)$("punto").add(new Option(p.nombre,String(p.id)));
     if([...$("punto").options].some(o=>o.value===prev))$("punto").value=prev;
     $("cola-meta").textContent=d.turnos.length+" de "+Object.values(d.conteos).reduce((a,b)=>a+b,0)+" turnos activos";
     $("cola").replaceChildren();
     for(const t of d.turnos){
       const r=$("cola").insertRow();for(const v of [t.turno+" · "+t.fecha_turno,estados[t.estado]||t.estado,(t.espera_min??"—")+" min"])r.insertCell().textContent=v;
       const td=r.insertCell();td.className="op-actions";td.append(btn("Detalle",()=>detalle(t.id)));
       for(const a of t.acciones.filter(x=>!["avanzar","finalizar","asignar_medico"].includes(x)))
         td.append(btn(labels[a],()=>accion(t.id,a,["llamar","rellamar"].includes(a)&&$("punto").value?{punto_id:Number($("punto").value)}:{}),a==="llamar"));
     }
     $("historial").replaceChildren();for(const t of d.historial){
       const r=$("historial").insertRow();for(const v of [t.turno+" · "+t.fecha_turno,estados[t.estado]||t.estado,(t.atencion_min??"—")+" min"])r.insertCell().textContent=v;r.insertCell().append(btn("Detalle",()=>detalle(t.id)));
     }
     if(!d.turnos.length){const r=$("cola").insertRow(),td=r.insertCell();td.colSpan=4;td.textContent="Sin turnos activos.";}
   }catch(e){$("historial").replaceChildren();$("cola").replaceChildren();$("cola-meta").textContent="Cola no actualizada";msg(e.message,true);}
   finally{loading=false;if(aid!==$("area").value&&!busy)cargar();}
 }
 async function detalle(id){
   if(busy)return;seleccionado=id;const n=++seq;
   try{
     const d=await api("/api/operacion/turnos/"+id);if(n!==seq)return;
     const box=$("detalle");box.replaceChildren(el("h3",d.turno.turno),el("p",d.turno.fecha_turno+" · "+(estados[d.turno.estado]||d.turno.estado)));
     if(d.problema)box.append(el("p",d.problema));
     if(d.ruta.length){const ul=el("ol","");ul.className="op-ruta";for(const x of d.ruta){const li=el("li",x.nombre);li.dataset.estado=x.estado;ul.append(li);}box.append(ul);}
     const ctrl=el("div","");ctrl.className="op-control";
     for(const a of d.acciones.filter(x=>["avanzar","finalizar","asignar_medico"].includes(x))){
       const lista=a==="avanzar"?d.siguiente?.medicos||[]:a==="asignar_medico"?d.medicos:[];
       let selector=null;if(lista.length){selector=elegir(lista,"Seleccionar médico");if(lista.length===1)selector.value=String(lista[0].id);ctrl.append(selector);}
       const label=a==="avanzar"?"Enviar a "+d.siguiente.nombre:labels[a];
       ctrl.append(btn(label,()=>{if(selector&&!selector.value){msg("Selecciona médico",true);return;}if(a==="finalizar"&&!confirm("¿Finalizar recorrido?"))return;accion(id,a,selector?{doctor_id:Number(selector.value)}:{});},true));
     }
     box.append(ctrl,el("h4","Historial de esta área"));
     const h=el("ul","");h.className="op-hist";for(const x of d.historial)h.append(el("li",new Date(x.fecha).toLocaleTimeString("es-MX")+" · "+x.accion.replaceAll("_"," ")));box.append(h);
   }catch(e){if(n===seq){$("detalle").replaceChildren(el("p",e.message));}}
 }
 async function accion(id,a,extra){
   if(busy)return;busy=true;
   if(a==="rellamar"){
     const k=id+":"+JSON.stringify(extra);if(!pendingRecall||pendingRecall.k!==k)pendingRecall={k,clave:uuid()};
     extra={...extra,clave:pendingRecall.clave};
   }
   try{await api("/api/operacion/turnos/"+id+"/accion",{accion:a,...extra});if(a==="rellamar")pendingRecall=null;msg("Operación confirmada");}
   catch(e){if(a==="rellamar"&&[400,403,404,409].includes(e.status))pendingRecall=null;msg(e.message,true);}
   finally{busy=false;await cargar();if(seleccionado===id)await detalle(id);}
 }
 $("area").addEventListener("change",()=>{seleccionado=null;seq++;$("cola").replaceChildren();$("detalle").replaceChildren(el("p","Selecciona un turno."));$("punto").value="";cargar();});
 $("actualizar").addEventListener("click",cargar);
 $("salir").addEventListener("click",async()=>{try{await api("/auth/logout",{});location.assign("/login");}catch(e){msg(e.message,true);}});
 cargar();setInterval(cargar,10000);
})();
