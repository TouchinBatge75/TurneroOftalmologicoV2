"""Reutiliza Consultorio como catálogo de puntos de atención (no clínicos)."""
from app.models import Consultorio, AsignacionDoctor
from app import db


def puntos_autorizados(operador, area_id):
    q = Consultorio.query.filter_by(sede_id=operador.sede_id, area_id=area_id, activo=True)
    if operador.rol == "MEDICO":
        q = q.join(AsignacionDoctor, AsignacionDoctor.consultorio_id == Consultorio.id).filter(
            AsignacionDoctor.doctor_id == operador.doctor_id,
            AsignacionDoctor.activo.is_(True),
        ).distinct()
    return q.order_by(Consultorio.nombre, Consultorio.id).all()


def elegir_punto(operador, turno, punto_id=None):
    if punto_id is not None and (type(punto_id) is not int or punto_id <= 0):
        raise ValueError("Punto de atención inválido")
    puntos = puntos_autorizados(operador, turno.area_id)
    if operador.rol == "MEDICO" and (not operador.doctor_id or turno.doctor_id != operador.doctor_id):
        raise ValueError("Turno no asignado al médico")
    if punto_id is not None:
        punto = next((p for p in puntos if p.id == punto_id), None)
        if punto is None:
            raise ValueError("Punto de atención no autorizado")
        return punto
    if len(puntos) == 1:
        return puntos[0]
    if operador.rol == "MEDICO":
        raise ValueError("Selecciona un consultorio activo asignado")
    return None
