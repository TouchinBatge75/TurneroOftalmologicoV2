from datetime import datetime
from uuid import uuid4

from flask import Blueprint, jsonify, request, current_app
from sqlalchemy import or_, and_
from sqlalchemy import text
from flask_login import current_user, login_required

from app import db
from app.recorridos import preparar_asignacion_recorrido


from app.models import (
    Doctor,
    Consultorio,
    AsignacionDoctor,
    Paciente,
    Atencion,
    AtencionServicio,
    SolicitudArea,
    TurnoArea,
    Area,
    Servicio,
    ServicioSede,
    HistorialTurno,
    PausaTurno,
    Cita,
    Sede,
    SedeArea,
    ReglaDestinoInicial,
    ReglaTransicion,
    Notificacion,
    OperadorArea,
)

from app.permisos import (
    requiere_permiso,
    verificar_permiso,
    verificar_area,
    verificar_acceso_turno
)


bp = Blueprint('api', __name__, url_prefix='/api')

# =====================================================
# AUTORIZACIÓN CENTRALIZADA — API TURNERO V2
# =====================================================
# Política cerrada: cada endpoint del Blueprint debe figurar
# aquí; cualquier ruta futura sin regla será denegada.
# Los permisos nuevos se encuentran en el SQL adjunto.

_POLITICAS_API = {
    'api_index': ('publico', None),
    'test': ('publico', None),
    'get_sedes': ('general', 'catalogos_ver'),
    'get_areas': ('general', 'catalogos_ver'),
    'get_servicios': ('general', 'catalogos_ver'),
    'get_doctores': ('general', 'catalogos_ver'),
    'get_doctor': ('general', 'catalogos_ver'),
    'get_estado_doctores': ('general', 'catalogos_ver'),
    'dashboard_doctores': ('general', 'catalogos_ver'),
    'get_areas_sede': ('catalogo_sede', 'catalogos_ver'),
    'get_servicios_sede': ('catalogo_sede', 'catalogos_ver'),
    'turnos_area_sede': ('area_id', 'turnos_ver'),
    'caja_turnos': ('area_query_caja', 'turnos_ver'),
    'opciones_avance_recepcion': ('turno', 'turnos_ver'),
    'trabajo_social_turnos': ('area_query_social', 'trabajo_social_ver'),
    'get_atenciones': ('sede_propia', 'atenciones_ver'),
    'get_turnos': ('sede_propia', 'turnos_ver'),
    'buscar_paciente_control': ('area_caja', 'recepcion_ver'),
    'doctores_recepcion': ('area_caja', 'recepcion_ver'),
    'registrar_control': ('area_json_caja', 'recepcion_registrar'),
    'emitir_turno_anonimo': ('area_json_caja', 'recepcion_registrar'),
    'opciones_emision_anonima': ('area_query_caja', 'recepcion_registrar'),
    'cola_anonima_caja': ('area_query_caja', 'recepcion_ver'),
    'crear_turno': ('area_json_caja', 'turnos_crear_legacy'),
    'llamar_turno': ('turno', 'turnos_llamar'),
    'iniciar_turno': ('turno', 'turnos_iniciar'),
    'omitir_turno': ('turno', 'turnos_omitir'),
    'pausar_turno': ('turno', 'turnos_pausar'),
    'reanudar_turno': ('turno', 'turnos_reanudar'),
    'ajustar_tiempo_pausa': ('pausa', 'turnos_pausas_ajustar'),
    'finalizar_turno': ('turno', 'turnos_finalizar'),
    'transicionar_turno': ('turno', 'turnos_transicionar'),
    'mover_turno': ('turno', 'turnos_mover'),
    'solicitar_servicio_turno': ('turno', 'servicios_solicitar'),
    'trabajo_social_afiliar': ('turno', 'trabajo_social_afiliar'),
    'crear_solicitud_area': ('turno', 'solicitudes_crear'),
    'iniciar_solicitud_area': ('solicitud_origen', 'solicitudes_iniciar'),
    'avanzar_solicitud_area': ('solicitud_caja', 'solicitudes_avanzar'),
    'cancelar_solicitud_area': ('solicitud_origen', 'solicitudes_cancelar'),
    'completar_solicitud_area': ('solicitud_destino', 'solicitudes_completar'),
    'activar_retorno_solicitud_area': ('solicitud_origen', 'solicitudes_retorno_activar'),
    'omitir_retorno_solicitud_area': ('solicitud_origen', 'solicitudes_retorno_omitir'),
    'derivar_servicio_externo': ('atencion_servicio', 'servicios_derivar_externo'),
    'actualizar_estado_doctor': ('administracion', 'doctores_gestionar'),
    'actualizar_servicio_sede': ('administracion', 'configuracion_gestionar'),
    'actualizar_area_sede': ('administracion', 'configuracion_gestionar'),
    'consultar_pagos_externos': ('area_caja', 'recepcion_ver'),
    'confirmar_pago_externo': ('area_caja', 'recepcion_registrar'),
}


def _rechazar_acceso(mensaje, estado=403):
    return jsonify({'success': False, 'error': mensaje}), estado


def _area_autorizada(sede_id, codigo_area):
    return verificar_area(current_user, sede_id, codigo_area)


def _comprobar_sede_propia(sede_id):
    return sede_id is not None and sede_id == current_user.sede_id


@bp.before_request
def comprobar_autorizacion_api():
    """Rechaza por defecto rutas no declaradas y cruces de sede/área."""
    nombre_endpoint = (request.endpoint or '').split('.')[-1]
    politica = _POLITICAS_API.get(nombre_endpoint)
    if politica is None:
        return _rechazar_acceso('Endpoint sin política de autorización')

    alcance, codigo_permiso = politica
    if alcance == 'publico':
        return None

    if not current_user.is_authenticated:
        return _rechazar_acceso('Debe iniciar sesión', 401)
    if not current_user.is_active or not current_user.activo:
        return _rechazar_acceso('Operador inactivo')
    if not verificar_permiso(codigo_permiso):
        return _rechazar_acceso('No tiene permiso para esta acción')
    if request.method in ('POST', 'PUT', 'PATCH', 'DELETE') and request.is_json:
        cuerpo = request.get_json(silent=True)
        if cuerpo is not None and not isinstance(cuerpo, dict):
            return _rechazar_acceso('El cuerpo JSON debe ser un objeto', 400)

    valores = request.view_args or {}

    # =====================================================
    # PANEL MÉDICO V2 — AUTORIZACIÓN INDIVIDUAL Y EXPLÍCITA
    # =====================================================
    # El rol MEDICO solo utiliza el panel individual y las
    # cinco acciones operativas autorizadas. El resto de la API
    # genérica (listados, movimientos y solicitudes) se deniega
    # para impedir consultas o mutaciones fuera de su bandeja.
    if current_user.rol == 'MEDICO':
        acciones_medicas = {
            'llamar_turno', 'iniciar_turno', 'omitir_turno',
            'pausar_turno', 'reanudar_turno',
        }
        if nombre_endpoint not in acciones_medicas:
            return _rechazar_acceso(
                'Utilice exclusivamente el Panel de Doctores para esta operación'
            )
        doctor = getattr(current_user, 'doctor', None)
        if (
            not getattr(current_user, 'doctor_id', None)
            or doctor is None or not doctor.activo
        ):
            return _rechazar_acceso('Operador sin médico activo vinculado')

        turno = db.session.get(TurnoArea, valores.get('turno_id'))
        if turno is None:
            return _rechazar_acceso('Turno no encontrado', 404)
        if (
            turno.doctor_id != current_user.doctor_id
            or turno.atencion is None
            or turno.atencion.sede_id != current_user.sede_id
            or turno.area is None
            or turno.area.codigo != 'CONSULTA'
        ):
            return _rechazar_acceso('El turno no pertenece al médico autenticado')
        if not verificar_acceso_turno(current_user, turno, codigo_permiso):
            return _rechazar_acceso('No tiene autorización sobre este turno')
        from app.models import AsignacionDoctor, Consultorio
        tiene_consultorio = (
            db.session.query(AsignacionDoctor.id)
            .join(Consultorio, Consultorio.id == AsignacionDoctor.consultorio_id)
            .filter(
                AsignacionDoctor.doctor_id == current_user.doctor_id,
                AsignacionDoctor.activo.is_(True),
                Consultorio.activo.is_(True),
                Consultorio.sede_id == current_user.sede_id,
                Consultorio.area_id == turno.area_id,
            )
            .first()
        )
        if not tiene_consultorio:
            return _rechazar_acceso('Sin consultorio activo asignado en esta sede')
        return None

    if alcance == 'general':
        return None
    if alcance == 'administracion':
        if current_user.rol != 'ADMIN' or not verificar_permiso('admin_acceder'):
            return _rechazar_acceso('Acción exclusiva de administración')
        return None

    # Las operaciones sobre una sede no deben exponer otras sedes.
    if alcance == 'catalogo_sede':
        if current_user.rol == 'ADMIN' and verificar_permiso('admin_acceder'):
            return None
        if _comprobar_sede_propia(valores.get('sede_id')):
            return None
        return _rechazar_acceso('No tiene autorización para esta sede')

    if alcance == 'sede_propia':
        if current_user.sede_id is None:
            return _rechazar_acceso('Sede no asignada')
        asignaciones = OperadorArea.query.filter_by(
            operador_id=current_user.id,
            sede_id=current_user.sede_id,
            activo=True
        ).all()
        if not any(
            a.area and verificar_area(current_user, current_user.sede_id, a.area.codigo)
            for a in asignaciones
        ):
            return _rechazar_acceso('No tiene un área activa asignada')
        return None

    if alcance == 'area_caja':
        if _area_autorizada(current_user.sede_id, 'CAJA'):
            return None
        return _rechazar_acceso('No tiene autorización para Recepción/Caja')

    if alcance in ('area_json_caja', 'area_query_caja', 'area_query_social'):
        if alcance == 'area_json_caja':
            datos = request.get_json(silent=True)
            if not isinstance(datos, dict):
                return _rechazar_acceso('Se requiere un objeto JSON', 400)
            sede_id = datos.get('sede_id')
        else:
            sede_id = request.args.get('sede_id')
        if sede_id is None or sede_id == '':
            return _rechazar_acceso('sede_id es requerido', 400)
        try:
            sede_id = int(sede_id)
        except (TypeError, ValueError):
            return _rechazar_acceso('sede_id no es válido', 400)
        sede = db.session.get(Sede, sede_id)
        if not sede:
            return _rechazar_acceso('Sede no encontrada', 404)
        if not sede.activo:
            return _rechazar_acceso('La sede está inactiva', 409)
        codigo = 'TRABAJO_SOCIAL' if alcance == 'area_query_social' else 'CAJA'
        if not _area_autorizada(sede_id, codigo):
            return _rechazar_acceso('No tiene autorización para esta sede y área')
        return None

    if alcance == 'area_id':
        sede_id = valores.get('sede_id')
        area = db.session.get(Area, valores.get('area_id'))
        if not area:
            return _rechazar_acceso('Área no encontrada', 404)
        if not _area_autorizada(sede_id, area.codigo):
            return _rechazar_acceso('No tiene autorización para esta área')
        return None

    if alcance == 'turno':
        turno = db.session.get(TurnoArea, valores.get('turno_id'))
        if turno is None:
            return _rechazar_acceso('Turno no encontrado', 404)
        if not verificar_acceso_turno(current_user, turno, codigo_permiso):
            return _rechazar_acceso('No tiene autorización para este turno')
        return None

    if alcance == 'pausa':
        pausa = db.session.get(PausaTurno, valores.get('pausa_id'))
        if pausa is None:
            return _rechazar_acceso('Pausa no encontrada', 404)
        if pausa.turno_area is None or not verificar_acceso_turno(
            current_user, pausa.turno_area, codigo_permiso
        ):
            return _rechazar_acceso('No tiene autorización para esta pausa')
        return None

    if alcance.startswith('solicitud_'):
        solicitud = db.session.get(SolicitudArea, valores.get('solicitud_id'))
        if solicitud is None:
            return _rechazar_acceso('Solicitud no encontrada', 404)
        if solicitud.atencion is None:
            return _rechazar_acceso('Atención no encontrada', 404)
        sede_id = solicitud.atencion.sede_id
        if alcance == 'solicitud_caja':
            codigo_area = 'CAJA'
        else:
            area = (
                solicitud.area_destino if alcance == 'solicitud_destino'
                else solicitud.area_origen
            )
            if area is None:
                return _rechazar_acceso('Área de la solicitud no encontrada', 409)
            codigo_area = area.codigo
        if not _area_autorizada(sede_id, codigo_area):
            return _rechazar_acceso('No tiene autorización para esta solicitud')
        # Iniciar una solicitud puede desplazar el turno activo.
        # Por tanto, también debe autorizarse el área ACTUAL del paciente.
        if nombre_endpoint == 'iniciar_solicitud_area':
            actual = (
                TurnoArea.query
                .filter(
                    TurnoArea.atencion_id == solicitud.atencion.id,
                    TurnoArea.estado.in_(('ESPERA', 'LLAMADO', 'EN_ATENCION', 'PAUSADO'))
                )
                .order_by(TurnoArea.id.desc())
                .first()
            )
            if actual is None:
                return _rechazar_acceso('La atención no tiene turno activo', 409)
            if not verificar_acceso_turno(current_user, actual, codigo_permiso):
                return _rechazar_acceso('No puede mover un turno de otra área')
        return None

    if alcance == 'atencion_servicio':
        item = db.session.get(AtencionServicio, valores.get('atencion_servicio_id'))
        if item is None:
            return _rechazar_acceso('Servicio de atención no encontrado', 404)
        if item.atencion is None or item.servicio is None or item.servicio.area is None:
            return _rechazar_acceso('Servicio de atención incompleto', 409)
        if not _area_autorizada(item.atencion.sede_id, item.servicio.area.codigo):
            return _rechazar_acceso('No tiene autorización para este servicio')
        return None

    # Jamás permitir implícitamente políticas futuras desconocidas.
    return _rechazar_acceso('Política de autorización no reconocida')



# =====================================================
# FUNCIONES AUXILIARES
# =====================================================

def generar_temporal():
    """
    Genera un identificador temporal con máximo 30 caracteres.
    TMP- = 4
    UUID recortado = 26
    Total = 30
    """
    return f'TMP-{uuid4().hex[:26]}'


def serializar_atencion(atencion):
    return {
        'id': atencion.id,
        'folio': atencion.folio,
        'numero_publico': atencion.numero_publico,
        'fecha_turno': atencion.fecha_turno.isoformat() if atencion.fecha_turno else None,

        'sede_id': atencion.sede_id,

        'sede': (
            {
                'id': atencion.sede.id,
                'codigo': atencion.sede.codigo,
                'nombre': atencion.sede.nombre
            }
            if atencion.sede
            else None
        ),

        'paciente_id': atencion.paciente_id,
        'paciente_nombre': atencion.nombre_paciente,
        'tipo': atencion.tipo_llegada,
        'afiliado': atencion.afiliado_al_llegar,
        'estado': atencion.estado,
        'cita_id': atencion.cita_id,
        'servicio_inicial_id': atencion.servicio_inicial_id,
        'doctor_solicitado_id': atencion.doctor_solicitado_id,

        'hora_llegada': (
            atencion.fecha_hora_llegada.isoformat()
            if atencion.fecha_hora_llegada
            else None
        ),

        'hora_salida': (
            atencion.fecha_hora_fin.isoformat()
            if atencion.fecha_hora_fin
            else None
        ),

        'observaciones': atencion.observaciones
    }

def serializar_turno_area(turno):
    atencion = turno.atencion

    return {
        'id': turno.id,
        'numero': turno.numero_turno,
        'numero_publico': atencion.numero_publico if atencion else None,
        'atencion_id': turno.atencion_id,

        'sede_id': (
            atencion.sede_id
            if atencion
            else None
        ),

        'sede': (
            {
                'id': atencion.sede.id,
                'codigo': atencion.sede.codigo,
                'nombre': atencion.sede.nombre
            }
            if atencion and atencion.sede
            else None
        ),

        'paciente_nombre': (
            atencion.nombre_paciente
            if atencion
            else None
        ),

        'tipo': (
            atencion.tipo_llegada
            if atencion
            else None
        ),

        'area_id': turno.area_id,

        'area': (
            turno.area.nombre
            if turno.area
            else None
        ),

        'servicio_id': turno.servicio_id,

        'servicio': (
            turno.servicio.nombre
            if turno.servicio
            else None
        ),

        'doctor_id': turno.doctor_id,

        'doctor': (
            turno.doctor.nombre
            if turno.doctor
            else None
        ),

        'estado': turno.estado,
        'tipo_prioridad': turno.tipo_prioridad,

        'fecha_entrada_cola': (
            turno.fecha_entrada_cola.isoformat()
            if turno.fecha_entrada_cola
            else None
        ),

        'fecha_llamado': (
            turno.fecha_llamado.isoformat()
            if turno.fecha_llamado
            else None
        ),

        'fecha_inicio': (
            turno.fecha_inicio.isoformat()
            if turno.fecha_inicio
            else None
        ),

        'fecha_fin': (
            turno.fecha_fin.isoformat()
            if turno.fecha_fin
            else None
        ),

        'veces_omitido': turno.veces_omitido
    }

def serializar_solicitud_area(solicitud):
    return {
        'id': solicitud.id,
        'atencion_id': solicitud.atencion_id,

        'area_origen_id': solicitud.area_origen_id,
        'area_origen': (
            {
                'id': solicitud.area_origen.id,
                'codigo': solicitud.area_origen.codigo,
                'nombre': solicitud.area_origen.nombre
            }
            if solicitud.area_origen
            else None
        ),

        'area_destino_id': solicitud.area_destino_id,
        'area_destino': (
            {
                'id': solicitud.area_destino.id,
                'codigo': solicitud.area_destino.codigo,
                'nombre': solicitud.area_destino.nombre
            }
            if solicitud.area_destino
            else None
        ),

        'estado': solicitud.estado,
        'prioridad': solicitud.prioridad,
        'motivo': solicitud.motivo,
        'creado_por': solicitud.creado_por,

        'tipo_retorno': solicitud.tipo_retorno,
        'estado_retorno': solicitud.estado_retorno,
        'area_retorno_id': solicitud.area_retorno_id,
        'area_retorno': (
            {
                'id': solicitud.area_retorno.id,
                'codigo': solicitud.area_retorno.codigo,
                'nombre': solicitud.area_retorno.nombre
            }
            if solicitud.area_retorno
            else None
        ),
        'doctor_retorno_id': solicitud.doctor_retorno_id,
        'doctor_retorno': (
            {
                'id': solicitud.doctor_retorno.id,
                'nombre': solicitud.doctor_retorno.nombre
            }
            if solicitud.doctor_retorno
            else None
        ),

                'servicios': [
            {
                'atencion_servicio_id': item.id,
                'servicio_id': item.servicio_id,

                'codigo': (
                    item.servicio.codigo
                    if item.servicio
                    else None
                ),

                'nombre': (
                    item.servicio.nombre
                    if item.servicio
                    else None
                ),

                'estado': item.estado,
                'modalidad': item.modalidad,
                'requiere_pago': item.requiere_pago,
                'pagado': item.pagado,
                'orden': item.orden
            }
            for item in sorted(
                solicitud.servicios,
                key=lambda item: (
                    item.orden
                    if item.orden is not None
                    else 999999,
                    item.id
                )
            )
        ],


        'fecha_solicitud': (
            solicitud.fecha_solicitud.isoformat()
            if solicitud.fecha_solicitud
            else None
        ),

        'fecha_inicio': (
            solicitud.fecha_inicio.isoformat()
            if solicitud.fecha_inicio
            else None
        ),

        'fecha_fin': (
            solicitud.fecha_fin.isoformat()
            if solicitud.fecha_fin
            else None
        )
    }


def nombre_completo_paciente(paciente):
    partes = [
        paciente.nombre,
        paciente.apellido_paterno,
        paciente.apellido_materno
    ]

    return ' '.join(
        parte.strip()
        for parte in partes
        if parte and parte.strip()
    )


def obtener_sede_desde_query():
    sede_id = request.args.get(
        'sede_id'
    )

    if not sede_id:
        return None, (
            jsonify({
                'success': False,
                'error': 'sede_id es requerido'
            }),
            400
        )

    try:
        sede_id = int(
            sede_id
        )

    except (
        TypeError,
        ValueError
    ):
        return None, (
            jsonify({
                'success': False,
                'error': 'sede_id no es válido'
            }),
            400
        )

    sede = db.session.get(
        Sede,
        sede_id
    )

    if not sede:
        return None, (
            jsonify({
                'success': False,
                'error': 'Sede no encontrada'
            }),
            404
        )

    if not sede.activo:
        return None, (
            jsonify({
                'success': False,
                'error': 'La sede está inactiva'
            }),
            400
        )

    return sede, None
def area_disponible_en_sede(sede_id, area_id):
    """
    Indica si un área está disponible para operar
    dentro de una sede específica.

    Se consideran dos niveles:
    1. El área debe estar activa globalmente.
    2. La relación SedeArea debe estar activa.
    """

    sede_area = (
        SedeArea.query
        .join(
            Area,
            SedeArea.area_id == Area.id
        )
        .filter(
            SedeArea.sede_id == sede_id,
            SedeArea.area_id == area_id,
            SedeArea.activo.is_(True),
            Area.activo.is_(True)
        )
        .first()
    )

    return sede_area is not None


def obtener_configuracion_area_sede(
    sede_id,
    area_id
):
    """
    Obtiene la configuración activa de un área
    dentro de una sede.

    No modifica datos.
    """

    return (
        SedeArea.query
        .join(
            Area,
            SedeArea.area_id == Area.id
        )
        .filter(
            SedeArea.sede_id == sede_id,
            SedeArea.area_id == area_id,
            SedeArea.activo.is_(True),
            Area.activo.is_(True)
        )
        .first()
    )

def resolver_recorrido_area_sede(
    sede_id,
    area_destino_id
):
    """
    Construye el recorrido requerido para llegar
    a un área destino según la configuración
    de SedeArea.area_previa_id.

    Ejemplo:

        GABINETE -> previa CAJA
        CAJA      -> previa AUTORIZACIONES

    Resultado:

        AUTORIZACIONES -> CAJA -> GABINETE

    No mueve turnos.
    No modifica estados.
    No realiza commit.
    """

    visitados = set()

    recorrido_inverso = []

    area_actual_id = area_destino_id

    while area_actual_id:

        # =============================================
        # DETECTAR CICLOS
        # =============================================

        if area_actual_id in visitados:
            return {
                'valido': False,
                'tipo': 'CICLO',
                'error': (
                    'Se detectó un ciclo en las reglas '
                    'de recorrido de áreas'
                ),
                'area_id': area_actual_id
            }

        visitados.add(
            area_actual_id
        )

        # =============================================
        # OBTENER CONFIGURACIÓN DEL ÁREA
        # =============================================

        configuracion = (
            obtener_configuracion_area_sede(
                sede_id,
                area_actual_id
            )
        )

        if not configuracion:
            return {
                'valido': False,
                'tipo': 'AREA_NO_DISPONIBLE',
                'error': (
                    f'El área {area_actual_id} '
                    f'no está disponible '
                    f'en la sede {sede_id}'
                ),
                'area_id': area_actual_id
            }

        area = configuracion.area

        recorrido_inverso.append({
            'sede_area_id': configuracion.id,

            'area_id': configuracion.area_id,

            'codigo': (
                area.codigo
                if area
                else None
            ),

            'nombre': (
                area.nombre
                if area
                else None
            ),

            'area_previa_id': (
                configuracion.area_previa_id
            )
        })

        # =============================================
        # SI NO HAY PREVIA, TERMINAMOS
        # =============================================

        if not configuracion.area_previa_id:
            break

        # =============================================
        # CONTINUAR HACIA EL ÁREA PREVIA
        # =============================================

        area_actual_id = (
            configuracion.area_previa_id
        )

    # Construimos el recorrido en orden real:
    #
    # previa más lejana
    #       ↓
    # previa inmediata
    #       ↓
    # destino
    #
    recorrido = list(
        reversed(
            recorrido_inverso
        )
    )

    return {
        'valido': True,
        'tipo': (
            'DIRECTO'
            if len(recorrido) == 1
            else 'CON_AREAS_PREVIAS'
        ),
        'sede_id': sede_id,
        'area_destino_id': area_destino_id,
        'total_pasos': len(recorrido),
        'recorrido': recorrido
    }

def resolver_destino_inicial(
    sede_id,
    afiliado_actual
):
    """
    Resuelve el primer destino de una atención
    usando reglas configuradas en la base de datos.
    """

    condicion = (
        'AFILIADO'
        if afiliado_actual
        else 'NO_AFILIADO'
    )

    regla = (
        ReglaDestinoInicial.query
        .filter(
            ReglaDestinoInicial.sede_id == sede_id,
            ReglaDestinoInicial.condicion == condicion,
            ReglaDestinoInicial.activo.is_(True)
        )
        .order_by(
            ReglaDestinoInicial.prioridad.desc(),
            ReglaDestinoInicial.id.asc()
        )
        .first()
    )

    if not regla:
        return {
            'success': False,
            'error': (
                f'No existe una regla de destino inicial '
                f'para la condición {condicion}'
            ),
            'status': 409
        }

    area = regla.area

    if not area:
        return {
            'success': False,
            'error': (
                'La regla de destino inicial no tiene '
                'un área válida asociada'
            ),
            'status': 500
        }

    if not area.activo:
        return {
            'success': False,
            'error': (
                f'El área {area.nombre} está inactiva'
            ),
            'status': 409
        }

    if not area_disponible_en_sede(
        sede_id,
        area.id
    ):
        return {
            'success': False,
            'error': (
                f'El área {area.nombre} '
                f'no está disponible en esta sede'
            ),
            'status': 409
        }

    servicio_cola_id = None

    if regla.servicio_id:
        servicio = regla.servicio

        if not servicio:
            return {
                'success': False,
                'error': (
                    'La regla tiene un servicio asociado '
                    'que no existe'
                ),
                'status': 500
            }

        configuracion_servicio = (
            obtener_servicio_en_sede(
                sede_id,
                servicio.id
            )
        )

        if not configuracion_servicio:
            return {
                'success': False,
                'error': (
                    f'El servicio {servicio.nombre} '
                    f'no está disponible en esta sede'
                ),
                'status': 409
            }

        servicio_cola_id = servicio.id

    return {
        'success': True,
        'area': area,
        'servicio_cola_id': servicio_cola_id
    }


