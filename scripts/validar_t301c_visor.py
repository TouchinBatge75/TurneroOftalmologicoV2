"""HTTP real, credenciales, delta y recuperación en PostgreSQL aislado."""
import os
from pathlib import Path
import secrets
import sys
from uuid import uuid4

from validar_t201a_postgres import postgres_temporal, migrar, DB
from validar_t201b_emision import crear_fixture, login, post, exigir, status, csrf
from validar_t301b_pantallas import crear_admin

ROOT = Path(__file__).resolve().parents[1]
HEAD = "t301c0000001"


def validar(app, db, m, ids, password):
    from app.visor_pantallas import nueva_credencial
    crear_admin(app, db, m, ids, password)
    with app.app_context():
        p = m.PantallaTurnero(sede_id=ids["sede"], codigo="TV-A", nombre="Sala A",
                              activo=True, voz_activa=True)
        token, p.credencial_hash = nueva_credencial()
        db.session.add(p)
        db.session.flush()
        pid = p.id
        db.session.add(m.PantallaTurneroArea(pantalla_id=pid,sede_id=ids["sede"],area_id=ids["caja"]))
        punto = m.Consultorio(sede_id=ids["sede"], area_id=ids["caja"], codigo="CAJA-01",
                             nombre="Ventanilla 1",activo=True)
        db.session.add(punto)
        db.session.flush()
        punto_id = punto.id
        db.session.commit()
    c,t=login(app,"test_t201b_a",password)
    otro,ot=login(app,"test_t201b_otra",password)
    admin,adt=login(app,"test_t301b_admin",password)
    tv=app.test_client()
    status(tv.get("/pantalla/feed"),401,"sin vincular")
    status(tv.get("/pantalla"),200,"shell")
    status(tv.post("/pantalla/vincular",json={"token":token}),400,"sin CSRF")
    status(post(tv,csrf(tv),{"token":"A"*43},"/pantalla/vincular"),403,"token falso")
    status(post(tv,csrf(tv),{"token":token},"/pantalla/vincular"),200,"vincular")
    tv2=app.test_client()
    status(post(tv2,csrf(tv2),{"token":token},"/pantalla/vincular"),403,"token consumido")
    status(tv.get("/admin/pantallas"),401,"TV no es operador")
    status(tv.get("/api/turnos"),401,"TV sin datos operativos")
    status(admin.get("/admin/pantallas"),200,"panel config")
    status(admin.get("/admin/puntos"),200,"panel puntos")
    status(admin.get("/pantalla/feed"),401,"admin no es pantalla")
    print("OK acceso de dispositivo, código de un solo uso, CSRF y privilegios separados",flush=True)

    def emitir(cliente=c,tk=t,sede=ids["sede"]):
        r=post(cliente,tk,{"sede_id":sede,"servicio_id":ids["servicio"],"area_id":ids["caja"],
                           "idempotencia":str(uuid4())})
        status(r,201,"emitir")
        return r.get_json()["turno_area_id"]

    def accion(tid,a,cliente=c,tk=t,**datos):
        return post(cliente,tk,datos,f"/api/turnos/{tid}/{a}")

    def feed(cursor=None,epoca=None):
        r=tv.get("/pantalla/feed",query_string={} if cursor is None else {"cursor":cursor,"epoca":epoca})
        status(r,200,"feed")
        exigir(r.headers["Cache-Control"]=="no-store","feed cacheable")
        return r.get_json()

    inicial=feed();exigir(inicial["reinicio"] and not inicial["eventos"],"snapshot inicial")
    a=emitir();b=emitir(otro,ot,ids["otra_sede"])
    status(accion(a,"llamar",punto_id=punto_id),200,"llamar punto")
    status(accion(b,"llamar",otro,ot),200,"otra sede")
    d=feed(inicial["cursor"],inicial["epoca"])
    exigir(not d["reinicio"] and len(d["eventos"])==1 and d["eventos"][0]["punto_id"]==punto_id and
           d["eventos"][0]["destino"]=="Ventanilla 1","punto o sede de evento incorrectos")
    exigir(set(d["eventos"][0])=={"id","area_id","punto_id","turno","fecha_turno","destino","llamado_utc"},
           "Campos inesperados en TV")
    exigir(not feed(d["cursor"],d["epoca"])["eventos"],"delta duplicado")
    status(accion(a,"iniciar"),200,"iniciar")
    r=accion(a,"mover",area_id=ids["destino"],servicio_id=ids["servicio"])
    status(r,200,"mover")
    status(accion(r.get_json()["turno"]["id"],"llamar"),200,"llamar en destino")
    exigir(not feed(d["cursor"],d["epoca"])["eventos"],"otra área filtrada incorrectamente")
    snap=feed();exigir(snap["reinicio"] and len(snap["snapshot"])==1,"recarga")
    print("OK snapshot, delta, destinos, privacidad y filtros por sede y área",flush=True)

    # Simula una interrupción y más de un lote sin depender del navegador.
    from app.models import EventoLlamado
    with app.app_context():
        e=EventoLlamado.query.filter_by(turno_area_id=a).one()
        for _ in range(105):
            db.session.add(EventoLlamado(sede_id=e.sede_id,area_id=e.area_id,turno_area_id=a,
                   fecha_turno=e.fecha_turno,numero_publico=e.numero_publico,destino=e.destino,
                   fecha_llamado=e.fecha_llamado,punto_id=punto_id))
        db.session.commit()
    lote=feed(d["cursor"],d["epoca"])
    exigir(lote["mas"] and len(lote["eventos"])==100,"lote de recuperación")
    final=feed(lote["cursor"],lote["epoca"])
    exigir(not final["mas"] and len(final["eventos"])==5,"recuperación incompleta")
    exigir(len({e["id"] for e in lote["eventos"]+final["eventos"]})==105,"eventos duplicados")
    with app.app_context():
        p=db.session.get(m.PantallaTurnero,pid)
        exigir(p.visto_utc is not None,"sin telemetría")
        p.version+=1
        db.session.add(m.PantallaTurneroArea(pantalla_id=pid,sede_id=ids["sede"],area_id=ids["destino"]))
        db.session.commit()
    cambiado=feed(final["cursor"],final["epoca"])
    exigir(cambiado["reinicio"] and len(cambiado["areas"])==2,"cambio de configuración")
    with app.app_context():
        db.session.get(m.Area,ids["destino"]).activo=False
        db.session.commit()
    desactivado=feed(cambiado["cursor"],cambiado["epoca"])
    exigir(desactivado["reinicio"] and len(desactivado["areas"])==1,"área inactiva")
    status(admin.post(f"/admin/pantallas/{pid}/credencial",data={"csrf_token":adt,"accion":"revocar"}),
           303,"revocar")
    status(tv.get("/pantalla/feed"),401,"revocación efectiva")
    print("OK reconexión paginada, reconfiguración, área inactiva y revocación",flush=True)


def main():
    with postgres_temporal() as (_,url):
        migrar(url,HEAD)
        if url.database!=DB or url.host!="127.0.0.1" or url.port==5432:
            raise RuntimeError("Base temporal inesperada")
        os.environ.update(DATABASE_URL=url.render_as_string(hide_password=False),SECRET_KEY=secrets.token_hex(32),
                          TURNERO_EMISION_ANONIMA="1",TURNERO_EVENTOS_LLAMADO="1",TURNERO_PANTALLAS="1",TURNERO_VISOR="1",
                          TURNERO_OPERACION_ANONIMA="0")
        sys.path.insert(0,str(ROOT))
        from app import create_app,db,models
        from sqlalchemy import text
        app=create_app();app.config.update(TESTING=True)
        try:
            with app.app_context():
                exigir(db.session.execute(text("SELECT current_database()")).scalar_one()==DB,"BD no temporal")
            ids,password=crear_fixture(app,db,models)
            validar(app,db,models,ids,password)
            print("RESULTADO: VALIDACION T3.01CDE EXITOSA",flush=True)
        finally:
            with app.app_context():
                db.session.remove();db.engine.dispose()


if __name__=="__main__":
    main()
