"""Valida T2.01A contra PostgreSQL real y desechable. No usa la BD existente."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import importlib.util
import os
from pathlib import Path
import secrets
import subprocess
import sys
import time
import uuid

ROOT = Path(__file__).resolve().parents[1]
DB = "turnero_t201a_test"
USER = "turnero_pruebas"
BASE = "d2686ead492d"
HEAD = "t201a0000001"


def docker(*args):
    # Nunca imprime los argumentos de docker run (incluyen clave efímera).
    result = subprocess.run(["docker", *args], capture_output=True, text=True, timeout=120)
    if result.returncode:
        raise RuntimeError(f"Docker {args[0]} falló (código {result.returncode}).")
    return result.stdout.strip()


def cargar_numerador():
    spec = importlib.util.spec_from_file_location(
        "numeracion_integracion_t201a", ROOT / "app" / "numeracion_turnos.py"
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module.reservar_numero_turno


@contextmanager
def postgres_temporal():
    from sqlalchemy import create_engine, text
    from sqlalchemy.engine import URL
    from sqlalchemy.exc import OperationalError

    token = uuid.uuid4().hex
    nombre = f"turnero-t201a-{token[:12]}"
    password = secrets.token_hex(24)
    creado = False
    engine = None
    try:
        docker("run", "--pull=never", "--rm", "-d", "--name", nombre,
               "--label", f"turnero.t201a={token}",
               "-e", f"POSTGRES_DB={DB}", "-e", f"POSTGRES_USER={USER}",
               "-e", f"POSTGRES_PASSWORD={password}",
               "-p", "127.0.0.1::5432", "postgres:16")
        creado = True
        endpoint = docker("port", nombre, "5432/tcp")
        if not endpoint.startswith("127.0.0.1:") or "\n" in endpoint:
            raise RuntimeError("Puerto temporal inesperado.")
        port = int(endpoint.rsplit(":", 1)[1])
        url = URL.create("postgresql+psycopg", username=USER, password=password,
                         host="127.0.0.1", port=port, database=DB)
        engine = create_engine(url, connect_args={"connect_timeout": 3}, pool_pre_ping=True)
        for _ in range(60):
            try:
                with engine.connect() as conn:
                    actual = conn.execute(text("SELECT current_database()")).scalar_one()
                if actual != DB:
                    raise RuntimeError("Base inesperada: prueba cancelada.")
                break
            except OperationalError:
                time.sleep(1)
        else:
            raise RuntimeError("PostgreSQL temporal no estuvo disponible.")
        print(f"OK PostgreSQL temporal: {nombre}, puerto {port}", flush=True)
        yield engine, url
    finally:
        if engine is not None:
            engine.dispose()
        if creado:
            # El nombre aleatorio y la etiqueta confirman que no se elimina otro contenedor.
            etiqueta = subprocess.run(
                ["docker", "inspect", "--format", '{{index .Config.Labels "turnero.t201a"}}', nombre],
                capture_output=True, text=True, timeout=30,
            )
            if etiqueta.returncode == 0 and etiqueta.stdout.strip() == token:
                docker("rm", "-f", "-v", nombre)
                print(f"OK contenedor temporal eliminado: {nombre}", flush=True)
            elif etiqueta.returncode == 0:
                raise RuntimeError(f"Etiqueta inesperada: no se elimina {nombre}.")
            else:
                # --rm puede retirarlo automáticamente si terminó.
                print(f"Verificar cierre del contenedor temporal {nombre}.", flush=True)


def migrar(url, revision):
    # No lee DATABASE_URL de la .env original. El proceso hijo recibe
    # exclusivamente la URL del contenedor temporal generado por este script.
    if url.database != DB or url.host != "127.0.0.1" or url.port == 5432:
        raise RuntimeError("URL temporal no válida.")
    env = os.environ.copy()
    env["DATABASE_URL"] = url.render_as_string(hide_password=False)
    env["SECRET_KEY"] = secrets.token_hex(32)
    env["FLASK_SKIP_DOTENV"] = "1"
    subprocess.run(
        [sys.executable, "-m", "flask", "--app", "app:create_app", "db", "upgrade", revision],
        cwd=ROOT, env=env, check=True, timeout=240,
    )


def validar(engine, url):
    from sqlalchemy import text
    from sqlalchemy.exc import IntegrityError, DBAPIError

    reservar = cargar_numerador()
    migrar(url, BASE)
    with engine.begin() as c:
        assert c.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == BASE
        sedes = []
        for codigo in ("T201A-S1", "T201A-S2"):
            sedes.append(c.execute(text("""
                INSERT INTO sedes(codigo,nombre,activo,fecha_creacion)
                VALUES (:codigo,:codigo,true,now()) RETURNING id
            """), {"codigo": codigo}).scalar_one())
        s1, s2 = sedes
        c.execute(text("""
            INSERT INTO atenciones(folio,sede_id,nombre_paciente,tipo_llegada,
                afiliado_al_llegar,estado,fecha_hora_llegada)
            VALUES ('LEGADO-PRUEBA',:sede,'TEST SINTETICO','SIN_CITA',false,'ACTIVA',now())
        """), {"sede": s1})
    print("OK migraciones históricas y registro sintético previo", flush=True)

    migrar(url, HEAD)
    with engine.begin() as c:
        assert c.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == HEAD
        legado = c.execute(text("""
            SELECT nombre_paciente, fecha_turno, consecutivo_turno
            FROM atenciones WHERE folio='LEGADO-PRUEBA'
        """)).one()
        assert tuple(legado) == ("TEST SINTETICO", None, None)
        hoy = c.execute(text("""
            SELECT CAST(statement_timestamp() AT TIME ZONE 'America/Mexico_City' AS DATE)
        """)).scalar_one()
        c.execute(text("""
            INSERT INTO consecutivos_turno_diario(sede_id,fecha_operativa,ultimo_numero)
            VALUES (:sede,:hoy - 1,99)
        """), {"sede": s1, "hoy": hoy})
    print("OK migración T2.01A sin alterar dato histórico", flush=True)

    def emitir(sede):
        with engine.begin() as c:
            numero = reservar(c, sede)
            c.execute(text("""
                INSERT INTO atenciones(folio,sede_id,nombre_paciente,tipo_llegada,
                    afiliado_al_llegar,estado,fecha_hora_llegada,fecha_turno,consecutivo_turno)
                VALUES (:folio,:sede,:alias,'SIN_CITA',false,'ACTIVA',now(),:fecha,:numero)
            """), {"folio": f"T-{uuid.uuid4().hex[:24]}",
                   "sede": sede, "alias": numero.numero_publico,
                   "fecha": numero.fecha_operativa, "numero": numero.consecutivo})
            return numero

    with ThreadPoolExecutor(max_workers=8) as pool:
        numeros = list(pool.map(lambda _: emitir(s1), range(16)))
    assert all(n.fecha_operativa == hoy for n in numeros), "Cambio de día durante la prueba: repetir."
    assert sorted(n.consecutivo for n in numeros) == list(range(1, 17))
    print("OK 16 reservas concurrentes únicas (A-001 a A-016); reinicio diario", flush=True)

    otro = emitir(s2)
    assert otro.fecha_operativa == hoy and otro.numero_publico == "A-001"
    print("OK numeración independiente por sede", flush=True)

    with engine.connect() as c:
        tx = c.begin()
        reservado = reservar(c, s1)
        assert reservado.consecutivo == 17 and reservado.fecha_operativa == hoy
        tx.rollback()
    siguiente = emitir(s1)
    assert siguiente.consecutivo == 17 and siguiente.fecha_operativa == hoy
    print("OK rollback no consume consecutivo", flush=True)

    def insertar_invalido(numero, fecha, paciente=None, sede=s1, sqlstate="23514"):
        try:
            with engine.begin() as c:
                c.execute(text("""
                    INSERT INTO atenciones(folio,sede_id,paciente_id,nombre_paciente,
                        tipo_llegada,afiliado_al_llegar,estado,fecha_hora_llegada,
                        fecha_turno,consecutivo_turno)
                    VALUES (:folio,:sede,:paciente,'TEST','SIN_CITA',false,'ACTIVA',now(),:fecha,:numero)
                """), {"folio": f"X-{uuid.uuid4().hex[:24]}", "sede": sede,
                       "numero": numero, "fecha": fecha, "paciente": paciente})
        except IntegrityError as e:
            assert getattr(e.orig, "sqlstate", None) == sqlstate
        else:
            raise AssertionError("La restricción debía rechazar el registro.")

    insertar_invalido(1, hoy, sqlstate="23505")
    insertar_invalido(None, hoy)
    insertar_invalido(0, hoy)
    insertar_invalido(99, hoy, paciente=1)
    insertar_invalido(99, hoy, sede=None)
    print("OK unicidad, campos vinculados, valor positivo, sede y anonimato", flush=True)

    # Verificar que el downgrade guardado rechaza borrar numeración, sin invocar
    # el CLI contra otro entorno. Importar exclusivamente la revisión local.
    spec = importlib.util.spec_from_file_location(
        "revision_t201a", ROOT / "migrations" / "versions" / "t201a0000001_numeracion_diaria.py"
    )
    revision = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(revision)
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    try:
        with engine.begin() as c:
            with Operations.context(MigrationContext.configure(c)):
                revision.downgrade()
    except DBAPIError as e:
        assert getattr(e.orig, "sqlstate", None) == "P0001"
        assert "downgrade bloqueado" in str(e.orig)
    else:
        raise AssertionError("El downgrade debía quedar bloqueado.")
    print("OK downgrade bloqueado cuando existe numeración", flush=True)
    print("RESULTADO: VALIDACION T2.01A EXITOSA", flush=True)


if __name__ == "__main__":
    try:
        # Requiere el entorno virtual existente; no instalar ni modificar dependencias.
        import sqlalchemy
        import psycopg
        import alembic
        if not (ROOT / "migrations" / "versions" / "t201a0000001_numeracion_diaria.py").is_file():
            raise RuntimeError("No se encontró la migración T2.01A.")
        with postgres_temporal() as (engine, url):
            validar(engine, url)
    except Exception as e:
        # No imprimir URLs, credenciales ni trazas de conexión.
        print(f"VALIDACION FALLIDA: {type(e).__name__}", file=sys.stderr)
        if isinstance(e, (RuntimeError, AssertionError)):
            print(str(e), file=sys.stderr)
        sys.exit(1)
