"use strict";
(() => {
  const $=id=>document.getElementById(id), C=window.VisorCore;
  let cursor="",epoca="",config=null,areas=[],mapa=new Map(),actual=null,pagina=0;
  let activo=!$("visor").hidden,ultimaRespuesta=0,errorSeg=0,prueba=false,habilitadoAudio=false,offset=0;
  const synth=window.speechSynthesis;
  const opcionesBase={voz:true,volumen:100,velocidad:90,repeticiones:1};
  let cancelActual=null;
  function vozEstado(msg){$("audio-estado").textContent=msg;}
  function hablar(texto,opts){
    return new Promise((resolve,reject)=>{
      if(!synth||typeof SpeechSynthesisUtterance!=="function"){reject(new Error("No hay síntesis"));return;}
      const voces=synth.getVoices(), es=voces.filter(v=>/^es(?:[-_]|$)/i.test(v.lang));
      if(voces.length&&!es.length){reject(new Error("Sin voz española"));return;}
      const u=new SpeechSynthesisUtterance(texto);
      u.lang="es-MX";
      const v=es.find(v=>v.voiceURI===$("voz").value)||es.find(v=>/^es[-_]MX$/i.test(v.lang))||es[0];
      if(v){u.voice=v;u.lang=v.lang;}
      u.volume=opts.volumen/100;u.rate=opts.velocidad/100;
      let hecha=false,tiempo;
      const terminar=(err)=>{
        if(hecha)return;hecha=true;clearTimeout(tiempo);cancelActual=null;
        u.onend=null;u.onerror=null;err?reject(err):resolve();
      };
      cancelActual=()=>terminar(new Error("Cancelado"));
      u.onend=()=>terminar();u.onerror=()=>terminar(new Error("Síntesis"));
      tiempo=setTimeout(()=>{terminar(new Error("Tiempo agotado"));synth.cancel();},20000);
      try{synth.speak(u);}catch(e){terminar(e);}
    });
  }
  function cancelar(){const f=cancelActual;if(f)f();if(synth)synth.cancel();}
  const cola=new C.ColaVoz({hablar,cancelar,estado:msg=>{habilitadoAudio=false;vozEstado(msg);},ahora:()=>Date.now()+offset});
  function cargarVoces(){
    const s=$("voz"),prev=s.value;s.replaceChildren(new Option("Automática",""));
    if(synth)for(const v of synth.getVoices().filter(v=>/^es(?:[-_]|$)/i.test(v.lang)))s.add(new Option(v.name,v.voiceURI));
    if([...s.options].some(o=>o.value===prev))s.value=prev;
  }
  cargarVoces();if(synth&&typeof synth.addEventListener==="function")synth.addEventListener("voiceschanged",cargarVoces);
  async function post(url,body){
    const opts={credentials:"same-origin",cache:"no-store"};
    const t=await fetch("/csrf-token",opts);if(!t.ok)throw Error("No se obtuvo seguridad");
    const r=await fetch(url,{...opts,method:"POST",headers:{"Content-Type":"application/json","X-CSRFToken":(await t.json()).csrf_token},body:JSON.stringify(body||{})});
    const d=await r.json();if(!r.ok||!d.success)throw Error(d.error||"Solicitud rechazada");return d;
  }
  $("vincular").addEventListener("submit",async e=>{
    e.preventDefault();const b=e.currentTarget.querySelector("button");b.disabled=true;
    try{await post("/pantalla/vincular",{token:$("token").value.trim()});$("token").value="";location.replace("/pantalla");}
    catch(err){$("error-vincular").textContent=err.message;b.disabled=false;}
  });
  $("desvincular").addEventListener("click",async()=>{try{await post("/pantalla/desvincular",{});location.replace("/pantalla");}catch(e){vozEstado(e.message);}});
  $("configurar").addEventListener("click",()=>{$("controles").hidden=!$("controles").hidden;});
  $("cerrar-controles").addEventListener("click",()=>{$("controles").hidden=true;});
  $("pantalla-completa").addEventListener("click",async()=>{try{if(!document.fullscreenElement)await document.documentElement.requestFullscreen();else await document.exitFullscreen();}catch(_){vozEstado("Pantalla completa no disponible");}});
  $("silenciar").addEventListener("click",()=>{habilitadoAudio=false;cola.limpiar();vozEstado("Silenciado");});
  $("habilitar-audio").addEventListener("click",async()=>{
    if(prueba||!config?.voz||!activo){vozEstado("Voz no habilitada para esta pantalla");return;}
    prueba=true;cola.limpiar();habilitadoAudio=false;
    try{await hablar("Prueba de audio del sistema de turnos.",config);if(activo&&config?.voz){habilitadoAudio=true;cola.activar();vozEstado("Voz activa");}}
    catch(_){vozEstado("No se pudo activar la voz. Comprueba el navegador y altavoces.");}
    finally{prueba=false;}
  });
  function conexion(m,error=false){$("conexion").textContent=m;$("conexion").dataset.error=String(error);$("visor").dataset.stale=String(error);}
  function texto(tag,txt,cls){const e=document.createElement(tag);e.textContent=txt;if(cls)e.className=cls;return e;}
  function mostrar(){
    if(!config)return;
    $("sede").textContent=config.sede;$("ubicacion").textContent=config.nombre;
    document.documentElement.style.setProperty("--escala",String(config.escala/100));
    $("logo").hidden=!config.logo;if(config.logo)$("logo").src=config.logo;
    $("turno-actual").textContent=actual?.turno||"—";
    $("area-actual").textContent=areas.find(a=>a.id===actual?.area_id)?.nombre||"Esperando llamados";
    $("destino-actual").textContent=actual?.destino||"Permanezca atento a su turno";
    $("fecha-actual").textContent=actual&&actual.fecha_turno!==$("fecha").dataset.dia?"Turno del "+actual.fecha_turno:"";
    const zonas=C.zonas(areas,mapa), d=C.distribucion(zonas.length,config.distribucion), total=Math.max(1,Math.ceil(zonas.length/d.cap));
    pagina=Math.min(pagina,total-1);
    $("zonas").style.setProperty("--cols",d.cols);$("zonas").style.setProperty("--rows",d.rows);
    const fragment=document.createDocumentFragment();
    for(const z of zonas.slice(pagina*d.cap,(pagina+1)*d.cap)){
      const item=texto("section","","zona");item.append(texto("h2",z.nombre));
      const e=z.lista[0];
      if(!e)item.append(texto("div",(z.punto?z.punto+" · ":"")+"Sin llamados","sin-turno"));
      else{
        const fila=texto("div","","llamado"+(actual?.id===e.id?" reciente":""));
        fila.append(texto("strong",e.turno),texto("small",e.destino+(e.fecha_turno!==$("fecha").dataset.dia?" · "+e.fecha_turno:"")));item.append(fila);
        if(z.lista.length>1)item.append(texto("div","Anteriores: "+z.lista.slice(1).map(e=>e.turno+(e.fecha_turno!==$("fecha").dataset.dia?" ("+e.fecha_turno+")":"")).join(" · "),"historia"));
      }
      fragment.append(item);
    }
    $("zonas").replaceChildren(fragment);$("paginacion").textContent=total>1?"Vista "+(pagina+1)+" / "+total:"";
  }
  function procesar(d){
    const cambio=d.reinicio||epoca!==d.epoca;
    const vozAntes=config?.voz;
    config=d.pantalla;areas=d.areas;$("fecha").dataset.dia=d.fecha;offset=Date.parse(d.servidor_utc)-Date.now();
    if(cambio){mapa=new Map();actual=null;pagina=0;cola.limpiar(true);if(habilitadoAudio&&config.voz)cola.activar();C.aplicar(mapa,d.snapshot);}
    if(!config.voz){habilitadoAudio=false;cola.limpiar();vozEstado("Voz desactivada");}
    else if(vozAntes===false)vozEstado("Activa la voz en controles");
    C.aplicar(mapa,d.eventos);
    const ultima=d.eventos.at(-1);
    if(ultima){actual=ultima;const z=C.zonas(areas,mapa),i=z.findIndex(x=>x.key===C.clave(ultima));pagina=Math.floor(Math.max(0,i)/C.distribucion(z.length,config.distribucion).cap);}
    if(!cambio&&!prueba)cola.agregar(d.eventos,config);
    if(cambio&&d.eventos.length)cola.ultimo=d.eventos.at(-1).id;
    cursor=d.cursor;epoca=d.epoca;mostrar();conexion("En línea");
  }
  async function poll(){
    if(!activo)return;
    let espera=2000,controller=new AbortController(),timeout=setTimeout(()=>controller.abort(),8000);
    try{
      const q=new URLSearchParams({cursor,epoca}), r=await fetch("/pantalla/feed?"+q,{credentials:"same-origin",cache:"no-store",signal:controller.signal});
      if([401,403,404].includes(r.status)){
        activo=false;cola.limpiar();habilitadoAudio=false;mapa.clear();actual=null;config=null;
        $("visor").hidden=true;$("inicio").hidden=false;$("error-vincular").textContent="Acceso revocado o pantalla deshabilitada. Solicita vinculación.";return;
      }
      if(!r.ok)throw Error("Sin conexión");
      const d=await r.json();if(!d.success)throw Error("Respuesta inválida");
      procesar(d);ultimaRespuesta=Date.now();errorSeg=0;espera=d.mas?100:2000;
    }catch(_){errorSeg++;conexion("Reconectando",true);if(Date.now()-ultimaRespuesta>12000){cola.limpiar();habilitadoAudio=false;vozEstado("Audio detenido; activa al reconectar");$("zonas").replaceChildren();$("turno-actual").textContent="—";$("destino-actual").textContent="Sin conexión";}espera=Math.min(15000,2000*2**Math.min(errorSeg,3));}
    finally{clearTimeout(timeout);if(activo)setTimeout(poll,espera);}
  }
  setInterval(()=>{
    const ahora=new Date(Date.now()+offset);
    $("hora").textContent=ahora.toLocaleTimeString("es-MX",{hour:"2-digit",minute:"2-digit",timeZone:"America/Mexico_City"});
    $("fecha").textContent=ahora.toLocaleDateString("es-MX",{weekday:"long",day:"numeric",month:"long",timeZone:"America/Mexico_City"});
  },1000);
  setInterval(()=>{if(!activo||!config||Date.now()-ultimaRespuesta>12000)return;const n=C.zonas(areas,mapa).length,d=C.distribucion(n,config.distribucion);if(n>d.cap){pagina=(pagina+1)%Math.ceil(n/d.cap);mostrar();}},8000);
  if(activo)poll();
})();
