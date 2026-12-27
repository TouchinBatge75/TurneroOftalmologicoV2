"""Operación anónima por área. Reutiliza las transiciones y núcleos históricos."""
from datetime import datetime, timezone
from uuid import UUID

from flask import Blueprint, current_app, jsonify, render_template, request, redirect, url_for
from flask_login import current_user
from sqlalchemy import func, text
from sqlalchemy.orm import selectinload

from app import db
from app.models import (Area, Atencion, TurnoArea, Sede, SedeArea, OperadorArea, HistorialTurno,
                        EventoLlamado, PlanTurnoAnonimo, Operador)
from app.permisos import verificar_permiso, verificar_area
from app.puntos_atencion import puntos_autorizados, elegir_punto
from app.planes_anonimos import plan_visita
from app.eventos_llamado import registrar_llamado
from app import pausas_core

bp=Blueprint("operacion",__name__)
ACTIVOS=("ESPERA","LLAMADO","EN_ATENCION","PAUSADO")
PERMISOS={"llamar":"turnos_llamar","rellamar":"turnos_llamar","iniciar":"turnos_iniciar",
          "omitir":"turnos_omitir","pausar":"turnos_pausar","reanudar":"turnos_reanudar",
          "avanzar":"turnos_mover","finalizar":"turnos_finalizar","asignar_medico":"turnos_mover"}


def habilitada():
    return all(current_app.config.get(x,False) for x in (
        "TURNERO_OPERACION_ANONIMA","TURNERO_EMISION_ANONIMA","TURNERO_EVENTOS_LLAMADO"))


def error(msg,estado=400):
    return jsonify(success=False,error=msg),estado


def areas_operador():
    if not current_user.is_authenticated or not verificar_permiso("turnos_ver"):
        return []
    sede_id=current_user.sede_id
    areas=(Area.query.join(OperadorArea,OperadorArea.area_id==Area.id)
           .join(SedeArea,(SedeArea.area_id==Area.id)&(SedeArea.sede_id==OperadorArea.sede_id))
           .join(Sede,Sede.id==SedeArea.sede_id)
           .filter(OperadorArea.operador_id==current_user.id,OperadorArea.sede_id==sede_id,
                   OperadorArea.activo.is_(True),SedeArea.activo.is_(True),Area.activo.is_(True),
                   Area.genera_cola.is_(True),Sede.activo.is_(True)).order_by(Area.nombre).all())
    if current_user.rol=="MEDICO":
        if not current_user.doctor_id or not current_user.doctor or not current_user.doctor.activo:
            return []
        areas=[a for a in areas if puntos_autorizados(current_user,a.id)]
    return areas


@bp.before_request
def proteger():
    if not habilitada():return error("Operación anónima no habilitada",404)
    if not current_user.is_authenticated:return error("Debe iniciar sesión",401)
    if not verificar_permiso("turnos_ver"):return error("Sin permiso para ver turnos",403)


@bp.after_request
def no_cache(r):
    r.headers["Cache-Control"]="no-store"
    return r


def base(area_ids):
    q=(TurnoArea.query.join(Atencion,Atencion.id==TurnoArea.atencion_id)
       .filter(Atencion.sede_id==current_user.sede_id,Atencion.fecha_turno.isnot(None),
               Atencion.consecutivo_turno.isnot(None),Atencion.paciente_id.is_(None),
               Atencion.cita_id.is_(None),TurnoArea.area_id.in_(area_ids)))
    if current_user.rol=="MEDICO":
        return q.filter(TurnoArea.doctor_id==current_user.doctor_id)
    return q.filter(TurnoArea.doctor_id.is_(None))


