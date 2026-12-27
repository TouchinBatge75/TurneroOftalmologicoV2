"""Integración HTTP real de emisión anónima en PostgreSQL desechable."""
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import secrets
import sys
from unittest.mock import patch
from uuid import uuid4

from validar_t201a_postgres import postgres_temporal, migrar, DB, HEAD

ROOT = Path(__file__).resolve().parents[1]
RUTA = "/api/turnos/anonimos"


def exigir(condicion, mensaje):
    if not condicion:
        raise AssertionError(mensaje)


def status(respuesta, esperado, paso):
    exigir(respuesta.status_code == esperado,
           f"{paso}: HTTP {respuesta.status_code}, esperado {esperado}")


def crear_fixture(app, db, m):
    password = secrets.token_hex(16)
    with app.app_context():
        sedes = [m.Sede(codigo=f"T201B-S{i}", nombre=f"Sede sintética {i}", activo=True)
                 for i in (1, 2)]
        caja = m.Area(codigo="CAJA", nombre="Caja sintética", genera_cola=True, activo=True)
        destino = m.Area(codigo="T201B_DESTINO", nombre="Destino sintético",
                         genera_cola=True, activo=True)
        rol = m.Rol(codigo="T201B_PRUEBA", nombre="Prueba emisión", activo=True)
        rol_sin = m.Rol(codigo="T201B_SIN_PERMISO", nombre="Prueba sin permiso", activo=True)
        db.session.add_all([*sedes, caja, destino, rol, rol_sin])
        db.session.flush()
        for sede in sedes:
            db.session.add_all([
                m.SedeArea(sede_id=sede.id, area_id=caja.id, activo=True),
                m.SedeArea(sede_id=sede.id, area_id=destino.id, activo=True),
            ])
        servicios = [
            m.Servicio(codigo=f"T201B-SERV-{i}", nombre=f"Servicio sintético {i}",
                       area_id=destino.id, activo=True, requiere_pago=True)
            for i in (1, 2)
        ]
        db.session.add_all(servicios)
        db.session.flush()
        for sede in sedes:
            for servicio in servicios:
                db.session.add(m.ServicioSede(
                    sede_id=sede.id, servicio_id=servicio.id, disponible=True,
                    modalidad="INTERNO", area_previa_id=caja.id,
                ))
        for codigo in ("recepcion_registrar", "turnos_ver", "turnos_llamar",
                       "turnos_iniciar", "turnos_mover"):
            permiso = m.Permiso.query.filter_by(codigo=codigo).first()
            if permiso is None:
                permiso = m.Permiso(codigo=codigo, nombre=codigo, activo=True)
                db.session.add(permiso)
                db.session.flush()
            else:
                permiso.activo = True
            db.session.add(m.RolPermiso(rol=rol.codigo, permiso_id=permiso.id))

        for cuenta, sede, tipo_rol, tiene_caja in (
            ("test_t201b_a", sedes[0], rol, True),
            ("test_t201b_b", sedes[0], rol, True),
            ("test_t201b_otra", sedes[1], rol, True),
            ("test_t201b_sinperm", sedes[0], rol_sin, True),
            ("test_t201b_sinarea", sedes[0], rol, False),
        ):
            operador = m.Operador(usuario=cuenta, nombre="Operador sintético",
                                  rol=tipo_rol.codigo, sede_id=sede.id, activo=True)
            operador.establecer_password(password)
            db.session.add(operador)
            db.session.flush()
            if tiene_caja:
                db.session.add(m.OperadorArea(operador_id=operador.id, sede_id=sede.id,
                                            area_id=caja.id, activo=True))
                db.session.add(m.OperadorArea(operador_id=operador.id, sede_id=sede.id,
                                            area_id=destino.id, activo=True))
        ids = {"sede": sedes[0].id, "otra_sede": sedes[1].id, "caja": caja.id,
               "destino": destino.id, "servicio": servicios[0].id,
               "otro_servicio": servicios[1].id}
        db.session.commit()
    return ids, password


