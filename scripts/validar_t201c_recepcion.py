"""Prueba renderizado y consultas del piloto en PostgreSQL desechable."""
import os
from pathlib import Path
import secrets
import sys

from validar_t201a_postgres import postgres_temporal, migrar, HEAD, DB
from validar_t201b_emision import crear_fixture, login, post, exigir, status, RUTA
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]


def validar(app, db, m, ids, password):
    with app.app_context():
        for codigo in ("recepcion_ver", "turnos_omitir"):
            permiso = m.Permiso.query.filter_by(codigo=codigo).first()
            if permiso is None:
                permiso = m.Permiso(codigo=codigo, nombre=codigo, activo=True)
                db.session.add(permiso)
                db.session.flush()
            else:
                permiso.activo = True
            db.session.add(m.RolPermiso(rol="T201B_PRUEBA", permiso_id=permiso.id))
        # Atención nominal ficticia preexistente; el nuevo endpoint no debe verla.
        legado = m.Atencion(folio="LEGADO-PILOTO", sede_id=ids["sede"],
                            nombre_paciente="NOMINAL-FICTICIO", tipo_llegada="SIN_CITA",
                            afiliado_al_llegar=False, estado="ACTIVA")
        db.session.add(legado)
        db.session.flush()
        db.session.add(m.TurnoArea(atencion_id=legado.id, area_id=ids["caja"],
                                  numero_turno="LEG-001", estado="ESPERA", tipo_prioridad="NORMAL"))
        db.session.commit()

    c, token = login(app, "test_t201b_a", password)
    query = "?sede_id=" + str(ids["sede"])
    app.config["TURNERO_EMISION_ANONIMA"] = False
    r = c.get("/recepcion")
    status(r, 200, "HTML legacy")
    exigir('id="registerForm"' in r.get_data(as_text=True), "No se conservó recepción anterior")
    status(c.get("/api/turnos/anonimos/opciones" + query), 404, "opciones deshabilitadas")
    app.config["TURNERO_EMISION_ANONIMA"] = True
    r = c.get("/recepcion")
    status(r, 200, "HTML piloto")
    html = r.get_data(as_text=True)
    exigir('id="emision"' in html and 'id="registerForm"' not in html and
           "NOMINAL-FICTICIO" not in html, "La plantilla no es anónima")
    for ruta in ("/static/js/recepcion_anonima.js", "/static/css/recepcion_anonima.css"):
        status(c.get(ruta), 200, "recurso piloto")
    print("OK recepción legacy/piloto y recursos estáticos", flush=True)

    url = "/api/turnos/anonimos/opciones" + query
    r = c.get(url)
    status(r, 200, "opciones")
    opciones = r.get_json()["opciones"]
    exigir(len(opciones) == 2, "Catálogo inesperado")
    exigir(all(set(x) == {"servicio_id","servicio","area_id","area"} and
                x["area_id"] == ids["caja"] for x in opciones), "Opciones exponen campos o destino incorrecto")
    status(c.get("/api/turnos/anonimos/opciones?sede_id=" + str(ids["otra_sede"])),
           403, "opciones sede ajena")
    print("OK opciones configuradas sin datos clínicos ni precios", flush=True)

    cola_url = "/api/turnos/anonimos/cola" + query
    r = c.get(cola_url)
    status(r, 200, "cola vacía")
    exigir(r.get_json()["turnos"] == [], "Fila nominal visible en cola piloto")
    datos = {"sede_id":ids["sede"], "servicio_id":ids["servicio"],
             "area_id":ids["caja"], "idempotencia":str(uuid4())}
    r = post(c, token, datos, RUTA)
    status(r, 201, "emisión desde contrato de UI")
    tid = r.get_json()["turno_area_id"]
    status(post(c, token, datos, RUTA), 200, "reintento UI")
    r = c.get(cola_url)
    status(r, 200, "cola emitida")
    filas = r.get_json()["turnos"]
    exigir(len(filas) == 1 and filas[0]["numero_publico"] == "A-001"
           and filas[0]["acciones"] == ["llamar"], "Cola anónima incorrecta")
    exigir(set(filas[0]) == {"id","numero_publico","fecha_turno","estado","acciones"},
           "Campos personales en cola")
    status(post(c, token, {}, f"/api/turnos/{tid}/llamar"), 200, "llamar desde cola")
    fila = c.get(cola_url).get_json()["turnos"][0]
    exigir(fila["estado"] == "LLAMADO" and fila["acciones"] == ["iniciar","omitir"],
           "Acciones de estado incorrectas")
    status(c.get("/api/turnos/anonimos/cola?sede_id=" + str(ids["otra_sede"])),
           403, "cola sede ajena")
    print("OK cola anónima, idempotencia, acciones y aislamiento", flush=True)
    print("RESULTADO: VALIDACION T2.01C EXITOSA", flush=True)


def main():
    with postgres_temporal() as (engine, url):
        migrar(url, HEAD)
        if url.database != DB or url.host != "127.0.0.1" or url.port == 5432:
            raise RuntimeError("Base temporal inesperada")
        os.environ["DATABASE_URL"] = url.render_as_string(hide_password=False)
        os.environ["SECRET_KEY"] = secrets.token_hex(32)
        os.environ["TURNERO_EMISION_ANONIMA"] = "1"
        os.environ["TURNERO_EVENTOS_LLAMADO"] = "0"
        os.environ["TURNERO_VISOR"] = "0"
        os.environ["TURNERO_OPERACION_ANONIMA"] = "0"
        sys.path.insert(0, str(ROOT))
        from app import create_app, db, models
        from sqlalchemy import text
        app = create_app()
        app.config.update(TESTING=True)
        with app.app_context():
            exigir(db.session.execute(text("SELECT current_database()")).scalar_one() == DB,
                   "La aplicación no apunta a la base temporal")
        try:
            ids, password = crear_fixture(app, db, models)
            validar(app, db, models, ids, password)
        finally:
            with app.app_context():
                db.session.remove()
                db.engine.dispose()


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print(f"VALIDACION FALLIDA: {type(error).__name__}", file=sys.stderr)
        if isinstance(error, (AssertionError, RuntimeError)):
            print(str(error), file=sys.stderr)
        sys.exit(1)
