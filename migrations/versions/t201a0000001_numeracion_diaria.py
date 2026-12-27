"""Numeración diaria por sede, compatible con atenciones históricas.

Revision ID: t201a0000001
Revises: d2686ead492d
"""
from alembic import op
import sqlalchemy as sa

revision = "t201a0000001"
down_revision = "d2686ead492d"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "consecutivos_turno_diario",
        sa.Column("sede_id", sa.Integer(), sa.ForeignKey("sedes.id"), nullable=False),
        sa.Column("fecha_operativa", sa.Date(), nullable=False),
        sa.Column("ultimo_numero", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("sede_id", "fecha_operativa"),
        sa.CheckConstraint("ultimo_numero > 0", name="ck_consecutivo_turno_diario_positivo"),
    )
    op.add_column("atenciones", sa.Column("fecha_turno", sa.Date(), nullable=True))
    op.add_column("atenciones", sa.Column("consecutivo_turno", sa.Integer(), nullable=True))
    op.create_unique_constraint(
        "uq_atencion_turno_diario", "atenciones",
        ["sede_id", "fecha_turno", "consecutivo_turno"],
    )
    op.create_check_constraint(
        "ck_atencion_turno_anonimo", "atenciones",
        "(fecha_turno IS NULL AND consecutivo_turno IS NULL) OR "
        "(fecha_turno IS NOT NULL AND consecutivo_turno IS NOT NULL "
        "AND consecutivo_turno > 0 AND sede_id IS NOT NULL "
        "AND paciente_id IS NULL AND cita_id IS NULL)",
    )


def downgrade():
    # Evitar borrar números ya emitidos o reservados por transición accidental.
    op.execute("""
    DO $$
    BEGIN
        IF EXISTS (SELECT 1 FROM atenciones WHERE consecutivo_turno IS NOT NULL)
           OR EXISTS (SELECT 1 FROM consecutivos_turno_diario) THEN
            RAISE EXCEPTION 'T2.01A contiene numeracion: downgrade bloqueado';
        END IF;
    END
    $$;
    """)
    op.drop_constraint("ck_atencion_turno_anonimo", "atenciones", type_="check")
    op.drop_constraint("uq_atencion_turno_diario", "atenciones", type_="unique")
    op.drop_column("atenciones", "consecutivo_turno")
    op.drop_column("atenciones", "fecha_turno")
    op.drop_table("consecutivos_turno_diario")
