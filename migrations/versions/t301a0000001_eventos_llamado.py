"""Registro transaccional de llamados públicos.

Revision ID: t301a0000001
Revises: t201a0000001
"""
from alembic import op
import sqlalchemy as sa

revision = "t301a0000001"
down_revision = "t201a0000001"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "eventos_llamado",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("sede_id", sa.Integer(), sa.ForeignKey("sedes.id"), nullable=False),
        sa.Column("area_id", sa.Integer(), sa.ForeignKey("areas.id"), nullable=False),
        sa.Column("turno_area_id", sa.Integer(), sa.ForeignKey("turnos_area.id"), nullable=False),
        sa.Column("fecha_turno", sa.Date(), nullable=False),
        sa.Column("numero_publico", sa.String(30), nullable=False),
        sa.Column("destino", sa.String(100), nullable=False),
        sa.Column("fecha_llamado", sa.DateTime(), nullable=False),
        sa.CheckConstraint(
            "numero_publico ~ '^A-[0-9]{3,}$'",
            name="ck_eventos_llamado_numero_publico",
        ),
    )
    op.create_index("ix_eventos_llamado_sede_id", "eventos_llamado", ["sede_id", "id"])


def downgrade():
    op.execute("""
    DO $$
    BEGIN
        IF EXISTS (SELECT 1 FROM eventos_llamado) THEN
            RAISE EXCEPTION 'T3.01A contiene llamados: downgrade bloqueado';
        END IF;
    END
    $$;
    """)
    op.drop_index("ix_eventos_llamado_sede_id", table_name="eventos_llamado")
    op.drop_table("eventos_llamado")
