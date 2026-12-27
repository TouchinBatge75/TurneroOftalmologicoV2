"""Piloto integral con datos sintéticos, ocho áreas y dos médicos."""
import os
import secrets
import sys
from pathlib import Path
from uuid import uuid4

from validar_t201a_postgres import postgres_temporal,migrar,DB
from validar_t201b_emision import crear_fixture,exigir,login,post,status
from validar_t4_operacion import HEAD,fixture_t4

ROOT=Path(__file__).resolve().parents[1]


def main():
    with postgres_temporal() as (_,url):
        migrar(url,HEAD)
        if url.database!=DB or url.host!="127.0.0.1" or url.port==5432:raise RuntimeError("BD inesperada")
        os.environ.update(DATABASE_URL=url.render_as_string(hide_password=False),SECRET_KEY=secrets.token_hex(32),
             TURNERO_EMISION_ANONIMA="1",TURNERO_EVENTOS_LLAMADO="1",TURNERO_PANTALLAS="1",
             TURNERO_VISOR="1",TURNERO_OPERACION_ANONIMA="1",TURNERO_COOKIE_SECURE="0")
        sys.path.insert(0,str(ROOT))
        from app import create_app,db,models as m
        from sqlalchemy import text
        from werkzeug.serving import make_server
        app=create_app();server=None
        try:
            with app.app_context():
                exigir(db.session.execute(text("SELECT current_database()")).scalar_one()==DB,"BD no temporal")
            ids,password=crear_fixture(app,db,m);fixture_t4(app,db,m,ids,password)
            demo=[]
            with app.app_context():
                db.session.get(m.Sede,ids["sede"]).nombre="Clínica de demostración"
                db.session.get(m.Area,ids["caja"]).nombre="Caja"
                db.session.get(m.Area,ids["destino"]).nombre="Consulta médica"
                db.session.get(m.Servicio,ids["servicio"]).nombre="Consulta general"
                op=m.Operador.query.filter_by(usuario="test_t201b_a").one()
                p=m.PantallaTurnero(sede_id=ids["sede"],codigo="TV-01",nombre="Sala de espera general",
                                    activo=True,voz_activa=True,distribucion=6)
                db.session.add(p);db.session.flush()
                areas=[ids["caja"],ids["destino"]]
                for n,nombre in enumerate(("Trabajo Social","Gabinete","Toma de cálculos","Enfermería","Farmacia","Asesoría visual"),1):
                    a=m.Area(codigo=f"DEMO-{n}",nombre=nombre,activo=True,genera_cola=True)
                    db.session.add(a);db.session.flush()
                    db.session.add(m.SedeArea(sede_id=ids["sede"],area_id=a.id,activo=True))
                    db.session.add(m.OperadorArea(operador_id=op.id,sede_id=ids["sede"],area_id=a.id,activo=True))
                    s=m.Servicio(codigo=f"DEMO-S-{n}",nombre=nombre,area_id=a.id,activo=True,requiere_pago=False)
                    db.session.add(s);db.session.flush()
                    db.session.add(m.ServicioSede(sede_id=ids["sede"],servicio_id=s.id,disponible=True,modalidad="INTERNO"))
                    demo.append((a.id,s.id));areas.append(a.id)
                db.session.flush()
                for aid in areas:db.session.add(m.PantallaTurneroArea(pantalla_id=p.id,sede_id=p.sede_id,area_id=aid))
                db.session.commit()
            # Eventos reales del flujo HTTP, exclusivamente con datos ficticios.
            c,t=login(app,"test_t201b_a",password)
            for i,(aid,sid) in enumerate(demo):
                r=post(c,t,{"sede_id":ids["sede"],"servicio_id":sid,"area_id":aid,"idempotencia":str(uuid4())})
                status(r,201,"emitir demo");tid=r.get_json()["turno_area_id"]
                if i<4:status(post(c,t,{"accion":"llamar"},f"/api/operacion/turnos/{tid}/accion"),200,"llamar demo")
            server=make_server("127.0.0.1",0,app,threaded=True)
            print(f"URL: http://127.0.0.1:{server.server_port}/login",flush=True)
            print("Admin: test_t301b_admin | Recepción: test_t201b_a | Médicos: test_t4_med1, test_t4_med2 | Kiosco: test_t4_kiosco",flush=True)
            print(f"Contraseña temporal: {password}",flush=True)
            print("Admin > Pantallas > Generar acceso TV; /pantalla en otro perfil de navegador. Activar voz en controles. En recepción entra a Operación por área.",flush=True)
            print("Los llamados ya emitidos son históricos en el visor; llama uno nuevo para oírlo. No compartas credenciales. Ctrl+C descarta el piloto.",flush=True)
            server.serve_forever()
        except KeyboardInterrupt:
            print("Cierre solicitado",flush=True)
        finally:
            if server:server.server_close()
            with app.app_context():db.session.remove();db.engine.dispose()


if __name__=="__main__":
    main()
