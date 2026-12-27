"""Pantallas multizona, credenciales revocables, voz y puntos de llamado.
Revision ID: t301c0000001
Revises: t301b0000001
"""
from alembic import op
import sqlalchemy as sa

revision = "t301c0000001"
down_revision = "t301b0000001"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("pantallas_turnero", sa.Column("credencial_hash", sa.String(64), nullable=True))
    op.create_unique_constraint("uq_pantalla_credencial_hash", "pantallas_turnero", ["credencial_hash"])
    for nombre, tipo, defecto in [
        ("distribucion", sa.Integer(), "0"),
        ("escala", sa.Integer(), "100"),
        ("volumen", sa.Integer(), "100"),
        ("velocidad", sa.Integer(), "90"),
        ("repeticiones", sa.Integer(), "1"),
    ]:
        op.add_column("pantallas_turnero", sa.Column(nombre, tipo, nullable=False, server_default=defecto))
    op.create_check_constraint("ck_pantalla_distribucion", "pantallas_turnero", "distribucion IN (0,1,2,4,6,9)")
    op.create_check_constraint("ck_pantalla_escala", "pantallas_turnero", "escala BETWEEN 80 AND 150")
    op.create_check_constraint("ck_pantalla_volumen", "pantallas_turnero", "volumen BETWEEN 0 AND 100")
    op.create_check_constraint("ck_pantalla_velocidad", "pantallas_turnero", "velocidad BETWEEN 60 AND 140")
    op.create_check_constraint("ck_pantalla_repeticiones", "pantallas_turnero", "repeticiones BETWEEN 1 AND 3")
    op.add_column("eventos_llamado", sa.Column("punto_id", sa.Integer(), nullable=True))
    op.create_foreign_key("fk_evento_punto", "eventos_llamado", "consultorios", ["punto_id"], ["id"])
    op.add_column("eventos_llamado", sa.Column("clave_rellamado", sa.String(36), nullable=True))
    op.create_unique_constraint("uq_evento_clave_rellamado", "eventos_llamado", ["clave_rellamado"])
    op.create_index("ix_evento_sede_fecha_area_id", "eventos_llamado", ["sede_id", "fecha_llamado", "area_id", "id"])
    op.add_column("pantallas_turnero", sa.Column("visto_utc", sa.DateTime(), nullable=True))


def downgrade():
    op.execute("""DO $$ BEGIN
        IF EXISTS (SELECT 1 FROM pantallas_turnero WHERE credencial_hash IS NOT NULL OR visto_utc IS NOT NULL
                   OR distribucion <> 0 OR escala <> 100 OR volumen <> 100 OR velocidad <> 90 OR repeticiones <> 1)
        OR EXISTS (SELECT 1 FROM eventos_llamado WHERE punto_id IS NOT NULL OR clave_rellamado IS NOT NULL)
        THEN RAISE EXCEPTION 'T3.01C contiene configuración o llamados extendidos'; END IF;
    END $$;""")
    op.drop_column("pantallas_turnero", "visto_utc")
    op.drop_index("ix_evento_sede_fecha_area_id", table_name="eventos_llamado")
    op.drop_constraint("uq_evento_clave_rellamado", "eventos_llamado", type_="unique")
    op.drop_column("eventos_llamado", "clave_rellamado")
    op.drop_constraint("fk_evento_punto", "eventos_llamado", type_="foreignkey")
    op.drop_column("eventos_llamado", "punto_id")
    for c in ("repeticiones", "velocidad", "volumen", "escala", "distribucion"):
        op.drop_constraint("ck_pantalla_" + c, "pantallas_turnero", type_="check")
        op.drop_column("pantallas_turnero", c)
    op.drop_constraint("uq_pantalla_credencial_hash", "pantallas_turnero", type_="unique")
    op.drop_column("pantallas_turnero", "credencial_hash")