def csrf(client):
    respuesta = client.get("/csrf-token")
    status(respuesta, 200, "obtener CSRF")
    return respuesta.get_json()["csrf_token"]


def login(app, usuario, password):
    client = app.test_client()
    respuesta = client.post("/auth/login", json={"usuario": usuario, "password": password},
                           headers={"X-CSRFToken": csrf(client)})
    status(respuesta, 200, "login sintético")
    return client, csrf(client)


def post(client, token, datos, ruta=RUTA):
    return client.post(ruta, json=datos, headers={"X-CSRFToken": token})


def validar(app, db, m, ids, password):
    def peticion():
        return {"sede_id": ids["sede"], "servicio_id": ids["servicio"],
                "idempotencia": str(uuid4()), "area_id": ids["caja"]}

    cliente, token = login(app, "test_t201b_a", password)
    anonimo = app.test_client()
    status(post(anonimo, csrf(anonimo), peticion()), 401, "sin autenticación")
    status(cliente.post(RUTA, json=peticion()), 400, "sin CSRF")
    status(post(cliente, token, dict(peticion(), sede_id=ids["otra_sede"])),
           403, "sede ajena")
    for cuenta in ("test_t201b_sinperm", "test_t201b_sinarea"):
        c, t = login(app, cuenta, password)
        status(post(c, t, peticion()), 403, cuenta)
    app.config["TURNERO_EMISION_ANONIMA"] = False
    status(post(cliente, token, peticion()), 404, "piloto deshabilitado")
    app.config["TURNERO_EMISION_ANONIMA"] = True
    status(post(cliente, token, dict(peticion(), nombre="DATO NO ADMITIDO")),
           400, "dato nominal")
    status(post(cliente, token, dict(peticion(), area_id=ids["destino"])),
           409, "salto de área previa")
    print("OK autenticación, CSRF, permiso, área, sede, flag, privacidad y destino", flush=True)

    with app.app_context():
        exigir(m.Atencion.query.count() == 0, "Solicitudes rechazadas crearon visitas")
        exigir(m.ConsecutivoTurnoDiario.query.count() == 0, "Rechazo consumió consecutivo")

    datos = peticion()
    primera = post(cliente, token, datos)
    status(primera, 201, "emisión inicial")
    emitida = primera.get_json()
    exigir(emitida["numero_publico"] == "A-001", "Primera numeración inesperada")
    exigir(emitida["area_inicial_id"] == ids["caja"], "Destino incorrecto")
    repetir = post(cliente, token, datos)
    status(repetir, 200, "reintento secuencial")
    exigir(repetir.get_json()["repetido"] is True and
           repetir.get_json()["atencion_id"] == emitida["atencion_id"], "Duplicado secuencial")
    status(post(cliente, token, dict(datos, servicio_id=ids["otro_servicio"])), 409,
           "reutilización de clave con servicio diferente")
    otro_operador, otro_token = login(app, "test_t201b_b", password)
    status(post(otro_operador, otro_token, datos), 409, "clave de otro operador")
    print("OK emisión A-001, repetición y rechazo de claves ajenas", flush=True)

    mismo = peticion()
    def intento(_):
        c, t = login(app, "test_t201b_a", password)
        r = post(c, t, mismo)
        exigir(r.status_code in (200, 201), f"Concurrencia HTTP {r.status_code}")
        return (r.status_code, r.get_json()["atencion_id"], r.get_json()["numero_publico"])

    with ThreadPoolExecutor(max_workers=4) as pool:
        resultados = list(pool.map(intento, range(8)))
    exigir(sorted(r[0] for r in resultados) == [200] * 7 + [201], "No hubo exactamente una creación")
    exigir(len({r[1] for r in resultados}) == 1 and {r[2] for r in resultados} == {"A-002"},
           "Reintentos emitieron números distintos")
    print("OK ocho solicitudes concurrentes con una sola clave: una visita A-002", flush=True)

    # Falla provocada después de insertar atención y turno, antes de confirmar.
    with patch.object(m, "HistorialTurno", side_effect=RuntimeError("falla sintética de historial")):
        fallida = post(cliente, token, peticion())
    status(fallida, 500, "falla inyectada")
    exigir("falla sintética" not in fallida.get_data(as_text=True), "Error interno expuesto")
    with app.app_context():
        exigir(m.Atencion.query.count() == 2 and m.TurnoArea.query.count() == 2
               and m.AtencionServicio.query.count() == 2 and m.HistorialTurno.query.count() == 4,
               "Rollback incompleto")
        exigir(m.ConsecutivoTurnoDiario.query.filter_by(sede_id=ids["sede"]).one().ultimo_numero == 2,
               "Rollback consumió número")
        exigir(m.Paciente.query.count() == 0 and m.Cita.query.count() == 0 and m.Pago.query.count() == 0,
               "Se crearon pacientes, citas o pagos")
        for a in m.Atencion.query.all():
            exigir(a.paciente_id is None and a.cita_id is None
                   and a.nombre_paciente == a.numero_publico, "La visita no es anónima")
        for item in m.AtencionServicio.query.all():
            exigir(item.requiere_pago is False and item.pagado is False, "Se creó requisito de cobro")
    print("OK rollback completo, anonimato, historial y sin cobros", flush=True)

    otro_sede_client, otro_sede_token = login(app, "test_t201b_otra", password)
    r = post(otro_sede_client, otro_sede_token, dict(peticion(), sede_id=ids["otra_sede"]))
    status(r, 201, "emisión otra sede")
    exigir(r.get_json()["numero_publico"] == "A-001", "La otra sede no reinició secuencia")
    print("OK emisión HTTP independiente por sede", flush=True)

    tid = emitida["turno_area_id"]
    for accion in ("llamar", "iniciar"):
        r = post(cliente, token, {}, f"/api/turnos/{tid}/{accion}")
        status(r, 200, accion)
        exigir(r.get_json()["turno"]["numero_publico"] == "A-001", "Número público cambió")
    r = post(cliente, token, {"area_id": ids["destino"], "servicio_id": ids["servicio"]},
             f"/api/turnos/{tid}/mover")
    status(r, 200, "mover")
    nuevo = r.get_json()["turno"]
    exigir(nuevo["numero_publico"] == "A-001" and nuevo["id"] != tid, "Número no persistió al mover")
    cola = cliente.get(f"/api/sedes/{ids['sede']}/areas/{ids['destino']}/turnos")
    status(cola, 200, "cola de destino")
    exigir(any(t["id"] == nuevo["id"] and t["numero_publico"] == "A-001"
               for t in cola.get_json()["turnos"]), "Cola no muestra número público")
    print("OK llamar, iniciar y mover; número estable A-001 en cola de destino", flush=True)


def main():
    if not __debug__:
        raise RuntimeError("No ejecutar con optimización.")
    with postgres_temporal() as (engine, url):
        migrar(url, HEAD)
        if url.database != DB or url.host != "127.0.0.1" or url.port == 5432:
            raise RuntimeError("Base de integración inesperada.")
        os.environ["DATABASE_URL"] = url.render_as_string(hide_password=False)
        os.environ["SECRET_KEY"] = secrets.token_hex(32)
        os.environ["TURNERO_EMISION_ANONIMA"] = "1"
        os.environ["TURNERO_EVENTOS_LLAMADO"] = "0"
        os.environ["TURNERO_VISOR"] = "0"
        os.environ["TURNERO_OPERACION_ANONIMA"] = "0"
        sys.path.insert(0, str(ROOT))
        from app import create_app, db, models
        app = create_app()
        app.config.update(TESTING=True)
        with app.app_context():
            from sqlalchemy import text
            exigir(db.session.execute(text("SELECT current_database()")).scalar_one() == DB,
                   "La aplicación no apunta a la base temporal")
        try:
            ids, password = crear_fixture(app, db, models)
            validar(app, db, models, ids, password)
            print("RESULTADO: VALIDACION T2.01B EXITOSA", flush=True)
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
