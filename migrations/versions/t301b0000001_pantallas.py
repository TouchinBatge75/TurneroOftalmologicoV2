"""Configuración de televisiones por sede y áreas.

Revision ID: t301b0000001
Revises: t301a0000001
"""
from alembic import op
import sqlalchemy as sa

revision = "t301b0000001"
down_revision = "t301a0000001"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "pantallas_turnero",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("sede_id", sa.Integer(), sa.ForeignKey("sedes.id"), nullable=False),
        sa.Column("codigo", sa.String(30), nullable=False),
        sa.Column("nombre", sa.String(100), nullable=False),
        sa.Column("activo", sa.Boolean(), nullable=False),
        sa.Column("voz_activa", sa.Boolean(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.UniqueConstraint("sede_id", "codigo", name="uq_pantalla_turnero_codigo"),
        sa.UniqueConstraint("id", "sede_id", name="uq_pantalla_turnero_sede"),
        sa.CheckConstraint("version > 0", name="ck_pantalla_turnero_version"),
    )
    op.create_table(
        "pantallas_turnero_areas",
        sa.Column("pantalla_id", sa.Integer(), primary_key=True),
        sa.Column("area_id", sa.Integer(), primary_key=True),
        sa.Column("sede_id", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ["pantalla_id", "sede_id"], ["pantallas_turnero.id", "pantallas_turnero.sede_id"],
            name="fk_pantalla_area_pantalla", ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["sede_id", "area_id"], ["sede_areas.sede_id", "sede_areas.area_id"],
            name="fk_pantalla_area_sede_area",
        ),
    )


def downgrade():
    op.execute("""
    DO $$ BEGIN
        IF EXISTS (SELECT 1 FROM pantallas_turnero) THEN
            RAISE EXCEPTION 'T3.01B contiene pantallas: downgrade bloqueado';
        END IF;
    END $$;
    """)
    op.drop_table("pantallas_turnero_areas")
    op.drop_table("pantallas_turnero")
