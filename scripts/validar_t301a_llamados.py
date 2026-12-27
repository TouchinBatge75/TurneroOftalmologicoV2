"""Prueba HTTP de eventos de llamado en PostgreSQL temporal, sin BD operativa."""
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import secrets
import sys
from unittest.mock import patch
from uuid import uuid4

from validar_t201a_postgres import postgres_temporal, migrar, DB
from validar_t201b_emision import crear_fixture, login, post, exigir, status, csrf

ROOT = Path(__file__).resolve().parents[1]
HEAD = "t301c0000001"


def validar(app, db, m, ids, password):
    from app import eventos_llamado
    with app.app_context():
        permiso = m.Permiso.query.filter_by(codigo="turnos_omitir").first()
        if permiso is None:
            permiso = m.Permiso(codigo="turnos_omitir", nombre="Omitir", activo=True)
            db.session.add(permiso)
            db.session.flush()
        permiso.activo = True
        db.session.add(m.RolPermiso(rol="T201B_PRUEBA", permiso_id=permiso.id))
        legado = m.Atencion(folio="LEGADO-T301A", sede_id=ids["sede"],
                            nombre_paciente="NOMINAL-FICTICIO", tipo_llegada="SIN_CITA",
                            afiliado_al_llegar=False, estado="ACTIVA")
        db.session.add(legado)
        db.session.flush()
        turno = m.TurnoArea(atencion_id=legado.id, area_id=ids["caja"],
                           numero_turno="LEG-001", estado="ESPERA", tipo_prioridad="NORMAL")
        db.session.add(turno)
        db.session.flush()
        legado_id = turno.id
        db.session.commit()

    c, t = login(app, "test_t201b_a", password)
    otro, ot = login(app, "test_t201b_otra", password)

    def emitir(cliente=c, token=t, sede=ids["sede"]):
        r = post(cliente, token, {"sede_id": sede, "servicio_id": ids["servicio"],
                                 "area_id": ids["caja"], "idempotencia": str(uuid4())})
        status(r, 201, "emisión")
        return r.get_json()["turno_area_id"]

    def accion(tid, nombre="llamar", cliente=c, token=t):
        return post(cliente, token, {}, f"/api/turnos/{tid}/{nombre}")

    def eventos():
        with app.app_context():
            return [(e.id, e.sede_id, e.area_id, e.turno_area_id,
                     e.numero_publico, e.destino)
                    for e in m.EventoLlamado.query.order_by(m.EventoLlamado.id).all()]

    a = emitir()
    b = emitir()
    z = emitir(otro, ot, ids["otra_sede"])
    exigir(eventos() == [], "Emitir no debe anunciar")
    status(accion(legado_id), 200, "llamado legacy")
    exigir(eventos() == [], "Un turno nominal generó evento")
    app.config["TURNERO_EVENTOS_LLAMADO"] = False
    status(accion(b), 200, "flag deshabilitado")
    exigir(eventos() == [], "Flag deshabilitado no respetado")
    status(accion(b, "omitir"), 200, "omitir")
    app.config["TURNERO_EVENTOS_LLAMADO"] = True
    status(accion(a, cliente=otro, token=ot), 403, "sede ajena")
    for cuenta in ("test_t201b_sinperm", "test_t201b_sinarea"):
        x, xt = login(app, cuenta, password)
        status(accion(a, cliente=x, token=xt), 403, cuenta)
    anon = app.test_client()
    status(accion(a, cliente=anon, token=csrf(anon)), 401, "sin login")
    status(c.post(f"/api/turnos/{a}/llamar", json={}), 400, "sin CSRF")
    exigir(eventos() == [], "Rechazo generó evento")
    print("OK flags, autorización, CSRF, anonimato y ausencia de anuncios al emitir", flush=True)

    def simultaneo(_):
        x, xt = login(app, "test_t201b_a", password)
        return accion(a, cliente=x, token=xt).status_code

    with ThreadPoolExecutor(max_workers=4) as pool:
        resultados = list(pool.map(simultaneo, range(8)))
    exigir(sorted(resultados) == [200] + [409] * 7,
           f"Llamados concurrentes: {resultados}")
    filas = eventos()
    exigir(len(filas) == 1 and filas[0][1:] ==
           (ids["sede"], ids["caja"], a, "A-001", "Caja sintética"),
           "Evento inicial incorrecto")
    with app.app_context():
        exigir(m.HistorialTurno.query.filter_by(turno_area_id=a, accion="TURNO_LLAMADO").count() == 1,
               "Historial duplicado")
    status(accion(a), 409, "llamado repetido")
    status(accion(a, "omitir"), 200, "omitir para volver a llamar")
    status(accion(a), 200, "segundo llamado")
    filas = eventos()
    exigir(len(filas) == 2 and filas[1][0] > filas[0][0] and
           filas[1][1:] == filas[0][1:], "Segundo llamado no tiene evento propio")
    print("OK concurrencia, repetición rechazada y nuevo llamado después de omitir", flush=True)

    original = eventos_llamado.registrar_llamado
    def falla(session, turno):
        original(session, turno)
        session.flush()
        raise RuntimeError("falla sintética después del INSERT")

    with patch.object(eventos_llamado, "registrar_llamado", side_effect=falla):
        r = accion(b)
        status(r, 500, "rollback del evento")
        exigir("falla sintética" not in r.get_data(as_text=True), "Error interno expuesto")
    exigir(eventos() == filas, "Evento confirmado pese a la falla")
    with app.app_context():
        exigir(db.session.get(m.TurnoArea, b).estado == "ESPERA", "Cambio de estado no revertido")
        # El único llamado anterior corresponde a la prueba con flag apagado.
        exigir(m.HistorialTurno.query.filter_by(turno_area_id=b, accion="TURNO_LLAMADO").count() == 1,
               "Historial de fallo confirmado")
    status(accion(b), 200, "reintento después del rollback")
    status(accion(z, cliente=otro, token=ot), 200, "llamado de otra sede")
    filas = eventos()
    exigir(len(filas) == 4 and filas[-1][1:] ==
           (ids["otra_sede"], ids["caja"], z, "A-001", "Caja sintética"),
           "Evento de otra sede incorrecto")
    status(accion(a, "iniciar"), 200, "iniciar")
    r = post(c, t, {"area_id": ids["destino"], "servicio_id": ids["servicio"]},
             f"/api/turnos/{a}/mover")
    status(r, 200, "mover")
    nuevo = r.get_json()["turno"]["id"]
    exigir(eventos() == filas, "Iniciar o mover generó anuncio")
    status(accion(nuevo), 200, "llamar desde destino")
    filas = eventos()
    exigir(len(filas) == 5 and filas[-1][1:] ==
           (ids["sede"], ids["destino"], nuevo, "A-001", "Destino sintético"),
           "Número público o destino incorrecto")
    with app.app_context():
        e = m.EventoLlamado.query.filter_by(turno_area_id=nuevo).one()
        turno = db.session.get(m.TurnoArea, nuevo)
        exigir(e.fecha_turno == turno.atencion.fecha_turno and e.fecha_llamado == turno.fecha_llamado,
               "Fechas no coinciden")
        exigir(set(m.EventoLlamado.__table__.columns.keys()) ==
               {"id", "sede_id", "area_id", "turno_area_id", "fecha_turno",
                "numero_publico", "destino", "fecha_llamado", "punto_id", "clave_rellamado"}, "Campos no previstos")
    print("OK rollback completo, reintento, separación por sede y estabilidad del número", flush=True)


