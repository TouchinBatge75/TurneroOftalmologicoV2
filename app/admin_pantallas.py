"""Gestión de pantallas: administrador general, sin acceso público ni audio."""
import re

from flask import Blueprint, abort, current_app, jsonify, redirect, render_template, request, url_for
from flask_login import current_user
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app import db
from app.models import Area, PantallaTurnero, PantallaTurneroArea, Sede, SedeArea, Consultorio, AsignacionDoctor
from app.permisos import verificar_permiso
from app.visor_pantallas import nueva_credencial, habilitado

bp = Blueprint("admin_pantallas", __name__)


@bp.before_request
def proteger():
    if not current_user.is_authenticated:
        return jsonify(error="Debe iniciar sesión"), 401
    if current_user.rol != "ADMIN" or not verificar_permiso("permisos_gestionar"):
        return jsonify(error="No tiene autorización para administrar pantallas"), 403
    if not current_app.config.get("TURNERO_PANTALLAS", False):
        abort(404)


@bp.after_request
def no_cache(respuesta):
    respuesta.headers["Cache-Control"] = "no-store"
    return respuesta


def areas_habilitadas(sede_id):
    return (Area.query.join(SedeArea, SedeArea.area_id == Area.id)
            .filter(SedeArea.sede_id == sede_id, SedeArea.activo.is_(True),
                    Area.activo.is_(True), Area.genera_cola.is_(True))
            .order_by(Area.nombre).all())


def ids_asignados(pantalla_id):
    return {a.area_id for a in PantallaTurneroArea.query.filter_by(pantalla_id=pantalla_id).all()}


def pagina(sede_id=None, editar_id=None, error=None, estado=200):
    # Mantener disponibles las sedes inactivas para visualizar y desactivar sus pantallas.
    sedes = Sede.query.order_by(Sede.nombre).all()
    sede = next((s for s in sedes if s.id == sede_id), None)
    if sede is None and sede_id is not None:
        abort(404)
    if sede is None:
        sede = next((s for s in sedes if s.id == current_user.sede_id), None) or (
            sedes[0] if sedes else None)
    pantallas = (PantallaTurnero.query.filter_by(sede_id=sede.id)
                 .order_by(PantallaTurnero.nombre).all()) if sede else []
    editar = next((p for p in pantallas if p.id == editar_id), None)
    if editar_id is not None and editar is None:
        abort(404)
    areas = areas_habilitadas(sede.id) if sede and sede.activo else []
    catalogo = {a.id: a.nombre for a in Area.query.all()}
    asignaciones = {p.id: ids_asignados(p.id) for p in pantallas}
    return render_template(
        "admin_pantallas.html", sedes=sedes, sede=sede, pantallas=pantallas,
        areas=areas, catalogo=catalogo, asignaciones=asignaciones, editar=editar,
        seleccion=asignaciones.get(editar_id, set()), error=error,
        guardado=request.args.get("guardado") == "1",
        nombre_sede=sede.nombre if sede else "Sin sede",
        nombre_operador=current_user.nombre,
    ), estado


@bp.get("/admin/pantallas")
def index():
    return pagina(request.args.get("sede_id", type=int), request.args.get("editar", type=int))


@bp.post("/admin/pantallas")
def guardar():
    # Flask-WTF verifica CSRF antes de la vista.
    sede_id = request.form.get("sede_id", type=int)
    pantalla_id = request.form.get("pantalla_id", type=int)
    version = request.form.get("version", type=int)
    if not sede_id or ("pantalla_id" in request.form and not pantalla_id):
        abort(400)
    sede = db.session.get(Sede, sede_id)
    if sede is None:
        abort(404)
    pantalla = None
    if pantalla_id:
        pantalla = (PantallaTurnero.query.filter_by(id=pantalla_id, sede_id=sede_id)
                    .populate_existing().with_for_update().one_or_none())
        if pantalla is None:
            abort(404)
        if version != pantalla.version:
            db.session.rollback()
            return pagina(sede_id, pantalla_id, "La configuración cambió. Revísala y vuelve a guardar.", 409)

    def rechazo(mensaje, estado=400):
        db.session.rollback()
        return pagina(sede_id, pantalla_id, mensaje, estado)

    codigo = request.form.get("codigo", "").strip().upper()
    nombre = request.form.get("nombre", "").strip()
    activo = request.form.get("activo") == "1"
    voz = request.form.get("voz_activa") == "1"
    if not re.fullmatch(r"[A-Z0-9][A-Z0-9_-]{1,29}", codigo) or not 2 <= len(nombre) <= 100:
        return rechazo("Usa un código de 2 a 30 caracteres y un nombre de 2 a 100.")
    if not sede.activo and (activo or pantalla is None):
        return rechazo("La sede está inactiva; solo puedes desactivar una pantalla existente.")
    try:
        areas = [int(i) for i in request.form.getlist("area_id")]
    except ValueError:
        return rechazo("Área inválida.")
    permitidas = {a.id for a in areas_habilitadas(sede_id)} if sede.activo else set()
    if len(areas) != len(set(areas)) or not set(areas).issubset(permitidas):
        return rechazo("Selecciona únicamente áreas activas de esta sede que generen cola.")
    if activo and not areas:
        return rechazo("Una pantalla activa necesita al menos un área.")

    ajustes = {}
    for campo, permitidos in (
        ("distribucion", (0, 1, 2, 4, 6, 9)), ("escala", range(80, 151)),
        ("volumen", range(0, 101)), ("velocidad", range(60, 141)),
        ("repeticiones", (1, 2, 3)),
    ):
        if campo not in request.form:
            continue
        valor = request.form.get(campo, type=int)
        if valor not in permitidos:
            return rechazo("Configuración visual o de voz inválida.")
        ajustes[campo] = valor

    try:
        if pantalla is None:
            pantalla = PantallaTurnero(sede_id=sede_id, codigo=codigo, nombre=nombre,
                                      activo=activo, voz_activa=voz, version=1)
            db.session.add(pantalla)
            db.session.flush()
        else:
            pantalla.codigo, pantalla.nombre = codigo, nombre
            pantalla.activo, pantalla.voz_activa = activo, voz
            pantalla.version += 1
            PantallaTurneroArea.query.filter_by(pantalla_id=pantalla.id).delete()
        for campo, valor in ajustes.items():
            setattr(pantalla, campo, valor)
        if not activo:
            pantalla.credencial_hash = None
            pantalla.visto_utc = None
        for area_id in areas:
            db.session.add(PantallaTurneroArea(pantalla_id=pantalla.id, sede_id=sede_id, area_id=area_id))
        db.session.commit()
    except IntegrityError:
        return rechazo("Código duplicado en la sede o configuración incompatible.", 409)
    return redirect(url_for("admin_pantallas.index", sede_id=sede_id, guardado=1), code=303)


