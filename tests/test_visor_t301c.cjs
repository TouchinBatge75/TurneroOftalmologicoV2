const test=require("node:test"),assert=require("node:assert/strict");
const C=require("../static/js/visor_core.js");
const mk=(id,area=1,punto=null,turno="A-028")=>({id:String(id),area_id:area,punto_id:punto,turno,destino:"Caja 1",llamado_utc:new Date().toISOString()});
test("pronuncia cada dígito y respeta el destino",()=>assert.equal(C.frase(mk(1)),"Turno A cero dos ocho, favor de pasar a Caja 1."));
test("grupos por área y punto, sin borrar otros llamados",()=>{
 const m=C.aplicar(new Map(),[mk(1),mk(2,2),mk(3,1,8),mk(4),mk(4)]);
 const z=C.zonas([{id:1,nombre:"Caja"},{id:2,nombre:"Consulta"},{id:3,nombre:"Gabinete"}],m);
 assert.equal(z.length,4);assert.deepEqual(m.get("1:area").map(e=>e.id),["4","1"]);assert.equal(m.get("2:area")[0].id,"2");
 assert.equal(C.distribucion(23,0).cap,6);assert.equal(C.distribucion(23,9).cap,9);
});
test("IDs mayores a entero seguro",()=>assert.equal(C.idCompare("9223372036854775807","9223372036854775806"),1));
test("voz secuencial y duplicados",async()=>{
 let ocupada=false,s=[];
 const hablar=async(t)=>{assert.equal(ocupada,false);ocupada=true;s.push(t);await new Promise(r=>setImmediate(r));ocupada=false;};
 const q=new C.ColaVoz({hablar,cancelar:()=>{}});
 q.activar();q.agregar([mk(1),mk(1),mk(2,1,null,"A-029")],{voz:true,repeticiones:2});
 while(q.corriendo)await new Promise(r=>setImmediate(r));
 assert.equal(s.length,4);assert.match(s[0],/ocho/);assert.match(s[2],/nueve/);
});
test("no leer eventos viejos, desactivados o duplicados",async()=>{
 let llamadas=0;
 const q=new C.ColaVoz({hablar:async()=>{llamadas++;},cancelar:()=>{}});
 const e=mk(1);e.llamado_utc=new Date(Date.now()-180000).toISOString();
 q.activar();q.agregar([e],{voz:true,repeticiones:2});q.limpiar();q.agregar([mk(2)],{voz:true,repeticiones:1});
 q.activar();q.agregar([mk(2)],{voz:true,repeticiones:1});assert.equal(llamadas,0);
});
test("cancelar no inicia otra locución tras revocar",async()=>{
 let resolve,n=0;
 const q=new C.ColaVoz({hablar:()=>{n++;return new Promise(r=>resolve=r);},cancelar:()=>{}});
 q.activar();q.agregar([mk(1),mk(2)],{voz:true,repeticiones:2});
 q.limpiar();resolve();await new Promise(r=>setImmediate(r));assert.equal(n,1);
});

test("muestra puntos configurados antes de recibir llamadas",()=>{
 const z=C.zonas([{id:1,nombre:"Caja",puntos:[{id:1,nombre:"Ventanilla 1"},{id:2,nombre:"Ventanilla 2"}]}],new Map());
 assert.equal(z.length,2);assert.equal(z[1].punto,"Ventanilla 2");
});
