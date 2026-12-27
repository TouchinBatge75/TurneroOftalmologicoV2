"""Piloto visual de configuración de pantallas en una BD nueva y local."""
import os
from pathlib import Path
import secrets
import sys

from validar_t201a_postgres import postgres_temporal, migrar, DB
from validar_t201b_emision import crear_fixture, exigir
from validar_t301b_pantallas import crear_admin, HEAD

ROOT = Path(__file__).resolve().parents[1]


def main():
    with postgres_temporal() as (engine, url):
        migrar(url, HEAD)
        if url.database != DB or url.host != "127.0.0.1" or url.port == 5432:
            raise RuntimeError("Base temporal inesperada")
        os.environ["DATABASE_URL"] = url.render_as_string(hide_password=False)
        os.environ["SECRET_KEY"] = secrets.token_hex(32)
        os.environ["TURNERO_PANTALLAS"] = "1"
        sys.path.insert(0, str(ROOT))
        from app import create_app, db, models as m
        from sqlalchemy import text
        from werkzeug.serving import make_server
        app = create_app()
        app.config.update(TESTING=False, DEBUG=False)
        server = None
        try:
            with app.app_context():
                exigir(db.session.execute(text("SELECT current_database()")).scalar_one() == DB,
                       "BD inesperada")
            ids, password = crear_fixture(app, db, m)
            crear_admin(app, db, m, ids, password)
            with app.app_context():
                db.session.get(m.Sede, ids["sede"]).nombre = "Clínica de demostración"
                db.session.get(m.Area, ids["caja"]).nombre = "Caja"
                db.session.get(m.Area, ids["destino"]).nombre = "Consulta"
                for codigo, nombre, areas, voz in (
                    ("TV-01", "Sala de espera principal", [ids["caja"], ids["destino"]], True),
                    ("TV-02", "Sala de consulta", [ids["destino"]], False),
                ):
                    p = m.PantallaTurnero(sede_id=ids["sede"], codigo=codigo, nombre=nombre,
                                          activo=True, voz_activa=voz, version=1)
                    db.session.add(p)
                    db.session.flush()
                    for area_id in areas:
                        db.session.add(m.PantallaTurneroArea(pantalla_id=p.id, sede_id=p.sede_id,
                                                            area_id=area_id))
                db.session.commit()
            server = make_server("127.0.0.1", 0, app, threaded=True)
            print(f"URL: http://127.0.0.1:{server.server_port}/login", flush=True)
            print("Usuario temporal: test_t301b_admin", flush=True)
            print(f"Contraseña temporal: {password}", flush=True)
            print("Inicia sesión y entra en Pantallas desde Roles y permisos.", flush=True)
            print("No compartas la contraseña. Ctrl+C elimina el piloto.", flush=True)
            server.serve_forever()
        except KeyboardInterrupt:
            print("Cierre solicitado.", flush=True)
        finally:
            if server is not None:
                server.server_close()
            with app.app_context():
                db.session.remove()
                db.engine.dispose()


if __name__ == "__main__":
    main()
