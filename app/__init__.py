
from flask import (
    Flask,
    render_template,
    jsonify,
    redirect,
    url_for,
    abort
)

from flask_login import LoginManager, current_user
from flask_sqlalchemy import SQLAlchemy
from flask_migrate import Migrate
from flask_wtf.csrf import CSRFProtect, generate_csrf

from config import Config
from flask import render_template


# =====================================================
# EXTENSIONES
# =====================================================

db = SQLAlchemy()
migrate = Migrate()
login_manager = LoginManager()
csrf = CSRFProtect()


# =====================================================
# FACTORY DE FLASK
# =====================================================

def create_app():

    app = Flask(
        __name__,
        template_folder='../templates',
        static_folder='../static'
    )

    app.config.from_object(Config)

    # =================================================
    # INICIALIZAR EXTENSIONES
    # =================================================

    db.init_app(app)
    migrate.init_app(app, db)
    login_manager.init_app(app)
    csrf.init_app(app)

  
    # =================================================
    # MODELOS
    # =================================================

    from app import models

    # =================================================
    # PROTECCIÓN DE RECORRIDOS
    # =================================================

    from app import proteccion_recorridos


    # =================================================
    # AUTENTICACION
    # =================================================

    @login_manager.user_loader
    def cargar_operador(operador_id):

        try:
            return db.session.get(
                models.Operador,
                int(operador_id)
            )

        except (TypeError, ValueError):
            return None

    @login_manager.unauthorized_handler
    def acceso_no_autorizado():

        return jsonify({
            'success': False,
            'error': 'Debe iniciar sesión'
        }), 401

    # =================================================
    # BLUEPRINTS
    # =================================================

    from app import routes
    app.register_blueprint(routes.bp)

    from app import auth
    app.register_blueprint(auth.bp)

    from app import admin_consultorios
    app.register_blueprint(
        admin_consultorios.bp_admin_consultorios
    )

    from app import admin_asignaciones
    app.register_blueprint(
        admin_asignaciones.bp_admin_asignaciones
    )

    from app import notificaciones
    app.register_blueprint(
        notificaciones.bp_notificaciones
    )

    from app import recepcion_kpis
    app.register_blueprint(
        recepcion_kpis.bp_recepcion_kpis
    )

    # =================================================
    # SEGUIMIENTO DE PACIENTES - RECEPCION V5
    # =================================================

    from app import seguimiento_recepcion


    app.register_blueprint(
        seguimiento_recepcion.bp_seguimiento_recepcion
    )

    from app.admin_operador_areas import bp_admin_operador_areas
    app.register_blueprint(bp_admin_operador_areas)

        # =================================================
    # PANEL DE DOCTORES V1
    # =================================================

    from app import panel_medicos

    app.register_blueprint(
        panel_medicos.bp_panel_medicos
    )

    # =================================================
    # INTERFACES V2
    # =================================================
    # ADMINISTRACION DE ROLES CONFIGURABLES
    from app import admin_roles
    app.register_blueprint(admin_roles.bp_admin_roles)

    from app import admin_pantallas
    app.register_blueprint(admin_pantallas.bp)

    from app import visor_pantallas
    app.register_blueprint(visor_pantallas.bp)

    from app import operacion, supervision
    app.register_blueprint(operacion.bp)
    app.register_blueprint(supervision.bp)
    from app import kiosco
    app.register_blueprint(kiosco.bp)

    @app.before_request
    def proteger_modo_anonimo():
        # La flag cambia el modo operativo, NO los datos ni los permisos.
        # Las rutas clínicas antiguas quedan fuera del piloto anónimo.
        from flask import request
        endpoint = request.endpoint or ""
        # No consultar current_user en el feed del visor (abre su snapshot
        # REPEATABLE READ). La cuenta KIOSCO nunca recibe permisos de operador.
        if endpoint and not endpoint.startswith("visor_pantallas.") and endpoint != "static":
            if current_user.is_authenticated and current_user.rol == "KIOSCO" and endpoint not in {
                "home","login_page","mi_panel","obtener_csrf_token","auth.login","auth.logout","auth.me",
                "kiosco.pagina","api.emitir_turno_anonimo","api.opciones_emision_anonima",
            }:
                return jsonify(success=False,error="Cuenta de kiosco: solo emisión"),403
        if not operacion.habilitada():
            if endpoint in {"api.emitir_turno_anonimo","api.opciones_emision_anonima"} and current_user.is_authenticated and current_user.rol == "KIOSCO":
                return jsonify(success=False,error="Kiosco no habilitado"),404
            return None
        if endpoint == "panel_medicos.pagina_medicos" or endpoint == "trabajo_social":
            return redirect(url_for("operacion.pagina"))
        if endpoint.split(".")[0] in {"panel_medicos", "seguimiento_recepcion", "recepcion_kpis", "notificaciones"}:
            return jsonify(success=False,error="Ruta histórica deshabilitada en modo anónimo"), 409
        if endpoint.startswith("api.") and endpoint.split(".")[-1] not in {
            "api_index", "test", "get_sedes", "get_areas", "get_servicios", "get_areas_sede",
            "get_servicios_sede", "get_doctores", "get_doctor", "get_estado_doctores",
            "actualizar_estado_doctor", "actualizar_servicio_sede", "actualizar_area_sede",
            "emitir_turno_anonimo", "opciones_emision_anonima", "cola_anonima_caja",
        }:
            return jsonify(success=False,error="Utilice el panel de operación anónima"), 409
        return None


    from app.permisos import verificar_permiso, verificar_area

    def operador_puede_recepcion():
        return (
            current_user.is_authenticated
            and current_user.is_active
            and bool(current_user.activo)
            and current_user.sede_id is not None
            and verificar_permiso('recepcion_ver')
            and verificar_area(current_user, current_user.sede_id, 'CAJA')
        )

    @app.route('/')
    def home():
        if not current_user.is_authenticated:
            return redirect(url_for('login_page'))
        return redirect(url_for('mi_panel'))

    @app.route('/login')
    def login_page():
        if current_user.is_authenticated:
            return redirect(url_for('mi_panel'))
        return render_template('login.html')

        # =================================================
    # REDIRECCION CENTRALIZADA POR PERMISOS Y AREAS
    # =================================================

    @app.route('/mi-panel')
    def mi_panel():

        # 1. Verificar autenticación
        if not current_user.is_authenticated:
            return redirect(
                url_for('login_page')
            )

        # 2. Verificar operador activo
        if not current_user.is_active or not current_user.activo:
            return jsonify({
                'success': False,
                'error': 'El operador se encuentra inactivo'
            }), 403

        # 3. RECEPCION / CAJA
        # Hasta que exista un Dashboard Admin completo, dirigir al catálogo de roles.
        if current_user.rol == 'ADMIN' and verificar_permiso('permisos_gestionar'):
            return redirect(url_for('admin_roles.pagina_roles'))

        if operacion.habilitada() and current_user.rol == "KIOSCO":
            return redirect(url_for("kiosco.pagina"))

        if operador_puede_recepcion():

            return redirect(
                url_for('recepcion')
            )

        if operacion.habilitada() and operacion.areas_operador():
            return redirect(url_for("operacion.pagina"))

        if operacion.habilitada() and (supervision.admin_global() or verificar_permiso("supervision_ver")):
            return redirect(url_for("supervision.pagina"))

        # 4. CONSULTA MEDICA
        if panel_medicos.operador_tiene_area_medica(
            current_user
        ):

            return redirect(
                url_for('panel_medicos.pagina_medicos')
            )

        # 5. SIN PANEL AUTORIZADO
        # Panel operativo TS: se usa el mismo login central.
        if (verificar_permiso('trabajo_social_ver')
                and verificar_area(current_user, current_user.sede_id, 'TRABAJO_SOCIAL')):
            return redirect(url_for('trabajo_social'))

        return (
            '<!doctype html>'
            '<html lang="es">'
            '<meta charset="utf-8">'
            '<title>Turnero | Sin panel</title>'
            '<body style="font-family:system-ui;'
            'margin:10vh auto;max-width:540px;padding:20px">'
            '<h1>Tu panel aún no está disponible</h1>'
            '<p>Tu sesión está activa, pero no tienes '
            'una pantalla operativa habilitada.</p>'
            '<p>Comunícate con Administración.</p>'
            '</body>'
            '</html>',
            200
        )

    @app.route('/recepcion')
    def recepcion():
        if not current_user.is_authenticated:
            return redirect(url_for('login_page'))
        if not operador_puede_recepcion():
            return jsonify({
                'success': False,
                'error': 'No tiene acceso a Recepción / Caja'
            }), 403
        if app.config.get('TURNERO_EMISION_ANONIMA', False):
            return render_template(
                'recepcion_anonima.html',
                contexto={
                    'sede_id': current_user.sede_id,
                    'operador_id': current_user.id,
                    'puede_emitir': verificar_permiso('recepcion_registrar'),
                    'operacion': operacion.habilitada(),
                },
                nombre_sede=current_user.sede.nombre,
                nombre_operador=current_user.nombre,
            )
        return render_template('recepcion.html')


    # =================================================
    # INTERFACES V1 DESHABILITADAS TEMPORALMENTE
    # =================================================

    @app.route('/doctor/login')
    def doctor_login():
        abort(404)

    @app.route('/doctor/dashboard')
    def doctor_dashboard():
        abort(404)

    @app.route('/toma-calculos')
    def toma_calculos():
        abort(404)

  
    @app.route('/trabajo-social')
    def trabajo_social():

        if not current_user.is_authenticated:
            return redirect(url_for('login_page'))

        if not (
            verificar_permiso('trabajo_social_ver')
            and current_user.sede_id is not None
            and verificar_area(
                current_user,
                current_user.sede_id,
                'TRABAJO_SOCIAL'
            )
        ):
            return jsonify({
                'success': False,
                'error': 'Sin acceso a Trabajo Social'
            }), 403

        return render_template('trabajo_social_dashboard.html')

    # =================================================
    # CSRF CENTRALIZADO
    # =================================================

    @app.route('/csrf-token', methods=['GET'])
    def obtener_csrf_token():

        return jsonify({
            'success': True,
            'csrf_token': generate_csrf()
        })
    
    return app
