"""Plan de tránsito anónimo y consultas operativas.
Revision ID: t40100000001
Revises: t301c0000001
"""
from alembic import op
import sqlalchemy as sa

revision = "t40100000001"
down_revision = "t301c0000001"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("planes_turno_anonimo",
        sa.Column("atencion_id", sa.Integer(), sa.ForeignKey("atenciones.id"), primary_key=True),
        sa.Column("areas", sa.JSON(), nullable=False),
        sa.CheckConstraint("json_typeof(areas) = 'array' AND json_array_length(areas) > 0",
                           name="ck_plan_anonimo_areas"))
    op.execute("""INSERT INTO permisos(codigo,nombre,descripcion,activo)
        VALUES ('supervision_ver','Supervisar turnos','Indicadores anónimos por áreas autorizadas',TRUE)
        ON CONFLICT (codigo) DO NOTHING""")
    op.execute("""INSERT INTO roles(codigo,nombre,descripcion,activo)
        VALUES ('KIOSCO','Kiosco de autoservicio','Cuenta restringida de emisión anónima',TRUE)
        ON CONFLICT (codigo) DO NOTHING""")
    op.create_index("ix_turno_area_estado_entrada", "turnos_area", ["area_id","estado","fecha_entrada_cola"])
    op.create_index("ix_atencion_sede_fecha_turno", "atenciones", ["sede_id","fecha_turno"])


def downgrade():
    op.execute("""DO $$ BEGIN IF EXISTS (SELECT 1 FROM planes_turno_anonimo) THEN
        RAISE EXCEPTION 'T4.01 contiene planes anónimos'; END IF; END $$;""")
    # Conservar el permiso y asignaciones existentes; no borrar autorizaciones.
    op.drop_index("ix_atencion_sede_fecha_turno", table_name="atenciones")
    op.drop_index("ix_turno_area_estado_entrada", table_name="turnos_area")
    op.drop_table("planes_turno_anonimo")