@bp.post("/admin/pantallas/<int:pantalla_id>/credencial")
def credencial(pantalla_id):
    if not habilitado():
        abort(404)
    p = PantallaTurnero.query.filter_by(id=pantalla_id).populate_existing().with_for_update().one_or_none()
    if p is None:
        abort(404)
    accion = request.form.get("accion")
    if accion == "revocar":
        p.credencial_hash = None
        token = None
    elif accion == "generar" and p.activo and db.session.get(Sede, p.sede_id).activo:
        token, p.credencial_hash = nueva_credencial()
    else:
        abort(400)
    p.visto_utc = None
    p.version += 1
    sede_id = p.sede_id
    db.session.commit()
    if token is None:
        return redirect(url_for("admin_pantallas.index", sede_id=sede_id), code=303)
    return render_template("credencial_pantalla.html", token=token, pantalla=p,
                           nombre_sede=db.session.get(Sede, sede_id).nombre,
                           nombre_operador=current_user.nombre)


@bp.route("/admin/puntos", methods=["GET", "POST"])
def puntos():
    if not habilitado():
        abort(404)
    sede_id = (request.form if request.method == "POST" else request.args).get("sede_id", type=int) or current_user.sede_id
    sede = db.session.get(Sede, sede_id)
    if sede is None or not sede.activo:
        abort(404)
    areas = areas_habilitadas(sede_id)
    error = None
    if request.method == "POST":
        area_id = request.form.get("area_id", type=int)
        codigo = request.form.get("codigo", "").strip().upper()
        nombre = request.form.get("nombre", "").strip()
        punto_id = request.form.get("punto_id", type=int)
        activo = request.form.get("activo") == "1"
        if not re.fullmatch(r"[A-Z0-9][A-Z0-9_-]{1,29}", codigo) or not 2 <= len(nombre) <= 100:
            error = "Código o nombre inválido."
        elif area_id not in {a.id for a in areas}:
            error = "Área no habilitada en la sede."
        else:
            try:
                if punto_id:
                    db.session.execute(text("SELECT pg_advisory_xact_lock(731204, 1)"))
                    p = Consultorio.query.filter_by(sede_id=sede_id,id=punto_id,area_id=area_id).with_for_update().one_or_none()
                    if not p:
                        abort(404)
                    if not activo and AsignacionDoctor.query.filter_by(consultorio_id=p.id,activo=True).first():
                        raise ValueError("Desactiva primero las asignaciones médicas del punto.")
                    p.codigo, p.nombre, p.activo = codigo, nombre, activo
                else:
                    db.session.add(Consultorio(sede_id=sede_id,area_id=area_id,codigo=codigo,nombre=nombre,activo=activo))
                db.session.commit()
                return redirect(url_for("admin_pantallas.puntos", sede_id=sede_id), code=303)
            except ValueError as e:
                db.session.rollback()
                error = str(e)
            except IntegrityError:
                db.session.rollback()
                error = "Código duplicado en la sede."
    objetos = Consultorio.query.filter_by(sede_id=sede_id).order_by(Consultorio.area_id,Consultorio.nombre).all()
    return render_template("admin_puntos.html", sede=sede, areas=areas,
                           sedes=Sede.query.filter_by(activo=True).order_by(Sede.nombre).all(),
                           puntos=objetos, error=error,nombre_sede=sede.nombre,
                           nombre_operador=current_user.nombre), 400 if error else 200
