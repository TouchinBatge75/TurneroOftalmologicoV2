"""Pruebas integradas de recorrido, panel médico, kiosco y supervisión en PG temporal."""
from concurrent.futures import ThreadPoolExecutor
from datetime import time
import os
from pathlib import Path
import secrets
import sys
from unittest.mock import patch
from uuid import uuid4

from validar_t201a_postgres import postgres_temporal, migrar, DB
from validar_t201b_emision import crear_fixture, login, post, exigir, status, csrf
from validar_t301b_pantallas import crear_admin

ROOT=Path(__file__).resolve().parents[1]
HEAD="t40100000001"


def conceder(db,m,rol,codigos):
    for codigo in codigos:
        p=m.Permiso.query.filter_by(codigo=codigo).first()
        if not p:
            p=m.Permiso(codigo=codigo,nombre=codigo,activo=True);db.session.add(p);db.session.flush()
        p.activo=True
        if not m.RolPermiso.query.filter_by(rol=rol,permiso_id=p.id).first():
            db.session.add(m.RolPermiso(rol=rol,permiso_id=p.id))


def fixture_t4(app,db,m,ids,password):
    crear_admin(app,db,m,ids,password)
    with app.app_context():
        acciones=("turnos_ver","turnos_llamar","turnos_iniciar","turnos_omitir","turnos_pausar",
                  "turnos_reanudar","turnos_mover","turnos_finalizar")
        conceder(db,m,"T201B_PRUEBA",acciones+("recepcion_ver","supervision_ver"))
        conceder(db,m,"MEDICO",acciones)
        conceder(db,m,"ADMIN",("admin_acceder",))
        conceder(db,m,"KIOSCO",("recepcion_registrar",))
        # Dos médicos, cada uno con un consultorio; sin horario automático.
        medicos=[]
        for n in (1,2):
            d=m.Doctor(nombre=f"Médico sintético {n}",activo=True)
            p=m.Consultorio(sede_id=ids["sede"],area_id=ids["destino"],codigo=f"CONS-{n}",
                           nombre=f"Consultorio {n}",activo=True)
            db.session.add_all([d,p]);db.session.flush()
            db.session.add(m.AsignacionDoctor(doctor_id=d.id,consultorio_id=p.id,dia_semana=1,
                                            hora_inicio=time(9),hora_fin=time(14),activo=True))
            o=m.Operador(usuario=f"test_t4_med{n}",nombre=f"Operador médico {n}",rol="MEDICO",
                         sede_id=ids["sede"],doctor_id=d.id,activo=True)
            o.establecer_password(password);db.session.add(o);db.session.flush()
            db.session.add(m.OperadorArea(operador_id=o.id,sede_id=ids["sede"],area_id=ids["destino"],activo=True))
            medicos.append((d.id,p.id))
        o=m.Operador(usuario="test_t4_kiosco",nombre="Kiosco sintético",rol="KIOSCO",sede_id=ids["sede"],activo=True)
        o.establecer_password(password);db.session.add(o);db.session.flush()
        db.session.add(m.OperadorArea(operador_id=o.id,sede_id=ids["sede"],area_id=ids["caja"],activo=True))
        db.session.commit()
    return medicos


def publicar(app,db,m,ids,version,areas):
    from app.recorridos import activar_recorrido_servicio
    with app.app_context():
        r=m.RecorridoServicio(sede_id=ids["sede"],servicio_id=ids["otro_servicio"],
                             version=version,estado_publicacion="BORRADOR",activo=False)
        db.session.add(r);db.session.flush();rid=r.id
        for i,a in enumerate(areas,1):
            db.session.add(m.RecorridoPaso(recorrido_id=rid,area_id=a,orden=i,tipo_paso="OBLIGATORIO"))
        db.session.commit()
        resultado=activar_recorrido_servicio(rid)
        exigir(resultado["success"],"No se publicó el recorrido sintético")
        return rid


