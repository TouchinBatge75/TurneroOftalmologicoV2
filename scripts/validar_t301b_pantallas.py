"""Prueba de administración de pantallas con PostgreSQL desechable."""
import os
from pathlib import Path
import secrets
import sys

from validar_t201a_postgres import postgres_temporal, migrar, DB
from validar_t201b_emision import crear_fixture, login, csrf, exigir, status

ROOT = Path(__file__).resolve().parents[1]
HEAD = "t301c0000001"
RUTA = "/admin/pantallas"


def crear_admin(app, db, m, ids, password):
    with app.app_context():
        permiso = m.Permiso.query.filter_by(codigo="permisos_gestionar").first()
        if permiso is None:
            permiso = m.Permiso(codigo="permisos_gestionar", nombre="Administrar permisos", activo=True)
            db.session.add(permiso)
            db.session.flush()
        permiso.activo = True
        if not m.RolPermiso.query.filter_by(rol="ADMIN", permiso_id=permiso.id).first():
            db.session.add(m.RolPermiso(rol="ADMIN", permiso_id=permiso.id))
        db.session.add(m.Operador(usuario="test_t301b_admin", nombre="Admin sintético",
                                 rol="ADMIN", sede_id=ids["sede"], activo=True))
        db.session.flush()
        admin = m.Operador.query.filter_by(usuario="test_t301b_admin").one()
        admin.establecer_password(password)
        exclusiva = m.Area(codigo="T301B_EXCLUSIVA", nombre="Área exclusiva",
                           genera_cola=True, activo=True)
        db.session.add(exclusiva)
        db.session.flush()
        db.session.add(m.SedeArea(sede_id=ids["otra_sede"], area_id=exclusiva.id, activo=True))
        exclusiva_id = exclusiva.id
        db.session.commit()
    return exclusiva_id


