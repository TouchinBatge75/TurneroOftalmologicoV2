"""Mutaciones de pausa reutilizadas por paneles; sin commit."""
from datetime import datetime
from app import db
from app.models import PausaTurno, HistorialTurno


def pausar(turno, usuario, motivo_codigo="OTRO", motivo=None, tiempo_segundos=None):
    if turno.estado != "EN_ATENCION":
        raise ValueError("Solo se puede pausar un turno en atención")
    if PausaTurno.query.filter_by(turno_area_id=turno.id, fecha_fin=None).first():
        raise ValueError("El turno ya tiene una pausa activa")
    pausa=PausaTurno(turno_area_id=turno.id,motivo_codigo=motivo_codigo,motivo=motivo,
                     fecha_inicio=datetime.utcnow(),tiempo_objetivo_segundos=tiempo_segundos,
                     usuario_inicio=usuario)
    db.session.add(pausa)
    turno.estado="PAUSADO"
    db.session.add(HistorialTurno(turno_area_id=turno.id,atencion_id=turno.atencion_id,
                   accion="TURNO_PAUSADO",estado_anterior="EN_ATENCION",estado_nuevo="PAUSADO",
                   motivo=motivo or motivo_codigo,usuario=usuario))
    return pausa


def reanudar(turno, usuario, motivo="Atención reanudada"):
    if turno.estado!="PAUSADO":
        raise ValueError("Solo se puede reanudar un turno pausado")
    pausa=PausaTurno.query.filter_by(turno_area_id=turno.id,fecha_fin=None).order_by(
        PausaTurno.fecha_inicio.desc()).first()
    if not pausa:
        raise ValueError("No existe pausa activa")
    pausa.fecha_fin=datetime.utcnow();pausa.usuario_fin=usuario
    turno.estado="EN_ATENCION"
    db.session.add(HistorialTurno(turno_area_id=turno.id,atencion_id=turno.atencion_id,
                   accion="TURNO_REANUDADO",estado_anterior="PAUSADO",estado_nuevo="EN_ATENCION",
                   motivo=motivo,usuario=usuario))
    return pausa, int((pausa.fecha_fin-pausa.fecha_inicio).total_seconds())