def serializar(t,ahora):
    def minutos(inicio,fin):
        return round(max(0,(fin-inicio).total_seconds())/60,1) if inicio and fin else None
    return {"id":t.id,"turno":t.atencion.numero_publico,"fecha_turno":t.atencion.fecha_turno.isoformat(),
            "estado":t.estado,"area_id":t.area_id,
            "espera_min":minutos(t.fecha_entrada_cola,t.fecha_inicio or (t.fecha_fin or ahora)),
            "atencion_min":minutos(t.fecha_inicio,t.fecha_fin or ahora),
            "omisiones":t.veces_omitido}


def doctores(area_id):
    from app.routes import _filas_doctores_habilitados
    vistos={}
    for d,p in _filas_doctores_habilitados(current_user.sede_id,area_id=area_id):
        vistos[d.id]={"id":d.id,"nombre":d.nombre}
    return list(vistos.values())


def permisos():
    return {a for a,p in PERMISOS.items() if verificar_permiso(p)}


def acciones(t,perms,medicos):
    if t.atencion.estado!="ACTIVA":return []
    estados={"ESPERA":["llamar"],"LLAMADO":["rellamar","iniciar","omitir"],
             "EN_ATENCION":["pausar","avanzar","finalizar"],"PAUSADO":["reanudar"]}
    disponibles=estados.get(t.estado,[])
    if t.estado=="ESPERA" and medicos and t.doctor_id is None:
        disponibles=["asignar_medico"]
    return [a for a in disponibles if a in perms]


@bp.get("/operacion")
def pagina():
    areas=areas_operador()
    if not areas:return error("No tiene áreas de atención autorizadas",403)
    return render_template("operacion.html",nombre_sede=current_user.sede.nombre,
        nombre_operador=current_user.nombre,medico=current_user.rol=="MEDICO",areas=areas,
        recepcion=verificar_permiso("recepcion_ver") and verificar_area(current_user,current_user.sede_id,"CAJA"),
        supervision=verificar_permiso("supervision_ver") or (current_user.rol=="ADMIN" and verificar_permiso("admin_acceder")))


@bp.get("/api/operacion/cola")
def cola():
    areas=areas_operador()
    if not areas:return error("No tiene áreas autorizadas",403)
    aid=request.args.get("area_id",type=int) if "area_id" in request.args else areas[0].id
    if aid not in {a.id for a in areas}:return error("Área no autorizada",403)
    q=base([aid]).filter(Atencion.estado=="ACTIVA",TurnoArea.estado.in_(ACTIVOS))
    conteos=dict(q.with_entities(TurnoArea.estado,func.count(TurnoArea.id)).group_by(TurnoArea.estado).all())
    filas=q.options(selectinload(TurnoArea.atencion)).order_by(
        TurnoArea.prioridad_manual.desc(),TurnoArea.fecha_entrada_cola,TurnoArea.id).limit(200).all()
    from app.visor_pantallas import inicio_local
    _,inicio=inicio_local()
    historicos=(base([aid]).filter(TurnoArea.estado.in_(("FINALIZADO","CANCELADO")),
                 TurnoArea.fecha_fin>=inicio).options(selectinload(TurnoArea.atencion))
                 .order_by(TurnoArea.fecha_fin.desc(),TurnoArea.id.desc()).limit(30).all())
    ahora=datetime.utcnow();perms=permisos();medicos=doctores(aid)
    return jsonify(success=True,areas=[{"id":a.id,"nombre":a.nombre} for a in areas],
        area_id=aid,conteos={k:conteos.get(k,0) for k in ACTIVOS},limite=200,
        turnos=[dict(serializar(t,ahora),acciones=acciones(t,perms,medicos)) for t in filas],
        puntos=[{"id":p.id,"nombre":p.nombre} for p in puntos_autorizados(current_user,aid)],
        medicos=medicos,historial=[serializar(t,ahora) for t in historicos])