def main():
    with postgres_temporal() as (engine, url):
        migrar(url, HEAD)
        if url.database != DB or url.host != "127.0.0.1" or url.port == 5432:
            raise RuntimeError("Base temporal inesperada")
        os.environ["DATABASE_URL"] = url.render_as_string(hide_password=False)
        os.environ["SECRET_KEY"] = secrets.token_hex(32)
        os.environ["TURNERO_EMISION_ANONIMA"] = "1"
        os.environ["TURNERO_EVENTOS_LLAMADO"] = "1"
        os.environ["TURNERO_VISOR"] = "0"
        os.environ["TURNERO_OPERACION_ANONIMA"] = "0"
        sys.path.insert(0, str(ROOT))
        from app import create_app, db, models
        from sqlalchemy import text
        app = create_app()
        app.config.update(TESTING=True)
        try:
            with app.app_context():
                exigir(db.session.execute(text("SELECT current_database()")).scalar_one() == DB,
                       "La aplicación no usa la BD temporal")
            ids, password = crear_fixture(app, db, models)
            validar(app, db, models, ids, password)
            print("RESULTADO: VALIDACION T3.01A EXITOSA", flush=True)
        finally:
            with app.app_context():
                db.session.remove()
                db.engine.dispose()


if __name__ == "__main__":
    main()
