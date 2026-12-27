"""Emisión anónima, independiente de pacientes y cobros.

El endpoint autentica y autoriza. Este servicio no hace commit.
"""
import base64
from dataclasses import dataclass
from uuid import UUID


class EmitirError(ValueError):
    def __init__(self, mensaje, status=400):
        super().__init__(mensaje)
        self.status = status


@dataclass(frozen=True)
class PeticionEmision:
    sede_id: int
    servicio_id: int
    area_id: int | None
    folio: str


def _id(valor, nombre):
    if type(valor) is not int or valor <= 0 or valor > 2147483647:
        raise EmitirError(f"{nombre} debe ser un entero positivo")
    return valor


def folio_idempotente(clave):
    if not isinstance(clave, str):
        raise EmitirError("idempotencia debe ser un UUID v4")
    try:
        uid = UUID(clave)
    except (ValueError, AttributeError):
        raise EmitirError("idempotencia debe ser un UUID v4") from None
    if uid.version != 4 or str(uid) != clave.lower():
        raise EmitirError("idempotencia debe ser un UUID v4 canónico")
    # 128 bits completos; 26 caracteres base32 + prefijo TA- = 29.
    return "TA-" + base64.b32encode(uid.bytes).decode("ascii").rstrip("=")


def validar_peticion(datos):
    if not isinstance(datos, dict):
        raise EmitirError("Se requiere un objeto JSON")
    if set(datos) - {"sede_id", "servicio_id", "area_id", "idempotencia"}:
        raise EmitirError("Campo no permitido; el turno no admite datos personales")
    area = datos.get("area_id")
    return PeticionEmision(
        _id(datos.get("sede_id"), "sede_id"),
        _id(datos.get("servicio_id"), "servicio_id"),
        _id(area, "area_id") if area is not None else None,
        folio_idempotente(datos.get("idempotencia")),
    )


def resolver_area_inicio(configuracion, asignacion, resolver_recorrido, sede_id):
    """El recorrido publicado manda; en su ausencia, respetar áreas previas."""
    if asignacion.get("success"):
        return asignacion["area_inicial_id"]
    if asignacion.get("accion") != "SIN_RECORRIDO":
        raise EmitirError("Recorrido publicado incompleto", 409)
    destino = configuracion.area_previa_id or configuracion.servicio.area_id
    cadena = resolver_recorrido(sede_id, destino)
    if not cadena.get("valido") or not cadena.get("recorrido"):
        raise EmitirError("Recorrido inicial no válido", 409)
    return cadena["recorrido"][0]["area_id"]


def _respuesta(atencion, turno):
    return {
        "atencion_id": atencion.id,
        "turno_area_id": turno.id,
        "sede_id": atencion.sede_id,
        "area_inicial_id": turno.area_id,
        "fecha_turno": atencion.fecha_turno.isoformat(),
        "numero_publico": atencion.numero_publico,
    }


