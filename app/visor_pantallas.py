"""Feed de sólo lectura con identidad de dispositivo, no de operador."""
import hashlib
import hmac
import re
import secrets
from datetime import datetime, timedelta, time, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from flask import Blueprint, abort, current_app, jsonify, render_template, request, session, url_for
from sqlalchemy import func, text

from app import db
from app.models import Area, EventoLlamado, PantallaTurnero, PantallaTurneroArea, Sede, SedeArea, Consultorio

bp = Blueprint("visor_pantallas", __name__)
ZONA = ZoneInfo("America/Mexico_City")
BATCH = 100


def habilitado():
    cfg = current_app.config
    return all(cfg.get(k, False) for k in ("TURNERO_EMISION_ANONIMA", "TURNERO_EVENTOS_LLAMADO",
                                             "TURNERO_PANTALLAS", "TURNERO_VISOR")) and len(
        str(cfg.get("SECRET_KEY") or "")) >= 32


def digest(token):
    return hashlib.sha256(token.encode("ascii")).hexdigest()


def nueva_credencial():
    token = secrets.token_urlsafe(32)
    return token, digest(token)


@bp.before_request
def comprobar_flag():
    if not habilitado():
        abort(404)


@bp.after_request
def cabeceras(r):
    r.headers["Cache-Control"] = "no-store"
    r.headers["Referrer-Policy"] = "no-referrer"
    r.headers["X-Content-Type-Options"] = "nosniff"
    r.headers["X-Frame-Options"] = "DENY"
    return r


def pantalla_activa(p):
    return bool(p and p.activo and p.credencial_hash and
                db.session.get(Sede, p.sede_id) and db.session.get(Sede, p.sede_id).activo)


def pantalla_sesion():
    info = session.get("turnero_visor")
    if not isinstance(info, list) or len(info) != 2 or type(info[0]) is not int or not isinstance(info[1], str):
        return None
    p = db.session.get(PantallaTurnero, info[0])
    if not pantalla_activa(p) or not hmac.compare_digest(p.credencial_hash, info[1]):
        session.pop("turnero_visor", None)
        return None
    return p


def areas_pantalla(p):
    return (Area.query.join(SedeArea, SedeArea.area_id == Area.id)
            .join(PantallaTurneroArea, (PantallaTurneroArea.area_id == Area.id) &
                  (PantallaTurneroArea.sede_id == SedeArea.sede_id))
            .filter(PantallaTurneroArea.pantalla_id == p.id, SedeArea.sede_id == p.sede_id,
                    SedeArea.activo.is_(True), Area.activo.is_(True), Area.genera_cola.is_(True))
            .order_by(SedeArea.orden_visual, Area.nombre, Area.id).all())


def logo():
    nombre = current_app.config.get("TURNERO_LOGO_PANTALLA", "")
    if isinstance(nombre, str) and re.fullmatch(r"img/[A-Za-z0-9_-]+\.(png|jpg|jpeg|webp|svg)", nombre):
        if (Path(current_app.static_folder) / nombre).is_file():
            return url_for("static", filename=nombre)
    return None


@bp.get("/pantalla")
def pagina():
    # Shell accesible sin cuenta, no lleva datos de ninguna sede al no estar vinculado.
    return render_template("visor_pantalla.html", vinculada=pantalla_sesion() is not None)


@bp.post("/pantalla/vincular")
def vincular():
    datos = request.get_json(silent=True)
    token = datos.get("token") if isinstance(datos, dict) else None
    if not isinstance(token, str) or not re.fullmatch(r"[A-Za-z0-9_-]{43}", token):
        return jsonify(success=False, error="Código de vinculación inválido"), 400
    p = (PantallaTurnero.query.filter_by(credencial_hash=digest(token))
         .populate_existing().with_for_update().one_or_none())
    if not pantalla_activa(p) or not areas_pantalla(p):
        return jsonify(success=False, error="Vinculación rechazada"), 403
    # Consumo único: se sustituye el hash de enrolamiento por un identificador
    # aleatorio de sesión; el código original deja de funcionar.
    _, p.credencial_hash = nueva_credencial()
    p.visto_utc = None
    p.version += 1
    identidad = [p.id, p.credencial_hash]
    db.session.commit()
    session["turnero_visor"] = identidad
    return jsonify(success=True)


@bp.post("/pantalla/desvincular")
def desvincular():
    session.pop("turnero_visor", None)
    return jsonify(success=True)


def utc_iso(dt):
    return dt.replace(tzinfo=timezone.utc).isoformat() if dt else None


def serializar(e):
    return {"id": str(e.id), "area_id": e.area_id, "punto_id": e.punto_id,
            "turno": e.numero_publico, "fecha_turno": e.fecha_turno.isoformat(),
            "destino": e.destino, "llamado_utc": utc_iso(e.fecha_llamado)}


