"""Autoservicio con cuenta de dispositivo KIOSCO, emisión anónima existente."""
from flask import Blueprint, render_template, jsonify, redirect, url_for
from flask_login import current_user
from app.operacion import habilitada
from app.permisos import verificar_permiso, verificar_area

bp=Blueprint("kiosco",__name__)


@bp.get("/kiosco")
def pagina():
    if not habilitada():return jsonify(success=False,error="Kiosco no habilitado"),404
    if not current_user.is_authenticated:return redirect(url_for("login_page"))
    if (current_user.rol!="KIOSCO" or not verificar_permiso("recepcion_registrar") or
        not verificar_area(current_user,current_user.sede_id,"CAJA")):
        return jsonify(success=False,error="Sin permiso de emisión de kiosco"),403
    response=render_template("kiosco.html",contexto={"sede_id":current_user.sede_id,
        "operador_id":current_user.id},nombre_sede=current_user.sede.nombre)
    return response,200,{"Cache-Control":"no-store"}
