"""Registro transaccional de llamados anónimos (sin envío ni reproducción)."""
from sqlalchemy import text


def registrar_llamado(session, turno, punto=None, clave=None):
    """Añade un evento a la transacción del llamado. Nunca confirma por separado."""
    from app.models import EventoLlamado

    atencion = turno.atencion
    if atencion is None or atencion.numero_publico is None:
        return None
    if atencion.paciente_id is not None or atencion.cita_id is not None:
        raise ValueError("La atención no es anónima")
    if turno.estado != "LLAMADO" or turno.fecha_llamado is None:
        raise ValueError("El turno todavía no se ha llamado")

    # Serializa la asignación de IDs por sede hasta el commit. Un consumidor
    # futuro podrá avanzar por ID dentro de su sede sin saltar commits tardíos.
    session.execute(
        text("SELECT pg_advisory_xact_lock(731210, :sede_id)"),
        {"sede_id": atencion.sede_id},
    )
    evento = EventoLlamado(
        sede_id=atencion.sede_id,
        area_id=turno.area_id,
        turno_area_id=turno.id,
        fecha_turno=atencion.fecha_turno,
        numero_publico=atencion.numero_publico,
        destino=punto.nombre[:100] if punto is not None else turno.area.nombre,
        punto_id=punto.id if punto is not None else None,
        clave_rellamado=clave,
        fecha_llamado=turno.fecha_llamado,
    )
    session.add(evento)
    return evento