def resolver_transicion(
    sede_id,
    area_origen_id,
    evento
):
    """
    Resuelve el siguiente destino de una atención
    según la sede, el área actual y el evento ocurrido.
    """

    regla = (
        ReglaTransicion.query
        .filter(
            ReglaTransicion.sede_id == sede_id,
            ReglaTransicion.area_origen_id == area_origen_id,
            ReglaTransicion.evento == evento,
            ReglaTransicion.activo.is_(True)
        )
        .order_by(
            ReglaTransicion.prioridad.desc(),
            ReglaTransicion.id.asc()
        )
        .first()
    )

    if not regla:
        return {
            'success': False,
            'error': (
                f'No existe una transición configurada '
                f'para el evento {evento}'
            ),
            'status': 409
        }

    area_destino = regla.area_destino

    if not area_destino:
        return {
            'success': False,
            'error': (
                'La transición no tiene un '
                'área destino válida'
            ),
            'status': 500
        }

    if not area_disponible_en_sede(
        sede_id,
        area_destino.id
    ):
        return {
            'success': False,
            'error': (
                f'El área {area_destino.nombre} '
                f'no está disponible en esta sede'
            ),
            'status': 409
        }

    servicio_id = None

    if regla.servicio_id:
        configuracion_servicio = (
            obtener_servicio_en_sede(
                sede_id,
                regla.servicio_id
            )
        )

        if not configuracion_servicio:
            return {
                'success': False,
                'error': (
                    'El servicio configurado para '
                    'la transición no está disponible '
                    'en esta sede'
                ),
                'status': 409
            }

        servicio_id = regla.servicio_id

    return {
        'success': True,
        'area_destino': area_destino,
        'servicio_id': servicio_id
    }

def obtener_servicio_en_sede(sede_id, servicio_id):
    """
    Obtiene la configuración de un servicio
    dentro de una sede.

    Para que sea utilizable:
    1. El servicio debe estar activo globalmente.
    2. Su área debe estar activa globalmente.
    3. El área debe estar habilitada en la sede.
    4. El servicio debe estar disponible en la sede.
    """

    servicio_sede = (
        ServicioSede.query
        .join(
            Servicio,
            ServicioSede.servicio_id == Servicio.id
        )
        .join(
            Area,
            Servicio.area_id == Area.id
        )
        .join(
            SedeArea,
            and_(
                SedeArea.sede_id == ServicioSede.sede_id,
                SedeArea.area_id == Servicio.area_id
            )
        )
        .filter(
            ServicioSede.sede_id == sede_id,
            ServicioSede.servicio_id == servicio_id,
            ServicioSede.disponible.is_(True),
            Servicio.activo.is_(True),
            Area.activo.is_(True),
            SedeArea.activo.is_(True)
        )
        .first()
    )

    return servicio_sede


def obtener_turnos_area_sede(sede, area):
    """
    Obtiene la cola activa de un área dentro de una sede.

    Esta función es genérica: no depende de que el área sea
    Caja, Trabajo Social, Gabinete, Recepción, etc.
    """

    turnos = (
        TurnoArea.query
        .join(
            Atencion,
            TurnoArea.atencion_id == Atencion.id
        )
        .filter(
            TurnoArea.area_id == area.id,
            Atencion.sede_id == sede.id,
            TurnoArea.estado.in_([
                'ESPERA',
                'LLAMADO',
                'EN_ATENCION'
            ])
        )
        .order_by(
            TurnoArea.prioridad_manual.desc(),
            TurnoArea.fecha_entrada_cola.asc()
        )
        .all()
    )

    resultado = []

    for turno in turnos:
        atencion = turno.atencion

        if not atencion:
            continue

        paciente = atencion.paciente

        atencion_servicios = (
            AtencionServicio.query
            .filter_by(
                atencion_id=atencion.id
            )
            .order_by(
                AtencionServicio.orden.asc(),
                AtencionServicio.id.asc()
            )
            .all()
        )

        servicios = []

        for atencion_servicio in atencion_servicios:
            servicio = atencion_servicio.servicio

            if not servicio:
                continue

            servicios.append({
                'atencion_servicio_id': atencion_servicio.id,
                'servicio_id': servicio.id,
                'codigo': servicio.codigo,
                'nombre': servicio.nombre,
                'estado': atencion_servicio.estado,
                'modalidad': atencion_servicio.modalidad,
                'area_destino': (
                    {
                        'id': servicio.area.id,
                        'codigo': servicio.area.codigo,
                        'nombre': servicio.area.nombre
                    }
                    if servicio.area
                    else None
                )
            })

        resultado.append({
            'id': turno.id,
            'numero_turno': turno.numero_turno,
            'numero_publico': atencion.numero_publico,
            'fecha_turno': atencion.fecha_turno.isoformat() if atencion.fecha_turno else None,
            'estado': turno.estado,
            'tipo_prioridad': turno.tipo_prioridad,
            'veces_omitido': turno.veces_omitido,
            'fecha_entrada_cola': (
                turno.fecha_entrada_cola.isoformat()
                if turno.fecha_entrada_cola
                else None
            ),
            'atencion': {
                'id': atencion.id,
                'folio': atencion.folio,
                'sede_id': atencion.sede_id,
                'tipo_llegada': atencion.tipo_llegada,
                'nombre_paciente': atencion.nombre_paciente
            },
            'paciente': (
                {
                    'id': paciente.id,
                    'nombre_completo': nombre_completo_paciente(
                        paciente
                    ),
                    'numero_afiliacion': paciente.numero_afiliacion,
                    'afiliado': paciente.afiliado
                }
                if paciente
                else None
            ),
            'servicios': servicios
        })

    return resultado

def actualizar_estado_servicios_solicitud(
    solicitud,
    nuevo_estado,
    usuario='sistema',
    turno_area_id=None
):
    """
    Actualiza todos los AtencionServicio asociados
    a una SolicitudArea.

    No realiza commit.
    """

    mapa_acciones = {
        'EN_PROCESO': 'SERVICIO_INICIADO',
        'COMPLETADO': 'SERVICIO_COMPLETADO',
        'CANCELADO': 'SERVICIO_CANCELADO'
    }

    accion_historial = mapa_acciones.get(
        nuevo_estado,
        'SERVICIO_ESTADO_ACTUALIZADO'
    )

    for atencion_servicio in solicitud.servicios:

        # Evitar modificar servicios que ya terminaron.
        if atencion_servicio.estado in (
            'COMPLETADO',
            'CANCELADO'
        ):
            continue

        estado_anterior = (
            atencion_servicio.estado
        )

        atencion_servicio.estado = (
            nuevo_estado
        )

        servicio = (
            atencion_servicio.servicio
        )

        historial = HistorialTurno(
            turno_area_id=turno_area_id,

            atencion_id=solicitud.atencion_id,

            accion=accion_historial,

            estado_anterior=estado_anterior,

            estado_nuevo=nuevo_estado,

            motivo=(
                f'Servicio '
                f'{servicio.nombre if servicio else atencion_servicio.servicio_id} '
                f'actualizado por solicitud '
                f'#{solicitud.id}'
            ),

            usuario=usuario
        )

        db.session.add(
            historial
        )


# RECEPCION_MEDICOS_V1: catálogo y propagación de médico solicitado

def _filas_doctores_habilitados(sede_id, doctor_id=None, area_id=None):
    """Médicos activos con consultorio y asignación activa en la sede.

    La validación es por sede y área, NO por fecha/hora: aún no está
    confirmada la convención de dia_semana de asignaciones_doctores.
    """
    consulta = (
        db.session.query(Doctor, Consultorio)
        .join(AsignacionDoctor, AsignacionDoctor.doctor_id == Doctor.id)
        .join(Consultorio, Consultorio.id == AsignacionDoctor.consultorio_id)
        .join(Area, Area.id == Consultorio.area_id)
        .join(SedeArea, and_(
            SedeArea.sede_id == Consultorio.sede_id,
            SedeArea.area_id == Consultorio.area_id,
        ))
        .filter(
            Consultorio.sede_id == sede_id,
            Doctor.activo.is_(True),
            AsignacionDoctor.activo.is_(True),
            Consultorio.activo.is_(True),
            Area.activo.is_(True),
            SedeArea.activo.is_(True),
        )
    )
    if doctor_id is not None:
        consulta = consulta.filter(Doctor.id == doctor_id)
    if area_id is not None:
        consulta = consulta.filter(Consultorio.area_id == area_id)
    return consulta.order_by(Doctor.nombre.asc(), Consultorio.codigo.asc()).all()


def _doctor_habilitado_en_sede(doctor_id, sede_id, area_id=None):
    filas = _filas_doctores_habilitados(sede_id, doctor_id, area_id)
    return filas[0][0] if filas else None


def _doctor_solicitado_para_destino(atencion, area_destino):
    """Asigna al médico solo al entrar al área donde tiene consultorio.

    En CAJA y otras áreas NO se escribe doctor_id en el turno.
    La atención conserva el médico solicitado durante el recorrido.
    """
    solicitado_id = getattr(atencion, 'doctor_solicitado_id', None)
    if not solicitado_id or area_destino is None:
        return None

    # Un área con consultorios es el destino médico. El propio catálogo
    # define el área (no se inventan destinos ni se salta Caja).
    tiene_consultorio = (
        db.session.query(Consultorio.id)
        .join(SedeArea, and_(
            SedeArea.sede_id == Consultorio.sede_id,
            SedeArea.area_id == Consultorio.area_id,
        ))
        .filter(
            Consultorio.sede_id == atencion.sede_id,
            Consultorio.area_id == area_destino.id,
            Consultorio.activo.is_(True),
            SedeArea.activo.is_(True),
        )
        .first()
    )
    if not tiene_consultorio:
        return None

    doctor = _doctor_habilitado_en_sede(
        solicitado_id, atencion.sede_id, area_destino.id
    )
    if doctor is None:
        raise ValueError(
            'El médico solicitado ya no tiene asignación activa en el área '
            'de Consulta Médica. Corrige la asignación antes de avanzar.'
        )
    return doctor.id


@bp.get('/recepcion/doctores')
def doctores_recepcion():
    """Catálogo acotado a la sede de Recepción/Caja autenticada."""
    filas = _filas_doctores_habilitados(current_user.sede_id)
    resultado = {}
    for doctor, consultorio in filas:
        item = resultado.setdefault(doctor.id, {
            'id': doctor.id,
            'nombre': doctor.nombre,
            'especialidad': doctor.especialidad,
            'consultorios': [],
        })
        if not any(c['id'] == consultorio.id for c in item['consultorios']):
            item['consultorios'].append({
                'id': consultorio.id,
                'codigo': consultorio.codigo,
                'nombre': consultorio.nombre,
                'area_id': consultorio.area_id,
            })
    return jsonify(success=True, doctores=list(resultado.values()),
                   total=len(resultado))


def mover_turno_a_area(
    turno_actual,
    area_destino,
    servicio_id=None,
    doctor_id=None,
    tipo_prioridad=None,
    motivo_salida=None,
    motivo_entrada=None,
    usuario='sistema'
):
    """
    Mueve un turno de su área actual hacia otra área.

    Esta función realiza únicamente la operación común
    del Core:

    1. Finaliza el turno actual.
    2. Crea un nuevo TurnoArea.
    3. Genera el número del nuevo turno.
    4. Registra la salida del área anterior.
    5. Registra la entrada al área destino.

    Las validaciones de negocio deben realizarse antes
    de llamar a esta función.

    Esta función NO hace commit.
    El endpoint que la utilice decide cuándo guardar.
    """

    # Mantener el médico elegido al llegar a su consultorio, sin alterar
    # la cola de CAJA ni los recorridos previamente publicados.
    if doctor_id is None and turno_actual.atencion is not None:
        doctor_id = _doctor_solicitado_para_destino(
            turno_actual.atencion, area_destino
        )

    # =============================================
    # 1. DATOS DEL TURNO ACTUAL
    # =============================================

    ahora = datetime.utcnow()

    estado_anterior = (
        turno_actual.estado
    )

    # =============================================
    # 2. FINALIZAR TURNO ACTUAL
    # =============================================

    turno_actual.estado = 'FINALIZADO'
    turno_actual.fecha_fin = ahora

    # =============================================
    # 3. DETERMINAR PRIORIDAD
    # =============================================

    prioridad_nueva = (
        tipo_prioridad
        if tipo_prioridad is not None
        else (
            turno_actual.tipo_prioridad
            or 'NORMAL'
        )
    )

    # =============================================
    # 4. CREAR NUEVO TURNO
    # =============================================

    nuevo_turno = TurnoArea(
        atencion_id=turno_actual.atencion_id,
        area_id=area_destino.id,
        servicio_id=servicio_id,
        doctor_id=doctor_id,
        numero_turno=generar_temporal(),
        tipo_prioridad=prioridad_nueva,
        estado='ESPERA'
    )

    db.session.add(
        nuevo_turno
    )

    db.session.flush()

    # =============================================
    # 5. GENERAR NÚMERO DEL TURNO
    # =============================================

    prefijo = (
        area_destino.codigo[:3].upper()
        if area_destino.codigo
        else 'T'
    )

    nuevo_turno.numero_turno = (
        f'{prefijo}-{nuevo_turno.id:04d}'
    )

    # =============================================
    # 6. HISTORIAL DE SALIDA
    # =============================================

    historial_salida = HistorialTurno(
        turno_area_id=turno_actual.id,
        atencion_id=turno_actual.atencion_id,
        accion='SALIDA_AREA',
        estado_anterior=estado_anterior,
        estado_nuevo='FINALIZADO',
        motivo=(
            motivo_salida
            or (
                f'Salida de '
                f'{turno_actual.area.nombre}'
                if turno_actual.area
                else 'Salida del área'
            )
        ),
        usuario=usuario
    )

    # =============================================
    # 7. HISTORIAL DE ENTRADA
    # =============================================

    historial_entrada = HistorialTurno(
        turno_area_id=nuevo_turno.id,
        atencion_id=nuevo_turno.atencion_id,
        accion='ENTRADA_AREA',
        estado_nuevo='ESPERA',
        motivo=(
            motivo_entrada
            or (
                f'Derivado a '
                f'{area_destino.nombre}'
            )
        ),
        usuario=usuario
    )

    db.session.add(
        historial_salida
    )

    db.session.add(
        historial_entrada
    )

    # =============================================
    # 8. DEVOLVER NUEVO TURNO
    # =============================================

    return nuevo_turno


def aplicar_accion_turno(
    turno,
    accion,
    usuario='sistema',
    motivo=None
):
    """
    Ejecuta una acción operativa sobre un TurnoArea.

    Acciones soportadas:
    - LLAMAR
    - INICIAR
    - OMITIR

    No realiza commit.
    """

    if not turno:
        raise ValueError(
            'El turno es requerido'
        )

    accion = str(
        accion or ''
    ).strip().upper()

    usuario = str(
        usuario or 'sistema'
    ).strip()

    ahora = datetime.utcnow()
    estado_anterior = turno.estado

    # =============================================
    # LLAMAR
    # ESPERA -> LLAMADO
    # =============================================

    if accion == 'LLAMAR':

        if turno.estado != 'ESPERA':
            raise ValueError(
                'Solo se puede llamar un turno '
                'que esté en espera'
            )

        turno.estado = 'LLAMADO'
        turno.fecha_llamado = ahora

        accion_historial = 'TURNO_LLAMADO'

    # =============================================
    # INICIAR ATENCIÓN
    # LLAMADO -> EN_ATENCION
    # =============================================

    elif accion == 'INICIAR':

        if turno.estado != 'LLAMADO':
            raise ValueError(
                'Solo se puede iniciar un turno '
                'que haya sido llamado'
            )

        turno.estado = 'EN_ATENCION'
        turno.fecha_inicio = ahora

        accion_historial = (
            'ATENCION_INICIADA'
        )

    # =============================================
    # OMITIR
    # LLAMADO -> ESPERA
    # =============================================

    elif accion == 'OMITIR':

        if turno.estado != 'LLAMADO':
            raise ValueError(
                'Solo se puede omitir un turno '
                'que haya sido llamado'
            )

        turno.estado = 'ESPERA'

        turno.veces_omitido = (
            turno.veces_omitido or 0
        ) + 1

        turno.ultima_omision = ahora

        accion_historial = 'TURNO_OMITIDO'

    # =============================================
    # ACCIÓN NO SOPORTADA
    # =============================================

    else:
        raise ValueError(
            f'Acción de turno no válida: {accion}'
        )

    # =============================================
    # HISTORIAL
    # =============================================

    historial = HistorialTurno(
        turno_area_id=turno.id,
        atencion_id=turno.atencion_id,
        accion=accion_historial,
        estado_anterior=estado_anterior,
        estado_nuevo=turno.estado,
        motivo=motivo,
        usuario=usuario
    )

    db.session.add(historial)

    return turno


# =====================================================
# API / PRUEBAS
# =====================================================

@bp.route('/')
def api_index():
    return jsonify({
        'app': 'Turnero Oftalmológico API',
        'version': '2.0',
        'status': 'running',
        'database': 'PostgreSQL',

        'endpoints': {
            'doctores': '/api/doctores',
            'atenciones': '/api/atenciones',
            'turnos': '/api/turnos',
            'areas': '/api/areas',
            'servicios': '/api/servicios',
            'sedes': '/api/sedes',
            'buscar_paciente': '/api/control/buscar-paciente?q=nombre',
            'registrar_control': '/api/control/registrar',
            'test': '/api/test'
        }
    })


@bp.route('/test')
def test():
    return jsonify({
        'success': True,
        'message': 'API funcionando correctamente',
        'timestamp': datetime.now().isoformat()
    })


@bp.route('/sedes', methods=['GET'])
def get_sedes():
    try:
        sedes = (
            Sede.query
            .filter(
                Sede.activo.is_(True)
            )
            .order_by(
                Sede.nombre.asc()
            )
            .all()
        )

        return jsonify({
            'success': True,
            'sedes': [
                sede.to_dict()
                for sede in sedes
            ],
            'total': len(sedes)
        })

    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500
@bp.route('/sedes/<int:sede_id>/areas', methods=['GET'])
def get_areas_sede(sede_id):
    try:
        # =============================================
        # 1. BUSCAR SEDE
        # =============================================

        sede = db.session.get(
            Sede,
            sede_id
        )

        if not sede:
            return jsonify({
                'success': False,
                'error': 'Sede no encontrada'
            }), 404

        # =============================================
        # 2. BUSCAR TODAS LAS ÁREAS DE LA SEDE
        # =============================================

        areas_sede = (
            SedeArea.query
            .join(
                Area,
                SedeArea.area_id == Area.id
            )
            .filter(
                SedeArea.sede_id == sede.id
            )
            .order_by(
                SedeArea.orden_visual.asc(),
                Area.nombre.asc()
            )
            .all()
        )

        # =============================================
        # 3. RESPUESTA
        # =============================================

        return jsonify({
            'success': True,

            'sede': sede.to_dict(),

            'areas': [
                sede_area.to_dict()
                for sede_area in areas_sede
            ],

            'total': len(areas_sede)
        })

    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@bp.route(
    '/sedes/<int:sede_id>/areas/<int:area_id>/turnos',
    methods=['GET']
)
def turnos_area_sede(sede_id, area_id):
    try:
        # =============================================
        # 1. VALIDAR SEDE
        # =============================================

        sede = db.session.get(
            Sede,
            sede_id
        )

        if not sede:
            return jsonify({
                'success': False,
                'error': 'Sede no encontrada'
            }), 404

        if not sede.activo:
            return jsonify({
                'success': False,
                'error': 'La sede está inactiva'
            }), 409

        # =============================================
        # 2. VALIDAR ÁREA
        # =============================================

        area = db.session.get(
            Area,
            area_id
        )

        if not area:
            return jsonify({
                'success': False,
                'error': 'Área no encontrada'
            }), 404

        # =============================================
        # 3. VALIDAR ÁREA EN LA SEDE
        # =============================================

        if not area_disponible_en_sede(
            sede.id,
            area.id
        ):
            return jsonify({
                'success': False,
                'error': (
                    f'El área {area.nombre} '
                    f'no está disponible en la sede '
                    f'{sede.nombre}'
                )
            }), 409

        # =============================================
        # 4. OBTENER COLA
        # =============================================

        turnos = obtener_turnos_area_sede(
            sede,
            area
        )

        # =============================================
        # 5. RESPUESTA
        # =============================================

        return jsonify({
            'success': True,
            'sede': sede.to_dict(),
            'area': {
                'id': area.id,
                'codigo': area.codigo,
                'nombre': area.nombre
            },
            'total': len(turnos),
            'turnos': turnos
        })

    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


# =====================================================
# ACCIONES GENÉRICAS DE TURNO
# =====================================================
@bp.route(
    '/turnos/<int:turno_id>/llamar',
    methods=['POST']
)
@requiere_permiso('turnos_llamar')
def llamar_turno(turno_id):
    try:
        # =============================================
        # 1. BUSCAR TURNO
        # =============================================

        eventos_activos = (
            current_app.config.get('TURNERO_EMISION_ANONIMA', False)
            and current_app.config.get('TURNERO_EVENTOS_LLAMADO', False)
        )
        if eventos_activos:
            # La política central pudo cargar el objeto en la sesión.
            # Releer bajo bloqueo evita dos llamados concurrentes del mismo turno.
            turno = (
                TurnoArea.query.filter_by(id=turno_id)
                .populate_existing().with_for_update().one_or_none()
            )
        else:
            turno = db.session.get(TurnoArea, turno_id)

        if not turno:
            return jsonify({
                'success': False,
                'error': 'Turno no encontrado'
            }), 404

        # =============================================
        # 2. VALIDAR ACCESO AL TURNO
        # =============================================

        if not verificar_acceso_turno(
            current_user,
            turno,
            'turnos_llamar'
        ):
            return jsonify({
                'success': False,
                'error': (
                    'No tiene autorización para '
                    'llamar este turno'
                )
            }), 403

        # =============================================
        # 3. LEER DATOS
        # =============================================

        data = request.get_json(
            silent=True
        ) or {}

        usuario = current_user.usuario

        motivo = data.get(
            'motivo'
        )

        # =============================================
        # 4. EJECUTAR ACCIÓN DEL CORE
        # =============================================

        aplicar_accion_turno(
            turno=turno,
            accion='LLAMAR',
            usuario=usuario,
            motivo=motivo
        )

        # =============================================
        # 5. GUARDAR
        # =============================================

        if eventos_activos:
            from app.eventos_llamado import registrar_llamado
            if current_app.config.get('TURNERO_VISOR', False) and turno.atencion.numero_publico:
                from app.puntos_atencion import elegir_punto
                punto = elegir_punto(current_user, turno, data.get('punto_id'))
                registrar_llamado(db.session, turno, punto=punto)
            else:
                registrar_llamado(db.session, turno)

        db.session.commit()

        # =============================================
        # 6. RESPUESTA
        # =============================================

        return jsonify({
            'success': True,
            'message': (
                f'Turno {turno.atencion.numero_publico or turno.numero_turno} llamado'
            ),
            'turno': serializar_turno_area(
                turno
            )
        })

    except ValueError as e:
        db.session.rollback()

        return jsonify({
            'success': False,
            'error': str(e)
        }), 409

    except Exception:
        db.session.rollback()
        current_app.logger.error('Error interno al llamar turno')

        return jsonify({
            'success': False,
            'error': 'No se pudo llamar el turno'
        }), 500

    
@bp.route(
    '/turnos/<int:turno_id>/iniciar',
    methods=['POST']
)
@requiere_permiso('turnos_iniciar')
def iniciar_turno(turno_id):
    try:
        # =============================================
        # 1. BUSCAR TURNO
        # =============================================

        turno = db.session.get(
            TurnoArea,
            turno_id
        )

        if not turno:
            return jsonify({
                'success': False,
                'error': 'Turno no encontrado'
            }), 404

        # =============================================
        # VALIDAR ACCESO AL TURNO
        # =============================================

        if not verificar_acceso_turno(
            current_user,
            turno,
            'turnos_iniciar'
        ):
            return jsonify({
                'success': False,
                'error': (
                    'No tiene autorización para '
                    'iniciar este turno'
                )
            }), 403

        # =============================================
        # 2. LEER DATOS
        # =============================================

        data = request.get_json(
            silent=True
        ) or {}

        usuario = current_user.usuario

        motivo = data.get(
            'motivo'
        )

        # =============================================
        # 3. EJECUTAR ACCIÓN DEL CORE
        # =============================================

        aplicar_accion_turno(
            turno=turno,
            accion='INICIAR',
            usuario=usuario,
            motivo=motivo
        )

        # =============================================
        # 4. GUARDAR
        # =============================================

        db.session.commit()

        # =============================================
        # 5. RESPUESTA
        # =============================================

        return jsonify({
            'success': True,
            'message': (
                f'Atención iniciada para '
                f'{turno.numero_turno}'
            ),
            'turno': serializar_turno_area(
                turno
            )
        })

    except ValueError as e:
        db.session.rollback()

        return jsonify({
            'success': False,
            'error': str(e)
        }), 409

    except Exception as e:
        db.session.rollback()

        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@bp.route(
    '/turnos/<int:turno_id>/omitir',
    methods=['POST']
)
@requiere_permiso('turnos_omitir')
def omitir_turno(turno_id):
    try:
        # =============================================
        # 1. BUSCAR TURNO
        # =============================================

        turno = db.session.get(
            TurnoArea,
            turno_id
        )

        if not turno:
            return jsonify({
                'success': False,
                'error': 'Turno no encontrado'
            }), 404

        # =============================================
        # VALIDAR ACCESO AL TURNO
        # =============================================

        if not verificar_acceso_turno(
            current_user,
            turno,
            'turnos_omitir'
        ):
            return jsonify({
                'success': False,
                'error': (
                    'No tiene autorización para '
                    'omitir este turno'
                )
            }), 403

        # =============================================
        # 2. LEER DATOS
        # =============================================

        data = request.get_json(
            silent=True
        ) or {}

        usuario = current_user.usuario

        motivo = (
            data.get('motivo')
            or 'Paciente no respondió al llamado'
        )

        # =============================================
        # 3. EJECUTAR ACCIÓN DEL CORE
        # =============================================

        aplicar_accion_turno(
            turno=turno,
            accion='OMITIR',
            usuario=usuario,
            motivo=motivo
        )

        # =============================================
        # 4. GUARDAR
        # =============================================

        db.session.commit()

        # =============================================
        # 5. RESPUESTA
        # =============================================

        return jsonify({
            'success': True,
            'message': (
                f'Turno {turno.numero_turno} omitido'
            ),
            'turno': serializar_turno_area(
                turno
            )
        })

    except ValueError as e:
        db.session.rollback()

        return jsonify({
            'success': False,
            'error': str(e)
        }), 409

    except Exception as e:
        db.session.rollback()

        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