def inicio_local():
    hoy = datetime.now(ZONA).date()
    return hoy, datetime.combine(hoy, time.min, tzinfo=ZONA).astimezone(timezone.utc).replace(tzinfo=None)


@bp.get("/pantalla/feed")
def feed():
    # Snapshot coherente de configuración, marca de agua y eventos. READ COMMITTED
    # sería insuficiente si el administrador editara áreas entre ambas consultas.
    db.session.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"))
    p = pantalla_sesion()
    if p is None:
        return jsonify(success=False, error="Pantalla no vinculada o revocada"), 401
    areas = areas_pantalla(p)
    if not areas:
        return jsonify(success=False, error="Pantalla sin áreas habilitadas"), 403
    ids = [a.id for a in areas]
    hoy, inicio = inicio_local()
    puntos = Consultorio.query.filter(Consultorio.sede_id == p.sede_id,
                Consultorio.area_id.in_(ids), Consultorio.activo.is_(True)).order_by(Consultorio.id).all()
    puntos_por_area = {aid: [] for aid in ids}
    for punto in puntos:
        puntos_por_area[punto.area_id].append({"id": punto.id, "nombre": punto.nombre})
    firma_areas = [(a.id, a.nombre, puntos_por_area[a.id]) for a in areas]
    epoca = hashlib.sha256(repr((p.id,p.version,hoy,firma_areas)).encode()).hexdigest()[:24]
    filtros = (EventoLlamado.sede_id == p.sede_id, EventoLlamado.area_id.in_(ids),
               EventoLlamado.fecha_llamado >= inicio)
    maximo = db.session.query(func.max(EventoLlamado.id)).filter(*filtros).scalar() or 0
    raw = request.args.get("cursor", "")
    valido = bool(re.fullmatch(r"[0-9]{1,19}", raw))
    cursor = int(raw) if valido else 0
    reinicio = not valido or request.args.get("epoca") != epoca or cursor > maximo
    base = EventoLlamado.query.filter(*filtros, EventoLlamado.id <= maximo)
    snapshot = []
    if reinicio:
        ranking = (db.session.query(EventoLlamado.id.label("evento_id"),
                   func.row_number().over(
                       partition_by=(EventoLlamado.area_id, EventoLlamado.punto_id),
                       order_by=EventoLlamado.id.desc()).label("rn"))
                   .filter(*filtros, EventoLlamado.id <= maximo).subquery())
        snapshot = (EventoLlamado.query.join(ranking, ranking.c.evento_id == EventoLlamado.id)
                    .filter(ranking.c.rn <= 3).order_by(EventoLlamado.id.asc()).all())
        eventos = base.order_by(EventoLlamado.id.desc()).limit(12).all()[::-1]
        siguiente = maximo
        mas = False
    else:
        filas = base.filter(EventoLlamado.id > cursor).order_by(EventoLlamado.id.asc()).limit(BATCH + 1).all()
        mas = len(filas) > BATCH
        eventos = filas[:BATCH]
        siguiente = eventos[-1].id if mas else maximo
    ahora = datetime.utcnow()
    payload = dict(success=True, reinicio=reinicio, epoca=epoca, cursor=str(siguiente), mas=mas,
                   fecha=hoy.isoformat(), servidor_utc=utc_iso(ahora),
                   pantalla={"nombre": p.nombre, "sede": db.session.get(Sede, p.sede_id).nombre,
                             "distribucion": p.distribucion, "escala": p.escala, "voz": p.voz_activa,
                             "volumen": p.volumen, "velocidad": p.velocidad,
                             "repeticiones": p.repeticiones, "logo": logo()},
                   areas=[{"id": a.id, "nombre": a.nombre, "puntos": puntos_por_area[a.id]} for a in areas],
                   snapshot=[serializar(e) for e in snapshot], eventos=[serializar(e) for e in eventos])
    # Cierra el snapshot antes del heartbeat; no bloquear la entrega por una
    # actualización de telemetría. Se condiciona al hash y estado actuales.
    pid, cred = p.id, p.credencial_hash
    actualizar = not p.visto_utc or p.visto_utc < ahora - timedelta(seconds=30)
    db.session.rollback()
    if actualizar:
        try:
            db.session.query(PantallaTurnero).filter(
                PantallaTurnero.id == pid, PantallaTurnero.credencial_hash == cred,
                PantallaTurnero.activo.is_(True),
            ).update({PantallaTurnero.visto_utc: ahora}, synchronize_session=False)
            db.session.commit()
        except Exception:
            db.session.rollback()
            current_app.logger.warning("No se pudo actualizar presencia de pantalla")
    return jsonify(payload)