def emitir_visita(datos, usuario, *, obtener_servicio_en_sede,
                  resolver_recorrido_area_sede, area_disponible_en_sede,
                  preparar_asignacion_recorrido):
    from sqlalchemy import text
    from app import db
    from app.models import Atencion, TurnoArea, AtencionServicio, HistorialTurno, Area
    from app.numeracion_turnos import reservar_numero_turno

    sesion = db.session
    # Serializa reintentos concurrentes de la misma clave. La restricción unique
    # del folio protege además contra duplicados; colisiones del hash sólo esperan.
    sesion.execute(text("SELECT pg_advisory_xact_lock(731209, hashtext(:folio))"),
                   {"folio": datos.folio})
    anterior = Atencion.query.filter_by(folio=datos.folio).first()
    if anterior is not None:
        if (anterior.sede_id != datos.sede_id or anterior.creado_por != usuario
                or anterior.servicio_inicial_id != datos.servicio_id
                or anterior.numero_publico is None):
            raise EmitirError("Clave de emisión ya utilizada para otra solicitud", 409)
        turno = TurnoArea.query.filter_by(atencion_id=anterior.id).order_by(TurnoArea.id.asc()).first()
        if turno is None:
            raise EmitirError("Emisión anterior incompleta", 409)
        if datos.area_id is not None and datos.area_id != turno.area_id:
            raise EmitirError("Clave de emisión ya utilizada para otra área", 409)
        return _respuesta(anterior, turno), True

    config = obtener_servicio_en_sede(datos.sede_id, datos.servicio_id)
    if config is None:
        raise EmitirError("Servicio no disponible en la sede", 409)
    if config.modalidad != "INTERNO":
        raise EmitirError("El piloto admite sólo servicios internos configurados", 409)
    asignacion = preparar_asignacion_recorrido(datos.sede_id, datos.servicio_id)
    area_id = resolver_area_inicio(config, asignacion, resolver_recorrido_area_sede, datos.sede_id)
    # No aceptar saltos arbitrarios de un recorrido obligatorio.
    if datos.area_id is not None and datos.area_id != area_id:
        raise EmitirError("El destino indicado no coincide con el inicio configurado", 409)
    area = sesion.get(Area, area_id)
    if area is None or not area.genera_cola or not area_disponible_en_sede(datos.sede_id, area_id):
        raise EmitirError("Área inicial sin cola disponible en la sede", 409)

    numero = reservar_numero_turno(sesion, datos.sede_id)
    atencion = Atencion(
        folio=datos.folio, sede_id=datos.sede_id,
        fecha_turno=numero.fecha_operativa, consecutivo_turno=numero.consecutivo,
        paciente_id=None, cita_id=None, nombre_paciente=numero.numero_publico,
        tipo_llegada="SIN_CITA", afiliado_al_llegar=False,
        servicio_inicial_id=datos.servicio_id, estado="ACTIVA", creado_por=usuario,
    )
    sesion.add(atencion)
    sesion.flush()
    item = AtencionServicio(
        atencion_id=atencion.id, servicio_id=datos.servicio_id,
        origen="CONTROL", estado="PENDIENTE", modalidad="INTERNO",
        requiere_pago=False, pagado=False, orden=1,
    )
    if asignacion.get("success"):
        item.recorrido_id = asignacion["recorrido_id"]
        item.paso_actual_id = asignacion["paso_actual_id"]
    sesion.add(item)
    from flask import current_app
    if current_app.config.get("TURNERO_OPERACION_ANONIMA", False):
        from app.planes_anonimos import construir_plan
        from app.models import PlanTurnoAnonimo
        try:
            ruta = construir_plan(config, asignacion, resolver_recorrido_area_sede, datos.sede_id)
            if ruta[0] != area_id or any(not area_disponible_en_sede(datos.sede_id, a) or
                                         not sesion.get(Area, a).genera_cola for a in ruta):
                raise ValueError("El itinerario contiene áreas sin cola disponible")
        except ValueError as error:
            raise EmitirError(str(error), 409) from None
        sesion.add(PlanTurnoAnonimo(atencion_id=atencion.id, areas=ruta))
    turno = TurnoArea(
        atencion_id=atencion.id, area_id=area_id,
        servicio_id=datos.servicio_id if config.servicio.area_id == area_id else None,
        numero_turno=numero.numero_publico, tipo_prioridad="NORMAL", estado="ESPERA",
    )
    sesion.add(turno)
    sesion.flush()
    turno.numero_turno = f"{area.codigo[:3].upper()}-{turno.id:04d}"
    sesion.add(HistorialTurno(
        atencion_id=atencion.id, accion="ATENCION_CREADA", estado_nuevo="ACTIVA",
        motivo="Emisión anónima", usuario=usuario,
    ))
    sesion.add(HistorialTurno(
        atencion_id=atencion.id, turno_area_id=turno.id, accion="ENTRADA_AREA",
        estado_nuevo="ESPERA", motivo="Ingreso a cola inicial", usuario=usuario,
    ))
    return _respuesta(atencion, turno), False
