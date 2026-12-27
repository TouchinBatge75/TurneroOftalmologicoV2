"""Numeración pública diaria por sede. No registra pacientes ni hace commit."""
from dataclasses import dataclass
from datetime import date


ZONA_OPERATIVA = "America/Mexico_City"

# PostgreSQL toma la fecha del inicio de la sentencia, no del reloj del kiosco.
# ON CONFLICT serializa las reservas del mismo día/sede dentro de la transacción.
SQL_RESERVA = """
INSERT INTO consecutivos_turno_diario (sede_id, fecha_operativa, ultimo_numero)
VALUES (
    :sede_id,
    CAST(statement_timestamp() AT TIME ZONE 'America/Mexico_City' AS DATE),
    1
)
ON CONFLICT (sede_id, fecha_operativa)
DO UPDATE SET ultimo_numero = consecutivos_turno_diario.ultimo_numero + 1
RETURNING fecha_operativa, ultimo_numero
"""


def _entero_positivo(valor, nombre):
    if type(valor) is not int or valor <= 0:
        raise ValueError(f"{nombre} debe ser un entero positivo")
    return valor


def formatear_numero_publico(consecutivo):
    return f"A-{_entero_positivo(consecutivo, 'consecutivo'):03d}"


@dataclass(frozen=True)
class NumeroTurno:
    fecha_operativa: date
    consecutivo: int

    def __post_init__(self):
        if type(self.fecha_operativa) is not date:
            raise ValueError("fecha_operativa debe ser una fecha")
        _entero_positivo(self.consecutivo, "consecutivo")

    @property
    def numero_publico(self):
        return formatear_numero_publico(self.consecutivo)


def reservar_numero_turno(sesion, sede_id):
    """Reserva en la transacción del llamador.

    El llamador debe validar la sede y autorización, insertar Atencion,
    TurnoArea e historial, y confirmar todo junto. Si algo falla hace rollback.
    NO llamar desde un endpoint de reserva independiente ni reusar el resultado
    de una transacción abortada.
    """
    _entero_positivo(sede_id, "sede_id")
    from sqlalchemy import text

    fecha, numero = sesion.execute(text(SQL_RESERVA), {"sede_id": sede_id}).one()
    return NumeroTurno(fecha, numero)