def obtener(tid,bloquear=False):
    ids=[a.id for a in areas_operador()]
    t=base(ids).filter(TurnoArea.id==tid).first() if ids else None
    if t is None:return None
    if bloquear:
        # Orden común de bloqueo: visita -> turno -> evento por sede.
        a=Atencion.query.filter_by(id=t.atencion_id).populate_existing().with_for_update().one()
        t=TurnoArea.query.filter_by(id=tid).populate_existing().with_for_update().one()
        if (a.sede_id!=current_user.sede_id or not a.numero_publico or
            a.paciente_id is not None or a.cita_id is not None or t.area_id not in
            {x.id for x in areas_operador()} or
            (current_user.rol=="MEDICO" and t.doctor_id!=current_user.doctor_id) or
            (current_user.rol!="MEDICO" and t.doctor_id is not None)):
            return None
    return t


@bp.get("/api/operacion/turnos/<int:tid>")
def detalle(tid):
    from app import routes as motor
    t=obtener(tid)
    if not t:return error("Turno no autorizado o inexistente",404)
    info=serializar(t,datetime.utcnow());ruta=[];sig=None;problema=None
    medicos=doctores(t.area_id);perms=permisos()
    acts=acciones(t,perms,medicos)
    if t.atencion.estado=="ACTIVA":
        try:
            _,_,plan,pos,_,siguiente=plan_visita(t.atencion,motor)
            nombres={a.id:a.nombre for a in Area.query.filter(Area.id.in_(plan)).all()}
            ruta=[{"nombre":nombres.get(a,"Área"),"estado":"anterior" if i<pos else "actual" if i==pos else "pendiente"}
                  for i,a in enumerate(plan)]
            if siguiente:
                sig={"id":siguiente,"nombre":nombres.get(siguiente,"Área"),"medicos":doctores(siguiente)}
                acts=[a for a in acts if a!="finalizar"]
            else:acts=[a for a in acts if a!="avanzar"]
        except ValueError as e:
            problema=str(e);acts=[a for a in acts if a not in ("avanzar","finalizar")]
    hs=(HistorialTurno.query.filter_by(turno_area_id=t.id).order_by(HistorialTurno.id.desc()).limit(30).all())
    return jsonify(success=True,turno=info,acciones=acts,ruta=ruta,siguiente=sig,problema=problema,
        historial=[{"accion":h.accion,"estado":h.estado_nuevo,"fecha":h.fecha_hora.replace(tzinfo=timezone.utc).isoformat()} for h in hs],
        puntos=[{"id":p.id,"nombre":p.nombre} for p in puntos_autorizados(current_user,t.area_id)],
        medicos=medicos)


def elegir_medico(medicos,dato,area_id):
    if dato is not None and (type(dato) is not int or dato not in {m["id"] for m in medicos}):
        raise ValueError("Médico no autorizado en el área")
    if medicos and dato is None:
        if len(medicos)==1:dato=medicos[0]["id"]
        else:raise ValueError("Selecciona un médico con asignación activa")
    if dato is not None:
        area=db.session.get(Area,area_id)
        cuentas=Operador.query.filter_by(doctor_id=dato,sede_id=current_user.sede_id,rol="MEDICO",activo=True).all()
        if not area or not any(verificar_area(o,current_user.sede_id,area.codigo) and verificar_permiso("turnos_ver",o) for o in cuentas):
            raise ValueError("El médico no tiene una cuenta operativa autorizada en el área")
    return dato


