"""Piloto aislado con pantallas y operadores sintéticos, solo loopback."""
import os
import secrets
import sys
from pathlib import Path
from validar_t201a_postgres import postgres_temporal, migrar, DB
from validar_t201b_emision import crear_fixture, exigir
from validar_t301b_pantallas import crear_admin
from validar_t301c_visor import HEAD

ROOT=Path(__file__).resolve().parents[1]


def main():
    with postgres_temporal() as (_,url):
        migrar(url,HEAD)
        if url.database!=DB or url.host!="127.0.0.1" or url.port==5432:
            raise RuntimeError("BD temporal inesperada")
        os.environ.update(DATABASE_URL=url.render_as_string(hide_password=False),SECRET_KEY=secrets.token_hex(32),
                          TURNERO_EMISION_ANONIMA="1",TURNERO_EVENTOS_LLAMADO="1",
                          TURNERO_PANTALLAS="1",TURNERO_VISOR="1",TURNERO_OPERACION_ANONIMA="0")
        sys.path.insert(0,str(ROOT))
        from app import create_app,db,models as m
        from sqlalchemy import text
        from werkzeug.serving import make_server
        app=create_app();server=None
        try:
            with app.app_context():
                exigir(db.session.execute(text("SELECT current_database()")).scalar_one()==DB,"BD no temporal")
            ids,password=crear_fixture(app,db,m);crear_admin(app,db,m,ids,password)
            with app.app_context():
                db.session.get(m.Sede,ids["sede"]).nombre="Clínica de demostración"
                db.session.get(m.Area,ids["caja"]).nombre="Caja"
                db.session.get(m.Area,ids["destino"]).nombre="Consulta"
                permisos=("recepcion_ver","turnos_omitir")
                for codigo in permisos:
                    p=m.Permiso.query.filter_by(codigo=codigo).first()
                    if p is None:
                        p=m.Permiso(codigo=codigo,nombre=codigo,activo=True);db.session.add(p);db.session.flush()
                    p.activo=True
                    if not m.RolPermiso.query.filter_by(rol="T201B_PRUEBA",permiso_id=p.id).first():
                        db.session.add(m.RolPermiso(rol="T201B_PRUEBA",permiso_id=p.id))
                p=m.PantallaTurnero(sede_id=ids["sede"],codigo="TV-01",nombre="Sala principal",activo=True,voz_activa=True)
                db.session.add(p);db.session.flush()
                areas=[ids["caja"],ids["destino"]]
                for n,nombre in enumerate(("Trabajo Social","Gabinete","Toma de cálculos","Enfermería","Farmacia","Asesoría visual"),1):
                    a=m.Area(codigo=f"DEMO-{n}",nombre=nombre,activo=True,genera_cola=True)
                    db.session.add(a);db.session.flush()
                    db.session.add(m.SedeArea(sede_id=ids["sede"],area_id=a.id,activo=True));areas.append(a.id)
                db.session.flush()
                for aid in areas:
                    db.session.add(m.PantallaTurneroArea(pantalla_id=p.id,sede_id=p.sede_id,area_id=aid))
                db.session.commit()
            server=make_server("127.0.0.1",0,app,threaded=True)
            print(f"URL: http://127.0.0.1:{server.server_port}/login",flush=True)
            print("Administrador: test_t301b_admin | Operador: test_t201b_a",flush=True)
            print(f"Contraseña temporal: {password}",flush=True)
            print("Admin: Pantallas > Generar acceso TV. Abre /pantalla en otro perfil de navegador. Vincula y prueba audio. Recepción: emite y llama.",flush=True)
            print("No compartas la contraseña o código. Ctrl+C elimina el piloto.",flush=True)
            server.serve_forever()
        except KeyboardInterrupt:
            print("Cierre solicitado.",flush=True)
        finally:
            if server: server.server_close()
            with app.app_context(): db.session.remove();db.engine.dispose()


if __name__=="__main__":
    main()