# =====================================================
# PAUSAR TURNO
# EN_ATENCION -> PAUSADO
# =====================================================

@bp.route(
    '/turnos/<int:turno_id>/pausar',
    methods=['POST']
)
def pausar_turno(turno_id):
    try:
        turno = db.session.get(
            TurnoArea,
            turno_id
        )

        if not turno:
            return jsonify({
                'success': False,
                'error': 'Turno no encontrado'
            }), 404

        # =============================================
        # 1. VALIDAR ESTADO
        # =============================================

        if turno.estado == 'PAUSADO':
            return jsonify({
                'success': False,
                'error': 'El turno ya está pausado'
            }), 409

        if turno.estado != 'EN_ATENCION':
            return jsonify({
                'success': False,
                'error': (
                    'Solo se puede pausar un turno '
                    'que esté en atención'
                )
            }), 409

        # =============================================
        # 2. EVITAR DOS PAUSAS ABIERTAS
        # =============================================

        pausa_abierta = (
            PausaTurno.query
            .filter(
                PausaTurno.turno_area_id
                == turno.id,

                PausaTurno.fecha_fin.is_(None)
            )
            .first()
        )

        if pausa_abierta:
            return jsonify({
                'success': False,
                'error': (
                    'Este turno ya tiene '
                    'una pausa activa'
                )
            }), 409

        # =============================================
        # 3. DATOS RECIBIDOS
        # =============================================

        data = request.get_json(
            silent=True
        ) or {}

        motivo_codigo = str(
            data.get('motivo_codigo')
            or 'OTRO'
        ).strip().upper()

        motivo = str(
            data.get('motivo')
            or ''
        ).strip()

        usuario = current_user.usuario

        tiempo_minutos = (
            data.get('tiempo_objetivo_minutos')
        )

        tiempo_segundos = None

        # =============================================
        # 4. VALIDAR TIMER OPCIONAL
        # =============================================

        if tiempo_minutos is not None:
            try:
                tiempo_minutos = int(
                    tiempo_minutos
                )
            except (TypeError, ValueError):
                return jsonify({
                    'success': False,
                    'error': (
                        'tiempo_objetivo_minutos '
                        'debe ser un número entero'
                    )
                }), 400

            if tiempo_minutos <= 0:
                return jsonify({
                    'success': False,
                    'error': (
                        'tiempo_objetivo_minutos '
                        'debe ser mayor a cero'
                    )
                }), 400

            tiempo_segundos = (
                tiempo_minutos * 60
            )

        from app.pausas_core import pausar
        pausa = pausar(turno, usuario, motivo_codigo, motivo or None, tiempo_segundos)

        # Necesitamos el ID de la pausa
        # antes de construir la respuesta.
        db.session.flush()

        db.session.commit()

        # =============================================
        # 8. RESPUESTA
        # =============================================

        return jsonify({
            'success': True,

            'message': (
                f'Turno {turno.numero_turno} '
                f'pausado'
            ),

            'turno': (
                serializar_turno_area(
                    turno
                )
            ),

            'pausa': {
                'id': pausa.id,
                'turno_area_id': (
                    pausa.turno_area_id
                ),
                'motivo_codigo': (
                    pausa.motivo_codigo
                ),
                'motivo': pausa.motivo,

                'fecha_inicio': (
                    pausa.fecha_inicio.isoformat()
                ),

                'fecha_fin': None,

                'tiempo_objetivo_segundos': (
                    pausa
                    .tiempo_objetivo_segundos
                ),

                'tiempo_objetivo_minutos': (
                    pausa.tiempo_objetivo_segundos
                    // 60
                    if pausa.tiempo_objetivo_segundos
                    is not None
                    else None
                )
            }
        }), 200

    except Exception as e:
        db.session.rollback()

        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


# =====================================================
# REANUDAR TURNO
# PAUSADO -> EN_ATENCION
# =====================================================

@bp.route(
    '/turnos/<int:turno_id>/reanudar',
    methods=['POST']
)
def reanudar_turno(turno_id):
    try:
        turno = db.session.get(
            TurnoArea,
            turno_id
        )

        if not turno:
            return jsonify({
                'success': False,
                'error': 'Turno no encontrado'
            }), 404

        # =============================================
        # 1. VALIDAR ESTADO
        # =============================================

        if turno.estado != 'PAUSADO':
            return jsonify({
                'success': False,
                'error': (
                    'Solo se puede reanudar un turno '
                    'que esté pausado'
                )
            }), 409

        # =============================================
        # 2. BUSCAR PAUSA ACTIVA
        # =============================================

        pausa = (
            PausaTurno.query
            .filter(
                PausaTurno.turno_area_id
                == turno.id,

                PausaTurno.fecha_fin.is_(None)
            )
            .order_by(
                PausaTurno.fecha_inicio.desc()
            )
            .first()
        )

        if not pausa:
            return jsonify({
                'success': False,
                'error': (
                    'El turno está marcado como pausado, '
                    'pero no existe una pausa activa'
                )
            }), 409

        # =============================================
        # 3. DATOS RECIBIDOS
        # =============================================

        data = request.get_json(
            silent=True
        ) or {}

        usuario = current_user.usuario

        motivo = str(
            data.get('motivo')
            or 'Atención reanudada'
        ).strip()

        from app.pausas_core import reanudar
        pausa, duracion_segundos = reanudar(turno, usuario, motivo)

        db.session.commit()

        # =============================================
        # 7. OBJETIVO DE TIEMPO
        # =============================================

        objetivo_cumplido = None

        if (
            pausa.tiempo_objetivo_segundos
            is not None
        ):
            objetivo_cumplido = (
                duracion_segundos
                >= pausa.tiempo_objetivo_segundos
            )

        # =============================================
        # 8. RESPUESTA
        # =============================================

        return jsonify({
            'success': True,

            'message': (
                f'Atención reanudada para '
                f'{turno.numero_turno}'
            ),

            'turno': (
                serializar_turno_area(
                    turno
                )
            ),

            'pausa': {
                'id': pausa.id,

                'motivo_codigo': (
                    pausa.motivo_codigo
                ),

                'motivo': pausa.motivo,

                'fecha_inicio': (
                    pausa.fecha_inicio.isoformat()
                ),

                'fecha_fin': (
                    pausa.fecha_fin.isoformat()
                ),

                'duracion_segundos': (
                    duracion_segundos
                ),

                'tiempo_objetivo_segundos': (
                    pausa
                    .tiempo_objetivo_segundos
                ),

                'objetivo_cumplido': (
                    objetivo_cumplido
                )
            }
        }), 200

    except Exception as e:
        db.session.rollback()

        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


# =====================================================
# AJUSTAR TIEMPO DE PAUSA
# =====================================================

@bp.route(
    '/pausas/<int:pausa_id>/ajustar-tiempo',
    methods=['PATCH']
)
def ajustar_tiempo_pausa(pausa_id):
    try:
        # =============================================
        # 1. BUSCAR PAUSA
        # =============================================

        pausa = db.session.get(
            PausaTurno,
            pausa_id
        )

        if not pausa:
            return jsonify({
                'success': False,
                'error': 'Pausa no encontrada'
            }), 404

        # =============================================
        # 2. SOLO PAUSAS ACTIVAS
        # =============================================

        if pausa.fecha_fin is not None:
            return jsonify({
                'success': False,
                'error': (
                    'No se puede modificar una pausa '
                    'que ya terminó'
                )
            }), 409

        turno = pausa.turno_area

        if not turno:
            return jsonify({
                'success': False,
                'error': (
                    'No se encontró el turno '
                    'asociado a la pausa'
                )
            }), 404

        if turno.estado != 'PAUSADO':
            return jsonify({
                'success': False,
                'error': (
                    'El turno asociado '
                    'no se encuentra pausado'
                )
            }), 409

        # =============================================
        # 3. DATOS
        # =============================================

        data = request.get_json(
            silent=True
        ) or {}

        usuario = current_user.usuario

        nuevo_total_minutos = (
            data.get('tiempo_objetivo_minutos')
        )

        ajuste_minutos = (
            data.get('ajuste_minutos')
        )

        # Debe venir uno u otro,
        # pero no ambos.
        if (
            nuevo_total_minutos is None
            and ajuste_minutos is None
        ):
            return jsonify({
                'success': False,
                'error': (
                    'Debes enviar '
                    'tiempo_objetivo_minutos '
                    'o ajuste_minutos'
                )
            }), 400

        if (
            nuevo_total_minutos is not None
            and ajuste_minutos is not None
        ):
            return jsonify({
                'success': False,
                'error': (
                    'Envía solo uno: '
                    'tiempo_objetivo_minutos '
                    'o ajuste_minutos'
                )
            }), 400

        objetivo_anterior = (
            pausa.tiempo_objetivo_segundos
        )

        # =============================================
        # 4A. FIJAR NUEVO TOTAL
        # =============================================

        if nuevo_total_minutos is not None:
            try:
                nuevo_total_minutos = int(
                    nuevo_total_minutos
                )
            except (TypeError, ValueError):
                return jsonify({
                    'success': False,
                    'error': (
                        'tiempo_objetivo_minutos '
                        'debe ser un número entero'
                    )
                }), 400

            if nuevo_total_minutos <= 0:
                return jsonify({
                    'success': False,
                    'error': (
                        'tiempo_objetivo_minutos '
                        'debe ser mayor a cero'
                    )
                }), 400

            nuevo_objetivo = (
                nuevo_total_minutos * 60
            )

        # =============================================
        # 4B. SUMAR O RESTAR MINUTOS
        # =============================================

        else:
            try:
                ajuste_minutos = int(
                    ajuste_minutos
                )
            except (TypeError, ValueError):
                return jsonify({
                    'success': False,
                    'error': (
                        'ajuste_minutos '
                        'debe ser un número entero'
                    )
                }), 400

            if objetivo_anterior is None:
                return jsonify({
                    'success': False,
                    'error': (
                        'La pausa no tiene un '
                        'tiempo objetivo actual. '
                        'Primero establece uno.'
                    )
                }), 409

            nuevo_objetivo = (
                objetivo_anterior
                + (ajuste_minutos * 60)
            )

            if nuevo_objetivo <= 0:
                return jsonify({
                    'success': False,
                    'error': (
                        'El nuevo tiempo objetivo '
                        'debe ser mayor a cero'
                    )
                }), 400

        # =============================================
        # 5. ACTUALIZAR
        # =============================================

        pausa.tiempo_objetivo_segundos = (
            nuevo_objetivo
        )

        # =============================================
        # 6. CALCULAR ESTADO DEL TIMER
        # =============================================

        ahora = datetime.utcnow()

        transcurrido_segundos = max(
            0,
            int(
                (
                    ahora
                    - pausa.fecha_inicio
                ).total_seconds()
            )
        )

        restante_segundos = max(
            0,
            nuevo_objetivo
            - transcurrido_segundos
        )

        objetivo_cumplido = (
            transcurrido_segundos
            >= nuevo_objetivo
        )

        # =============================================
        # 7. HISTORIAL
        # =============================================

        anterior_minutos = (
            objetivo_anterior // 60
            if objetivo_anterior is not None
            else None
        )

        nuevo_minutos = (
            nuevo_objetivo // 60
        )

        historial = HistorialTurno(
            turno_area_id=turno.id,
            atencion_id=turno.atencion_id,
            accion='PAUSA_AJUSTADA',
            estado_anterior='PAUSADO',
            estado_nuevo='PAUSADO',
            motivo=(
                f'Tiempo objetivo ajustado '
                f'de {anterior_minutos} '
                f'a {nuevo_minutos} minutos'
                if anterior_minutos is not None
                else (
                    f'Tiempo objetivo establecido '
                    f'en {nuevo_minutos} minutos'
                )
            ),
            usuario=usuario
        )

        db.session.add(
            historial
        )

        db.session.commit()

        # =============================================
        # 8. RESPUESTA
        # =============================================

        return jsonify({
            'success': True,

            'message': (
                'Tiempo de pausa actualizado'
            ),

            'pausa': {
                'id': pausa.id,

                'turno_area_id': (
                    pausa.turno_area_id
                ),

                'motivo_codigo': (
                    pausa.motivo_codigo
                ),

                'motivo': pausa.motivo,

                'fecha_inicio': (
                    pausa.fecha_inicio.isoformat()
                ),

                'tiempo_objetivo_segundos': (
                    pausa.tiempo_objetivo_segundos
                ),

                'tiempo_objetivo_minutos': (
                    pausa.tiempo_objetivo_segundos
                    // 60
                ),

                'transcurrido_segundos': (
                    transcurrido_segundos
                ),

                'restante_segundos': (
                    restante_segundos
                ),

                'objetivo_cumplido': (
                    objetivo_cumplido
                )
            }
        }), 200

    except Exception as e:
        db.session.rollback()

        return jsonify({
            'success': False,
            'error': str(e)
        }), 500

@bp.route(
    '/turnos/<int:turno_id>/finalizar',
    methods=['POST']
)
def finalizar_turno(turno_id):
    try:
        # =============================================
        # 1. BUSCAR TURNO
        # =============================================

        turno = db.session.get(
            TurnoArea,
            turno_id
        )

        if not turno:
            return jsonify({
                'success': False,
                'error': 'Turno no encontrado'
            }), 404

        # =============================================
        # 2. VALIDAR ATENCIÓN
        # =============================================

        atencion = turno.atencion

        if not atencion:
            return jsonify({
                'success': False,
                'error': (
                    'La atención asociada '
                    'no fue encontrada'
                )
            }), 404

        # =============================================
        # 3. REVISAR SERVICIOS PENDIENTES
        # =============================================

        servicios_pendientes = (
            AtencionServicio.query
            .filter(
                AtencionServicio.atencion_id
                == atencion.id,

                AtencionServicio.estado
                == 'PENDIENTE'
            )
            .count()
        )

        if servicios_pendientes > 0:
            return jsonify({
                'success': False,
                'error': (
                    'La atención todavía tiene '
                    'servicios pendientes'
                ),
                'servicios_pendientes': (
                    servicios_pendientes
                )
            }), 409

        # =============================================
        # 4. LEER DATOS
        # =============================================

        data = request.get_json(
            silent=True
        ) or {}

        usuario = current_user.usuario

        motivo = (
            data.get('motivo')
            or 'Recorrido del paciente finalizado'
        )

        # =============================================
        # 5. FINALIZAR USANDO EL CORE
        # =============================================

        finalizar_atencion(
            turno=turno,
            usuario=usuario,
            motivo=motivo
        )

        # =============================================
        # 6. GUARDAR
        # =============================================

        db.session.commit()

        # =============================================
        # 7. RESPUESTA
        # =============================================

        return jsonify({
            'success': True,
            'message': (
                f'Atención {atencion.folio} finalizada'
            ),
            'turno': serializar_turno_area(
                turno
            ),
            'atencion': serializar_atencion(
                atencion
            )
        })

    except ValueError as e:
        db.session.rollback()

        return jsonify({
            'success': False,
            'error': str(e)
        }), 409

    except Exception as e:
        db.session.rollback()

        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@bp.route(
    '/turnos/<int:turno_id>/transicionar',
    methods=['POST']
)
def transicionar_turno(turno_id):
    try:
        # =============================================
        # 1. BUSCAR TURNO
        # =============================================

        turno = db.session.get(
            TurnoArea,
            turno_id
        )

        if not turno:
            return jsonify({
                'success': False,
                'error': 'Turno no encontrado'
            }), 404

        # =============================================
        # 2. VALIDAR ESTADO
        # =============================================

        if turno.estado != 'EN_ATENCION':
            return jsonify({
                'success': False,
                'error': (
                    'Solo se puede transicionar '
                    'un turno que esté en atención'
                )
            }), 409

        # =============================================
        # 3. VALIDAR ATENCIÓN
        # =============================================

        atencion = turno.atencion

        if not atencion:
            return jsonify({
                'success': False,
                'error': (
                    'La atención asociada '
                    'no fue encontrada'
                )
            }), 404

        if not atencion.sede_id:
            return jsonify({
                'success': False,
                'error': (
                    'La atención no tiene '
                    'una sede asignada'
                )
            }), 409

                # =============================================
        # 3.1 PROTEGER RECORRIDOS ACTIVOS
        # =============================================

        solicitud_en_recorrido = (
            SolicitudArea.query
            .filter(
                SolicitudArea.atencion_id == atencion.id,
                SolicitudArea.estado == 'PENDIENTE',
                SolicitudArea.fecha_inicio.isnot(None)
            )
            .first()
        )

        if solicitud_en_recorrido:
            return jsonify({
                'success': False,
                'error': (
                    'El paciente tiene una solicitud '
                    'con un recorrido pendiente. '
                    'Debe completar sus pasos previos '
                    'antes de realizar otra transición.'
                ),
                'solicitud_id': solicitud_en_recorrido.id
            }), 409

        # =============================================
        # 4. LEER DATOS
        # =============================================

        data = request.get_json(
            silent=True
        ) or {}

        evento = str(
            data.get('evento')
            or ''
        ).strip().upper()

        if not evento:
            return jsonify({
                'success': False,
                'error': 'evento es requerido'
            }), 400

        usuario = current_user.usuario

        motivo = (
            data.get('motivo')
            or f'Evento {evento}'
        )

        # =============================================
        # 5. RESOLVER TRANSICIÓN CONFIGURADA
        # =============================================

        transicion = resolver_transicion(
            atencion.sede_id,
            turno.area_id,
            evento
        )

        if not transicion['success']:
            return jsonify({
                'success': False,
                'error': transicion['error']
            }), transicion['status']

        area_destino = (
            transicion['area_destino']
        )

        servicio_destino_id = (
            transicion['servicio_id']
        )
        # =============================================
        # 5.1 VALIDAR REQUISITOS DEL DESTINO
        # =============================================

        resultado_recorrido = resolver_recorrido_area_sede(
            atencion.sede_id,
            area_destino.id
        )

        if not resultado_recorrido.get('valido'):
            return jsonify({
                'success': False,
                'error': resultado_recorrido.get(
                    'error',
                    'No se pudo resolver el recorrido'
                )
            }), 409

        recorrido = resultado_recorrido['recorrido']

        # Si el destino requiere áreas previas,
        # no permitir que esta transición las omita.
        if len(recorrido) > 1:
            return jsonify({
                'success': False,
                'error': (
                    f'El destino {area_destino.nombre} '
                    'tiene requisitos previos. '
                    'Debe utilizarse el recorrido '
                    'de una solicitud de área.'
                ),
                'recorrido_requerido': [
                    paso['codigo']
                    for paso in recorrido
                ]
            }), 409


        # =============================================
        # 6. VALIDAR PAGOS DEL ÁREA DE DESTINO
        # =============================================
        # Los servicios pendientes de pago impiden avanzar.
        # Se usan la atención y el área reales del turno.
        servicios_sin_pago = (
            AtencionServicio.query
            .join(Servicio, Servicio.id == AtencionServicio.servicio_id)
            .filter(
                AtencionServicio.atencion_id == atencion.id,
                Servicio.area_id == area_destino.id,
                AtencionServicio.requiere_pago.is_(True),
                AtencionServicio.pagado.is_(False),
                AtencionServicio.estado.notin_(['COMPLETADO', 'CANCELADO'])
            )
            .all()
        )

        if servicios_sin_pago:
            return jsonify({
                'success': False,
                'error': 'Existen servicios pendientes de pago para el área destino',
                'servicios_pendientes': [
                    item.servicio.nombre if item.servicio
                    else f'Servicio #{item.servicio_id}'
                    for item in servicios_sin_pago
                ]
            }), 409

        # =============================================
        # 6. MOVER TURNO USANDO EL CORE
        # =============================================

        nuevo_turno = mover_turno_a_area(
            turno_actual=turno,
            area_destino=area_destino,
            servicio_id=servicio_destino_id,
            tipo_prioridad=data.get(
                'tipo_prioridad'
            ),
            motivo_salida=motivo,
            motivo_entrada=(
                f'Evento {evento}. '
                f'Enviado a {area_destino.nombre}'
            ),
            usuario=usuario
        )

        # =============================================
        # 7. GUARDAR
        # =============================================

        db.session.commit()

        # =============================================
        # 8. RESPUESTA
        # =============================================

        return jsonify({
            'success': True,
            'message': (
                f'Turno enviado a '
                f'{area_destino.nombre}'
            ),
            'evento': evento,
            'turno_anterior': {
                'id': turno.id,
                'numero': turno.numero_turno,
                'estado': turno.estado
            },
            'turno_nuevo': (
                serializar_turno_area(
                    nuevo_turno
                )
            )
        })

    except Exception as e:
        db.session.rollback()

        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


# =====================================================
# SOLICITAR ATENCIÓN EN OTRA ÁREA
#
# Crea trabajo pendiente para una atención.
# IMPORTANTE:
# Este endpoint NO mueve al paciente ni crea un TurnoArea.
# =====================================================

# =====================================================
# INICIAR SOLICITUD DE ÁREA
#
# Convierte una necesidad pendiente en el destino
# operativo actual del paciente.
#
# PENDIENTE -> EN_PROCESO
#
# Si el paciente todavía está en otra área:
# - finaliza el TurnoArea actual
# - crea un nuevo TurnoArea en el área destino
#
# En esta etapa NO se aplican todavía pasos previos
# como CAJA. Eso se resolverá posteriormente con
# reglas de recorrido.
# =====================================================