@bp.post("/api/operacion/turnos/<int:tid>/accion")
def ejecutar(tid):
    from app import routes as motor
    from sqlalchemy.exc import IntegrityError
    datos=request.get_json(silent=True)
    if not isinstance(datos,dict) or set(datos)-{"accion","punto_id","doctor_id","clave"}:
        return error("Solicitud inválida; no se admiten datos personales")
    accion=datos.get("accion")
    if not isinstance(accion,str) or accion not in PERMISOS:return error("Acción inválida")
    # Rechaza parámetros fuera de la acción para evitar interpretaciones ambiguas.
    permitidos={"accion"}|({"punto_id"} if accion=="llamar" else
        {"punto_id","clave"} if accion=="rellamar" else {"doctor_id"} if accion in ("avanzar","asignar_medico") else set())
    if set(datos)-permitidos:return error("Parámetros no admitidos para esta acción")
    if not verificar_permiso(PERMISOS[accion]):return error("No tiene permiso para esta acción",403)
    try:
        t=obtener(tid,True)
        if not t:return error("Turno no autorizado o inexistente",404)
        usuario=current_user.usuario
        clave=None
        if accion=="rellamar":
            try:
                uid=UUID(datos.get("clave",""))
                if uid.version!=4 or str(uid)!=datos["clave"]:raise ValueError()
                clave=str(uid)
            except (ValueError,TypeError,AttributeError,KeyError):return error("Clave de llamado inválida")
            previo=EventoLlamado.query.filter_by(clave_rellamado=clave).first()
            if previo:
                if previo.turno_area_id!=tid or (datos.get("punto_id") is not None and previo.punto_id!=datos["punto_id"]):
                    return error("Clave utilizada para otro llamado",409)
                return jsonify(success=True,repetido=True)
        if accion in ("asignar_medico","avanzar"):
            db.session.execute(text("SELECT pg_advisory_xact_lock(731204, 1)"))
        medicos=doctores(t.area_id)
        if accion not in acciones(t,permisos(),medicos):return error("Acción no válida para el estado actual",409)
        if accion in ("llamar","rellamar"):
            punto=elegir_punto(current_user,t,datos.get("punto_id"))
            if accion=="llamar":
                motor.aplicar_accion_turno(t,"LLAMAR",usuario)
            else:
                t.fecha_llamado=datetime.utcnow()
                db.session.add(HistorialTurno(turno_area_id=t.id,atencion_id=t.atencion_id,
                    accion="TURNO_RELLAMADO",estado_anterior="LLAMADO",estado_nuevo="LLAMADO",usuario=usuario))
            registrar_llamado(db.session,t,punto=punto,clave=clave)
        elif accion in ("iniciar","omitir"):
            motor.aplicar_accion_turno(t,accion.upper(),usuario)
        elif accion=="pausar":
            pausas_core.pausar(t,usuario)
        elif accion=="reanudar":
            pausas_core.reanudar(t,usuario)
        elif accion=="asignar_medico":
            doctor=elegir_medico(medicos,datos.get("doctor_id"),t.area_id)
            if doctor is None:raise ValueError("No hay médico asignable")
            t.doctor_id=doctor
            db.session.add(HistorialTurno(turno_area_id=t.id,atencion_id=t.atencion_id,
                accion="MEDICO_ASIGNADO",estado_anterior=t.estado,estado_nuevo=t.estado,usuario=usuario))
        else:
            item,plan,ruta,pos,pasos,siguiente=plan_visita(t.atencion,motor)
            if not plan:db.session.add(PlanTurnoAnonimo(atencion_id=t.atencion_id,areas=ruta))
            if accion=="avanzar":
                if siguiente is None:raise ValueError("Último paso; finaliza el recorrido")
                area=db.session.get(Area,siguiente)
                if not area or not area.genera_cola:raise ValueError("El destino no tiene cola")
                doctor=elegir_medico(doctores(siguiente),datos.get("doctor_id"),siguiente)
                nuevo=motor.mover_turno_a_area(t,area,servicio_id=item.servicio_id if item.servicio.area_id==siguiente else None,
                    doctor_id=doctor,usuario=usuario)
                if pasos:item.paso_actual_id=pasos[pos+1].id
            else:
                if siguiente is not None:raise ValueError("Hay pasos pendientes")
                item.estado="COMPLETADO"
                motor.finalizar_atencion(t,usuario)
        db.session.commit()
        return jsonify(success=True)
    except ValueError as e:
        db.session.rollback();return error(str(e),409)
    except IntegrityError:
        db.session.rollback();return error("Conflicto de operación; actualiza la cola",409)
    except Exception:
        db.session.rollback();current_app.logger.error("Error de operación anónima");return error("No se pudo completar la operación",500)