def validar(app, db, m, ids, password):
    from sqlalchemy.exc import IntegrityError
    exclusiva_id = crear_admin(app, db, m, ids, password)
    cliente, token = login(app, "test_t301b_admin", password)
    operador, op_token = login(app, "test_t201b_a", password)
    anon = app.test_client()
    status(anon.get(RUTA), 401, "sin sesión")
    status(operador.get(RUTA), 403, "operador no administrador")
    status(operador.post(RUTA, data={"csrf_token": op_token}), 403, "mutación no autorizada")
    app.config["TURNERO_PANTALLAS"] = False
    status(cliente.get(RUTA), 404, "flag desactivado")
    app.config["TURNERO_PANTALLAS"] = True
    r = cliente.get(RUTA)
    status(r, 200, "panel admin")
    exigir("Pantallas de espera" in r.get_data(as_text=True), "No renderiza panel")
    exigir("no-store" in r.headers.get("Cache-Control", ""), "Panel cacheable")
    status(cliente.get("/static/css/admin_pantallas.css"), 200, "CSS")
    status(cliente.get("/static/js/admin_pantallas.js"), 200, "JS")

    def guardar(**cambios):
        datos = {"csrf_token": token, "sede_id": ids["sede"], "codigo": "TV-01",
                 "nombre": "Sala principal", "activo": "1", "voz_activa": "1",
                 "area_id": [str(ids["caja"]), str(ids["destino"])]}
        datos.update(cambios)
        return cliente.post(RUTA, data=datos)

    status(cliente.post(RUTA, data={"sede_id": ids["sede"]}), 400, "sin CSRF")
    status(guardar(area_id=[str(exclusiva_id)]), 400, "área de otra sede")
    status(guardar(area_id=[]), 400, "pantalla activa sin áreas")
    status(guardar(area_id=[str(ids["caja"])] * 2), 400, "área duplicada")
    with app.app_context():
        exigir(m.PantallaTurnero.query.count() == 0, "Rechazo persistió una pantalla")
    status(guardar(), 303, "crear pantalla")
    status(guardar(), 409, "código repetido en misma sede")
    status(guardar(sede_id=ids["otra_sede"], area_id=[str(exclusiva_id)]), 303,
           "mismo código en otra sede")
    with app.app_context():
        p = m.PantallaTurnero.query.filter_by(sede_id=ids["sede"]).one()
        exigir(p.activo and p.voz_activa and p.version == 1, "Datos de pantalla incorrectos")
        pantalla_id = p.id
        exigir(m.PantallaTurneroArea.query.filter_by(pantalla_id=p.id).count() == 2,
               "No guardó las dos áreas")
        exigir(m.PantallaTurnero.query.count() == 2, "Número de pantallas incorrecto")
    print("OK autenticación, CSRF, flag, registro, áreas y códigos por sede", flush=True)

    status(cliente.get(f"{RUTA}?sede_id={ids['otra_sede']}&editar={pantalla_id}"), 404,
           "editar pantalla de sede incorrecta")
    status(guardar(pantalla_id=pantalla_id, version=1, sede_id=ids["otra_sede"]), 404,
           "cambiar sede de pantalla")
    status(guardar(pantalla_id=pantalla_id, version=1, voz_activa="0",
                   nombre="Sala renovada", area_id=[str(ids["destino"])]), 303, "editar")
    status(guardar(pantalla_id=pantalla_id, version=1), 409, "edición obsoleta")
    with app.app_context():
        p = db.session.get(m.PantallaTurnero, pantalla_id)
        exigir(p.nombre == "Sala renovada" and not p.voz_activa and p.version == 2,
               "Actualización de configuración incorrecta")
        exigir([a.area_id for a in m.PantallaTurneroArea.query.filter_by(pantalla_id=p.id).all()]
               == [ids["destino"]], "No reemplazó asignaciones")
        # Intento de escritura directa, independiente de las validaciones HTTP.
        db.session.add(m.PantallaTurneroArea(pantalla_id=p.id, sede_id=ids["otra_sede"],
                                           area_id=exclusiva_id))
        try:
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
        else:
            raise AssertionError("FK permitió mezclar sedes")
        db.session.add(m.PantallaTurneroArea(pantalla_id=pantalla_id, sede_id=ids["sede"],
                                           area_id=exclusiva_id))
        try:
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
        else:
            raise AssertionError("FK permitió área no asignada a sede")
    r = cliente.get(f"{RUTA}?sede_id={ids['sede']}&editar={pantalla_id}")
    status(r, 200, "render editar")
    exigir("Sala renovada" in r.get_data(as_text=True), "No aparece pantalla editada")
    status(guardar(pantalla_id=pantalla_id, version=2, activo="0", area_id=[]),
           303, "desactivar sin eliminar")
    with app.app_context():
        p = db.session.get(m.PantallaTurnero, pantalla_id)
        exigir(not p.activo and p.version == 3, "No conserva pantalla desactivada")
        exigir(m.PantallaTurneroArea.query.filter_by(pantalla_id=p.id).count() == 0,
               "Asignaciones no eliminadas")
    print("OK edición, versión, desactivación y restricciones PostgreSQL", flush=True)

    # El permiso existente mantiene su denegación individual.
    with app.app_context():
        admin_id = m.Operador.query.filter_by(usuario="test_t301b_admin").one().id
        permiso_id = m.Permiso.query.filter_by(codigo="permisos_gestionar").one().id
        db.session.add(m.OperadorPermiso(operador_id=admin_id, permiso_id=permiso_id, permitido=False))
        db.session.commit()
    status(cliente.get(RUTA), 403, "denegación individual")
    print("OK denegación individual de permisos", flush=True)


def main():
    with postgres_temporal() as (engine, url):
        migrar(url, HEAD)
        if url.database != DB or url.host != "127.0.0.1" or url.port == 5432:
            raise RuntimeError("Base temporal inesperada")
        os.environ["DATABASE_URL"] = url.render_as_string(hide_password=False)
        os.environ["SECRET_KEY"] = secrets.token_hex(32)
        os.environ["TURNERO_PANTALLAS"] = "1"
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
            print("RESULTADO: VALIDACION T3.01B EXITOSA", flush=True)
        finally:
            with app.app_context():
                db.session.remove()
                db.engine.dispose()


if __name__ == "__main__":
    main()
