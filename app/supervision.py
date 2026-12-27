"""Indicadores de cohortes anónimas con alcance de sede/áreas."""
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from flask import Blueprint, current_app, jsonify, render_template, request
from flask_login import current_user
from sqlalchemy import func, case, exists
from app import db
from app.models import Area, Atencion, TurnoArea, Sede, SedeArea, OperadorArea, PantallaTurnero, PantallaTurneroArea
from app.permisos import verificar_permiso
from app.operacion import habilitada

bp=Blueprint("supervision",__name__)


def admin_global():
    return current_user.rol=="ADMIN" and verificar_permiso("admin_acceder")


@bp.before_request
def proteger():
    if not habilitada():return jsonify(success=False,error="Supervisión no habilitada"),404
    if not current_user.is_authenticated:return jsonify(success=False,error="Debe iniciar sesión"),401
    if not (admin_global() or verificar_permiso("supervision_ver")):
        return jsonify(success=False,error="Sin permiso de supervisión"),403


@bp.after_request
def no_cache(r):
    r.headers["Cache-Control"]="no-store";return r


def alcance():
    sedes=Sede.query.order_by(Sede.nombre).all() if admin_global() else Sede.query.filter_by(
        id=current_user.sede_id,activo=True).all()
    if not sedes:raise ValueError("Sin sedes autorizadas")
    sid=request.args.get("sede_id",type=int) if "sede_id" in request.args else (
        current_user.sede_id if current_user.sede_id in {s.id for s in sedes} else sedes[0].id)
    if sid not in {s.id for s in sedes}:raise PermissionError("Sede no autorizada")
    q=Area.query.join(SedeArea,SedeArea.area_id==Area.id).filter(SedeArea.sede_id==sid)
    if not admin_global():
        q=q.join(OperadorArea,(OperadorArea.area_id==Area.id)&(OperadorArea.sede_id==SedeArea.sede_id)).filter(
            OperadorArea.operador_id==current_user.id,OperadorArea.activo.is_(True),
            SedeArea.activo.is_(True),Area.activo.is_(True))
    areas=q.order_by(Area.nombre).all()
    aid=request.args.get("area_id",type=int) if "area_id" in request.args else None
    if "area_id" in request.args and aid not in {a.id for a in areas}:raise PermissionError("Área no autorizada")
    if not admin_global() and not areas:raise PermissionError("Sin áreas autorizadas")
    return sedes,sid,areas,aid


@bp.get("/supervision")
def pagina():
    try:sedes,sid,areas,_=alcance()
    except (ValueError,PermissionError):return jsonify(success=False,error="No hay alcance autorizado"),403
    return render_template("supervision.html",sedes=sedes,sid=sid,areas=areas,
        nombre_sede=next(s.nombre for s in sedes if s.id==sid),nombre_operador=current_user.nombre)


@bp.get("/api/supervision/indicadores")
def indicadores():
    try:
        sedes,sid,areas,aid=alcance()
        hoy=datetime.now(ZoneInfo("America/Mexico_City")).date()
        desde=date.fromisoformat(request.args.get("desde",hoy.isoformat()))
        hasta=date.fromisoformat(request.args.get("hasta",hoy.isoformat()))
        if desde>hasta or hasta>hoy or (hasta-desde).days>=93:raise ValueError("Rango máximo de 93 días hasta hoy")
    except PermissionError as e:return jsonify(success=False,error=str(e)),403
    except ValueError as e:return jsonify(success=False,error=str(e)),400
    ids=[aid] if aid is not None else [a.id for a in areas]
    filtros=[Atencion.sede_id==sid,Atencion.fecha_turno.between(desde,hasta),
             Atencion.consecutivo_turno.isnot(None),Atencion.paciente_id.is_(None),Atencion.cita_id.is_(None)]
    # Cohorte por fecha de emisión, no por fecha de movimiento. Un filtro por
    # área refleja visitas que han pasado por ella, no "emisiones" en esa área.
    todos=admin_global() and aid is None
    filtro_visita=filtros if todos else filtros+[exists().where(
        TurnoArea.atencion_id==Atencion.id,TurnoArea.area_id.in_(ids))]
    estados=dict(db.session.query(Atencion.estado,func.count(Atencion.id)).filter(
        *filtro_visita).group_by(Atencion.estado).all())
    espera=func.extract("epoch",TurnoArea.fecha_inicio-TurnoArea.fecha_entrada_cola)/60
    duracion=func.extract("epoch",TurnoArea.fecha_fin-TurnoArea.fecha_inicio)/60
    activos=("ESPERA","LLAMADO","EN_ATENCION","PAUSADO")
    campos=[func.sum(case((TurnoArea.estado==x,1),else_=0)) for x in activos+("FINALIZADO",)]
    filas=(db.session.query(TurnoArea.area_id,Area.nombre,*campos,
        func.coalesce(func.sum(TurnoArea.veces_omitido),0),
        func.avg(case((espera>=0,espera),else_=None)),
        func.avg(case(((TurnoArea.estado=="FINALIZADO")&(duracion>=0),duracion),else_=None)))
        .join(Atencion,Atencion.id==TurnoArea.atencion_id).join(Area,Area.id==TurnoArea.area_id)
        .filter(*filtros,*([] if todos else [TurnoArea.area_id.in_(ids)]))
        .group_by(TurnoArea.area_id,Area.nombre).order_by(Area.nombre).all())
    def num(x):return round(float(x),1) if x is not None else None
    por_area=[dict(id=r[0],area=r[1],espera=int(r[2] or 0),llamados=int(r[3] or 0),
        atencion=int(r[4] or 0),pausados=int(r[5] or 0),finalizados=int(r[6] or 0),
        omisiones=int(r[7] or 0),espera_media=num(r[8]),atencion_media=num(r[9])) for r in filas]
    tvs=[]
    if current_app.config.get("TURNERO_PANTALLAS"):
        pantallas=PantallaTurnero.query.filter_by(sede_id=sid).all()
        for p in pantallas:
            asignadas={x.area_id for x in PantallaTurneroArea.query.filter_by(pantalla_id=p.id).all()}
            if not admin_global() and (not asignadas or not asignadas.issubset(set(ids))):continue
            if admin_global() and aid and aid not in asignadas:continue
            estado="Inactiva" if not p.activo or not next(s.activo for s in sedes if s.id==sid) else "Sin vincular" if not p.credencial_hash else (
                "En línea" if p.visto_utc and datetime.utcnow()-p.visto_utc<timedelta(seconds=65) else "Sin contacto")
            tvs.append({"nombre":p.nombre,"estado":estado})
    return jsonify(success=True,areas=[{"id":a.id,"nombre":a.nombre} for a in areas],desde=desde.isoformat(),
        hasta=hasta.isoformat(),visitas=sum(estados.values()),finalizadas=estados.get("FINALIZADA",0),
        activas=estados.get("ACTIVA",0),por_area=por_area,pantallas=tvs,
        criterio="Visitas emitidas en el periodo; área = visitas que pasaron por ella. Duración incluye pausas.")