@bp.route(
    '/solicitudes-area/<int:solicitud_id>/iniciar',
    methods=['POST']
)
def iniciar_solicitud_area(solicitud_id):
    try:
        # =============================================
        # 1. BUSCAR SOLICITUD
        # =============================================

        solicitud = db.session.get(
            SolicitudArea,
            solicitud_id
        )

        if not solicitud:
            return jsonify({
                'success': False,
                'error': 'Solicitud de área no encontrada'
            }), 404

                # =============================================
        # 2. VALIDAR ESTADO
        # =============================================

        if solicitud.estado != 'PENDIENTE':
            return jsonify({
                'success': False,
                'error': (
                    'Solo se puede iniciar una solicitud '
                    'que esté PENDIENTE'
                )
            }), 409

        # =============================================
        # 2.1 EVITAR INICIAR DOS VECES
        # =============================================

        if solicitud.fecha_inicio is not None:
            return jsonify({
                'success': False,
                'error': (
                    'Esta solicitud ya inició su recorrido. '
                    'No puede iniciarse nuevamente.'
                )
            }), 409
        # =============================================
        # 3. VALIDAR ATENCIÓN
        # =============================================

        atencion = solicitud.atencion

        if not atencion:
            return jsonify({
                'success': False,
                'error': 'Atención no encontrada'
            }), 404

        if atencion.estado == 'FINALIZADA':
            return jsonify({
                'success': False,
                'error': 'La atención ya está finalizada'
            }), 409

        if not atencion.sede_id:
            return jsonify({
                'success': False,
                'error': (
                    'La atención no tiene una sede asignada'
                )
            }), 409

        # =============================================
        # 4. VALIDAR ÁREA DESTINO
        # =============================================

        area_destino = solicitud.area_destino

        if not area_destino:
            return jsonify({
                'success': False,
                'error': 'Área destino no encontrada'
            }), 404

        if not area_destino.activo:
            return jsonify({
                'success': False,
                'error': (
                    f'El área {area_destino.nombre} '
                    f'está inactiva'
                )
            }), 409

        if not area_disponible_en_sede(
            atencion.sede_id,
            area_destino.id
        ):
            return jsonify({
                'success': False,
                'error': (
                    f'El área {area_destino.nombre} '
                    f'no está disponible en esta sede'
                )
            }), 409

        # =============================================
        # 5. EVITAR DOS SOLICITUDES EN PROCESO
        # =============================================

        otra_en_proceso = (
            SolicitudArea.query
            .filter(
                SolicitudArea.atencion_id == atencion.id,
                SolicitudArea.id != solicitud.id,
                db.or_(
                    SolicitudArea.estado == 'EN_PROCESO',
                    db.and_(
                        SolicitudArea.estado == 'PENDIENTE',
                        SolicitudArea.fecha_inicio.isnot(None)
                    )
                )
            )
            .first()
        )

        if otra_en_proceso:
            return jsonify({
                'success': False,
                'error': (
                    'La atención ya tiene otra '
                    'solicitud de área en proceso'
                ),
                'solicitud_en_proceso': (
                    serializar_solicitud_area(
                        otra_en_proceso
                    )
                )
            }), 409

        # =============================================
        # 6. BUSCAR TURNO ACTUAL
        # =============================================

        turno_actual = (
            TurnoArea.query
            .filter(
                TurnoArea.atencion_id == atencion.id,
                TurnoArea.estado.in_([
                    'ESPERA',
                    'LLAMADO',
                    'EN_ATENCION',
                    'PAUSADO'
                ])
            )
            .order_by(
                TurnoArea.id.desc()
            )
            .first()
        )

        if not turno_actual:
            return jsonify({
                'success': False,
                'error': (
                    'La atención no tiene '
                    'un turno activo'
                )
            }), 409

        # =============================================
        # 7. NO MOVER UN TURNO PAUSADO
        # =============================================

        if turno_actual.estado == 'PAUSADO':
            return jsonify({
                'success': False,
                'error': (
                    'El turno actual está pausado. '
                    'Debe reanudarse antes de mover '
                    'al paciente a otra área.'
                )
            }), 409

        # =============================================
        # 8. DATOS DE LA OPERACIÓN
        # =============================================

        data = request.get_json(
            silent=True
        ) or {}

        usuario = current_user.usuario

        if not usuario:
            usuario = current_user.usuario

        ahora = datetime.utcnow()

                # =============================================
        # 8.1 RESOLVER RECORRIDO CONFIGURADO
        # =============================================

        resultado_recorrido = resolver_recorrido_area_sede(
            atencion.sede_id,
            area_destino.id
        )

        if not resultado_recorrido.get('valido'):
            return jsonify({
                'success': False,
                'error': resultado_recorrido.get(
                    'error',
                    'No se pudo resolver el recorrido'
                )
            }), 409

        recorrido = resultado_recorrido['recorrido']

        primera_area_id = recorrido[0]['area_id']

        area_primer_paso = db.session.get(
            Area,
            primera_area_id
        )

        # =============================================
        # 9. CASO ESPECIAL:
        # YA ESTÁ EN EL ÁREA DESTINO
        # =============================================
        if (
            turno_actual.area_id == area_destino.id
            and len(recorrido) == 1
        ):

            solicitud.estado = 'EN_PROCESO'
            solicitud.fecha_inicio = ahora

            actualizar_estado_servicios_solicitud(
                solicitud=solicitud,
                nuevo_estado='EN_PROCESO',
                usuario=usuario,
                turno_area_id=turno_actual.id
            )

            historial = HistorialTurno(
                turno_area_id=turno_actual.id,
                atencion_id=atencion.id,
                accion='SOLICITUD_AREA_INICIADA',
                estado_anterior=turno_actual.estado,
                estado_nuevo=turno_actual.estado,
                motivo=(
                    f'Solicitud #{solicitud.id} '
                    f'iniciada en {area_destino.nombre}'
                ),
                usuario=usuario
            )

            db.session.add(
                historial
            )

            db.session.commit()

            return jsonify({
                'success': True,
                'message': (
                    'La solicitud fue iniciada. '
                    'El paciente ya se encontraba '
                    'en el área destino.'
                ),
                'solicitud': (
                    serializar_solicitud_area(
                        solicitud
                    )
                ),
                'turno_actual': (
                    serializar_turno_area(
                        turno_actual
                    )
                )
            }), 200

        # =============================================
        # 9.1 IDENTIFICAR TIPO DE MOVIMIENTO
        # =============================================

        es_destino_final = (
            area_primer_paso.id == area_destino.id
        )

                # =============================================
        # 9.2 EVITAR MOVIMIENTOS REPETIDOS
        # =============================================

        if turno_actual.area_id == area_primer_paso.id:
            return jsonify({
                'success': False,
                'error': (
                    'El paciente ya se encuentra en '
                    f'{area_primer_paso.nombre}. '
                    'No se iniciará un movimiento duplicado. '
                    'Debe verificarse el requisito pendiente.'
                )
            }), 409

        if (
            turno_actual.area_id == area_destino.id
            and not es_destino_final
        ):
            return jsonify({
                'success': False,
                'error': (
                    'El paciente ya está en el área destino, '
                    'pero tiene requisitos previos configurados. '
                    'No se puede iniciar la solicitud '
                    'sin verificar el recorrido.'
                )
            }), 409

        # =============================================
        # 10. MOVER PACIENTE AL ÁREA DESTINO
        # =============================================

        estado_anterior_turno = (
            turno_actual.estado
        )

        nuevo_turno = mover_turno_a_area(
            turno_actual=turno_actual,
            area_destino=area_primer_paso,
            servicio_id=None,
            doctor_id=None,
            tipo_prioridad=(
                solicitud.prioridad
                or turno_actual.tipo_prioridad
                or 'NORMAL'
            ),
            motivo_salida=(
                f'Inicio de solicitud de área '
                f'#{solicitud.id}'
            ),
            motivo_entrada=(
                f'Solicitud #{solicitud.id}: '
                f'{solicitud.motivo}'
                if solicitud.motivo
                else (
                    f'Inicio de solicitud '
                    f'#{solicitud.id}'
                )
            ),
            usuario=usuario
        )

               # =============================================
        # 11. ACTUALIZAR SOLICITUD SEGÚN RECORRIDO
        # =============================================

        solicitud.fecha_inicio = ahora

        if es_destino_final:

            # Llegó al área donde se realizará
            # el trabajo solicitado.
            solicitud.estado = 'EN_PROCESO'

            actualizar_estado_servicios_solicitud(
                solicitud=solicitud,
                nuevo_estado='EN_PROCESO',
                usuario=usuario,
                turno_area_id=nuevo_turno.id
            )

        else:

            # Está cumpliendo un requisito previo.
            # Los servicios todavía no comienzan.
            solicitud.estado = 'PENDIENTE'

        # =============================================
        # 12. HISTORIAL DE LA SOLICITUD
        # =============================================

        historial = HistorialTurno(
            turno_area_id=nuevo_turno.id,
            atencion_id=atencion.id,
            accion=(
                'SOLICITUD_AREA_INICIADA'
                if es_destino_final
                else 'SOLICITUD_RECORRIDO_INICIADO'
            ),
            estado_anterior='PENDIENTE',
            estado_nuevo=(
                'EN_PROCESO'
                if es_destino_final
                else 'PENDIENTE'
            ),
            motivo=(
                f'Solicitud #{solicitud.id}: '
                f'paciente enviado a {area_primer_paso.nombre}. '
                f'Destino final: {area_destino.nombre}'
            ),
            usuario=usuario
        )

        db.session.add(
            historial
        )

        # =============================================
        # 13. GUARDAR
        # =============================================

        db.session.commit()

        # =============================================
        # 14. RESPUESTA
        # =============================================

        return jsonify({
            'success': True,

            'message': (
                f'Solicitud #{solicitud.id} iniciada. '
                f'Paciente enviado a {area_primer_paso.nombre}. '
                f'Destino final: {area_destino.nombre}'
            ),

            'solicitud': (
                serializar_solicitud_area(
                    solicitud
                )
            ),

            'movimiento': {
                'area_origen': (
                    turno_actual.area.nombre
                    if turno_actual.area
                    else None
                ),

                'area_destino': area_primer_paso.nombre,
                'area_final': area_destino.nombre,
                'es_destino_final': es_destino_final,

                'estado_turno_anterior': (
                    estado_anterior_turno
                )
            },

            'turno_anterior': (
                serializar_turno_area(
                    turno_actual
                )
            ),

            'turno_actual': (
                serializar_turno_area(
                    nuevo_turno
                )
            )
        }), 200

    except Exception as e:
        db.session.rollback()

        return jsonify({
            'success': False,
            'error': str(e)
        }), 500

# =====================================================
# AVANZAR SOLICITUD DE ÁREA
#
# Confirma un paso previo del recorrido y mueve
# al paciente hacia la siguiente área.
#
# No registra pagos.
# No completa servicios.
# =====================================================

# BLOQUE PARA SUSTITUIR SOLO avanzar_solicitud_area EN app/routes.py
# IMPORTS NECESARIOS EN app/routes.py:
#     from sqlalchemy import text
#     from app.models import Notificacion  # agregarlo a la lista existente
# Los demás imports y funciones auxiliares ya deben existir.

@bp.route(
    '/solicitudes-area/<int:solicitud_id>/avanzar',
    methods=['POST']
)
@login_required
def avanzar_solicitud_area(solicitud_id):
    try:
        # =============================================
        # 1. VALIDAR OPERADOR AUTENTICADO
        # =============================================

        if not current_user.is_active:
            return jsonify({
                'success': False,
                'error': 'Operador inactivo'
            }), 403

        # Autorización por permiso y área aplicada en el control central.

        # =============================================
        # 2. BUSCAR SOLICITUD
        # =============================================

        # Serializar autorizaciones concurrentes de la misma solicitud.
        # El bloqueo dura hasta commit/rollback.
        db.session.execute(
            text("SELECT pg_advisory_xact_lock(731205, :solicitud_id)"),
            {"solicitud_id": solicitud_id}
        )

        solicitud = db.session.get(
            SolicitudArea,
            solicitud_id
        )

        if not solicitud:
            return jsonify({
                'success': False,
                'error': 'Solicitud no encontrada'
            }), 404

        # =============================================
        # 3. VALIDAR RECORRIDO INICIADO
        # =============================================

        if (
            solicitud.estado != 'PENDIENTE'
            or solicitud.fecha_inicio is None
        ):
            return jsonify({
                'success': False,
                'error': (
                    'La solicitud no tiene un recorrido '
                    'pendiente de avanzar'
                )
            }), 409

        # =============================================
        # 4. VALIDAR ATENCION Y SEDE
        # =============================================

        atencion = solicitud.atencion

        if (
            not atencion
            or atencion.estado == 'FINALIZADA'
        ):
            return jsonify({
                'success': False,
                'error': 'Atención no disponible'
            }), 409

        if current_user.sede_id != atencion.sede_id:
            return jsonify({
                'success': False,
                'error': (
                    'No tiene autorización '
                    'para esta sede'
                )
            }), 403

        # =============================================
        # 5. BUSCAR TURNO ACTIVO
        # =============================================

        turno_actual = (
            TurnoArea.query
            .filter(
                TurnoArea.atencion_id == atencion.id,
                TurnoArea.estado.in_([
                    'ESPERA',
                    'LLAMADO',
                    'EN_ATENCION',
                    'PAUSADO'
                ])
            )
            .order_by(
                TurnoArea.id.desc()
            )
            .first()
        )

        if not turno_actual:
            return jsonify({
                'success': False,
                'error': 'No existe turno activo'
            }), 409

        # =============================================
        # 6. VALIDAR AREA DE CAJA
        # =============================================

        if (
            not turno_actual.area
            or turno_actual.area.codigo != 'CAJA'
        ):
            return jsonify({
                'success': False,
                'error': (
                    'La autorización debe realizarse '
                    'desde el área de Caja'
                )
            }), 409

        # =============================================
        # 7. VALIDAR ESTADO DEL TURNO
        # =============================================

        if turno_actual.estado != 'EN_ATENCION':
            return jsonify({
                'success': False,
                'error': (
                    'El turno debe estar EN_ATENCION '
                    'para confirmar el paso previo'
                )
            }), 409

        # =============================================
        # 8. RESOLVER RECORRIDO
        # =============================================

        resultado = resolver_recorrido_area_sede(
            atencion.sede_id,
            solicitud.area_destino_id
        )

        if not resultado.get('valido'):
            return jsonify({
                'success': False,
                'error': resultado.get(
                    'error',
                    'Recorrido no disponible'
                )
            }), 409

        recorrido = resultado['recorrido']

        ids_areas = [
            paso['area_id']
            for paso in recorrido
        ]

        if turno_actual.area_id not in ids_areas[:-1]:
            return jsonify({
                'success': False,
                'error': (
                    'El turno actual no corresponde '
                    'a un requisito previo'
                )
            }), 409

        indice_actual = ids_areas.index(
            turno_actual.area_id
        )

        siguiente_area_id = ids_areas[
            indice_actual + 1
        ]

        siguiente_area = db.session.get(
            Area,
            siguiente_area_id
        )

        if not siguiente_area:
            return jsonify({
                'success': False,
                'error': 'Siguiente área no encontrada'
            }), 409

        # =============================================
        # 9. VALIDAR DATOS DE LA PETICION
        # =============================================

        data = request.get_json(silent=True) or {}

        if not isinstance(data, dict):
            return jsonify({
                'success': False,
                'error': (
                    'El cuerpo de la petición '
                    'debe ser un objeto JSON'
                )
            }), 400

        if data.get('requisito_confirmado') is not True:
            return jsonify({
                'success': False,
                'error': (
                    'Debe confirmarse expresamente '
                    'el requisito previo'
                )
            }), 400

        # Identidad real de la sesión.
        # No confiar en data.get('usuario').
        usuario = current_user.usuario

        # =============================================
        # 10. REALIZAR MOVIMIENTO
        # =============================================

        nuevo_turno = mover_turno_a_area(
            turno_actual=turno_actual,
            area_destino=siguiente_area,
            tipo_prioridad=(
                solicitud.prioridad
                or turno_actual.tipo_prioridad
                or 'NORMAL'
            ),
            motivo_salida=(
                f'Requisito previo autorizado '
                f'por {usuario} '
                f'para solicitud #{solicitud.id}'
            ),
            motivo_entrada=(
                f'Siguiente paso de solicitud '
                f'#{solicitud.id}'
            ),
            usuario=usuario
        )

        # =============================================
        # 11. ACTUALIZAR SOLICITUD Y SERVICIOS
        # =============================================

        llego_al_destino = (
            siguiente_area_id == solicitud.area_destino_id
        )

        if llego_al_destino:

            solicitud.estado = 'EN_PROCESO'

            actualizar_estado_servicios_solicitud(
                solicitud=solicitud,
                nuevo_estado='EN_PROCESO',
                usuario=usuario,
                turno_area_id=nuevo_turno.id
            )

        # =============================================
        # 12. REGISTRAR HISTORIAL
        # =============================================

        db.session.add(
            HistorialTurno(
                turno_area_id=nuevo_turno.id,
                atencion_id=atencion.id,
                accion='SOLICITUD_RECORRIDO_AVANZADO',
                estado_anterior='PENDIENTE',
                estado_nuevo=solicitud.estado,
                motivo=(
                    f'Solicitud #{solicitud.id}: '
                    f'{turno_actual.area.nombre} '
                    f'→ {siguiente_area.nombre}. '
                    f'Autorizado por {usuario}'
                ),
                usuario=usuario
            )
        )

        # =============================================
        # 13. NOTIFICAR AL AREA QUE RECIBE EL PACIENTE
        # =============================================
        # No se notifica un area intermedia como si fuese
        # Gabinete: se utiliza el siguiente destino real.
        # La notificacion participa del mismo commit.

        prioridad_notificacion = (
            'URGENTE' if solicitud.prioridad == 'URGENTE'
            else 'ALTA' if solicitud.prioridad == 'ALTA'
            else 'NORMAL'
        )

        notificacion = Notificacion(
            sede_id=atencion.sede_id,
            area_origen_id=turno_actual.area_id,
            area_destino_id=siguiente_area.id,
            operador_origen_id=current_user.id,
            atencion_id=atencion.id,
            tipo='SOLICITUD_AREA_AUTORIZADA',
            titulo='Paciente autorizado para atención',
            mensaje=(
                'Recepción / Caja autorizó el siguiente paso '
                'de una solicitud. Consulte los turnos pendientes '
                'de su área.'
            ),
            prioridad=prioridad_notificacion,
            referencia_tipo='SOLICITUD_AREA',
            referencia_id=solicitud.id,
            activo=True
        )

        db.session.add(notificacion)

        # =============================================
        # 14. GUARDAR TRANSACCION
        # =============================================

        db.session.commit()

        # =============================================
        # 15. RESPUESTA
        # =============================================

        return jsonify({
            'success': True,
            'message': (
                f'Paciente enviado a '
                f'{siguiente_area.nombre}'
            ),
            'llego_al_destino': llego_al_destino,
            'autorizado_por': usuario,
            'notificacion_id': notificacion.id,
            'solicitud': serializar_solicitud_area(
                solicitud
            ),
            'turno_actual': serializar_turno_area(
                nuevo_turno
            )
        }), 200

    except Exception as e:

        db.session.rollback()

        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


# =====================================================
# CANCELAR SOLICITUD DE ÁREA
#
# Cancela una necesidad pendiente o en proceso.
#
# IMPORTANTE:
# Cancelar la solicitud NO mueve ni finaliza
# automáticamente el TurnoArea actual.
# =====================================================

@bp.route(
    '/solicitudes-area/<int:solicitud_id>/cancelar',
    methods=['POST']
)
def cancelar_solicitud_area(solicitud_id):
    try:
        # =============================================
        # 1. BUSCAR SOLICITUD
        # =============================================

        solicitud = db.session.get(
            SolicitudArea,
            solicitud_id
        )

        if not solicitud:
            return jsonify({
                'success': False,
                'error': 'Solicitud de área no encontrada'
            }), 404

        # =============================================
        # 2. VALIDAR ESTADO
        # =============================================

        if solicitud.estado == 'CANCELADA':
            return jsonify({
                'success': False,
                'error': 'La solicitud ya está cancelada'
            }), 409

        if solicitud.estado == 'COMPLETADA':
            return jsonify({
                'success': False,
                'error': (
                    'Una solicitud completada '
                    'ya no puede cancelarse'
                )
            }), 409

        if solicitud.estado not in (
            'PENDIENTE',
            'EN_PROCESO'
        ):
            return jsonify({
                'success': False,
                'error': (
                    f'No se puede cancelar una solicitud '
                    f'en estado {solicitud.estado}'
                )
            }), 409

        # =============================================
        # 3. LEER DATOS
        # =============================================

        data = request.get_json(
            silent=True
        ) or {}

        motivo_cancelacion = str(
            data.get('motivo')
            or ''
        ).strip()

        usuario = current_user.usuario

        if not usuario:
            usuario = current_user.usuario

        if not motivo_cancelacion:
            return jsonify({
                'success': False,
                'error': (
                    'Debe indicar el motivo '
                    'de cancelación'
                )
            }), 400

        # =============================================
        # 4. VALIDAR ATENCIÓN
        # =============================================

        atencion = solicitud.atencion

        if not atencion:
            return jsonify({
                'success': False,
                'error': 'Atención no encontrada'
            }), 404

        # =============================================
        # 5. LOCALIZAR TURNO ACTUAL
        #
        # Solo se utiliza como referencia para historial.
        # NO se modifica.
        # =============================================

        turno_actual = (
            TurnoArea.query
            .filter(
                TurnoArea.atencion_id == atencion.id,
                TurnoArea.estado.in_([
                    'ESPERA',
                    'LLAMADO',
                    'EN_ATENCION',
                    'PAUSADO'
                ])
            )
            .order_by(
                TurnoArea.id.desc()
            )
            .first()
        )

        # Si por alguna razón ya no hay turno activo,
        # tomamos el último turno conocido para conservar
        # trazabilidad en el historial.
        if not turno_actual:
            turno_actual = (
                TurnoArea.query
                .filter(
                    TurnoArea.atencion_id == atencion.id
                )
                .order_by(
                    TurnoArea.id.desc()
                )
                .first()
            )

        if not turno_actual:
            return jsonify({
                'success': False,
                'error': (
                    'No existe ningún turno asociado '
                    'a esta atención'
                )
            }), 409

        # =============================================
        # 6. CANCELAR SOLICITUD
        # =============================================

        estado_anterior = solicitud.estado

        solicitud.estado = 'CANCELADA'
        solicitud.fecha_fin = datetime.utcnow()

        actualizar_estado_servicios_solicitud(
            solicitud=solicitud,
            nuevo_estado='CANCELADO',
            usuario=usuario,
            turno_area_id=turno_actual.id
        )

        # =============================================
        # 7. REGISTRAR HISTORIAL
        # =============================================

        historial = HistorialTurno(
            turno_area_id=turno_actual.id,
            atencion_id=atencion.id,
            accion='SOLICITUD_AREA_CANCELADA',
            estado_anterior=estado_anterior,
            estado_nuevo='CANCELADA',
            motivo=motivo_cancelacion,
            usuario=usuario
        )

        db.session.add(
            historial
        )

        # =============================================
        # 8. GUARDAR
        # =============================================

        db.session.commit()

        # =============================================
        # 9. RESPUESTA
        # =============================================

        return jsonify({
            'success': True,

            'message': (
                f'Solicitud #{solicitud.id} cancelada'
            ),

            'motivo_cancelacion': (
                motivo_cancelacion
            ),

            'solicitud': (
                serializar_solicitud_area(
                    solicitud
                )
            ),

            'turno_actual': (
                serializar_turno_area(
                    turno_actual
                )
            )
        }), 200

    except Exception as e:
        db.session.rollback()

        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


# =====================================================
# COMPLETAR SOLICITUD DE ÁREA
#
# Marca como completado el trabajo solicitado al área
# destino y finaliza el TurnoArea correspondiente.
#
# IMPORTANTE:
# Esto NO finaliza toda la Atencion.
# Después podrá existir:
# - otra solicitud pendiente
# - retorno
# - otro destino
# - salida
# =====================================================

@bp.route(
    '/solicitudes-area/<int:solicitud_id>/completar',
    methods=['POST']
)
def completar_solicitud_area(solicitud_id):
    try:
        # =============================================
        # 1. BUSCAR SOLICITUD
        # =============================================

        solicitud = db.session.get(
            SolicitudArea,
            solicitud_id
        )

        if not solicitud:
            return jsonify({
                'success': False,
                'error': 'Solicitud de área no encontrada'
            }), 404

        # =============================================
        # 2. VALIDAR ESTADO DE LA SOLICITUD
        # =============================================

        if solicitud.estado == 'COMPLETADA':
            return jsonify({
                'success': False,
                'error': 'La solicitud ya está completada'
            }), 409

        if solicitud.estado == 'CANCELADA':
            return jsonify({
                'success': False,
                'error': (
                    'Una solicitud cancelada '
                    'no puede completarse'
                )
            }), 409

        if solicitud.estado != 'EN_PROCESO':
            return jsonify({
                'success': False,
                'error': (
                    'Solo se puede completar una solicitud '
                    'que esté EN_PROCESO'
                )
            }), 409

        # =============================================
        # 3. VALIDAR ATENCIÓN
        # =============================================

        atencion = solicitud.atencion

        if not atencion:
            return jsonify({
                'success': False,
                'error': 'Atención no encontrada'
            }), 404

        if atencion.estado == 'FINALIZADA':
            return jsonify({
                'success': False,
                'error': 'La atención ya está finalizada'
            }), 409

        # =============================================
        # 4. BUSCAR TURNO ACTUAL
        # =============================================

        turno_actual = (
            TurnoArea.query
            .filter(
                TurnoArea.atencion_id == atencion.id,
                TurnoArea.estado.in_([
                    'ESPERA',
                    'LLAMADO',
                    'EN_ATENCION',
                    'PAUSADO'
                ])
            )
            .order_by(
                TurnoArea.id.desc()
            )
            .first()
        )

        if not turno_actual:
            return jsonify({
                'success': False,
                'error': (
                    'La atención no tiene '
                    'un turno activo'
                )
            }), 409

        # =============================================
        # 5. VALIDAR QUE ESTÉ EN EL ÁREA DESTINO
        # =============================================

        if turno_actual.area_id != solicitud.area_destino_id:
            return jsonify({
                'success': False,
                'error': (
                    'El paciente no se encuentra '
                    'actualmente en el área destino '
                    'de esta solicitud'
                ),
                'area_actual_id': turno_actual.area_id,
                'area_destino_id': solicitud.area_destino_id
            }), 409

        # =============================================
        # 6. SOLO COMPLETAR DESDE EN_ATENCION
        # =============================================

        if turno_actual.estado != 'EN_ATENCION':
            return jsonify({
                'success': False,
                'error': (
                    'El turno debe estar EN_ATENCION '
                    'antes de completar la solicitud'
                ),
                'estado_turno_actual': turno_actual.estado
            }), 409

        # =============================================
        # 7. DATOS DE LA OPERACIÓN
        # =============================================

        data = request.get_json(
            silent=True
        ) or {}

        usuario = current_user.usuario

        if not usuario:
            usuario = current_user.usuario

        observacion = str(
            data.get('observacion')
            or ''
        ).strip()

        ahora = datetime.utcnow()

        # =============================================
        # 8. FINALIZAR TURNO DEL ÁREA
        # =============================================

        estado_turno_anterior = turno_actual.estado

        turno_actual.estado = 'FINALIZADO'
        turno_actual.fecha_fin = ahora

        historial_salida = HistorialTurno(
            turno_area_id=turno_actual.id,
            atencion_id=atencion.id,
            accion='SALIDA_AREA',
            estado_anterior=estado_turno_anterior,
            estado_nuevo='FINALIZADO',
            motivo=(
                observacion
                or (
                    f'Solicitud #{solicitud.id} '
                    f'completada en '
                    f'{solicitud.area_destino.nombre}'
                )
            ),
            usuario=usuario
        )

        db.session.add(
            historial_salida
        )

        # =============================================
        # 9. COMPLETAR SOLICITUD
        # =============================================

        solicitud.estado = 'COMPLETADA'
        solicitud.fecha_fin = ahora

        actualizar_estado_servicios_solicitud(
            solicitud=solicitud,
            nuevo_estado='COMPLETADO',
            usuario=usuario,
            turno_area_id=turno_actual.id
        )

        historial_solicitud = HistorialTurno(
            turno_area_id=turno_actual.id,
            atencion_id=atencion.id,
            accion='SOLICITUD_AREA_COMPLETADA',
            estado_anterior='EN_PROCESO',
            estado_nuevo='COMPLETADA',
            motivo=(
                observacion
                or (
                    f'Solicitud #{solicitud.id} '
                    f'completada'
                )
            ),
            usuario=usuario
        )

        db.session.add(
            historial_solicitud
        )

        # =============================================
        # 10. BUSCAR SOLICITUDES PENDIENTES
        #
        # Solo informamos cuáles quedan.
        # NO movemos al paciente todavía.
        # =============================================

        solicitudes_pendientes = (
            SolicitudArea.query
            .filter(
                SolicitudArea.atencion_id == atencion.id,
                SolicitudArea.estado == 'PENDIENTE'
            )
            .order_by(
                SolicitudArea.fecha_solicitud.asc()
            )
            .all()
        )

        # =============================================
        # 11. GUARDAR
        # =============================================

        db.session.commit()

        # =============================================
        # 12. RESPUESTA
        # =============================================

        return jsonify({
            'success': True,

            'message': (
                f'Solicitud #{solicitud.id} completada'
            ),

            'solicitud': (
                serializar_solicitud_area(
                    solicitud
                )
            ),

            'turno_finalizado': (
                serializar_turno_area(
                    turno_actual
                )
            ),

            'solicitudes_pendientes': [
                serializar_solicitud_area(item)
                for item in solicitudes_pendientes
            ],

            'requiere_decision_siguiente': True
        }), 200

    except Exception as e:
        db.session.rollback()

        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


# =====================================================
# ACTIVAR RETORNO DE UNA SOLICITUD
#
# Se utiliza después de completar una solicitud
# cuando el paciente debe regresar al área y doctor
# desde donde fue enviado.
#
# PENDIENTE -> ACTIVADO
#
# IMPORTANTE:
# Aquí se crea un NUEVO TurnoArea.
# No se reutiliza el turno anterior porque ya terminó.
# =====================================================

