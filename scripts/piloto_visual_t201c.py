"""Vista temporal de recepción sin tocar la base ni servidor habituales."""
import os
from pathlib import Path
import secrets
import sys

from validar_t201a_postgres import postgres_temporal, migrar, HEAD, DB
from validar_t201b_emision import crear_fixture, exigir

ROOT = Path(__file__).resolve().parents[1]


def main():
    # No se aceptan URL ni puertos por argumentos: siempre se crea una instancia nueva.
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
        from app import create_app, db, models as m
        from sqlalchemy import text
        from werkzeug.serving import make_server

        app = create_app()
        app.config.update(TESTING=False, DEBUG=False)
        with app.app_context():
            exigir(db.session.execute(text("SELECT current_database()")).scalar_one() == DB,
                   "La aplicación no apunta a la base temporal")
        server = None
        try:
            ids, password = crear_fixture(app, db, m)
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
                db.session.get(m.Sede, ids["sede"]).nombre = "Clínica de demostración"
                db.session.get(m.Area, ids["caja"]).nombre = "Caja"
                db.session.get(m.Area, ids["destino"]).nombre = "Atención"
                db.session.get(m.Servicio, ids["servicio"]).nombre = "Consulta general"
                db.session.get(m.Servicio, ids["otro_servicio"]).nombre = "Estudios"
                db.session.commit()

            # Puerto asignado por el sistema, sólo loopback; no usa 5001 ni la DB habitual.
            server = make_server("127.0.0.1", 0, app, threaded=True)
            print("\n===== RECEPCIÓN PILOTO TEMPORAL =====", flush=True)
            print(f"URL: http://127.0.0.1:{server.server_port}/login", flush=True)
            print("Usuario temporal: test_t201b_a", flush=True)
            print(f"Contraseña temporal: {password}", flush=True)
            print("No compartas la contraseña. Sólo funciona en este piloto desechable.", flush=True)
            print("Prueba en navegador. Ctrl+C cierra el piloto y elimina su base de datos.", flush=True)
            server.serve_forever()
        except KeyboardInterrupt:
            print("\nCierre del piloto solicitado.", flush=True)
        finally:
            if server is not None:
                server.server_close()
            with app.app_context():
                db.session.remove()
                db.engine.dispose()


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print(f"PILOTO FALLIDO: {type(error).__name__}", file=sys.stderr)
        if isinstance(error, (AssertionError, RuntimeError)):
            print(str(error), file=sys.stderr)
        sys.exit(1)
