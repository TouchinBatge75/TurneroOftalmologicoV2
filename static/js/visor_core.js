/* Funciones puras reutilizables en navegador y Node. */
(function(root) {
  "use strict";
  const DIGITOS = ["cero","uno","dos","tres","cuatro","cinco","seis","siete","ocho","nueve"];
  function frase(e) {
    const m = /^A-(\d+)$/.exec(e.turno);
    if (!m) return "";
    return "Turno A " + [...m[1]].map(x=>DIGITOS[Number(x)]).join(" ") +
      ", favor de pasar a " + e.destino + ".";
  }
  function idCompare(a,b) {
    const aa=String(a),bb=String(b);
    return aa.length-bb.length || (aa<bb?-1:aa>bb?1:0);
  }
  function clave(e) { return e.area_id + ":" + (e.punto_id ?? "area"); }
  function aplicar(mapa, eventos) {
    for (const e of eventos) {
      const k=clave(e), lista=mapa.get(k)||[];
      if (!lista.some(x=>x.id===e.id)) {
        mapa.set(k,[...lista,e].sort((a,b)=>idCompare(b.id,a.id)).slice(0,3));
      }
    }
    return mapa;
  }
  function zonas(areas,mapa) {
    const r=[];
    for (const a of areas) {
      const grupos=[...mapa.entries()].filter(([,lista])=>lista[0]?.area_id===a.id);
      const puntos=a.puntos||[];
      for (const p of puntos) {
        const key=a.id+":"+p.id,lista=mapa.get(key)||[];
        r.push({nombre:a.nombre,punto:p.nombre,lista,key});
      }
      for(const [key,lista] of grupos.sort((a,b)=>a[0].localeCompare(b[0]))) {
        if(!puntos.some(p=>key===a.id+":"+p.id))r.push({nombre:a.nombre,lista,key});
      }
      if(!grupos.length&&!puntos.length)r.push({nombre:a.nombre,lista:[],key:a.id+":area"});
    }
    return r;
  }
  function distribucion(n,config) {
    const cap=[1,2,4,6,9].includes(config)?config:n<=1?1:n<=2?2:n<=4?4:6;
    return {cap,cols:cap<=2?cap:cap===4?2:3,rows:Math.ceil(cap/(cap<=2?cap:cap===4?2:3))};
  }
  class ColaVoz {
    constructor({hablar,cancelar,ahora=()=>Date.now(),estado=()=>{}}) {
      Object.assign(this,{hablar,cancelar,ahora,estado});
      this.pendientes=[];this.ultimo=null;this.generacion=0;this.corriendo=false;this.activa=false;
    }
    activar(){this.activa=true;}
    limpiar(olvidar=false) {
      this.activa=false;this.generacion++;this.pendientes=[];this.cancelar();this.corriendo=false;
      if(olvidar)this.ultimo=null;
    }
    agregar(eventos,opts) {
      for(const e of eventos) {
        if(this.ultimo!==null && idCompare(e.id,this.ultimo)<=0)continue;
        this.ultimo=e.id;
        if(!this.activa||!opts.voz||!frase(e)||this.ahora()-Date.parse(e.llamado_utc)>120000)continue;
        if(this.pendientes.length>=50){this.estado("Cola de audio saturada");continue;}
        this.pendientes.push({e,opts:{...opts}});
      }
      if(this.activa&&!this.corriendo)void this.procesar();
    }
    async procesar(){
      const g=this.generacion;this.corriendo=true;
      try{
        while(this.activa&&g===this.generacion&&this.pendientes.length){
          const {e,opts}=this.pendientes.shift();
          if(this.ahora()-Date.parse(e.llamado_utc)>120000)continue;
          try{
            for(let n=0;n<opts.repeticiones&&this.activa&&g===this.generacion;n++){
              await this.hablar(frase(e),opts);
            }
          }catch(_){
            if(g===this.generacion){this.estado("Audio no disponible; prueba el sonido");this.limpiar();}
          }
        }
      }finally{if(g===this.generacion)this.corriendo=false;}
    }
  }
  const api={frase,idCompare,clave,aplicar,zonas,distribucion,ColaVoz};
  if(typeof module==="object"&&module.exports)module.exports=api;else root.VisorCore=api;
})(typeof window!=="undefined"?window:this);