@bp.route(
    '/solicitudes-area/<int:solicitud_id>/activar-retorno',
    methods=['POST']
)
def activar_retorno_solicitud_area(solicitud_id):
    try:
        # =============================================
        # 1. BUSCAR SOLICITUD
        # =============================================

        solicitud = db.session.get(
            SolicitudArea,
            solicitud_id
        )

        if not solicitud:
            return jsonify({
                'success': False,
                'error': 'Solicitud de área no encontrada'
            }), 404

        # =============================================
        # 2. VALIDAR SOLICITUD COMPLETADA
        # =============================================

        if solicitud.estado != 'COMPLETADA':
            return jsonify({
                'success': False,
                'error': (
                    'El retorno solo puede activarse '
                    'cuando la solicitud está COMPLETADA'
                )
            }), 409

        # =============================================
        # 3. VALIDAR TIPO DE RETORNO
        # =============================================

        if solicitud.tipo_retorno != 'OPCIONAL':
            return jsonify({
                'success': False,
                'error': (
                    'Esta solicitud no tiene '
                    'retorno opcional'
                )
            }), 409

        if solicitud.estado_retorno != 'PENDIENTE':
            return jsonify({
                'success': False,
                'error': (
                    f'El retorno no está pendiente. '
                    f'Estado actual: '
                    f'{solicitud.estado_retorno}'
                )
            }), 409

        # =============================================
        # 4. VALIDAR ATENCIÓN
        # =============================================

        atencion = solicitud.atencion

        if not atencion:
            return jsonify({
                'success': False,
                'error': 'Atención no encontrada'
            }), 404

        if atencion.estado == 'FINALIZADA':
            return jsonify({
                'success': False,
                'error': (
                    'No se puede activar el retorno '
                    'porque la atención ya finalizó'
                )
            }), 409

        if not atencion.sede_id:
            return jsonify({
                'success': False,
                'error': (
                    'La atención no tiene '
                    'una sede asignada'
                )
            }), 409

        # =============================================
        # 5. VALIDAR ÁREA DE RETORNO
        # =============================================

        area_retorno = solicitud.area_retorno

        if not area_retorno:
            return jsonify({
                'success': False,
                'error': (
                    'La solicitud no tiene '
                    'un área de retorno válida'
                )
            }), 409

        if not area_retorno.activo:
            return jsonify({
                'success': False,
                'error': (
                    f'El área {area_retorno.nombre} '
                    f'está inactiva'
                )
            }), 409

        if not area_disponible_en_sede(
            atencion.sede_id,
            area_retorno.id
        ):
            return jsonify({
                'success': False,
                'error': (
                    f'El área {area_retorno.nombre} '
                    f'no está disponible en esta sede'
                )
            }), 409

        # =============================================
        # 6. VALIDAR DOCTOR DE RETORNO
        # =============================================

        doctor_retorno = solicitud.doctor_retorno

        if not doctor_retorno:
            return jsonify({
                'success': False,
                'error': (
                    'La solicitud no tiene '
                    'un doctor de retorno válido'
                )
            }), 409

        if not doctor_retorno.activo:
            return jsonify({
                'success': False,
                'error': (
                    f'El doctor '
                    f'{doctor_retorno.nombre} '
                    f'está inactivo'
                )
            }), 409

        # =============================================
        # 7. EVITAR DOS TURNOS ACTIVOS
        #
        # Una atención representa a una sola persona
        # físicamente, por lo tanto no debe existir
        # simultáneamente en dos colas.
        # =============================================

        turno_activo = (
            TurnoArea.query
            .filter(
                TurnoArea.atencion_id == atencion.id,
                TurnoArea.estado.in_([
                    'ESPERA',
                    'LLAMADO',
                    'EN_ATENCION',
                    'PAUSADO'
                ])
            )
            .order_by(
                TurnoArea.id.desc()
            )
            .first()
        )

        if turno_activo:
            return jsonify({
                'success': False,
                'error': (
                    'No se puede activar el retorno '
                    'porque la atención ya tiene '
                    'un turno activo'
                ),
                'turno_actual': (
                    serializar_turno_area(
                        turno_activo
                    )
                )
            }), 409

        # =============================================
        # 8. DATOS
        # =============================================

        data = request.get_json(
            silent=True
        ) or {}

        usuario = current_user.usuario

        if not usuario:
            usuario = current_user.usuario

        # =============================================
        # 9. CREAR NUEVO TURNO DE RETORNO
        # =============================================

        nuevo_turno = TurnoArea(
            atencion_id=atencion.id,

            area_id=area_retorno.id,

            servicio_id=None,

            doctor_id=doctor_retorno.id,

            numero_turno=generar_temporal(),

            tipo_prioridad=(
                solicitud.prioridad
                or 'NORMAL'
            ),

            estado='ESPERA'
        )

        db.session.add(
            nuevo_turno
        )

        db.session.flush()

        # =============================================
        # 10. GENERAR NÚMERO DEL TURNO
        # =============================================

        prefijo = (
            area_retorno.codigo[:3].upper()
            if area_retorno.codigo
            else 'T'
        )

        nuevo_turno.numero_turno = (
            f'{prefijo}-{nuevo_turno.id:04d}'
        )

        # =============================================
        # 11. ACTUALIZAR RETORNO
        # =============================================

        solicitud.estado_retorno = 'ACTIVADO'

        # =============================================
        # 12. HISTORIAL DEL RETORNO
        # =============================================

        historial_retorno = HistorialTurno(
            turno_area_id=nuevo_turno.id,

            atencion_id=atencion.id,

            accion='RETORNO_ACTIVADO',

            estado_anterior='PENDIENTE',

            estado_nuevo='ACTIVADO',

            motivo=(
                f'Retorno de solicitud '
                f'#{solicitud.id} activado hacia '
                f'{area_retorno.nombre} con '
                f'{doctor_retorno.nombre}'
            ),

            usuario=usuario
        )

        db.session.add(
            historial_retorno
        )

        # =============================================
        # 13. HISTORIAL DE ENTRADA A LA COLA
        # =============================================

        historial_entrada = HistorialTurno(
            turno_area_id=nuevo_turno.id,

            atencion_id=atencion.id,

            accion='ENTRADA_AREA',

            estado_nuevo='ESPERA',

            motivo=(
                f'Retorno a '
                f'{area_retorno.nombre} '
                f'por solicitud #{solicitud.id}'
            ),

            usuario=usuario
        )

        db.session.add(
            historial_entrada
        )

        # =============================================
        # 14. GUARDAR
        # =============================================

        db.session.commit()

        # =============================================
        # 15. RESPUESTA
        # =============================================

        return jsonify({
            'success': True,

            'message': (
                f'Retorno activado hacia '
                f'{area_retorno.nombre}'
            ),

            'solicitud': (
                serializar_solicitud_area(
                    solicitud
                )
            ),

            'turno_retorno': (
                serializar_turno_area(
                    nuevo_turno
                )
            )
        }), 201

    except Exception as e:
        db.session.rollback()

        return jsonify({
            'success': False,
            'error': str(e)
        }), 500 



    # =====================================================
# OMITIR RETORNO DE UNA SOLICITUD
#
# Se utiliza cuando una solicitud ya fue completada,
# tenía retorno opcional, pero el paciente NO regresará
# al área/doctor de origen en este recorrido.
#
# PENDIENTE -> OMITIDO
#
# IMPORTANTE:
# NO se crea ningún TurnoArea.
# =====================================================

@bp.route(
    '/solicitudes-area/<int:solicitud_id>/omitir-retorno',
    methods=['POST']
)
def omitir_retorno_solicitud_area(solicitud_id):
    try:
        # =============================================
        # 1. BUSCAR SOLICITUD
        # =============================================

        solicitud = db.session.get(
            SolicitudArea,
            solicitud_id
        )

        if not solicitud:
            return jsonify({
                'success': False,
                'error': 'Solicitud de área no encontrada'
            }), 404

        # =============================================
        # 2. VALIDAR SOLICITUD COMPLETADA
        # =============================================

        if solicitud.estado != 'COMPLETADA':
            return jsonify({
                'success': False,
                'error': (
                    'El retorno solo puede omitirse '
                    'cuando la solicitud está COMPLETADA'
                )
            }), 409

        # =============================================
        # 3. VALIDAR RETORNO OPCIONAL
        # =============================================

        if solicitud.tipo_retorno != 'OPCIONAL':
            return jsonify({
                'success': False,
                'error': (
                    'Esta solicitud no tiene '
                    'retorno opcional'
                )
            }), 409

        if solicitud.estado_retorno != 'PENDIENTE':
            return jsonify({
                'success': False,
                'error': (
                    f'El retorno no está pendiente. '
                    f'Estado actual: '
                    f'{solicitud.estado_retorno}'
                )
            }), 409

        # =============================================
        # 4. VALIDAR ATENCIÓN
        # =============================================

        atencion = solicitud.atencion

        if not atencion:
            return jsonify({
                'success': False,
                'error': 'Atención no encontrada'
            }), 404

        # =============================================
        # 5. DATOS
        # =============================================

        data = request.get_json(
            silent=True
        ) or {}

        usuario = current_user.usuario

        if not usuario:
            usuario = current_user.usuario

        motivo = str(
            data.get('motivo')
            or (
                'El paciente no regresará '
                'al área de origen en este recorrido'
            )
        ).strip()

        # =============================================
        # 6. BUSCAR ÚLTIMO TURNO COMO REFERENCIA
        #
        # No modificamos este turno.
        # Solo se usa para trazabilidad.
        # =============================================

        turno_referencia = (
            TurnoArea.query
            .filter(
                TurnoArea.atencion_id == atencion.id
            )
            .order_by(
                TurnoArea.id.desc()
            )
            .first()
        )

        # =============================================
        # 7. OMITIR RETORNO
        # =============================================

        solicitud.estado_retorno = 'OMITIDO'

        # =============================================
        # 8. HISTORIAL
        # =============================================

        historial = HistorialTurno(
            turno_area_id=(
                turno_referencia.id
                if turno_referencia
                else None
            ),

            atencion_id=atencion.id,

            accion='RETORNO_OMITIDO',

            estado_anterior='PENDIENTE',

            estado_nuevo='OMITIDO',

            motivo=motivo,

            usuario=usuario
        )

        db.session.add(
            historial
        )

        # =============================================
        # 9. GUARDAR
        # =============================================

        db.session.commit()

        # =============================================
        # 10. RESPUESTA
        # =============================================

        return jsonify({
            'success': True,

            'message': (
                f'Retorno de solicitud '
                f'#{solicitud.id} omitido'
            ),

            'solicitud': (
                serializar_solicitud_area(
                    solicitud
                )
            ),

            'turno_creado': None
        }), 200

    except Exception as e:
        db.session.rollback()

        return jsonify({
            'success': False,
            'error': str(e)
        }), 500

# =====================================================
# SOLICITAR SERVICIO DESDE UN TURNO
# =====================================================

@bp.route(
    '/turnos/<int:turno_id>/solicitar-servicio',
    methods=['POST']
)
def solicitar_servicio_turno(turno_id):
    try:
        # =============================================
        # 1. BUSCAR TURNO
        # =============================================

        turno = db.session.get(
            TurnoArea,
            turno_id
        )

        if not turno:
            return jsonify({
                'success': False,
                'error': 'Turno no encontrado'
            }), 404

        # =============================================
        # 2. SOLO DESDE UN TURNO EN ATENCIÓN
        # =============================================

        if turno.estado != 'EN_ATENCION':
            return jsonify({
                'success': False,
                'error': (
                    'Solo se puede solicitar un servicio '
                    'desde un turno que esté en atención'
                )
            }), 409

        # =============================================
        # 3. VALIDAR ATENCIÓN
        # =============================================

        atencion = turno.atencion

        if not atencion:
            return jsonify({
                'success': False,
                'error': (
                    'La atención asociada '
                    'no fue encontrada'
                )
            }), 404

        if atencion.estado == 'FINALIZADA':
            return jsonify({
                'success': False,
                'error': 'La atención ya está finalizada'
            }), 409

        if not atencion.sede_id:
            return jsonify({
                'success': False,
                'error': (
                    'La atención no tiene '
                    'una sede asignada'
                )
            }), 409

        # =============================================
        # 4. LEER DATOS
        # =============================================

        data = request.get_json(
            silent=True
        ) or {}

        servicio_id = data.get(
            'servicio_id'
        )

        if not servicio_id:
            return jsonify({
                'success': False,
                'error': 'servicio_id es requerido'
            }), 400

        try:
            servicio_id = int(
                servicio_id
            )

        except (
            TypeError,
            ValueError
        ):
            return jsonify({
                'success': False,
                'error': 'servicio_id no es válido'
            }), 400

        usuario = current_user.usuario

        motivo = str(
            data.get('motivo')
            or ''
        ).strip()

        # =============================================
        # 5. BUSCAR SERVICIO
        # =============================================

        servicio = db.session.get(
            Servicio,
            servicio_id
        )

        if not servicio:
            return jsonify({
                'success': False,
                'error': 'Servicio no encontrado'
            }), 404

        if not servicio.activo:
            return jsonify({
                'success': False,
                'error': (
                    f'El servicio {servicio.nombre} '
                    f'está inactivo'
                )
            }), 409

        # =============================================
        # 6. CONFIGURACIÓN DEL SERVICIO EN LA SEDE
        # =============================================

        configuracion_servicio = (
            obtener_servicio_en_sede(
                atencion.sede_id,
                servicio.id
            )
        )

        if not configuracion_servicio:
            return jsonify({
                'success': False,
                'error': (
                    f'El servicio {servicio.nombre} '
                    f'no está disponible en esta sede'
                )
            }), 409

        # =============================================
        # 7. SERVICIO EXTERNO
        # =============================================

        if (
            configuracion_servicio.modalidad
            == 'EXTERNO'
        ):
            return jsonify({
                'success': False,
                'error': (
                    f'El servicio {servicio.nombre} '
                    f'está configurado como EXTERNO'
                )
            }), 409

        # =============================================
        # 8. EVITAR PENDIENTES DUPLICADOS
        # =============================================

        servicio_existente = (
            AtencionServicio.query
            .filter(
                AtencionServicio.atencion_id
                == atencion.id,

                AtencionServicio.servicio_id
                == servicio.id,

                AtencionServicio.estado.notin_([
                    'COMPLETADO',
                    'CANCELADO'
                ])
            )
            .first()
        )

        if servicio_existente:
            return jsonify({
                'success': False,
                'error': (
                    f'El servicio {servicio.nombre} '
                    f'ya está pendiente'
                ),
                'atencion_servicio_id': (
                    servicio_existente.id
                )
            }), 409

        # =============================================
        # 9. CALCULAR ORDEN
        # =============================================

        ultimo_servicio = (
            AtencionServicio.query
            .filter(
                AtencionServicio.atencion_id
                == atencion.id,

                AtencionServicio.orden.isnot(None)
            )
            .order_by(
                AtencionServicio.orden.desc(),
                AtencionServicio.id.desc()
            )
            .first()
        )

        orden = (
            (ultimo_servicio.orden or 0) + 1
            if ultimo_servicio
            else 1
        )

        # =============================================
        # 10. CREAR SERVICIO PENDIENTE
        # =============================================

        atencion_servicio = AtencionServicio(
            atencion_id=atencion.id,
            servicio_id=servicio.id,

            origen=(
                turno.area.codigo
                if turno.area
                else 'SISTEMA'
            ),

            estado='PENDIENTE',

            modalidad=(
                configuracion_servicio.modalidad
                or 'INTERNO'
            ),

            requiere_pago=False,
            pagado=False,

            orden=orden
        )

                
        # =================================================
        # VINCULAR RECORRIDO PUBLICADO AL SERVICIO
        # =================================================

        asignacion = preparar_asignacion_recorrido(
            sede_id=atencion.sede_id,
            servicio_id=servicio.id
        )

        if asignacion["success"]:
            atencion_servicio.recorrido_id = (
                asignacion["recorrido_id"]
            )

            atencion_servicio.paso_actual_id = (
                asignacion["paso_actual_id"]
            )


        db.session.add(
            atencion_servicio
        )

        db.session.flush()

        # =============================================
        # 11. DETERMINAR DESTINO
        #
        # SI HAY ÁREA PREVIA:
        #   vamos primero allí.
        #
        # SI NO:
        #   vamos directo al área ejecutora.
        # =============================================

        area_ejecutora = (
            servicio.area
        )

        if not area_ejecutora:
            db.session.rollback()

            return jsonify({
                'success': False,
                'error': (
                    'El servicio no tiene '
                    'un área ejecutora configurada'
                )
            }), 409

        area_previa = (
            configuracion_servicio.area_previa
        )

        if area_previa:

            if not area_disponible_en_sede(
                atencion.sede_id,
                area_previa.id
            ):
                db.session.rollback()

                return jsonify({
                    'success': False,
                    'error': (
                        f'El área previa '
                        f'{area_previa.nombre} '
                        f'no está disponible '
                        f'en esta sede'
                    )
                }), 409

            area_destino = (
                area_previa
            )

            tipo_destino = (
                'AREA_PREVIA'
            )

        else:
            area_destino = (
                area_ejecutora
            )

            tipo_destino = (
                'AREA_EJECUTORA'
            )

        # =============================================
        # 12. HISTORIAL DEL SERVICIO
        # =============================================

        if not motivo:
            motivo = (
                f'Servicio solicitado: '
                f'{servicio.nombre}'
            )

        historial = HistorialTurno(
            turno_area_id=turno.id,
            atencion_id=atencion.id,

            accion='SERVICIO_SOLICITADO',

            estado_nuevo='PENDIENTE',

            motivo=motivo,
            usuario=usuario
        )

        db.session.add(
            historial
        )

        # =============================================
        # 13. SI YA ESTAMOS EN EL DESTINO
        # =============================================

        if turno.area_id == area_destino.id:

            db.session.commit()

            return jsonify({
                'success': True,

                'message': (
                    f'Servicio {servicio.nombre} '
                    f'solicitado'
                ),

                'atencion_servicio': {
                    'id': atencion_servicio.id,
                    'servicio_id': servicio.id,
                    'codigo': servicio.codigo,
                    'nombre': servicio.nombre,
                    'estado': (
                        atencion_servicio.estado
                    ),
                    'modalidad': (
                        atencion_servicio.modalidad
                    )
                },

                'destino': {
                    'tipo': tipo_destino,
                    'area_id': area_destino.id,
                    'codigo': area_destino.codigo,
                    'nombre': area_destino.nombre
                },

                'area_ejecutora': {
                    'id': area_ejecutora.id,
                    'codigo': area_ejecutora.codigo,
                    'nombre': area_ejecutora.nombre
                },

                'turno_actual': (
                    serializar_turno_area(
                        turno
                    )
                )
            }), 201

        # =============================================
        # 14. MOVER AL DESTINO
        # =============================================

        nuevo_turno = mover_turno_a_area(
            turno_actual=turno,
            area_destino=area_destino,

            # El servicio sigue siendo el motivo
            # del recorrido aunque estemos todavía
            # en el área previa.
            servicio_id=servicio.id,

            doctor_id=None,

            tipo_prioridad=(
                turno.tipo_prioridad
            ),

            motivo_salida=(
                f'Servicio solicitado: '
                f'{servicio.nombre}'
            ),

            motivo_entrada=(
                f'Pendiente de continuar '
                f'con {servicio.nombre}'
            ),

            usuario=usuario
        )

        # =============================================
        # 15. GUARDAR
        # =============================================

        db.session.commit()

        # =============================================
        # 16. RESPUESTA
        # =============================================

        return jsonify({
            'success': True,

            'message': (
                f'Servicio {servicio.nombre} '
                f'solicitado. '
                f'Paciente enviado a '
                f'{area_destino.nombre}'
            ),

            'atencion_servicio': {
                'id': atencion_servicio.id,
                'servicio_id': servicio.id,
                'codigo': servicio.codigo,
                'nombre': servicio.nombre,
                'estado': (
                    atencion_servicio.estado
                ),
                'modalidad': (
                    atencion_servicio.modalidad
                ),
                'orden': (
                    atencion_servicio.orden
                )
            },

            'destino': {
                'tipo': tipo_destino,
                'area_id': area_destino.id,
                'codigo': area_destino.codigo,
                'nombre': area_destino.nombre
            },

            'area_ejecutora': {
                'id': area_ejecutora.id,
                'codigo': area_ejecutora.codigo,
                'nombre': area_ejecutora.nombre
            },

            'turno_anterior': {
                'id': turno.id,
                'numero': turno.numero_turno,
                'estado': turno.estado
            },

            'turno_nuevo': (
                serializar_turno_area(
                    nuevo_turno
                )
            )
        }), 201

    except Exception as e:
        db.session.rollback()

        return jsonify({
            'success': False,
            'error': str(e)
        }), 500

def finalizar_atencion(
    turno,
    usuario='sistema',
    motivo=None
):
    """
    Finaliza el turno activo y la atención completa.

    Se utiliza cuando el paciente ya no tiene
    ningún otro destino dentro del Turnero.

    Esta función NO hace commit.
    """

    if not turno:
        raise ValueError(
            'El turno es requerido'
        )

    if turno.estado != 'EN_ATENCION':
        raise ValueError(
            'Solo se puede finalizar una atención '
            'que esté en curso'
        )

    atencion = turno.atencion

    if not atencion:
        raise ValueError(
            'La atención asociada no fue encontrada'
        )

    if atencion.estado == 'FINALIZADA':
        raise ValueError(
            'La atención ya está finalizada'
        )

    usuario = str(
        usuario or 'sistema'
    ).strip()

    motivo = (
        motivo
        or 'Recorrido del paciente finalizado'
    )

    ahora = datetime.utcnow()

    estado_turno_anterior = turno.estado
    estado_atencion_anterior = atencion.estado

    # =============================================
    # 1. FINALIZAR TURNO
    # =============================================

    turno.estado = 'FINALIZADO'
    turno.fecha_fin = ahora

    historial_turno = HistorialTurno(
        turno_area_id=turno.id,
        atencion_id=turno.atencion_id,
        accion='SALIDA_AREA',
        estado_anterior=estado_turno_anterior,
        estado_nuevo='FINALIZADO',
        motivo=motivo,
        usuario=usuario
    )

    db.session.add(
        historial_turno
    )

    # =============================================
    # 2. FINALIZAR ATENCIÓN
    # =============================================

    atencion.estado = 'FINALIZADA'
    atencion.fecha_hora_fin = ahora

    historial_atencion = HistorialTurno(
        turno_area_id=None,
        atencion_id=atencion.id,
        accion='ATENCION_FINALIZADA',
        estado_anterior=estado_atencion_anterior,
        estado_nuevo='FINALIZADA',
        motivo=motivo,
        usuario=usuario
    )

    db.session.add(
        historial_atencion
    )

    return atencion

@bp.route(
    '/sedes/<int:sede_id>/servicios',
    methods=['GET']
)
def get_servicios_sede(sede_id):
    try:
        # =============================================
        # 1. VALIDAR SEDE
        # =============================================

        sede = db.session.get(
            Sede,
            sede_id
        )

        if not sede:
            return jsonify({
                'success': False,
                'error': 'Sede no encontrada'
            }), 404

        # =============================================
        # 2. BUSCAR SERVICIOS CONFIGURADOS EN LA SEDE
        # =============================================

        servicios_sede = (
            ServicioSede.query
            .join(
                Servicio,
                ServicioSede.servicio_id == Servicio.id
            )
            .join(
                Area,
                Servicio.area_id == Area.id
            )
            .filter(
                ServicioSede.sede_id == sede.id
            )
            .order_by(
                Area.orden_visual.asc(),
                Servicio.nombre.asc()
            )
            .all()
        )

        # =============================================
        # 3. RESPUESTA
        # =============================================

        return jsonify({
            'success': True,

            'sede': sede.to_dict(),

            'servicios': [
                servicio_sede.to_dict()
                for servicio_sede in servicios_sede
            ],

            'total': len(
                servicios_sede
            )
        })

    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500

@bp.route(
    '/sedes/<int:sede_id>/servicios/<int:servicio_id>',
    methods=['PUT']
)
def actualizar_servicio_sede(sede_id, servicio_id):
    try:
        # =============================================
        # 1. VALIDAR SEDE
        # =============================================

        sede = db.session.get(
            Sede,
            sede_id
        )

        if not sede:
            return jsonify({
                'success': False,
                'error': 'Sede no encontrada'
            }), 404

        # =============================================
        # 2. VALIDAR SERVICIO
        # =============================================

        servicio = db.session.get(
            Servicio,
            servicio_id
        )

        if not servicio:
            return jsonify({
                'success': False,
                'error': 'Servicio no encontrado'
            }), 404

        # =============================================
        # 3. BUSCAR CONFIGURACIÓN SEDE - SERVICIO
        # =============================================

        servicio_sede = (
            ServicioSede.query
            .filter_by(
                sede_id=sede.id,
                servicio_id=servicio.id
            )
            .first()
        )

        if not servicio_sede:
            return jsonify({
                'success': False,
                'error': (
                    'El servicio no está configurado '
                    'para esta sede'
                )
            }), 404

        # =============================================
        # 4. LEER DATOS
        # =============================================

        data = request.get_json(
            silent=True
        ) or {}

        if (
            'disponible' not in data
            and 'modalidad' not in data
        ):
            return jsonify({
                'success': False,
                'error': (
                    'Debes enviar disponible '
                    'y/o modalidad'
                )
            }), 400

        # =============================================
        # 5. VALIDAR DISPONIBLE
        # =============================================

        nuevo_disponible = data.get(
            'disponible',
            servicio_sede.disponible
        )

        if not isinstance(
            nuevo_disponible,
            bool
        ):
            return jsonify({
                'success': False,
                'error': (
                    'disponible debe ser '
                    'true o false'
                )
            }), 400

        # =============================================
        # 6. VALIDAR MODALIDAD
        # =============================================

        nueva_modalidad = data.get(
            'modalidad',
            servicio_sede.modalidad
        )

        if nueva_modalidad is not None:
            if not isinstance(
                nueva_modalidad,
                str
            ):
                return jsonify({
                    'success': False,
                    'error': (
                        'modalidad debe ser '
                        'INTERNO, EXTERNO o null'
                    )
                }), 400

            nueva_modalidad = (
                nueva_modalidad
                .strip()
                .upper()
            )

        # Si el servicio queda deshabilitado,
        # no necesita modalidad.
        if not nuevo_disponible:
            nueva_modalidad = None

        # Si está disponible, sí debe tener modalidad.
        if (
            nuevo_disponible
            and nueva_modalidad not in (
                'INTERNO',
                'EXTERNO'
            )
        ):
            return jsonify({
                'success': False,
                'error': (
                    'Un servicio disponible debe tener '
                    'modalidad INTERNO o EXTERNO'
                )
            }), 400

        # =============================================
        # 7. ACTUALIZAR
        # =============================================

        servicio_sede.disponible = (
            nuevo_disponible
        )

        servicio_sede.modalidad = (
            nueva_modalidad
        )

        db.session.commit()

        # =============================================
        # 8. RESPUESTA
        # =============================================

        return jsonify({
            'success': True,

            'message': (
                f'Servicio {servicio.nombre} '
                f'actualizado en {sede.nombre}'
            ),

            'servicio_sede': (
                servicio_sede.to_dict()
            )
        })

    except Exception as e:
        db.session.rollback()

        return jsonify({
            'success': False,
            'error': str(e)
        }), 500

