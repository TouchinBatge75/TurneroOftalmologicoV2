"use strict";
(()=>{
 const $=id=>document.getElementById(id);
 async function enviar(url,d){const c=await(await fetch("/csrf-token",{cache:"no-store"})).json();const r=await fetch(url,{method:"POST",headers:{"Content-Type":"application/json","X-CSRFToken":c.csrf_token},body:JSON.stringify(d)});const x=await r.json();if(!r.ok||!x.success)throw Error(x.error||"Solicitud rechazada");location.reload();}
 $("asignar").addEventListener("submit",async e=>{e.preventDefault();const b=e.currentTarget.querySelector("button");b.disabled=true;try{await enviar("/api/admin/asignaciones",{doctor_id:Number($("doctor").value),consultorio_id:Number($("punto").value),dia_semana:Number($("dia").value),hora_inicio:$("inicio").value,hora_fin:$("fin").value});}catch(e){$("mensaje").textContent=e.message;$("mensaje").dataset.error="true";b.disabled=false;}});
 for(const b of document.querySelectorAll(".desactivar"))b.addEventListener("click",async()=>{if(!confirm("¿Desactivar asignación?"))return;b.disabled=true;try{await enviar("/api/admin/asignaciones/"+b.dataset.id+"/desactivar",{});}catch(e){$("mensaje").textContent=e.message;$("mensaje").dataset.error="true";b.disabled=false;}});
})();