def validar(app,db,m,ids,password):
    medicos=fixture_t4(app,db,m,ids,password)
    op,t=login(app,"test_t201b_a",password)
    otro,ot=login(app,"test_t201b_otra",password)
    medico,mt=login(app,"test_t4_med1",password)
    med2,m2t=login(app,"test_t4_med2",password)
    admin,adt=login(app,"test_t301b_admin",password)
    kiosco,kt=login(app,"test_t4_kiosco",password)
    anon=app.test_client()
    status(anon.get("/api/operacion/cola"),401,"sin sesión")
    status(op.get("/operacion"),200,"panel")
    status(medico.get("/operacion"),200,"panel médico")
    status(admin.get("/api/admin/asignaciones/panel"),200,"administrador de asignaciones")
    status(admin.get("/supervision"),200,"supervisión")
    status(kiosco.get("/kiosco"),200,"kiosco")
    status(kiosco.get("/api/operacion/cola"),403,"kiosco no opera")
    status(kiosco.get("/api/turnos/anonimos/cola",query_string={"sede_id":ids["sede"]}),403,"kiosco sin cola")
    status(op.get("/api/operacion/cola",query_string={"area_id":999999}),403,"área no asignada")
    status(op.get("/api/atenciones"),409,"API nominal bloqueada")
    status(medico.get("/api/medicos/panel"),409,"panel nominal bloqueado")

    def emitir(cliente=op,token=t,servicio=ids["servicio"],sede=ids["sede"],area=ids["caja"],key=None):
        r=post(cliente,token,{"sede_id":sede,"servicio_id":servicio,"area_id":area,"idempotencia":key or str(uuid4())})
        status(r,201,"emitir")
        return r.get_json()

    def accion(tid,a,c=op,token=t,**dato):
        return post(c,token,{"accion":a,**dato},f"/api/operacion/turnos/{tid}/accion")
    v=emitir(kiosco,kt)
    tid=v["turno_area_id"];aid=v["atencion_id"]
    with app.app_context():
        exigir(db.session.get(m.PlanTurnoAnonimo,aid).areas==[ids["caja"],ids["destino"]],"plan no congelado")
    status(accion(tid,"llamar",otro,ot),404,"sede ajena")
    status(accion(tid,"llamar",medico,mt),404,"otro perfil")
    status(op.post(f"/api/operacion/turnos/{tid}/accion",json={"accion":"llamar"}),400,"CSRF")
    status(post(op,t,{},f"/api/turnos/{tid}/llamar"),409,"acción legacy bloqueada")
    status(accion(tid,"avanzar"),409,"no saltar llamada")
    def paralelo(_):
        c,token=login(app,"test_t201b_a",password)
        return accion(tid,"llamar",c,token).status_code
    with ThreadPoolExecutor(max_workers=4) as pool:
        r=list(pool.map(paralelo,range(8)))
    exigir(sorted(r)==[200]+[409]*7,"concurrencia llamada "+str(r))
    clave=str(uuid4())
    status(accion(tid,"rellamar",clave=clave),200,"rellamado")
    repetido=accion(tid,"rellamar",clave=clave)
    status(repetido,200,"reintento de rellamado")
    exigir(repetido.get_json()["repetido"],"no idempotente")
    status(accion(tid,"omitir"),200,"omitir")
    status(accion(tid,"llamar"),200,"llamar otra vez")
    status(accion(tid,"iniciar"),200,"iniciar")
    status(accion(tid,"pausar"),200,"pausar")
    status(accion(tid,"pausar"),409,"pausa repetida")
    status(accion(tid,"reanudar"),200,"reanudar")
    status(accion(tid,"finalizar"),409,"pasos pendientes")
    status(accion(tid,"avanzar"),409,"dos médicos debe elegir")
    # Fallo tras mutar el núcleo: toda la operación debe revertir.
    from app import routes as motor
    original=motor.mover_turno_a_area
    def falla(*a,**k):
        original(*a,**k)
        db.session.flush()
        raise RuntimeError("falla sintética")
    with patch.object(motor,"mover_turno_a_area",side_effect=falla):
        status(accion(tid,"avanzar",doctor_id=medicos[0][0]),500,"rollback")
    with app.app_context():
        exigir(m.TurnoArea.query.filter_by(atencion_id=aid).count()==1 and
               db.session.get(m.TurnoArea,tid).estado=="EN_ATENCION","rollback incompleto")
    status(accion(tid,"avanzar",doctor_id=medicos[0][0]),200,"avanzar a consulta")
    with app.app_context():
        nuevo=m.TurnoArea.query.filter_by(atencion_id=aid,area_id=ids["destino"]).one()
        nuevo_id=nuevo.id
        exigir(nuevo.atencion.numero_publico=="A-001" and nuevo.doctor_id==medicos[0][0],"número/médico")
        exigir(m.EventoLlamado.query.filter_by(turno_area_id=tid).count()==3,"eventos duplicados")
    status(accion(nuevo_id,"llamar",op,t),404,"operador no médico de turno asignado")
    status(accion(nuevo_id,"llamar",med2,m2t),404,"otro médico")
    status(accion(nuevo_id,"llamar",medico,mt,punto_id=medicos[1][1]),409,"consultorio ajeno")
    status(accion(nuevo_id,"llamar",medico,mt,punto_id=medicos[0][1]),200,"llamar consultorio")
    status(accion(nuevo_id,"iniciar",medico,mt),200,"iniciar consulta")
    status(accion(nuevo_id,"finalizar",medico,mt),200,"finalizar recorrido")
    with app.app_context():
        a=db.session.get(m.Atencion,aid)
        exigir(a.estado=="FINALIZADA" and a.servicios[0].estado=="COMPLETADO","no completó servicio")
        exigir(m.Paciente.query.count()==m.Cita.query.count()==m.Pago.query.count()==0,"datos clínicos/cobros")
        exigir(m.PausaTurno.query.filter_by(turno_area_id=tid).one().fecha_fin is not None,"pausa abierta")
    print("OK kiosco, estados, concurrencia, idempotencia, rollback, médico y cierre anónimo",flush=True)

    # Recorrido publicado y archivado: no cambiar la versión de una visita emitida.
    rid=publicar(app,db,m,ids,1,[ids["caja"],ids["destino"]])
    v2=emitir(servicio=ids["otro_servicio"]);tid2=v2["turno_area_id"]
    publicar(app,db,m,ids,2,[ids["caja"]])
    status(accion(tid2,"llamar"),200,"llamar recorrido publicado")
    status(accion(tid2,"iniciar"),200,"iniciar recorrido publicado")
    status(accion(tid2,"finalizar"),409,"no saltar versión archivada")
    status(accion(tid2,"avanzar",doctor_id=medicos[1][0]),200,"avanzar versión archivada")
    with app.app_context():
        item=m.AtencionServicio.query.filter_by(atencion_id=v2["atencion_id"]).one()
        exigir(item.recorrido_id==rid and item.paso_actual.area_id==ids["destino"],"versión/paso no conservado")
    status(op.get("/api/supervision/indicadores",query_string={"sede_id":ids["otra_sede"]}),403,"supervisor sede ajena")
    s=admin.get("/api/supervision/indicadores",query_string={"sede_id":ids["sede"]})
    status(s,200,"indicadores")
    exigir(s.get_json()["visitas"]==2 and s.get_json()["finalizadas"]==1,"indicadores no coinciden")
    print("OK recorrido versionado, indicadores reales y aislamiento",flush=True)

    # Carga sintética de lecturas concurrentes, medir tiempo real, no SLA ni benchmark de producción.
    from time import perf_counter
    def consultar(_):
        c,token=login(app,"test_t201b_a",password)
        start=perf_counter();r=c.get("/api/operacion/cola",query_string={"area_id":ids["caja"]})
        status(r,200,"carga cola");return (perf_counter()-start)*1000
    with ThreadPoolExecutor(max_workers=4) as pool:
        tiempos=sorted(pool.map(consultar,range(20)))
    print(f"OK 20 consultas concurrentes simuladas: mediana {tiempos[10]:.1f} ms; máximo {tiempos[-1]:.1f} ms",flush=True)


def main():
    with postgres_temporal() as (_,url):
        migrar(url,HEAD)
        if url.database!=DB or url.host!="127.0.0.1" or url.port==5432:raise RuntimeError("BD inesperada")
        os.environ.update(DATABASE_URL=url.render_as_string(hide_password=False),SECRET_KEY=secrets.token_hex(32),
             TURNERO_EMISION_ANONIMA="1",TURNERO_EVENTOS_LLAMADO="1",TURNERO_PANTALLAS="1",
             TURNERO_VISOR="1",TURNERO_OPERACION_ANONIMA="1")
        sys.path.insert(0,str(ROOT))
        from app import create_app,db,models
        from sqlalchemy import text
        app=create_app();app.config["TESTING"]=True
        try:
            with app.app_context():
                exigir(db.session.execute(text("SELECT current_database()")).scalar_one()==DB,"BD no temporal")
            ids,pw=crear_fixture(app,db,models);validar(app,db,models,ids,pw)
            print("RESULTADO: VALIDACION T4 EXITOSA",flush=True)
        finally:
            with app.app_context():db.session.remove();db.engine.dispose()


if __name__=="__main__":
    main()