@bp.route(
    '/sedes/<int:sede_id>/areas/<int:area_id>',
    methods=['PUT']
)
def actualizar_area_sede(sede_id, area_id):
    try:
        # =============================================
        # 1. VALIDAR SEDE
        # =============================================

        sede = db.session.get(
            Sede,
            sede_id
        )

        if not sede:
            return jsonify({
                'success': False,
                'error': 'Sede no encontrada'
            }), 404

        # =============================================
        # 2. VALIDAR ÁREA
        # =============================================

        area = db.session.get(
            Area,
            area_id
        )

        if not area:
            return jsonify({
                'success': False,
                'error': 'Área no encontrada'
            }), 404

        # =============================================
        # 3. BUSCAR RELACIÓN SEDE - ÁREA
        # =============================================

        sede_area = (
            SedeArea.query
            .filter_by(
                sede_id=sede.id,
                area_id=area.id
            )
            .first()
        )

        if not sede_area:
            return jsonify({
                'success': False,
                'error': (
                    'El área no está configurada '
                    'para esta sede'
                )
            }), 404

        # =============================================
        # 4. LEER DATOS
        # =============================================

        data = request.get_json(
            silent=True
        ) or {}

        if 'activo' not in data:
            return jsonify({
                'success': False,
                'error': (
                    'El campo activo es requerido'
                )
            }), 400

        if not isinstance(data['activo'], bool):
            return jsonify({
                'success': False,
                'error': (
                    'activo debe ser true o false'
                )
            }), 400

        # =============================================
        # 5. ACTUALIZAR
        # =============================================

        sede_area.activo = data['activo']

        db.session.commit()

        # =============================================
        # 6. RESPUESTA
        # =============================================

        return jsonify({
            'success': True,
            'message': (
                f'Área {area.nombre} '
                f'actualizada en {sede.nombre}'
            ),
            'sede_area': sede_area.to_dict()
        })

    except Exception as e:
        db.session.rollback()

        return jsonify({
            'success': False,
            'error': str(e)
        }), 500

# =====================================================
# CONTROL / RECEPCIÓN INICIAL
# =====================================================

@bp.route('/control/buscar-paciente', methods=['GET'])
def buscar_paciente_control():
    try:
        termino = (
            request.args.get('q')
            or ''
        ).strip()

        if len(termino) < 2:
            return jsonify({
                'success': True,
                'pacientes': [],
                'total': 0
            })

        patron = f'%{termino}%'

        pacientes = (
            Paciente.query
            .filter(
                Paciente.activo.is_(True),
                or_(
                    Paciente.nombre.ilike(patron),
                    Paciente.apellido_paterno.ilike(patron),
                    Paciente.apellido_materno.ilike(patron),
                    Paciente.numero_afiliacion.ilike(patron)
                )
            )
            .order_by(
                Paciente.apellido_paterno,
                Paciente.apellido_materno,
                Paciente.nombre
            )
            .limit(20)
            .all()
        )

        resultado = []

        for paciente in pacientes:
            resultado.append({
                'id': paciente.id,
                'nombre': paciente.nombre,
                'apellido_paterno': paciente.apellido_paterno,
                'apellido_materno': paciente.apellido_materno,
                'nombre_completo': nombre_completo_paciente(
                    paciente
                ),
                'numero_afiliacion': paciente.numero_afiliacion,
                'afiliado': paciente.afiliado,
                'telefono': paciente.telefono,

                'fecha_nacimiento': (
                    paciente.fecha_nacimiento.isoformat()
                    if paciente.fecha_nacimiento
                    else None
                ),

                'activo': paciente.activo
            })

        return jsonify({
            'success': True,
            'pacientes': resultado,
            'total': len(resultado)
        })

    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@bp.route('/control/registrar', methods=['POST'])
@requiere_permiso('recepcion_registrar')
def registrar_control():
    try:
        data = request.get_json(
            silent=True
        ) or {}

        # =================================================
        # VALIDAR SEDE
        # =================================================

        sede_id = data.get(
            'sede_id'
        )

        if not sede_id:
            return jsonify({
                'success': False,
                'error': 'sede_id es requerido'
            }), 400

        try:
            sede_id = int(
                sede_id
            )

        except (
            TypeError,
            ValueError
        ):
            return jsonify({
                'success': False,
                'error': 'sede_id no es válido'
            }), 400

        sede = db.session.get(
            Sede,
            sede_id
        )

        if not sede:
            return jsonify({
                'success': False,
                'error': 'Sede no encontrada'
            }), 404

        if not sede.activo:
            return jsonify({
                'success': False,
                'error': 'La sede está inactiva'
            }), 400

                # =================================================
        # VALIDAR ÁREA AUTORIZADA DEL OPERADOR
        # =================================================

        if not verificar_area(
            current_user,
            sede_id,
            'CAJA'
        ):
            return jsonify({
                'success': False,
                'error': (
                    'No tiene autorización para registrar '
                    'pacientes en esta sede y área'
                )
            }), 403

        # =================================================
        # DATOS BÁSICOS
        # =================================================

        paciente_id = data.get(
            'paciente_id'
        )

        nombre = (
            data.get('nombre')
            or data.get('nombre_paciente')
            or ''
        ).strip()

        apellido_paterno = (
            data.get('apellido_paterno')
            or ''
        ).strip() or None

        apellido_materno = (
            data.get('apellido_materno')
            or ''
        ).strip() or None

        telefono = (
            data.get('telefono')
            or ''
        ).strip() or None

        numero_afiliacion = (
            data.get('numero_afiliacion')
            or ''
        ).strip() or None

        afiliado_recibido = (
            'afiliado' in data
        )

        afiliado = bool(
            data.get(
                'afiliado',
                False
            )
        )

        tipo_llegada = str(
            data.get(
                'tipo_llegada',
                data.get(
                    'tipo',
                    'SIN_CITA'
                )
            )
        ).strip().upper()

        # Formato anterior: un solo servicio.
        servicio_id = data.get(
            'servicio_id'
        )

        # Formato nuevo: varios servicios.
        servicios_ids = data.get(
            'servicios_ids',
            []
        )

        if not isinstance(
            servicios_ids,
            list
        ):
            return jsonify({
                'success': False,
                'error': (
                    'servicios_ids debe ser '
                    'una lista'
                )
            }), 400

        # No modificamos directamente la lista que vino
        # en el JSON. Creamos una copia.
        servicios_ids = list(
            servicios_ids
        )

        # Compatibilidad con el formato anterior.
        if servicio_id is not None:
            servicios_ids.append(
                servicio_id
            )

        doctor_id = data.get(
            'doctor_id'
        )

        cita_id = data.get(
            'cita_id'
        )

        observaciones = data.get(
            'observaciones'
        )

        # =================================================
        # IDENTIDAD DEL OPERADOR AUTENTICADO
        # =================================================

        usuario = current_user.usuario

        # =================================================
        # VALIDAR TIPO DE LLEGADA
        # =================================================

        if tipo_llegada not in (
            'CITA',
            'SIN_CITA'
        ):
            return jsonify({
                'success': False,
                'error': (
                    'tipo_llegada debe ser '
                    'CITA o SIN_CITA'
                )
            }), 400

        # No se requiere cita_id: es una clasificacion de llegada.
        cita = None

        # RECHAZAR_CITA_ID_NO_REQUERIDO
        if data.get('cita_id') not in (None, ''):
            return jsonify({
                'success': False,
                'error': 'cita_id no se utiliza. Selecciona solo Con cita o Sin cita.'
            }), 400

        # =================================================
        # PACIENTE
        # =================================================

        paciente = None

        if paciente_id:
            try:
                paciente_id = int(
                    paciente_id
                )
            except (
                TypeError,
                ValueError
            ):
                return jsonify({
                    'success': False,
                    'error': (
                        'paciente_id no es válido'
                    )
                }), 400

            paciente = db.session.get(
                Paciente,
                paciente_id
            )

            if not paciente:
                return jsonify({
                    'success': False,
                    'error': (
                        'Paciente no encontrado'
                    )
                }), 404

        elif numero_afiliacion:
            paciente = (
                Paciente.query
                .filter_by(
                    numero_afiliacion=(
                        numero_afiliacion
                    )
                )
                .first()
            )

        if not paciente:
            if not nombre:
                return jsonify({
                    'success': False,
                    'error': (
                        'El nombre del paciente '
                        'es requerido'
                    )
                }), 400

            paciente = Paciente(
                nombre=nombre,
                apellido_paterno=apellido_paterno,
                apellido_materno=apellido_materno,
                telefono=telefono,
                numero_afiliacion=numero_afiliacion,
                afiliado=afiliado,
                activo=True
            )

            db.session.add(
                paciente
            )

            db.session.flush()

        else:
            if telefono:
                paciente.telefono = (
                    telefono
                )

            if numero_afiliacion:
                paciente.numero_afiliacion = (
                    numero_afiliacion
                )

            # Solo modificamos la afiliación de un
            # paciente existente si vino explícitamente
            # en la petición.
            if afiliado_recibido:
                paciente.afiliado = (
                    afiliado
                )
            else:
                afiliado = bool(
                    paciente.afiliado
                )

        afiliado_actual = bool(
            paciente.afiliado
        )

        # =================================================
        # NOMBRE SNAPSHOT
        # =================================================

        nombre_snapshot = (
            nombre_completo_paciente(
                paciente
            )
        )

        # =================================================
        # VALIDAR SERVICIOS
        # =================================================

        servicios = []
        servicios_vistos = set()
        configuraciones_servicios = {}

        for servicio_item_id in servicios_ids:
            try:
                servicio_item_id = int(
                    servicio_item_id
                )
            except (
                TypeError,
                ValueError
            ):
                return jsonify({
                    'success': False,
                    'error': (
                        'Uno de los servicio_id '
                        'no es válido'
                    )
                }), 400

            # Evitar duplicados, incluso si llegan como
            # 1 y "1".
            if servicio_item_id in servicios_vistos:
                continue

            servicios_vistos.add(
                servicio_item_id
            )

            servicio = db.session.get(
                Servicio,
                servicio_item_id
            )

            if not servicio:
                return jsonify({
                    'success': False,
                    'error': (
                        f'Servicio '
                        f'{servicio_item_id} '
                        f'no encontrado'
                    )
                }), 404

            configuracion_servicio = obtener_servicio_en_sede(
                sede.id,
                servicio.id
            )

            if not configuracion_servicio:
                return jsonify({
                    'success': False,
                    'error': (
                        f'El servicio {servicio.nombre} '
                        f'no está disponible en la sede '
                        f'{sede.nombre}'
                    )
                }), 409

            configuraciones_servicios[
                servicio.id
            ] = configuracion_servicio

            servicios.append(
                servicio
            )

        # =================================================
        # VALIDAR DOCTOR
        # =================================================

        doctor = None

        if doctor_id:
            try:
                doctor_id = int(
                    doctor_id
                )
            except (
                TypeError,
                ValueError
            ):
                return jsonify({
                    'success': False,
                    'error': (
                        'doctor_id no es válido'
                    )
                }), 400

            doctor = db.session.get(
                Doctor,
                doctor_id
            )

            if not doctor:
                return jsonify({
                    'success': False,
                    'error': (
                        'Doctor no encontrado'
                    )
                }), 404

            if not _doctor_habilitado_en_sede(doctor.id, sede.id):
                return jsonify({
                    'success': False,
                    'error': (
                        'El médico no está activo o no tiene una '
                        'asignación de consultorio activa en esta sede'
                    )
                }), 409

        # =================================================
        # CREAR ATENCIÓN
        # =================================================

        atencion = Atencion(
            folio=generar_temporal(),

            sede_id=sede.id,

            paciente_id=paciente.id,

            cita_id=(
                cita.id
                if cita
                else None
            ),

            nombre_paciente=(
                nombre_snapshot
            ),

            tipo_llegada=(
                tipo_llegada
            ),

            afiliado_al_llegar=(
                afiliado_actual
            ),

            servicio_inicial_id=(
                servicios[0].id
                if servicios
                else None
            ),

            doctor_solicitado_id=(
                doctor.id
                if doctor
                else None
            ),

            estado='ACTIVA',

            observaciones=(
                observaciones
            ),

            creado_por=usuario
        )

        db.session.add(
            atencion
        )

        db.session.flush()

        atencion.folio = (
            f'TV-{atencion.id:06d}'
        )

        
        # =================================================
        # REGISTRAR SERVICIOS SOLICITADOS
        # =================================================

        servicios_registrados = []

        for orden, servicio in enumerate(
            servicios,
            start=1
        ):
            atencion_servicio = AtencionServicio(
                atencion_id=atencion.id,
                servicio_id=servicio.id,
                origen='CONTROL',
                estado='PENDIENTE',

                modalidad=(
                    configuraciones_servicios[
                        servicio.id
                    ].modalidad
                ),

                requiere_pago=(
                    servicio.requiere_pago
                ),

                pagado=False,
                orden=orden
            )

            # =============================================
            # VINCULAR RECORRIDO PUBLICADO
            # =============================================

            asignacion = preparar_asignacion_recorrido(
                sede_id=atencion.sede_id,
                servicio_id=servicio.id
            )

            if asignacion["success"]:
                atencion_servicio.recorrido_id = (
                    asignacion["recorrido_id"]
                )

                atencion_servicio.paso_actual_id = (
                    asignacion["paso_actual_id"]
                )

            # =============================================
            # GUARDAR SERVICIO EN LA SESIÓN
            # =============================================

            db.session.add(
                atencion_servicio
            )

            servicios_registrados.append({
                'servicio_id': servicio.id,
                'codigo': servicio.codigo,
                'nombre': servicio.nombre,
                'modalidad': (
                    configuraciones_servicios[
                        servicio.id
                    ].modalidad
                ),
                'orden': orden,
                'pagado': False
            })

        # =================================================
        # RESOLVER DESTINO INICIAL
        # =================================================

        destino_inicial = resolver_destino_inicial(
            sede.id,
            afiliado_actual
        )

        if not destino_inicial['success']:
            db.session.rollback()

            return jsonify({
                'success': False,
                'error': destino_inicial['error']
            }), destino_inicial['status']

        area_destino = (
            destino_inicial['area']
        )

        servicio_cola_id = (
            destino_inicial['servicio_cola_id']
        )
        # =================================================
        # CREAR TURNO DE ÁREA
        # =================================================

        turno_area = TurnoArea(
            atencion_id=(
                atencion.id
            ),

            area_id=(
                area_destino.id
            ),

            servicio_id=(
                servicio_cola_id
            ),

            doctor_id=_doctor_solicitado_para_destino(
                atencion, area_destino
            ),

            numero_turno=(
                generar_temporal()
            ),

            tipo_prioridad=(
                'CITA'
                if tipo_llegada == 'CITA'
                else 'NORMAL'
            ),

            estado='ESPERA'
        )

        db.session.add(
            turno_area
        )

        db.session.flush()

        prefijo = (
            area_destino.codigo[:3]
            .upper()
        )

        turno_area.numero_turno = (
            f'{prefijo}-'
            f'{turno_area.id:04d}'
        )

        # =================================================
        # HISTORIAL
        # =================================================

        historial_atencion = HistorialTurno(
            atencion_id=atencion.id,
            accion='ATENCION_CREADA',
            estado_nuevo='ACTIVA',
            motivo=(
                'Paciente registrado '
                'en Recepción Inicial / Control'
            ),
            usuario=usuario
        )

        historial_cola = HistorialTurno(
            turno_area_id=turno_area.id,
            atencion_id=atencion.id,
            accion='ENTRADA_AREA',
            estado_nuevo='ESPERA',
            motivo=(
                f'Paciente enviado a '
                f'{area_destino.nombre}'
            ),
            usuario=usuario
        )

        db.session.add(
            historial_atencion
        )

        db.session.add(
            historial_cola
        )

        # =================================================
        # CITA
        # =================================================

        if cita:
            cita.estado = (
                'PRESENTE'
            )

        # =================================================
        # GUARDAR
        # =================================================

        db.session.commit()

        return jsonify({
            'success': True,

            'message': (
                f'Paciente registrado. '
                f'Destino: '
                f'{area_destino.nombre}'
            ),

            'sede': {
                'id': sede.id,
                'codigo': sede.codigo,
                'nombre': sede.nombre
            },

            'paciente': {
                'id': paciente.id,
                'nombre_completo': (
                    nombre_completo_paciente(
                        paciente
                    )
                ),
                'numero_afiliacion': (
                    paciente.numero_afiliacion
                ),
                'afiliado': (
                    paciente.afiliado
                )
            },

            'atencion': (
                serializar_atencion(
                    atencion
                )
            ),

            'servicios': (
                servicios_registrados
            ),

            'destino': {
                'area_id': (
                    area_destino.id
                ),
                'codigo': (
                    area_destino.codigo
                ),
                'nombre': (
                    area_destino.nombre
                )
            },

            'turno_area': (
                serializar_turno_area(
                    turno_area
                )
            )
        }), 201

    except Exception as e:
        db.session.rollback()

        return jsonify({
            'success': False,
            'error': str(e)
        }), 500

# =====================================================
# DOCTORES
# =====================================================

@bp.route('/doctores', methods=['GET'])
def get_doctores():
    try:
        doctores = (
            Doctor.query
            .order_by(
                Doctor.nombre
            )
            .all()
        )

        return jsonify({
            'success': True,

            'doctores': [
                doctor.to_dict()
                for doctor in doctores
            ],

            'total': len(
                doctores
            ),

            'timestamp': (
                datetime.now()
                .isoformat()
            )
        })

    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@bp.route(
    '/doctores/<int:doctor_id>',
    methods=['GET']
)
def get_doctor(doctor_id):
    doctor = db.session.get(
        Doctor,
        doctor_id
    )

    if not doctor:
        return jsonify({
            'success': False,
            'error': (
                'Doctor no encontrado'
            )
        }), 404

    return jsonify({
        'success': True,
        'doctor': doctor.to_dict()
    })


@bp.route(
    '/doctores/<int:doctor_id>/actualizar-estado',
    methods=['PUT']
)
def actualizar_estado_doctor(doctor_id):
    try:
        doctor = db.session.get(
            Doctor,
            doctor_id
        )

        if not doctor:
            return jsonify({
                'success': False,
                'error': (
                    'Doctor no encontrado'
                )
            }), 404

        data = request.get_json(
            silent=True
        ) or {}

        if 'activo' in data:
            doctor.activo = bool(
                data['activo']
            )

        if 'disponible' in data:
            doctor.disponible = bool(
                data['disponible']
            )

        if 'estado' in data:
            doctor.estado = (
                data['estado']
            )

        if 'consultorio' in data:
            doctor.consultorio = (
                data['consultorio']
            )

        db.session.commit()

        return jsonify({
            'success': True,

            'message': (
                f'Doctor '
                f'{doctor.nombre} '
                f'actualizado'
            ),

            'doctor': (
                doctor.to_dict()
            )
        })

    except Exception as e:
        db.session.rollback()

        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@bp.route(
    '/doctores/estado',
    methods=['GET']
)
def get_estado_doctores():
    try:
        doctores = (
            Doctor.query
            .all()
        )

        total = len(
            doctores
        )

        activos = sum(
            1
            for doctor in doctores
            if doctor.activo
        )

        disponibles = sum(
            1
            for doctor in doctores
            if doctor.activo
            and doctor.disponible
        )

        ocupados = sum(
            1
            for doctor in doctores
            if doctor.activo
            and not doctor.disponible
        )

        inactivos = sum(
            1
            for doctor in doctores
            if not doctor.activo
        )

        return jsonify({
            'success': True,

            'doctores': [
                doctor.to_dict()
                for doctor in doctores
            ],

            'estadisticas': {
                'total': total,
                'activos': activos,
                'disponibles': (
                    disponibles
                ),
                'ocupados': ocupados,
                'inactivos': inactivos
            },

            'timestamp': (
                datetime.now()
                .isoformat()
            )
        })

    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@bp.route(
    '/doctores/dashboard',
    methods=['GET']
)
def dashboard_doctores():
    try:
        doctores = (
            Doctor.query
            .order_by(
                Doctor.nombre
            )
            .all()
        )

        resultado = []

        for doctor in doctores:
            resultado.append({
                'id': doctor.id,
                'nombre': doctor.nombre,
                'especialidad': (
                    doctor.especialidad
                ),
                'activo': doctor.activo,
                'disponible': (
                    doctor.disponible
                ),
                'estatus': doctor.estado,
                'estado': doctor.estado,
                'consultorio': (
                    doctor.consultorio
                ),
                'consultorio_numero': (
                    doctor.consultorio
                ),
                'enfermero_nombre': None
            })

        total = len(
            doctores
        )

        activos = sum(
            1
            for doctor in doctores
            if doctor.activo
        )

        disponibles = sum(
            1
            for doctor in doctores
            if doctor.activo
            and doctor.disponible
        )

        ocupados = sum(
            1
            for doctor in doctores
            if doctor.activo
            and not doctor.disponible
        )

        return jsonify({
            'success': True,

            'doctores': (
                resultado
            ),

            'estadisticas': {
                'total': total,
                'activos': activos,
                'disponibles': (
                    disponibles
                ),
                'ocupados': ocupados,
                'inactivos': (
                    total - activos
                )
            }
        })

    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


# =====================================================
# ÁREAS
# =====================================================

@bp.route(
    '/areas',
    methods=['GET']
)
def get_areas():
    try:
        areas = (
            Area.query
            .order_by(
                Area.orden_visual
            )
            .all()
        )

        resultado = []

        for area in areas:
            resultado.append({
                'id': area.id,
                'codigo': area.codigo,
                'nombre': area.nombre,
                'descripcion': (
                    area.descripcion
                ),
                'genera_cola': (
                    area.genera_cola
                ),
                'activo': area.activo,
                'orden_visual': (
                    area.orden_visual
                )
            })

        return jsonify({
            'success': True,
            'areas': resultado,
            'total': len(
                resultado
            )
        })

    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


# =====================================================
# SERVICIOS
# =====================================================

@bp.route(
    '/servicios',
    methods=['GET']
)
def get_servicios():
    try:
        servicios = (
            Servicio.query
            .filter(
                Servicio.activo.is_(
                    True
                )
            )
            .order_by(
                Servicio.nombre
            )
            .all()
        )

        resultado = []

        for servicio in servicios:
            resultado.append({
                'id': servicio.id,
                'codigo': servicio.codigo,
                'nombre': servicio.nombre,
                'descripcion': (
                    servicio.descripcion
                ),
                'area_id': (
                    servicio.area_id
                ),

                'area': (
                    servicio.area.nombre
                    if servicio.area
                    else None
                ),

                'precio_base': (
                    float(
                        servicio.precio_base
                    )
                    if servicio.precio_base
                    is not None
                    else None
                ),

                'requiere_pago': (
                    servicio.requiere_pago
                ),

                'activo': (
                    servicio.activo
                )
            })

        return jsonify({
            'success': True,
            'servicios': resultado,
            'total': len(
                resultado
            )
        })

    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


# =====================================================
# ATENCIONES
# =====================================================

@bp.route(
    '/atenciones',
    methods=['GET']
)
def get_atenciones():
    try:
        atenciones = (
            Atencion.query
            .filter(Atencion.sede_id == current_user.sede_id)
            .order_by(Atencion.fecha_hora_llegada.desc())
            .all()
        )

        return jsonify({
            'success': True,

            'atenciones': [
                serializar_atencion(
                    atencion
                )
                for atencion
                in atenciones
            ],

            'total': len(
                atenciones
            )
        })

    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


# =====================================================
# RECEPCION / CAJA - CONFIRMACION DE PAGO EXTERNO
# El Turnero NO procesa ni registra cobros.
# =====================================================

@bp.route(
    '/atenciones/<int:atencion_id>/pagos-externos',
    methods=['GET']
)
def consultar_pagos_externos(atencion_id):
    atencion = db.session.get(Atencion, atencion_id)

    if atencion is None:
        return jsonify({
            'success': False,
            'error': 'Atencion no encontrada'
        }), 404

    if atencion.sede_id != current_user.sede_id:
        return jsonify({
            'success': False,
            'error': 'Atencion de otra sede'
        }), 403

    servicios = (
        AtencionServicio.query
        .filter_by(atencion_id=atencion.id)
        .order_by(AtencionServicio.orden, AtencionServicio.id)
        .all()
    )

    return jsonify({
        'success': True,
        'atencion_id': atencion.id,
        'folio': atencion.folio,
        'servicios': [
            {
                'id': item.id,
                'servicio_id': item.servicio_id,
                'nombre': (
                    item.servicio.nombre
                    if item.servicio else 'Servicio no disponible'
                ),
                'estado': item.estado,
                'requiere_pago': item.requiere_pago,
                'pagado': item.pagado
            }
            for item in servicios
        ]
    }), 200


@bp.route(
    '/atenciones/<int:atencion_id>/confirmar-pago-externo',
    methods=['POST']
)
def confirmar_pago_externo(atencion_id):
    try:
        data = request.get_json(silent=True)

        if not isinstance(data, dict):
            return jsonify({
                'success': False,
                'error': 'Se requiere un objeto JSON'
            }), 400

        servicio_id = data.get('atencion_servicio_id')

        if type(servicio_id) is not int or servicio_id <= 0:
            return jsonify({
                'success': False,
                'error': 'atencion_servicio_id invalido'
            }), 400

        if data.get('pago_verificado') is not True:
            return jsonify({
                'success': False,
                'error': 'Debe declarar que verifico el pago externo'
            }), 400

        # Serializar confirmaciones concurrentes de la atencion.
        db.session.execute(
            text(
                'SELECT pg_advisory_xact_lock('
                '731206, :atencion_id)'
            ),
            {'atencion_id': atencion_id}
        )

        atencion = db.session.get(Atencion, atencion_id)

        if atencion is None:
            return jsonify({
                'success': False,
                'error': 'Atencion no encontrada'
            }), 404

        if atencion.sede_id != current_user.sede_id:
            return jsonify({
                'success': False,
                'error': 'Atencion de otra sede'
            }), 403

        if atencion.estado != 'ACTIVA':
            return jsonify({
                'success': False,
                'error': 'La atencion no esta activa'
            }), 409

        servicio = (
            AtencionServicio.query
            .filter(
                AtencionServicio.id == servicio_id,
                AtencionServicio.atencion_id == atencion.id
            )
            .with_for_update()
            .first()
        )

        if servicio is None:
            return jsonify({
                'success': False,
                'error': 'Servicio no pertenece a esta atencion'
            }), 404

        if servicio.estado in ('COMPLETADO', 'CANCELADO'):
            return jsonify({
                'success': False,
                'error': 'El servicio ya esta cerrado'
            }), 409

        if not servicio.requiere_pago:
            return jsonify({
                'success': False,
                'error': 'Este servicio no requiere pago'
            }), 409

        if servicio.pagado:
            return jsonify({
                'success': False,
                'error': 'El pago ya fue confirmado'
            }), 409

        # Registrar verificacion, NO un cobro.
        servicio.pagado = True

        usuario = current_user.usuario

        db.session.add(
            HistorialTurno(
                atencion_id=atencion.id,
                turno_area_id=None,
                accion='PAGO_EXTERNO_CONFIRMADO',
                estado_anterior='PENDIENTE',
                estado_nuevo='CONFIRMADO',
                motivo=(
                    'Pago externo verificado por operador. '
                    f'AtencionServicio ID: {servicio.id}. '
                    f'Servicio ID: {servicio.servicio_id}. '
                    'Sin procesamiento monetario en Turnero.'
                ),
                usuario=usuario
            )
        )

        db.session.commit()

        return jsonify({
            'success': True,
            'message': 'Pago externo confirmado',
            'atencion_id': atencion.id,
            'atencion_servicio_id': servicio.id,
            'pagado': True,
            'confirmado_por': usuario
        }), 200

    except Exception:
        db.session.rollback()
        current_app.logger.exception(
            'Error al confirmar pago externo'
        )
        return jsonify({
            'success': False,
            'error': 'No se pudo confirmar el pago externo'
        }), 500


@bp.route(
    '/atencion-servicios/<int:atencion_servicio_id>/derivar-externo',
    methods=['POST']
)
def derivar_servicio_externo(atencion_servicio_id):
    try:
        # =============================================
        # 1. BUSCAR SERVICIO DE LA ATENCIÓN
        # =============================================

        atencion_servicio = db.session.get(
            AtencionServicio,
            atencion_servicio_id
        )

        if not atencion_servicio:
            return jsonify({
                'success': False,
                'error': (
                    'Servicio de atención '
                    'no encontrado'
                )
            }), 404

        # =============================================
        # 2. VALIDAR ATENCIÓN
        # =============================================

        atencion = atencion_servicio.atencion

        if not atencion:
            return jsonify({
                'success': False,
                'error': (
                    'La atención asociada '
                    'no fue encontrada'
                )
            }), 404

        # =============================================
        # 3. VALIDAR SERVICIO
        # =============================================

        servicio = atencion_servicio.servicio

        if not servicio:
            return jsonify({
                'success': False,
                'error': (
                    'El servicio asociado '
                    'no fue encontrado'
                )
            }), 404

        # =============================================
        # 4. VALIDAR MODALIDAD HISTÓRICA
        # =============================================

        if atencion_servicio.modalidad != 'EXTERNO':
            return jsonify({
                'success': False,
                'error': (
                    f'El servicio {servicio.nombre} '
                    f'no fue registrado como EXTERNO '
                    f'en esta atención'
                )
            }), 409

        # =============================================
        # 5. VALIDAR ESTADO
        # =============================================

        estados_permitidos = (
            'PENDIENTE',
            'DERIVADO_EXTERNO'
        )

        if (
            atencion_servicio.estado
            not in estados_permitidos
        ):
            return jsonify({
                'success': False,
                'error': (
                    f'El servicio no puede derivarse '
                    f'desde el estado '
                    f'{atencion_servicio.estado}'
                )
            }), 409

        ya_derivado = (
            atencion_servicio.estado
            == 'DERIVADO_EXTERNO'
        )

        # =============================================
        # 6. LEER DATOS OPCIONALES
        # =============================================

        if request.data:
            data = request.get_json(
                silent=True
            )

            if data is None:
                return jsonify({
                    'success': False,
                    'error': (
                        'El cuerpo JSON no es válido '
                        'o no pudo interpretarse correctamente'
                    )
                }), 400
        else:
            data = {}

        usuario = current_user.usuario

        motivo = str(
            data.get('motivo')
            or ''
        ).strip()

        if not motivo:
            motivo = (
                f'Servicio {servicio.nombre} '
                f'derivado para realización externa'
            )

        # =============================================
        # 7. BUSCAR OTROS SERVICIOS PENDIENTES
        # =============================================

        otros_pendientes = (
            AtencionServicio.query
            .filter(
                AtencionServicio.atencion_id
                == atencion.id,

                AtencionServicio.id
                != atencion_servicio.id,

                AtencionServicio.estado
                == 'PENDIENTE'
            )
            .all()
        )

        quedan_servicios_pendientes = (
            len(otros_pendientes) > 0
        )

        # =============================================
        # 8. BUSCAR TURNO ACTIVO DE LA ATENCIÓN
        # =============================================

        turnos_activos = (
            TurnoArea.query
            .filter(
                TurnoArea.atencion_id
                == atencion.id,

                TurnoArea.estado.in_([
                    'ESPERA',
                    'LLAMADO',
                    'EN_ATENCION'
                ])
            )
            .order_by(
                TurnoArea.id.desc()
            )
            .all()
        )

        # Una atención normalmente debe tener
        # solamente un turno activo.
        if len(turnos_activos) > 1:
            return jsonify({
                'success': False,
                'error': (
                    'La atención tiene más de un '
                    'turno activo. Debe revisarse '
                    'antes de finalizarla.'
                )
            }), 409

        # =============================================
        # 9. MARCAR SERVICIO COMO DERIVADO
        # =============================================

        if not ya_derivado:
            estado_anterior = (
                atencion_servicio.estado
            )

            atencion_servicio.estado = (
                'DERIVADO_EXTERNO'
            )

            historial_servicio = HistorialTurno(
                turno_area_id=None,
                atencion_id=atencion.id,

                accion=(
                    'SERVICIO_DERIVADO_EXTERNO'
                ),

                estado_anterior=estado_anterior,

                estado_nuevo=(
                    'DERIVADO_EXTERNO'
                ),

                motivo=motivo,
                usuario=usuario
            )

            db.session.add(
                historial_servicio
            )

        # =============================================
        # 10. FINALIZAR RECORRIDO SI YA NO QUEDA NADA
        # =============================================

        atencion_finalizada = False
        turno_finalizado = None

        if not quedan_servicios_pendientes:
            ahora = datetime.utcnow()

            # -----------------------------------------
            # FINALIZAR TURNO ACTIVO
            # -----------------------------------------

            if turnos_activos:
                turno_actual = turnos_activos[0]

                estado_turno_anterior = (
                    turno_actual.estado
                )

                turno_actual.estado = (
                    'FINALIZADO'
                )

                turno_actual.fecha_fin = (
                    ahora
                )

                turno_finalizado = (
                    turno_actual
                )

                historial_salida = HistorialTurno(
                    turno_area_id=turno_actual.id,
                    atencion_id=atencion.id,

                    accion='SALIDA_AREA',

                    estado_anterior=(
                        estado_turno_anterior
                    ),

                    estado_nuevo='FINALIZADO',

                    motivo=(
                        'Fin del recorrido del '
                        'paciente en la fundación'
                    ),

                    usuario=usuario
                )

                db.session.add(
                    historial_salida
                )

            # -----------------------------------------
            # FINALIZAR ATENCIÓN
            # -----------------------------------------

            if atencion.estado != 'FINALIZADA':
                estado_atencion_anterior = (
                    atencion.estado
                )

                atencion.estado = (
                    'FINALIZADA'
                )

                atencion.fecha_hora_fin = (
                    ahora
                )

                historial_atencion = HistorialTurno(
                    turno_area_id=None,
                    atencion_id=atencion.id,

                    accion='ATENCION_FINALIZADA',

                    estado_anterior=(
                        estado_atencion_anterior
                    ),

                    estado_nuevo='FINALIZADA',

                    motivo=(
                        'Recorrido del paciente '
                        'finalizado'
                    ),

                    usuario=usuario
                )

                db.session.add(
                    historial_atencion
                )

            atencion_finalizada = True

        # =============================================
        # 11. GUARDAR
        # =============================================

        db.session.commit()

        # =============================================
        # 12. RESPUESTA
        # =============================================

        return jsonify({
            'success': True,

            'message': (
                f'Servicio {servicio.nombre} '
                f'derivado externamente'
                if not ya_derivado
                else (
                    f'El servicio {servicio.nombre} '
                    f'ya estaba derivado externamente'
                )
            ),

            'servicio': {
                'id': atencion_servicio.id,
                'atencion_id': atencion.id,
                'servicio_id': servicio.id,
                'codigo': servicio.codigo,
                'nombre': servicio.nombre,
                'modalidad': (
                    atencion_servicio.modalidad
                ),
                'estado': (
                    atencion_servicio.estado
                )
            },

            'quedan_servicios_pendientes': (
                quedan_servicios_pendientes
            ),

            'atencion_finalizada': (
                atencion_finalizada
            ),

            'atencion': {
                'id': atencion.id,
                'folio': atencion.folio,
                'estado': atencion.estado,

                'fecha_hora_fin': (
                    atencion.fecha_hora_fin.isoformat()
                    if atencion.fecha_hora_fin
                    else None
                )
            },

            'turno_finalizado': (
                {
                    'id': turno_finalizado.id,
                    'numero': (
                        turno_finalizado.numero_turno
                    ),
                    'estado': (
                        turno_finalizado.estado
                    )
                }
                if turno_finalizado
                else None
            )
        })

    except Exception as e:
        db.session.rollback()

        return jsonify({
            'success': False,
            'error': str(e)
        }), 500
# =====================================================
# TURNOS POR ÁREA
# =====================================================

@bp.route(
    '/turnos',
    methods=['GET']
)
def get_turnos():
    try:
        # Ver solamente los turnos de áreas asignadas en su sede.
        asignaciones = (
            OperadorArea.query
            .filter_by(
                operador_id=current_user.id,
                sede_id=current_user.sede_id,
                activo=True
            )
            .all()
        )
        areas_autorizadas = [
            a.area_id for a in asignaciones
            if a.area and verificar_area(current_user, current_user.sede_id, a.area.codigo)
        ]
        turnos = (
            TurnoArea.query
            .join(Atencion, Atencion.id == TurnoArea.atencion_id)
            .filter(
                Atencion.sede_id == current_user.sede_id,
                TurnoArea.area_id.in_(areas_autorizadas)
            )
            .order_by(TurnoArea.fecha_entrada_cola.desc())
            .all()
        )

        return jsonify({
            'success': True,

            'turnos': [
                serializar_turno_area(
                    turno
                )
                for turno
                in turnos
            ],

            'total': len(
                turnos
            )
        })

    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500

@bp.route('/trabajo-social/turnos', methods=['GET'])
def trabajo_social_turnos():
    try:
        # =============================================
        # 1. VALIDAR SEDE
        # =============================================

        sede, error_sede = (
            obtener_sede_desde_query()
        )

        if error_sede:
            return error_sede

        # =============================================
        # 2. BUSCAR ÁREA DE TRABAJO SOCIAL
        # =============================================

        area = (
            Area.query
            .filter_by(
                codigo='TRABAJO_SOCIAL',
                activo=True
            )
            .first()
        )

        if not area:
            return jsonify({
                'success': False,
                'message': (
                    'No se encontró el área '
                    'de Trabajo Social'
                )
            }), 404

        # =============================================
        # 3. VALIDAR DISPONIBILIDAD EN LA SEDE
        # =============================================

        if not area_disponible_en_sede(
            sede.id,
            area.id
        ):
            return jsonify({
                'success': False,
                'error': (
                    f'El área {area.nombre} '
                    f'no está disponible en la sede '
                    f'{sede.nombre}'
                )
            }), 409

        # =============================================
        # 4. OBTENER COLA DESDE EL CORE GENÉRICO
        # =============================================

        turnos = obtener_turnos_area_sede(
            sede,
            area
        )

        # =============================================
        # 5. AGREGAR DATOS PROPIOS DE TRABAJO SOCIAL
        # =============================================

        for turno_data in turnos:
            atencion_id = (
                turno_data
                .get('atencion', {})
                .get('id')
            )

            if not atencion_id:
                continue

            atencion = db.session.get(
                Atencion,
                atencion_id
            )

            if not atencion:
                continue

            paciente = atencion.paciente

            turno_data['atencion'][
                'afiliado_al_llegar'
            ] = atencion.afiliado_al_llegar

            if paciente:
                turno_data['paciente'][
                    'telefono'
                ] = paciente.telefono

        # =============================================
        # 6. RESPUESTA
        # =============================================

        return jsonify({
            'success': True,

            'sede': sede.to_dict(),

            'area': {
                'id': area.id,
                'codigo': area.codigo,
                'nombre': area.nombre
            },

            'total': len(
                turnos
            ),

            'turnos': (
                turnos
            )
        })

    except Exception as e:
        return jsonify({
            'success': False,
            'message': (
                'Error al consultar la cola '
                'de Trabajo Social'
            ),
            'error': str(e)
        }), 500
@bp.route(
    '/trabajo-social/<int:turno_id>/afiliar',
    methods=['POST']
)
@requiere_permiso('trabajo_social_afiliar')
def trabajo_social_afiliar(turno_id):
    try:
        # =============================================
        # 1. BUSCAR EL TURNO
        # =============================================

        turno = db.session.get(
            TurnoArea,
            turno_id
        )

        if not turno:
            return jsonify({
                'success': False,
                'error': 'Turno no encontrado'
            }), 404

                # =============================================
        # VALIDAR ACCESO DEL OPERADOR
        # =============================================

        if not verificar_acceso_turno(
            current_user,
            turno,
            'trabajo_social_afiliar'
        ):
            return jsonify({
                'success': False,
                'error': (
                    'No tiene autorización para '
                    'afiliar pacientes en esta área'
                )
            }), 403

        # =============================================
        # 2. COMPROBAR QUE ESTÁ EN TRABAJO SOCIAL
        # =============================================

        if (
            not turno.area
            or turno.area.codigo != 'TRABAJO_SOCIAL'
        ):
            return jsonify({
                'success': False,
                'error': (
                    'El turno no pertenece '
                    'a Trabajo Social'
                )
            }), 400

        if turno.estado == 'FINALIZADO':
            return jsonify({
                'success': False,
                'error': 'El turno ya está finalizado'
            }), 400

        # =============================================
        # 3. OBTENER ATENCIÓN Y PACIENTE
        # =============================================

        atencion = turno.atencion

        if not atencion:
            return jsonify({
                'success': False,
                'error': 'La atención no fue encontrada'
            }), 404

        paciente = atencion.paciente

        if not paciente:
            return jsonify({
                'success': False,
                'error': 'El paciente no fue encontrado'
            }), 404

        # =============================================
        # 4. LEER LOS DATOS RECIBIDOS
        # =============================================

        data = request.get_json(
            silent=True
        ) or {}

        numero_afiliacion = (
            data.get('numero_afiliacion')
            or ''
        ).strip()

        usuario = current_user.usuario

        if not numero_afiliacion:
            return jsonify({
                'success': False,
                'error': (
                    'El número de afiliación '
                    'es requerido'
                )
            }), 400

        # =============================================
        # 5. EVITAR NÚMEROS DUPLICADOS
        # =============================================

        paciente_existente = (
            Paciente.query
            .filter(
                Paciente.numero_afiliacion
                == numero_afiliacion,
                Paciente.id != paciente.id
            )
            .first()
        )

        if paciente_existente:
            return jsonify({
                'success': False,
                'error': (
                    'Ese número de afiliación '
                    'ya pertenece a otro paciente'
                )
            }), 409

        # =============================================
        # 6. VALIDAR SEDE
        # =============================================

        if not atencion.sede_id:
            return jsonify({
                'success': False,
                'error': (
                    'La atención no tiene una sede asignada'
                )
            }), 409

        # =============================================
        # 7. RESOLVER SIGUIENTE DESTINO
        # =============================================

        transicion = resolver_transicion(
            atencion.sede_id,
            turno.area_id,
            'AFILIACION_COMPLETADA'
        )

        if not transicion['success']:
            return jsonify({
                'success': False,
                'error': transicion['error']
            }), transicion['status']

        area_destino = (
            transicion['area_destino']
        )

        servicio_destino_id = (
            transicion['servicio_id']
        )

        # =============================================
        # 8. AFILIAR AL PACIENTE
        # =============================================

        paciente.afiliado = True
        paciente.numero_afiliacion = (
            numero_afiliacion
        )

        # IMPORTANTE:
        # NO modificamos atencion.afiliado_al_llegar.
        # Ese campo conserva cómo llegó el paciente,
        # aunque sea afiliado posteriormente.

        # =============================================
        # 9. HISTORIAL ESPECÍFICO DE AFILIACIÓN
        # =============================================

        historial_afiliacion = HistorialTurno(
            atencion_id=atencion.id,
            accion='PACIENTE_AFILIADO',
            motivo=(
                f'Paciente afiliado con número '
                f'{numero_afiliacion}'
            ),
            usuario=usuario
        )

        db.session.add(
            historial_afiliacion
        )

        # =============================================
        # 10. MOVER TURNO CON EL CORE
        # =============================================

        nuevo_turno = mover_turno_a_area(
            turno_actual=turno,
            area_destino=area_destino,
            servicio_id=servicio_destino_id,
            doctor_id=None,
            tipo_prioridad=turno.tipo_prioridad,
            motivo_salida=(
                'Afiliación completada '
                'en Trabajo Social'
            ),
            motivo_entrada=(
                f'Paciente enviado a '
                f'{area_destino.nombre}'
            ),
            usuario=usuario
        )

        # =============================================
        # 11. GUARDAR TODO JUNTO
        # =============================================

        db.session.commit()

        # =============================================
        # 12. RESPUESTA
        # =============================================

        return jsonify({
            'success': True,

            'message': (
                f'Paciente afiliado y enviado a '
                f'{area_destino.nombre}'
            ),

            'paciente': {
                'id': paciente.id,
                'nombre_completo': (
                    nombre_completo_paciente(
                        paciente
                    )
                ),
                'afiliado': paciente.afiliado,
                'numero_afiliacion': (
                    paciente.numero_afiliacion
                )
            },

            'atencion': (
                serializar_atencion(
                    atencion
                )
            ),

            'turno_anterior': {
                'id': turno.id,
                'numero_turno': turno.numero_turno,
                'estado': turno.estado
            },

            # Se conserva esta clave por compatibilidad
            # con el frontend actual.
            'turno_caja': (
                serializar_turno_area(
                    nuevo_turno
                )
            )
        }), 200

    except Exception as e:
        db.session.rollback()

        return jsonify({
            'success': False,
            'error': str(e)
        }), 500
# =====================================================
# CAJA
# =====================================================


# RECEPCION_OPERACION_V6: consulta de opciones, sin modificar turnos.
@bp.route('/recepcion/turnos/<int:turno_id>/opciones-avance', methods=['GET'])
def opciones_avance_recepcion(turno_id):
    turno = db.session.get(TurnoArea, turno_id)
    if turno is None or turno.atencion is None:
        return jsonify({'success': False, 'error': 'Turno no encontrado'}), 404

    if not turno.area or turno.area.codigo != 'CAJA':
        return jsonify({'success': False, 'error': 'El turno no corresponde a Caja'}), 409

    if turno.estado != 'EN_ATENCION':
        return jsonify({
            'success': False,
            'error': 'Primero debes llamar e iniciar la atención en Caja'
        }), 409

    atencion = turno.atencion
    if atencion.estado != 'ACTIVA':
        return jsonify({'success': False, 'error': 'La atención no está activa'}), 409

    # Solo se presentan opciones del motor. El POST existente vuelve a
    # validar estado, sede, permisos, pagos y requisitos del recorrido.
    opciones = []
    solicitudes = (
        SolicitudArea.query
        .filter(
            SolicitudArea.atencion_id == atencion.id,
            SolicitudArea.estado == 'PENDIENTE',
            SolicitudArea.fecha_inicio.isnot(None)
        )
        .order_by(SolicitudArea.id.asc())
        .all()
    )
    if solicitudes:
        for solicitud in solicitudes:
            recorrido_info = resolver_recorrido_area_sede(
                atencion.sede_id, solicitud.area_destino_id
            )
            if not recorrido_info.get('valido'):
                continue
            ids = [paso['area_id'] for paso in recorrido_info['recorrido']]
            if turno.area_id not in ids[:-1]:
                continue
            siguiente = db.session.get(Area, ids[ids.index(turno.area_id) + 1])
            if siguiente:
                opciones.append({
                    'tipo': 'SOLICITUD',
                    'id': solicitud.id,
                    'etiqueta': 'Continuar solicitud #' + str(solicitud.id)
                                + ' hacia ' + siguiente.nombre,
                    'destino': siguiente.nombre,
                    'requiere_confirmar_requisito': True
                })
    else:
        reglas = (
            ReglaTransicion.query
            .filter(
                ReglaTransicion.sede_id == atencion.sede_id,
                ReglaTransicion.area_origen_id == turno.area_id,
                ReglaTransicion.activo.is_(True)
            )
            .order_by(ReglaTransicion.prioridad.desc(), ReglaTransicion.id.asc())
            .all()
        )
        vistos = set()
        for regla in reglas:
            if regla.evento in vistos:
                continue
            vistos.add(regla.evento)
            transicion = resolver_transicion(
                atencion.sede_id, turno.area_id, regla.evento
            )
            if not transicion.get('success'):
                continue
            destino = transicion['area_destino']
            # El endpoint de transición no admite destinos con requisitos previos.
            camino = resolver_recorrido_area_sede(atencion.sede_id, destino.id)
            if not camino.get('valido') or len(camino['recorrido']) > 1:
                continue
            opciones.append({
                'tipo': 'TRANSICION',
                'evento': regla.evento,
                'etiqueta': regla.evento.replace('_', ' ').capitalize()
                            + ' → ' + destino.nombre,
                'destino': destino.nombre,
                'requiere_confirmar_requisito': False
            })

    return jsonify({
        'success': True,
        'turno': {'id': turno.id, 'numero': turno.numero_turno, 'estado': turno.estado},
        'opciones': opciones,
        'mensaje': ('Selecciona el siguiente paso autorizado.' if opciones
                    else 'No existe un avance directo habilitado por el motor. '
                         'Revisa servicios, solicitudes y recorridos en Seguimiento.')
    })

@bp.route('/caja/turnos', methods=['GET'])
def caja_turnos():
    try:
        sede, error_sede = obtener_sede_desde_query()

        if error_sede:
            return error_sede

        area_caja = (
            Area.query
            .filter_by(codigo='CAJA', activo=True)
            .first()
        )

        if not area_caja:
            return jsonify({
                'success': False,
                'error': 'No se encontró el área de Caja'
            }), 404

        if not area_disponible_en_sede(sede.id, area_caja.id):
            return jsonify({
                'success': False,
                'error': (
                    f'El área {area_caja.nombre} '
                    f'no está disponible en la sede {sede.nombre}'
                )
            }), 409

        turnos = obtener_turnos_area_sede(sede, area_caja)

        return jsonify({
            'success': True,
            'sede': sede.to_dict(),
            'area': {
                'id': area_caja.id,
                'codigo': area_caja.codigo,
                'nombre': area_caja.nombre
            },
            'total': len(turnos),
            'turnos': turnos
        })

    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500

# =====================================================
# REGISTRO TEMPORAL LEGACY
# =====================================================

@bp.route(
    '/turnos/nuevo',
    methods=['POST']
)
def crear_turno():
    try:
        data = request.get_json(
            silent=True
        ) or {}

        # =================================================
        # VALIDAR SEDE
        # =================================================

        sede_id = data.get(
            'sede_id'
        )

        if not sede_id:
            return jsonify({
                'success': False,
                'error': 'sede_id es requerido'
            }), 400

        try:
            sede_id = int(
                sede_id
            )

        except (
            TypeError,
            ValueError
        ):
            return jsonify({
                'success': False,
                'error': 'sede_id no es válido'
            }), 400

        sede = db.session.get(
            Sede,
            sede_id
        )

        if not sede:
            return jsonify({
                'success': False,
                'error': 'Sede no encontrada'
            }), 404

        if not sede.activo:
            return jsonify({
                'success': False,
                'error': 'La sede está inactiva'
            }), 400

        nombre = (
            data.get(
                'paciente_nombre'
            )
            or data.get(
                'nombre_paciente'
            )
        )

        if not nombre:
            return jsonify({
                'success': False,
                'error': (
                    'El nombre del paciente '
                    'es requerido'
                )
            }), 400

        tipo_llegada = (
            data.get(
                'tipo',
                data.get(
                    'tipo_llegada',
                    'SIN_CITA'
                )
            )
        )

        tipo_llegada = (
            str(
                tipo_llegada
            )
            .strip()
            .upper()
        )

        if tipo_llegada not in (
            'CITA',
            'SIN_CITA'
        ):
            return jsonify({
                'success': False,
                'error': (
                    'tipo_llegada debe ser '
                    'CITA o SIN_CITA'
                )
            }), 400

        servicio_id = data.get(
            'servicio_id'
        )


        doctor_id = data.get(
            'doctor_id'
        )

        servicio = None
        doctor = None

        if servicio_id:
            try:
                servicio_id = int(
                    servicio_id
                )
            except (
                TypeError,
                ValueError
            ):
                return jsonify({
                    'success': False,
                    'error': (
                        'servicio_id '
                        'no es válido'
                    )
                }), 400

            servicio = db.session.get(
                Servicio,
                servicio_id
            )

            if not servicio:
                return jsonify({
                    'success': False,
                    'error': (
                        'Servicio no encontrado'
                    )
                }), 404

        if doctor_id:
            try:
                doctor_id = int(
                    doctor_id
                )
            except (
                TypeError,
                ValueError
            ):
                return jsonify({
                    'success': False,
                    'error': (
                        'doctor_id '
                        'no es válido'
                    )
                }), 400

            doctor = db.session.get(
                Doctor,
                doctor_id
            )

            if not doctor:
                return jsonify({
                    'success': False,
                    'error': (
                        'Doctor no encontrado'
                    )
                }), 404

        atencion = Atencion(
            folio=generar_temporal(),

            sede_id=sede.id,

            nombre_paciente=(
                nombre.strip()
            ),

            tipo_llegada=(
                tipo_llegada
            ),

            afiliado_al_llegar=bool(
                data.get(
                    'afiliado',
                    False
                )
            ),

            servicio_inicial_id=(
                servicio.id
                if servicio
                else None
            ),

            doctor_solicitado_id=(
                doctor.id
                if doctor
                else None
            ),

            estado='ACTIVA',

            observaciones=(
                data.get(
                    'observaciones'
                )
            ),

            creado_por=current_user.usuario
        )

        db.session.add(
            atencion
        )

        db.session.flush()

        atencion.folio = (
            f'TV-{atencion.id:06d}'
        )

        historial = (
            HistorialTurno(
                atencion_id=(
                    atencion.id
                ),

                accion=(
                    'ATENCION_CREADA'
                ),

                estado_nuevo='ACTIVA',

                motivo=(
                    'Ingreso del paciente '
                    'al sistema'
                ),

                usuario=current_user.usuario
            )
        )

        db.session.add(
            historial
        )

        db.session.commit()

        return jsonify({
            'success': True,

            'message': (
                f'Atención '
                f'{atencion.folio} '
                f'creada'
            ),

            'atencion': (
                serializar_atencion(
                    atencion
                )
            ),

            'turno': (
                serializar_atencion(
                    atencion
                )
            )
        }), 201

    except Exception as e:
        db.session.rollback()

        return jsonify({
            'success': False,
            'error': str(e)
        }), 500

@bp.route(
    '/turnos/<int:turno_id>/solicitudes-area',
    methods=['POST']
)
@login_required
def crear_solicitud_area(turno_id):

    # Autorización por permiso y área aplicada en el control central.

    try:
        # =============================================
        # 1. BUSCAR TURNO ACTUAL
        # =============================================

        turno = db.session.get(
            TurnoArea,
            turno_id
        )

        if not turno:
            return jsonify({
                'success': False,
                'error': 'Turno no encontrado'
            }), 404

        if turno.estado == 'FINALIZADO':
            return jsonify({
                'success': False,
                'error': (
                    'No se puede crear una solicitud '
                    'desde un turno finalizado'
                )
            }), 409

        # =============================================
        # 2. VALIDAR ATENCIÓN
        # =============================================

        atencion = turno.atencion

        if not atencion:
            return jsonify({
                'success': False,
                'error': (
                    'La atención asociada '
                    'no fue encontrada'
                )
            }), 404

        if atencion.estado == 'FINALIZADA':
            return jsonify({
                'success': False,
                'error': (
                    'La atención ya está finalizada'
                )
            }), 409

        if not atencion.sede_id:
            return jsonify({
                'success': False,
                'error': (
                    'La atención no tiene '
                    'una sede asignada'
                )
            }), 409

        # Validar que el operador pertenece a la sede de la atención.
        if current_user.sede_id != atencion.sede_id:
            return jsonify({
                'success': False,
                'error': 'No tiene permiso para operar en esta sede'
            }), 403

        # =============================================
        # 3. LEER JSON
        # =============================================

        data = request.get_json(silent=True)

        if not isinstance(data, dict):
            return jsonify({
                'success': False,
                'error': 'Se requiere un objeto JSON válido'
            }), 400

        # =============================================
        # 4. ÁREA DESTINO
        # =============================================

        area_destino_id = data.get(
            'area_destino_id'
        )

        if area_destino_id is None:
            return jsonify({
                'success': False,
                'error': (
                    'area_destino_id es requerido'
                )
            }), 400

        try:
            area_destino_id = int(
                area_destino_id
            )

        except (TypeError, ValueError):
            return jsonify({
                'success': False,
                'error': (
                    'area_destino_id no es válido'
                )
            }), 400

        # =============================================
        # 5. PRIORIDAD
        # =============================================

        prioridad = str(
            data.get('prioridad')
            or 'NORMAL'
        ).strip().upper()

        if not prioridad:
            prioridad = 'NORMAL'

        if len(prioridad) > 30:
            return jsonify({
                'success': False,
                'error': (
                    'prioridad no puede superar '
                    '30 caracteres'
                )
            }), 400

        # =============================================
        # 6. RETORNO
        # =============================================

        tipo_retorno = str(
            data.get('tipo_retorno')
            or 'NINGUNO'
        ).strip().upper()

        if tipo_retorno not in (
            'NINGUNO',
            'OPCIONAL'
        ):
            return jsonify({
                'success': False,
                'error': (
                    'tipo_retorno debe ser '
                    'NINGUNO u OPCIONAL'
                )
            }), 400

        # =============================================
        # 7. MOTIVO
        # =============================================

        motivo = str(
            data.get('motivo')
            or ''
        ).strip()

        # =============================================
        # 8. USUARIO
        # =============================================

        # Nunca confiar en el nombre de usuario enviado por JSON.
        usuario = current_user.usuario

               # =============================================
        # 9. SERVICIOS SOLICITADOS
        #
        # Es opcional para conservar compatibilidad
        # con solicitudes de área que no representen
        # servicios específicos.
        # =============================================

        servicio_ids_raw = data.get(
            'servicio_ids',
            []
        )

        if servicio_ids_raw is None:
            servicio_ids_raw = []

        if not isinstance(
            servicio_ids_raw,
            list
        ):
            return jsonify({
                'success': False,
                'error': (
                    'servicio_ids debe ser '
                    'una lista'
                )
            }), 400

        servicio_ids = []

        for valor in servicio_ids_raw:

            if isinstance(valor, bool):
                return jsonify({
                    'success': False,
                    'error': (
                        'Todos los elementos de '
                        'servicio_ids deben ser '
                        'identificadores válidos'
                    )
                }), 400

            try:
                servicio_id = int(
                    valor
                )

            except (
                TypeError,
                ValueError
            ):
                return jsonify({
                    'success': False,
                    'error': (
                        'Todos los elementos de '
                        'servicio_ids deben ser '
                        'identificadores válidos'
                    )
                }), 400

            if servicio_id <= 0:
                return jsonify({
                    'success': False,
                    'error': (
                        'Los identificadores de servicio '
                        'deben ser mayores a cero'
                    )
                }), 400

            # Evitar duplicados conservando el orden.
            if servicio_id not in servicio_ids:
                servicio_ids.append(
                    servicio_id
                )

        area_destino = db.session.get(
            Area,
            area_destino_id
        )

        if not area_destino:
            return jsonify({
                'success': False,
                'error': (
                    'Área destino no encontrada'
                )
            }), 404

        if not area_destino.activo:
            return jsonify({
                'success': False,
                'error': (
                    f'El área {area_destino.nombre} '
                    f'está inactiva'
                )
            }), 409

        if not area_disponible_en_sede(
            atencion.sede_id,
            area_destino.id
        ):
            return jsonify({
                'success': False,
                'error': (
                    f'El área {area_destino.nombre} '
                    f'no está disponible en esta sede'
                )
            }), 409

        if turno.area_id == area_destino.id:
            return jsonify({
                'success': False,
                'error': (
                    'El área destino no puede ser '
                    'la misma área del turno actual'
                )
            }), 409

                # =============================================
        # VALIDAR SERVICIOS SOLICITADOS
        #
        # Todos deben:
        # - existir y estar disponibles en la sede
        # - pertenecer al área destino de la solicitud
        #
        # Ejemplo:
        #
        # SolicitudArea -> GABINETE
        #   - Refracción      OK
        #   - Tonometría      OK
        #
        # No permitimos mezclar aquí un servicio
        # perteneciente a otra área.
        # =============================================

        configuraciones_servicios = []

        for servicio_id in servicio_ids:

            configuracion_servicio = (
                obtener_servicio_en_sede(
                    atencion.sede_id,
                    servicio_id
                )
            )

            if not configuracion_servicio:
                return jsonify({
                    'success': False,
                    'error': (
                        f'El servicio #{servicio_id} '
                        f'no está disponible '
                        f'en esta sede'
                    )
                }), 409

            servicio = (
                configuracion_servicio.servicio
            )

            if not servicio:
                return jsonify({
                    'success': False,
                    'error': (
                        f'El servicio #{servicio_id} '
                        f'no tiene una configuración válida'
                    )
                }), 409

            if servicio.area_id != area_destino.id:

                area_servicio = (
                    servicio.area.nombre
                    if servicio.area
                    else 'sin área'
                )

                return jsonify({
                    'success': False,
                    'error': (
                        f'El servicio {servicio.nombre} '
                        f'pertenece al área '
                        f'{area_servicio} y no a '
                        f'{area_destino.nombre}'
                    )
                }), 409

            configuraciones_servicios.append(
                configuracion_servicio
            )

        # =============================================
        # 10. EVITAR SOLICITUDES ACTIVAS DUPLICADAS
        # =============================================

        solicitud_existente = (
            SolicitudArea.query
            .filter(
                SolicitudArea.atencion_id
                == atencion.id,

                SolicitudArea.area_destino_id
                == area_destino.id,

                SolicitudArea.estado.in_([
                    'PENDIENTE',
                    'EN_PROCESO'
                ])
            )
            .order_by(
                SolicitudArea.id.desc()
            )
            .first()
        )

        if solicitud_existente:
            return jsonify({
                'success': False,

                'error': (
                    f'Ya existe una solicitud activa '
                    f'para {area_destino.nombre}'
                ),

                'solicitud': (
                    serializar_solicitud_area(
                        solicitud_existente
                    )
                )
            }), 409

        # =============================================
        # 11. CONFIGURAR RETORNO
        #
        # NINGUNO:
        #   no existe retorno asociado.
        #
        # OPCIONAL:
        #   podrá regresar posteriormente al área
        #   y doctor desde donde fue solicitado.
        #
        # IMPORTANTE:
        # Aquí NO se crea todavía otro TurnoArea.
        # Solo guardamos la intención de retorno.
        # =============================================

        area_retorno_id = None
        doctor_retorno_id = None
        estado_retorno = 'NO_APLICA'

        if tipo_retorno == 'OPCIONAL':

            # -----------------------------------------
            # Regresa al área donde se originó
            # la solicitud.
            # -----------------------------------------

            area_retorno_id = turno.area_id

            # -----------------------------------------
            # Por ahora el retorno siempre es
            # con el mismo doctor.
            # -----------------------------------------

            if not turno.doctor_id:
                return jsonify({
                    'success': False,

                    'error': (
                        'No se puede configurar retorno '
                        'opcional porque el turno actual '
                        'no tiene un doctor asignado'
                    )
                }), 409

            doctor_retorno_id = (
                turno.doctor_id
            )

            estado_retorno = 'PENDIENTE'

        # =============================================
        # 12. CREAR SOLICITUD
        #
        # NO se toca el TurnoArea actual.
        # El paciente permanece donde está.
        # =============================================

        solicitud = SolicitudArea(
            atencion_id=atencion.id,

            area_origen_id=turno.area_id,

            area_destino_id=(
                area_destino.id
            ),

            estado='PENDIENTE',

            prioridad=prioridad,

            motivo=(
                motivo
                or None
            ),

            creado_por=usuario,

            # -----------------------------------------
            # RETORNO
            # -----------------------------------------

            tipo_retorno=tipo_retorno,

            estado_retorno=(
                estado_retorno
            ),

            area_retorno_id=(
                area_retorno_id
            ),

            doctor_retorno_id=(
                doctor_retorno_id
            )
        )

        db.session.add(
            solicitud
        )

        # Necesitamos el ID antes del commit
        # para poder usarlo en trazabilidad.
        db.session.flush()

                # =============================================
        # CREAR SERVICIOS DE LA SOLICITUD
        #
        # Una SolicitudArea puede agrupar varios
        # AtencionServicio.
        # =============================================

        ultimo_servicio = (
            AtencionServicio.query
            .filter(
                AtencionServicio.atencion_id
                == atencion.id,

                AtencionServicio.orden.isnot(None)
            )
            .order_by(
                AtencionServicio.orden.desc(),
                AtencionServicio.id.desc()
            )
            .first()
        )

        siguiente_orden = (
            (ultimo_servicio.orden or 0) + 1
            if ultimo_servicio
            else 1
        )

        servicios_creados = []

        for configuracion_servicio in (
            configuraciones_servicios
        ):

            servicio = (
                configuracion_servicio.servicio
            )

            atencion_servicio = AtencionServicio(
                atencion_id=atencion.id,

                servicio_id=servicio.id,

                solicitud_area_id=solicitud.id,

                origen=(
                    turno.area.codigo
                    if turno.area
                    else 'SISTEMA'
                ),

                estado='PENDIENTE',

                modalidad=(
                    configuracion_servicio.modalidad
                    or 'INTERNO'
                ),

                requiere_pago=(
                    bool(servicio.requiere_pago)
                ),

                pagado=False,

                orden=siguiente_orden
            )

            db.session.add(
                atencion_servicio
            )

            servicios_creados.append(
                atencion_servicio
            )

            siguiente_orden += 1

        # Generamos los IDs antes de continuar.
        if servicios_creados:
            db.session.flush()

        # =============================================
        # 13. TRAZABILIDAD
        # =============================================

        historial = HistorialTurno(
            turno_area_id=turno.id,

            atencion_id=atencion.id,

            accion='SOLICITUD_AREA_CREADA',

            estado_anterior=turno.estado,

            estado_nuevo=turno.estado,

            motivo=(
                motivo
                or (
                    f'Solicitud creada para '
                    f'{area_destino.nombre}'
                )
            ),

            usuario=usuario
        )

        db.session.add(
            historial
        )

        # =============================================
        # 14. NOTIFICACIÓN AUTOMÁTICA A RECEPCIÓN / CAJA
        # =============================================
        # Solo para solicitudes originadas en CONSULTA.
        # No mueve turnos ni confirma pagos.
        # La notificación y la solicitud se guardan juntas.

        if turno.area and turno.area.codigo == 'CONSULTA':
            area_caja = Area.query.filter_by(
                codigo='CAJA',
                activo=True
            ).first()

            if area_caja is None or not area_disponible_en_sede(
                atencion.sede_id,
                area_caja.id if area_caja else -1
            ):
                db.session.rollback()
                return jsonify({
                    'success': False,
                    'error': (
                        'Recepción / Caja no está habilitada '
                        'en esta sede; no se creó la solicitud'
                    )
                }), 409

            # Las prioridades de las solicitudes pueden tener
            # un catálogo diferente al de las notificaciones.
            prioridad_notificacion = (
                prioridad if prioridad in ('NORMAL', 'ALTA', 'URGENTE')
                else 'NORMAL'
            )

            db.session.add(Notificacion(
                sede_id=atencion.sede_id,
                area_origen_id=turno.area_id,
                area_destino_id=area_caja.id,
                operador_origen_id=current_user.id,
                atencion_id=atencion.id,
                tipo='SOLICITUD_AREA_CREADA',
                titulo='Nueva solicitud médica',
                mensaje=(
                    'Consulta Médica registró una solicitud '
                    'pendiente de revisión en Recepción / Caja.'
                ),
                prioridad=prioridad_notificacion,
                referencia_tipo='SOLICITUD_AREA',
                referencia_id=solicitud.id,
                activo=True
            ))

        # =============================================
        # 15. GUARDAR LA TRANSACCIÓN
        # =============================================

        db.session.commit()

        # =============================================
        # 16. RESPUESTA
        # =============================================

        return jsonify({
            'success': True,

            'message': (
                f'Solicitud creada para '
                f'{area_destino.nombre}'
            ),

            'solicitud': (
                serializar_solicitud_area(
                    solicitud
                )
            ),

            'turno_actual': (
                serializar_turno_area(
                    turno
                )
            )
        }), 201

    except Exception as e:
        db.session.rollback()

        return jsonify({
            'success': False,
            'error': str(e)
        }), 500



# =====================================================
# MOVER / DERIVAR A OTRA ÁREA
# =====================================================

@bp.route(
    '/turnos/<int:turno_id>/mover',
    methods=['POST']
)
def mover_turno(turno_id):
    try:
        # =============================================
        # 1. BUSCAR TURNO ACTUAL
        # =============================================

        turno_actual = db.session.get(
            TurnoArea,
            turno_id
        )

        if not turno_actual:
            return jsonify({
                'success': False,
                'error': (
                    'Turno de área '
                    'no encontrado'
                )
            }), 404

        if turno_actual.estado == 'FINALIZADO':
            return jsonify({
                'success': False,
                'error': 'El turno ya está finalizado'
            }), 400

        # =============================================
        # 2. LEER DATOS
        # =============================================

        data = request.get_json(
            silent=True
        ) or {}

        area_destino_id = data.get('area_id')

        if not area_destino_id:
            return jsonify({
                'success': False,
                'error': 'area_id es requerido'
            }), 400

        try:
            area_destino_id = int(area_destino_id)
        except (TypeError, ValueError):
            return jsonify({
                'success': False,
                'error': 'area_id no es válido'
            }), 400

        # =============================================
        # 3. VALIDAR ÁREA DESTINO
        # =============================================

        area_destino = db.session.get(
            Area,
            area_destino_id
        )

        if not area_destino:
            return jsonify({
                'success': False,
                'error': 'Área destino no encontrada'
            }), 404

        # =============================================
        # 4. OBTENER ATENCIÓN Y SEDE
        # =============================================

        atencion = turno_actual.atencion

        if not atencion:
            return jsonify({
                'success': False,
                'error': (
                    'La atención asociada al turno '
                    'no fue encontrada'
                )
            }), 404

        if not atencion.sede_id:
            return jsonify({
                'success': False,
                'error': 'La atención no tiene una sede asignada'
            }), 409

        # =============================================
        # 5. VALIDAR ÁREA DESTINO EN LA SEDE
        # =============================================

        if not area_disponible_en_sede(
            atencion.sede_id,
            area_destino.id
        ):
            sede = db.session.get(
                Sede,
                atencion.sede_id
            )

            nombre_sede = (
                sede.nombre
                if sede
                else f'ID {atencion.sede_id}'
            )

            return jsonify({
                'success': False,
                'error': (
                    f'El área {area_destino.nombre} '
                    f'no está disponible en la sede '
                    f'{nombre_sede}'
                )
            }), 409

                # =============================================
        # 6. VALIDAR SERVICIO OPCIONAL
        # =============================================

        servicio_id = data.get(
            'servicio_id'
        )

        servicio = None
        configuracion_servicio = None

        if servicio_id:
            try:
                servicio_id = int(
                    servicio_id
                )

            except (
                TypeError,
                ValueError
            ):
                return jsonify({
                    'success': False,
                    'error': (
                        'servicio_id no es válido'
                    )
                }), 400

            servicio = db.session.get(
                Servicio,
                servicio_id
            )

            if not servicio:
                return jsonify({
                    'success': False,
                    'error': (
                        'Servicio no encontrado'
                    )
                }), 404

            # El servicio debe pertenecer al área
            # a la que estamos intentando enviar
            # al paciente.
            if servicio.area_id != area_destino.id:
                return jsonify({
                    'success': False,
                    'error': (
                        f'El servicio {servicio.nombre} '
                        f'no pertenece al área '
                        f'{area_destino.nombre}'
                    )
                }), 400

            # Validar disponibilidad completa:
            # Servicio global
            # + Área global
            # + Área en sede
            # + Servicio en sede
            configuracion_servicio = (
                obtener_servicio_en_sede(
                    atencion.sede_id,
                    servicio.id
                )
            )

            if not configuracion_servicio:
                sede = db.session.get(
                    Sede,
                    atencion.sede_id
                )

                nombre_sede = (
                    sede.nombre
                    if sede
                    else f'ID {atencion.sede_id}'
                )

                return jsonify({
                    'success': False,
                    'error': (
                        f'El servicio {servicio.nombre} '
                        f'no está disponible en la sede '
                        f'{nombre_sede}'
                    )
                }), 409

            # Un servicio EXTERNO sí está disponible,
            # pero NO debe generar una cola interna.
            if (
                configuracion_servicio.modalidad
                == 'EXTERNO'
            ):
                sede = db.session.get(
                    Sede,
                    atencion.sede_id
                )

                nombre_sede = (
                    sede.nombre
                    if sede
                    else f'ID {atencion.sede_id}'
                )

                return jsonify({
                    'success': False,
                    'error': (
                        f'El servicio {servicio.nombre} '
                        f'es EXTERNO en la sede '
                        f'{nombre_sede} y no puede '
                        f'generar un turno interno en '
                        f'{area_destino.nombre}'
                    ),
                    'modalidad': 'EXTERNO',
                    'servicio_id': servicio.id
                }), 409
        # =============================================
        # 7. VALIDAR DOCTOR OPCIONAL
        # =============================================

        doctor_id = data.get('doctor_id')

        if doctor_id:
            try:
                doctor_id = int(doctor_id)
            except (TypeError, ValueError):
                return jsonify({
                    'success': False,
                    'error': 'doctor_id no es válido'
                }), 400

            doctor = db.session.get(
                Doctor,
                doctor_id
            )

            if not doctor:
                return jsonify({
                    'success': False,
                    'error': 'Doctor no encontrado'
                }), 404

        # =============================================
        # 8. MOVER TURNO USANDO EL CORE
        # =============================================

        usuario = current_user.usuario

        nuevo_turno = mover_turno_a_area(
            turno_actual=turno_actual,
            area_destino=area_destino,
            servicio_id=servicio_id,
            doctor_id=doctor_id,
            tipo_prioridad=data.get(
                'tipo_prioridad'
            ),
            motivo_salida=data.get(
                'motivo'
            ),
            motivo_entrada=(
                f'Derivado a '
                f'{area_destino.nombre}'
            ),
            usuario=usuario
        )

        # =============================================
        # 9. GUARDAR
        # =============================================

        db.session.commit()

        return jsonify({
            'success': True,
            'message': (
                f'Paciente enviado a {area_destino.nombre}'
            ),
            'turno': serializar_turno_area(nuevo_turno)
        })

    except Exception as e:
        db.session.rollback()

        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


# =====================================================
# T2.01B — EMISIÓN ANÓNIMA (PILOTO AUTENTICADO)
# =====================================================
@bp.route('/turnos/anonimos', methods=['POST'])
def emitir_turno_anonimo():
    if not current_app.config.get('TURNERO_EMISION_ANONIMA', False):
        return jsonify({'success': False, 'error': 'Emisión anónima no habilitada'}), 404

    from app.emision_anonima import (
        EmitirError, emitir_visita, validar_peticion
    )
    try:
        datos = validar_peticion(request.get_json(silent=True))
        respuesta, repetido = emitir_visita(
            datos, current_user.usuario,
            obtener_servicio_en_sede=obtener_servicio_en_sede,
            resolver_recorrido_area_sede=resolver_recorrido_area_sede,
            area_disponible_en_sede=area_disponible_en_sede,
            preparar_asignacion_recorrido=preparar_asignacion_recorrido,
        )
        db.session.commit()
        return jsonify(success=True, repetido=repetido, **respuesta), 200 if repetido else 201
    except EmitirError as error:
        db.session.rollback()
        return jsonify(success=False, error=str(error)), error.status
    except Exception:
        db.session.rollback()
        current_app.logger.error('Error interno al emitir turno anónimo')
        return jsonify(success=False, error='No se pudo emitir el turno'), 500


@bp.route('/turnos/anonimos/opciones', methods=['GET'])
def opciones_emision_anonima():
    if not current_app.config.get('TURNERO_EMISION_ANONIMA', False):
        return jsonify(success=False, error='Emisión anónima no habilitada'), 404
    from app.emision_anonima import EmitirError, resolver_area_inicio
    sede_id = int(request.args['sede_id'])
    candidatos = ServicioSede.query.filter_by(
        sede_id=sede_id, disponible=True, modalidad='INTERNO'
    ).order_by(ServicioSede.servicio_id).all()
    resultado = []
    for candidato in candidatos:
        config = obtener_servicio_en_sede(sede_id, candidato.servicio_id)
        if config is None:
            continue
        try:
            asignacion = preparar_asignacion_recorrido(sede_id, config.servicio_id)
            area_id = resolver_area_inicio(config, asignacion, resolver_recorrido_area_sede, sede_id)
            if current_app.config.get('TURNERO_OPERACION_ANONIMA'):
                from app.planes_anonimos import construir_plan
                ruta = construir_plan(config, asignacion, resolver_recorrido_area_sede, sede_id)
                if (ruta[0] != area_id or any(not area_disponible_en_sede(sede_id, a) or
                                             not db.session.get(Area, a).genera_cola for a in ruta)):
                    continue
        except (EmitirError, ValueError):
            continue
        area = db.session.get(Area, area_id)
        if area is None or not area.genera_cola or not area_disponible_en_sede(sede_id, area_id):
            continue
        resultado.append({'servicio_id': config.servicio_id, 'servicio': config.servicio.nombre,
                          'area_id': area.id, 'area': area.nombre})
    resultado.sort(key=lambda item: (item['servicio'].casefold(), item['servicio_id']))
    return jsonify(success=True, opciones=resultado)


@bp.route('/turnos/anonimos/cola', methods=['GET'])
def cola_anonima_caja():
    if not current_app.config.get('TURNERO_EMISION_ANONIMA', False):
        return jsonify(success=False, error='Emisión anónima no habilitada'), 404
    sede_id = int(request.args['sede_id'])
    turnos = (TurnoArea.query.join(Atencion, TurnoArea.atencion_id == Atencion.id)
              .join(Area, TurnoArea.area_id == Area.id)
              .filter(Atencion.sede_id == sede_id, Atencion.fecha_turno.isnot(None),
                      Atencion.consecutivo_turno.isnot(None), Area.codigo == 'CAJA',
                      TurnoArea.estado.in_(('ESPERA', 'LLAMADO', 'EN_ATENCION', 'PAUSADO')))
              .order_by(TurnoArea.prioridad_manual.desc(),
                        TurnoArea.fecha_entrada_cola.asc(), TurnoArea.id.asc()).all())
    permisos = {accion: verificar_permiso('turnos_' + accion)
                for accion in ('llamar', 'iniciar', 'omitir')}
    acciones_por_estado = {'ESPERA': ('llamar',), 'LLAMADO': ('iniciar', 'omitir')}
    return jsonify(success=True, turnos=[
        {'id': turno.id, 'numero_publico': turno.atencion.numero_publico,
         'fecha_turno': turno.atencion.fecha_turno.isoformat(), 'estado': turno.estado,
         'acciones': [accion for accion in acciones_por_estado.get(turno.estado, ())
                      if permisos[accion]]}
        for turno in turnos
    ])
