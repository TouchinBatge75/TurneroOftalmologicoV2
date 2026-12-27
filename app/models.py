from datetime import datetime
from app import db


# =====================================================
# PACIENTES
# =====================================================

class Paciente(db.Model):
    __tablename__ = 'pacientes'

    id = db.Column(db.Integer, primary_key=True)

    nombre = db.Column(db.String(100), nullable=False)
    apellido_paterno = db.Column(db.String(100))
    apellido_materno = db.Column(db.String(100))

    fecha_nacimiento = db.Column(db.Date)
    telefono = db.Column(db.String(20))

    numero_afiliacion = db.Column(db.String(50), unique=True)
    afiliado = db.Column(db.Boolean, default=False, nullable=False)

    activo = db.Column(db.Boolean, default=True, nullable=False)

    fecha_registro = db.Column(
        db.DateTime,
        default=datetime.utcnow,
        nullable=False
    )

    atenciones = db.relationship(
        'Atencion',
        back_populates='paciente',
        lazy=True
    )

    citas = db.relationship(
        'Cita',
        back_populates='paciente',
        lazy=True
    )

    def __repr__(self):
        return f'<Paciente {self.nombre}>'

# =====================================================
# SEDES
# =====================================================

class Sede(db.Model):
    __tablename__ = 'sedes'

    id = db.Column(
        db.Integer,
        primary_key=True
    )

    id_ubicacion_fundacion = db.Column(
        db.Integer,
        unique=True,
        nullable=True,
        index=True
    )

    codigo = db.Column(
        db.String(30),
        unique=True,
        nullable=False,
        index=True
    )

    nombre = db.Column(
        db.String(120),
        nullable=False
    )

    direccion = db.Column(
        db.String(255),
        nullable=True
    )

    activo = db.Column(
        db.Boolean,
        nullable=False,
        default=True
    )

    fecha_creacion = db.Column(
        db.DateTime,
        nullable=False,
        default=datetime.utcnow
    )

    atenciones = db.relationship(
        'Atencion',
        back_populates='sede',
        lazy=True
    )

    areas = db.relationship(
        'SedeArea',
        back_populates='sede',
        cascade='all, delete-orphan',
        lazy=True
    )

    servicios = db.relationship(
        'ServicioSede',
        back_populates='sede',
        cascade='all, delete-orphan',
        lazy=True
    )

    def to_dict(self):
        return {
            'id': self.id,
            'id_ubicacion_fundacion': (
                self.id_ubicacion_fundacion
            ),
            'codigo': self.codigo,
            'nombre': self.nombre,
            'direccion': self.direccion,
            'activo': self.activo
        }

# =====================================================
# ÁREAS
# =====================================================

class Area(db.Model):
    __tablename__ = 'areas'

    id = db.Column(db.Integer, primary_key=True)

    codigo = db.Column(
        db.String(30),
        nullable=False,
        unique=True
    )

    nombre = db.Column(
        db.String(100),
        nullable=False
    )

    descripcion = db.Column(db.Text)

    genera_cola = db.Column(
        db.Boolean,
        default=True,
        nullable=False
    )

    activo = db.Column(
        db.Boolean,
        default=True,
        nullable=False
    )

    orden_visual = db.Column(
        db.Integer,
        default=0
    )

    servicios = db.relationship(
        'Servicio',
        back_populates='area',
        lazy=True
    )

    turnos = db.relationship(
        'TurnoArea',
        back_populates='area',
        lazy=True
    )

    sedes = db.relationship(
        'SedeArea',
        back_populates='area',
        foreign_keys='SedeArea.area_id',
        cascade='all, delete-orphan',
        lazy=True
    )

    def __repr__(self):
        return f'<Area {self.codigo}>'

# =====================================================
# ÁREAS DISPONIBLES POR SEDE
# =====================================================

class SedeArea(db.Model):
    __tablename__ = 'sede_areas'

    id = db.Column(
        db.Integer,
        primary_key=True
    )

    sede_id = db.Column(
        db.Integer,
        db.ForeignKey('sedes.id'),
        nullable=False,
        index=True
    )

    area_id = db.Column(
        db.Integer,
        db.ForeignKey('areas.id'),
        nullable=False,
        index=True
    )

    area_previa_id = db.Column(
        db.Integer,
        db.ForeignKey('areas.id'),
        nullable=True,
        index=True
    )

    activo = db.Column(
        db.Boolean,
        nullable=False,
        default=True
    )

    orden_visual = db.Column(
        db.Integer,
        nullable=False,
        default=0
    )

    fecha_creacion = db.Column(
        db.DateTime,
        nullable=False,
        default=datetime.utcnow
    )

    sede = db.relationship(
        'Sede',
        back_populates='areas'
    )

    area = db.relationship(
        'Area',
        back_populates='sedes',
        foreign_keys=[area_id]
    )

    area_previa = db.relationship(
        'Area',
        foreign_keys=[area_previa_id]
    )

    __table_args__ = (
        db.UniqueConstraint(
            'sede_id',
            'area_id',
            name='uq_sede_area'
        ),
    )

    def to_dict(self):
        return {
            'id': self.id,
            'sede_id': self.sede_id,
            'area_id': self.area_id,

            'sede': (
                self.sede.nombre
                if self.sede
                else None
            ),

            'area': (
                self.area.nombre
                if self.area
                else None
            ),

            'area_previa_id': self.area_previa_id,

            'area_previa': (
                {
                    'id': self.area_previa.id,
                    'codigo': self.area_previa.codigo,
                    'nombre': self.area_previa.nombre
                }
                if self.area_previa
                else None
            ),

            'codigo_area': (
                self.area.codigo
                if self.area
                else None
            ),

            'activo': self.activo,
            'orden_visual': self.orden_visual
        }

    def __repr__(self):
        return (
            f'<SedeArea '
            f'sede={self.sede_id} '
            f'area={self.area_id}>'
        )


# =====================================================
# REGLAS DE DESTINO INICIAL
# =====================================================

class ReglaDestinoInicial(db.Model):
    __tablename__ = 'reglas_destino_inicial'

    id = db.Column(
        db.Integer,
        primary_key=True
    )

    sede_id = db.Column(
        db.Integer,
        db.ForeignKey('sedes.id'),
        nullable=False,
        index=True
    )

    condicion = db.Column(
        db.String(50),
        nullable=False,
        index=True
    )

    area_id = db.Column(
        db.Integer,
        db.ForeignKey('areas.id'),
        nullable=False,
        index=True
    )

    servicio_id = db.Column(
        db.Integer,
        db.ForeignKey('servicios.id'),
        nullable=True,
        index=True
    )

    prioridad = db.Column(
        db.Integer,
        nullable=False,
        default=0
    )

    activo = db.Column(
        db.Boolean,
        nullable=False,
        default=True
    )

    fecha_creacion = db.Column(
        db.DateTime,
        nullable=False,
        default=datetime.utcnow
    )

    sede = db.relationship(
        'Sede'
    )

    area = db.relationship(
        'Area'
    )

    servicio = db.relationship(
        'Servicio'
    )

    __table_args__ = (
        db.UniqueConstraint(
            'sede_id',
            'condicion',
            'area_id',
            'servicio_id',
            name='uq_regla_destino_inicial'
        ),
    )

    def to_dict(self):
        return {
            'id': self.id,
            'sede_id': self.sede_id,
            'condicion': self.condicion,
            'area_id': self.area_id,
            'servicio_id': self.servicio_id,
            'prioridad': self.prioridad,
            'activo': self.activo
        }


# =====================================================
# REGLAS DE TRANSICIÓN ENTRE ÁREAS
# =====================================================

class ReglaTransicion(db.Model):
    __tablename__ = 'reglas_transicion'

    id = db.Column(
        db.Integer,
        primary_key=True
    )

    sede_id = db.Column(
        db.Integer,
        db.ForeignKey('sedes.id'),
        nullable=False,
        index=True
    )

    area_origen_id = db.Column(
        db.Integer,
        db.ForeignKey('areas.id'),
        nullable=False,
        index=True
    )

    evento = db.Column(
        db.String(80),
        nullable=False,
        index=True
    )

    area_destino_id = db.Column(
        db.Integer,
        db.ForeignKey('areas.id'),
        nullable=False,
        index=True
    )

    servicio_id = db.Column(
        db.Integer,
        db.ForeignKey('servicios.id'),
        nullable=True,
        index=True
    )

    prioridad = db.Column(
        db.Integer,
        nullable=False,
        default=0
    )

    activo = db.Column(
        db.Boolean,
        nullable=False,
        default=True
    )

    fecha_creacion = db.Column(
        db.DateTime,
        nullable=False,
        default=datetime.utcnow
    )

    sede = db.relationship(
        'Sede'
    )

    area_origen = db.relationship(
        'Area',
        foreign_keys=[area_origen_id]
    )

    area_destino = db.relationship(
        'Area',
        foreign_keys=[area_destino_id]
    )

    servicio = db.relationship(
        'Servicio'
    )

    __table_args__ = (
        db.UniqueConstraint(
            'sede_id',
            'area_origen_id',
            'evento',
            'area_destino_id',
            'servicio_id',
            name='uq_regla_transicion'
        ),
    )

    def to_dict(self):
        return {
            'id': self.id,
            'sede_id': self.sede_id,
            'area_origen_id': self.area_origen_id,
            'evento': self.evento,
            'area_destino_id': self.area_destino_id,
            'servicio_id': self.servicio_id,
            'prioridad': self.prioridad,
            'activo': self.activo
        }

# =====================================================
# SERVICIOS
# =====================================================

class Servicio(db.Model):
    __tablename__ = 'servicios'

    id = db.Column(db.Integer, primary_key=True)

    area_id = db.Column(
        db.Integer,
        db.ForeignKey('areas.id'),
        nullable=False
    )

    codigo = db.Column(
        db.String(50),
        nullable=False,
        unique=True
    )

    nombre = db.Column(
        db.String(150),
        nullable=False
    )

    descripcion = db.Column(db.Text)

    precio_base = db.Column(
        db.Numeric(10, 2)
    )

    requiere_pago = db.Column(
        db.Boolean,
        default=True,
        nullable=False
    )

    activo = db.Column(
        db.Boolean,
        default=True,
        nullable=False
    )

    area = db.relationship(
        'Area',
        back_populates='servicios'
    )

    sedes = db.relationship(
            'ServicioSede',
            back_populates='servicio',
            cascade='all, delete-orphan',
            lazy=True
        )

    def __repr__(self):
        return f'<Servicio {self.nombre}>'

# =====================================================
# SERVICIOS DISPONIBLES POR SEDE
# =====================================================

class ServicioSede(db.Model):
    __tablename__ = 'servicio_sedes'

    id = db.Column(
        db.Integer,
        primary_key=True
    )

    sede_id = db.Column(
        db.Integer,
        db.ForeignKey('sedes.id'),
        nullable=False,
        index=True
    )

    servicio_id = db.Column(
        db.Integer,
        db.ForeignKey('servicios.id'),
        nullable=False,
        index=True
    )

    disponible = db.Column(
        db.Boolean,
        nullable=False,
        default=True
    )

    modalidad = db.Column(
        db.String(20),
        nullable=True
    )

    area_previa_id = db.Column(
        db.Integer,
        db.ForeignKey('areas.id'),
        nullable=True,
        index=True
    )

    fecha_creacion = db.Column(
        db.DateTime,
        nullable=False,
        default=datetime.utcnow
    )

    sede = db.relationship(
        'Sede',
        back_populates='servicios'
    )

    servicio = db.relationship(
        'Servicio',
        back_populates='sedes'
    )
    area_previa = db.relationship(
        'Area',
        foreign_keys=[area_previa_id]
    )

    __table_args__ = (
        db.UniqueConstraint(
            'sede_id',
            'servicio_id',
            name='uq_servicio_sede'
        ),
    )

    def to_dict(self):
        return {
            'id': self.id,
            'sede_id': self.sede_id,
            'servicio_id': self.servicio_id,
            'area_previa_id': self.area_previa_id,
            'area_previa': (
                {
                    'id': self.area_previa.id,
                    'codigo': self.area_previa.codigo,
                    'nombre': self.area_previa.nombre
                }
                if self.area_previa
                else None
            ),
            
            'sede': (
                self.sede.nombre
                if self.sede
                else None
            ),

            'servicio': (
                self.servicio.nombre
                if self.servicio
                else None
            ),

            'codigo_servicio': (
                self.servicio.codigo
                if self.servicio
                else None
            ),

            'area_id': (
                self.servicio.area_id
                if self.servicio
                else None
            ),

            'area': (
                self.servicio.area.nombre
                if self.servicio
                and self.servicio.area
                else None
            ),

            'disponible': self.disponible,
            'modalidad': self.modalidad
        }
# =====================================================
# DOCTORES
# =====================================================

class Doctor(db.Model):
    __tablename__ = 'doctores'

    id = db.Column(db.Integer, primary_key=True)

    nombre = db.Column(
        db.String(150),
        nullable=False
    )

    especialidad = db.Column(
        db.String(100)
    )

    consultorio = db.Column(
        db.String(50)
    )

    activo = db.Column(
        db.Boolean,
        default=True,
        nullable=False
    )

    disponible = db.Column(
        db.Boolean,
        default=True,
        nullable=False
    )

    estado = db.Column(
        db.String(30),
        default='DISPONIBLE',
        nullable=False
    )

    fecha_creacion = db.Column(
        db.DateTime,
        default=datetime.utcnow,
        nullable=False
    )

    turnos_area = db.relationship(
        'TurnoArea',
        back_populates='doctor',
        lazy=True
    )

    citas = db.relationship(
        'Cita',
        back_populates='doctor',
        lazy=True
    )

    def to_dict(self):
        return {
            'id': self.id,
            'nombre': self.nombre,
            'especialidad': self.especialidad,
            'consultorio': self.consultorio,
            'activo': self.activo,
            'disponible': self.disponible,
            'estado': self.estado,
            'fecha_creacion': (
                self.fecha_creacion.isoformat()
                if self.fecha_creacion else None
            )
        }

    def __repr__(self):
        return f'<Doctor {self.nombre}>'


# =====================================================
# JORNADAS
# =====================================================

class Jornada(db.Model):
    __tablename__ = 'jornadas'

    id = db.Column(db.Integer, primary_key=True)

    nombre = db.Column(
        db.String(150),
        nullable=False
    )

    fecha = db.Column(
        db.Date,
        nullable=False
    )

    hora_inicio = db.Column(db.Time)
    hora_fin = db.Column(db.Time)

    estado = db.Column(
        db.String(30),
        default='PROGRAMADA',
        nullable=False
    )

    observaciones = db.Column(db.Text)

    fecha_creacion = db.Column(
        db.DateTime,
        default=datetime.utcnow,
        nullable=False
    )

    citas = db.relationship(
        'Cita',
        back_populates='jornada',
        lazy=True
    )

    def __repr__(self):
        return f'<Jornada {self.nombre}>'


# =====================================================
# CITAS
# =====================================================

class Cita(db.Model):
    __tablename__ = 'citas'

    id = db.Column(db.Integer, primary_key=True)

    jornada_id = db.Column(
        db.Integer,
        db.ForeignKey('jornadas.id'),
        nullable=True
    )

    paciente_id = db.Column(
        db.Integer,
        db.ForeignKey('pacientes.id'),
        nullable=True
    )

    servicio_id = db.Column(
        db.Integer,
        db.ForeignKey('servicios.id'),
        nullable=False
    )

    doctor_id = db.Column(
        db.Integer,
        db.ForeignKey('doctores.id'),
        nullable=True
    )

    # Snapshot para citas de personas aún no registradas
    nombre_paciente = db.Column(
        db.String(200),
        nullable=False
    )

    fecha_cita = db.Column(
        db.Date,
        nullable=False
    )

    hora_programada = db.Column(
        db.Time
    )

    estado = db.Column(
        db.String(30),
        default='PROGRAMADA',
        nullable=False
    )

    observaciones = db.Column(db.Text)

    fecha_registro = db.Column(
        db.DateTime,
        default=datetime.utcnow,
        nullable=False
    )

    jornada = db.relationship(
        'Jornada',
        back_populates='citas'
    )

    paciente = db.relationship(
        'Paciente',
        back_populates='citas'
    )

    servicio = db.relationship(
        'Servicio'
    )

    doctor = db.relationship(
        'Doctor',
        back_populates='citas'
    )

    atenciones = db.relationship(
        'Atencion',
        back_populates='cita',
        lazy=True
    )

    def __repr__(self):
        return f'<Cita {self.nombre_paciente}>'


# =====================================================
# ATENCIONES
# El "turno viajero"
# =====================================================

class ConsecutivoTurnoDiario(db.Model):
    __tablename__ = 'consecutivos_turno_diario'

    sede_id = db.Column(
        db.Integer, db.ForeignKey('sedes.id'), primary_key=True
    )
    fecha_operativa = db.Column(db.Date, primary_key=True)
    ultimo_numero = db.Column(db.Integer, nullable=False)

    __table_args__ = (
        db.CheckConstraint(
            'ultimo_numero > 0', name='ck_consecutivo_turno_diario_positivo'
        ),
    )


class Atencion(db.Model):
    __tablename__ = 'atenciones'

    # Identidad pública de la visita anónima; los registros históricos conservan NULL.
    fecha_turno = db.Column(db.Date, nullable=True)
    consecutivo_turno = db.Column(db.Integer, nullable=True)

    __table_args__ = (
        db.Index('ix_atencion_sede_fecha_turno', 'sede_id', 'fecha_turno'),
        db.UniqueConstraint(
            'sede_id', 'fecha_turno', 'consecutivo_turno',
            name='uq_atencion_turno_diario'
        ),
        db.CheckConstraint(
            '(fecha_turno IS NULL AND consecutivo_turno IS NULL) OR '
            '(fecha_turno IS NOT NULL AND consecutivo_turno IS NOT NULL '
            'AND consecutivo_turno > 0 AND sede_id IS NOT NULL '
            'AND paciente_id IS NULL AND cita_id IS NULL)',
            name='ck_atencion_turno_anonimo'
        ),
    )

    @property
    def numero_publico(self):
        if self.consecutivo_turno is None:
            return None
        from app.numeracion_turnos import formatear_numero_publico
        return formatear_numero_publico(self.consecutivo_turno)

    id = db.Column(db.Integer, primary_key=True)

    folio = db.Column(
        db.String(30),
        nullable=False,
        unique=True,
        index=True
    )

    paciente_id = db.Column(
        db.Integer,
        db.ForeignKey('pacientes.id'),
        nullable=True
    )

    cita_id = db.Column(
        db.Integer,
        db.ForeignKey('citas.id'),
        nullable=True
    )

    sede_id = db.Column(
    db.Integer,
    db.ForeignKey('sedes.id'),
    nullable=True,
    index=True
)

    sede = db.relationship(
        'Sede',
        back_populates='atenciones'
    )

    # Snapshot del nombre del paciente
    nombre_paciente = db.Column(
        db.String(200),
        nullable=False
    )

    tipo_llegada = db.Column(
        db.String(20),
        nullable=False,
        default='SIN_CITA'
    )

    afiliado_al_llegar = db.Column(
        db.Boolean,
        default=False,
        nullable=False
    )

    servicio_inicial_id = db.Column(
        db.Integer,
        db.ForeignKey('servicios.id'),
        nullable=True
    )

    doctor_solicitado_id = db.Column(
        db.Integer,
        db.ForeignKey('doctores.id'),
        nullable=True
    )

    estado = db.Column(
        db.String(30),
        default='ACTIVA',
        nullable=False
    )

    fecha_hora_llegada = db.Column(
        db.DateTime,
        default=datetime.utcnow,
        nullable=False
    )

    fecha_hora_fin = db.Column(
        db.DateTime
    )

    observaciones = db.Column(db.Text)

    creado_por = db.Column(
        db.String(100)
    )

    paciente = db.relationship(
        'Paciente',
        back_populates='atenciones'
    )

    cita = db.relationship(
        'Cita',
        back_populates='atenciones'
    )

    servicio_inicial = db.relationship(
        'Servicio',
        foreign_keys=[servicio_inicial_id]
    )

    doctor_solicitado = db.relationship(
        'Doctor',
        foreign_keys=[doctor_solicitado_id]
    )

    servicios = db.relationship(
        'AtencionServicio',
        back_populates='atencion',
        cascade='all, delete-orphan',
        lazy=True
    )

    solicitudes_area = db.relationship(
        'SolicitudArea',
        back_populates='atencion',
        cascade='all, delete-orphan',
        lazy=True
    )

    turnos_area = db.relationship(
        'TurnoArea',
        back_populates='atencion',
        cascade='all, delete-orphan',
        lazy=True
    )

    historial = db.relationship(
        'HistorialTurno',
        back_populates='atencion',
        cascade='all, delete-orphan',
        lazy=True
    )

    pagos = db.relationship(
        'Pago',
        back_populates='atencion',
        lazy=True
    )

    def __repr__(self):
        return f'<Atencion {self.folio}>'


# =====================================================
# SERVICIOS SOLICITADOS DURANTE UNA ATENCIÓN
# =====================================================

class AtencionServicio(db.Model):
    __tablename__ = 'atencion_servicios'

    id = db.Column(db.Integer, primary_key=True)

    atencion_id = db.Column(
        db.Integer,
        db.ForeignKey('atenciones.id'),
        nullable=False
    )
    servicio_id = db.Column(
        db.Integer,
        db.ForeignKey('servicios.id'),
        nullable=False
    )
    origen = db.Column(
        db.String(50)
    )
    estado = db.Column(
        db.String(30),
        default='PENDIENTE',
        nullable=False
    )
    modalidad = db.Column(
        db.String(20),
        nullable=True
    )
    requiere_pago = db.Column(
        db.Boolean,
        default=True,
        nullable=False
    )

    pagado = db.Column(
        db.Boolean,
        default=False,
        nullable=False
    )

    orden = db.Column(
        db.Integer,
        default=0
    )

    fecha_creacion = db.Column(
        db.DateTime,
        default=datetime.utcnow,
        nullable=False
    )

    solicitud_area_id = db.Column(
        db.Integer,
        db.ForeignKey('solicitudes_area.id'),
        nullable=True,
        index=True
    )

    atencion = db.relationship(
        'Atencion',
        back_populates='servicios'
    )

    servicio = db.relationship(
        'Servicio'
    )
    # AtencionServicio
    solicitud_area = db.relationship(
        'SolicitudArea',
        back_populates='servicios'
    )
    # Recorrido asignado a este servicio.
    # Conserva la versión elegida cuando inició.
    recorrido_id = db.Column(
        db.Integer,
        db.ForeignKey('recorridos_servicio.id'),
        nullable=True,
        index=True
    )

    # Paso actual dentro del recorrido asignado.
    paso_actual_id = db.Column(
        db.Integer,
        db.ForeignKey('recorrido_pasos.id'),
        nullable=True
    )

    recorrido = db.relationship(
        'RecorridoServicio',
        foreign_keys=[recorrido_id]
    )

    paso_actual = db.relationship(
        'RecorridoPaso',
        foreign_keys=[paso_actual_id]
    )

    
    

    def __repr__(self):
        return f'<AtencionServicio {self.id}>'


# =====================================================
# SOLICITUDES DE ÁREA
#
# Representa trabajo pendiente para una atención
# dentro de un área.
#
# No representa necesariamente un estudio específico.
# Ejemplo:
# CONSULTA -> GABINETE
# Motivo: Estudios solicitados
# =====================================================

class SolicitudArea(db.Model):
    __tablename__ = 'solicitudes_area'

    id = db.Column(
        db.Integer,
        primary_key=True
    )

    atencion_id = db.Column(
        db.Integer,
        db.ForeignKey('atenciones.id'),
        nullable=False,
        index=True
    )

    # Área desde donde nació la solicitud.
    # Puede ser NULL si fue creada por sistema,
    # integración externa, recepción, etc.
    area_origen_id = db.Column(
        db.Integer,
        db.ForeignKey('areas.id'),
        nullable=True,
        index=True
    )

    # Área que realmente necesita atender
    # al paciente.
    area_destino_id = db.Column(
        db.Integer,
        db.ForeignKey('areas.id'),
        nullable=False,
        index=True
    )

    estado = db.Column(
        db.String(30),
        default='PENDIENTE',
        nullable=False
    )

    prioridad = db.Column(
        db.String(30),
        default='NORMAL',
        nullable=False
    )

    motivo = db.Column(
        db.Text,
        nullable=True
    )

    fecha_solicitud = db.Column(
        db.DateTime,
        default=datetime.utcnow,
        nullable=False
    )

    fecha_inicio = db.Column(
        db.DateTime,
        nullable=True
    )

    fecha_fin = db.Column(
        db.DateTime,
        nullable=True
    )

    creado_por = db.Column(
        db.String(100),
        nullable=True
    )

        # =================================================
    # RETORNO OPCIONAL
    # =================================================

    tipo_retorno = db.Column(
        db.String(30),
        default='NINGUNO',
        nullable=False
    )

    estado_retorno = db.Column(
        db.String(30),
        default='NO_APLICA',
        nullable=False
    )

    area_retorno_id = db.Column(
        db.Integer,
        db.ForeignKey('areas.id'),
        nullable=True,
        index=True
    )

    doctor_retorno_id = db.Column(
        db.Integer,
        db.ForeignKey('doctores.id'),
        nullable=True,
        index=True
    )

    atencion = db.relationship(
        'Atencion',
        back_populates='solicitudes_area'
    )

    area_origen = db.relationship(
        'Area',
        foreign_keys=[area_origen_id]
    )

    area_destino = db.relationship(
        'Area',
        foreign_keys=[area_destino_id]
    )

    area_retorno = db.relationship(
        'Area',
        foreign_keys=[area_retorno_id]
    )

    doctor_retorno = db.relationship(
        'Doctor',
        foreign_keys=[doctor_retorno_id]
    )

     # SolicitudArea
    servicios = db.relationship(
            'AtencionServicio',
            back_populates='solicitud_area',
            lazy=True
            )

    def __repr__(self):
        return (
            f'<SolicitudArea '
            f'{self.id} '
            f'atencion={self.atencion_id} '
            f'destino={self.area_destino_id}>'
        )


# =====================================================
# TURNOS POR ÁREA
# Cada fila representa una cola real
# =====================================================

class TurnoArea(db.Model):
    __tablename__ = 'turnos_area'
    __table_args__ = (db.Index('ix_turno_area_estado_entrada', 'area_id', 'estado', 'fecha_entrada_cola'),)

    id = db.Column(db.Integer, primary_key=True)

    atencion_id = db.Column(
        db.Integer,
        db.ForeignKey('atenciones.id'),
        nullable=False,
        index=True
    )

    area_id = db.Column(
        db.Integer,
        db.ForeignKey('areas.id'),
        nullable=False,
        index=True
    )

    servicio_id = db.Column(
        db.Integer,
        db.ForeignKey('servicios.id'),
        nullable=True
    )

    doctor_id = db.Column(
        db.Integer,
        db.ForeignKey('doctores.id'),
        nullable=True
    )

    numero_turno = db.Column(
        db.String(30),
        nullable=False
    )

    tipo_prioridad = db.Column(
        db.String(30),
        default='NORMAL',
        nullable=False
    )

    estado = db.Column(
        db.String(30),
        default='ESPERA',
        nullable=False
    )

    fecha_entrada_cola = db.Column(
        db.DateTime,
        default=datetime.utcnow,
        nullable=False
    )

    fecha_llamado = db.Column(db.DateTime)
    fecha_inicio = db.Column(db.DateTime)
    fecha_fin = db.Column(db.DateTime)

    veces_omitido = db.Column(
        db.Integer,
        default=0,
        nullable=False
    )

    ultima_omision = db.Column(db.DateTime)

    posicion_manual = db.Column(db.Integer)

    prioridad_manual = db.Column(
        db.Boolean,
        default=False,
        nullable=False
    )

    observaciones = db.Column(db.Text)

    atencion = db.relationship(
        'Atencion',
        back_populates='turnos_area'
    )

    area = db.relationship(
        'Area',
        back_populates='turnos'
    )
    servicio = db.relationship(
        'Servicio'
    )
    doctor = db.relationship(
        'Doctor',
        back_populates='turnos_area'
    )
    historial = db.relationship(
        'HistorialTurno',
        back_populates='turno_area',
        lazy=True
    )


    pausas = db.relationship(
        'PausaTurno',
        back_populates='turno_area',
        lazy=True
    )

    def __repr__(self):
        return f'<TurnoArea {self.numero_turno}>'


# =====================================================
# PAUSAS DE TURNOS
# Cada fila representa una pausa dentro de la atención
# de un turno en un área.
# =====================================================

class PausaTurno(db.Model):
    __tablename__ = 'pausas_turno'

    id = db.Column(
        db.Integer,
        primary_key=True
    )

    turno_area_id = db.Column(
        db.Integer,
        db.ForeignKey('turnos_area.id'),
        nullable=False,
        index=True
    )

    # Código genérico para poder sacar estadísticas.
    # Ejemplos:
    # MEDICAMENTO
    # EQUIPO
    # PERSONAL
    # RESULTADO
    # OTRO
    motivo_codigo = db.Column(
        db.String(50),
        nullable=False,
        default='OTRO'
    )

    # Detalle libre opcional.
    # Ejemplo: "Esperando efecto de gotas"
    motivo = db.Column(
        db.Text,
        nullable=True
    )

    fecha_inicio = db.Column(
        db.DateTime,
        default=datetime.utcnow,
        nullable=False
    )

    fecha_fin = db.Column(
        db.DateTime,
        nullable=True
    )

    # Si es NULL:
    #   funciona como cronómetro.
    #
    # Si tiene valor:
    #   funciona como cuenta regresiva.
    #
    # Ejemplo:
    # 1200 = 20 minutos
    tiempo_objetivo_segundos = db.Column(
        db.Integer,
        nullable=True
    )

    usuario_inicio = db.Column(
        db.String(100),
        nullable=True
    )

    usuario_fin = db.Column(
        db.String(100),
        nullable=True
    )

    turno_area = db.relationship(
        'TurnoArea',
        back_populates='pausas'
    )

    def __repr__(self):
        return (
            f'<PausaTurno '
            f'{self.id} '
            f'turno={self.turno_area_id}>'
        )
# =====================================================
# HISTORIAL / TRAZABILIDAD
# =====================================================

class HistorialTurno(db.Model):
    __tablename__ = 'historial_turnos'

    id = db.Column(db.Integer, primary_key=True)

    turno_area_id = db.Column(
        db.Integer,
        db.ForeignKey('turnos_area.id'),
        nullable=True
    )

    atencion_id = db.Column(
        db.Integer,
        db.ForeignKey('atenciones.id'),
        nullable=False,
        index=True
    )

    accion = db.Column(
        db.String(50),
        nullable=False
    )

    estado_anterior = db.Column(
        db.String(30)
    )

    estado_nuevo = db.Column(
        db.String(30)
    )

    motivo = db.Column(db.Text)

    usuario = db.Column(
        db.String(100)
    )

    fecha_hora = db.Column(
        db.DateTime,
        default=datetime.utcnow,
        nullable=False
    )

    turno_area = db.relationship(
        'TurnoArea',
        back_populates='historial'
    )

    atencion = db.relationship(
        'Atencion',
        back_populates='historial'
    )

    def __repr__(self):
        return f'<HistorialTurno {self.accion}>'


# =====================================================
# PAGOS
# =====================================================

class Pago(db.Model):
    __tablename__ = 'pagos'

    id = db.Column(db.Integer, primary_key=True)

    atencion_id = db.Column(
        db.Integer,
        db.ForeignKey('atenciones.id'),
        nullable=False
    )

    total = db.Column(
        db.Numeric(10, 2),
        nullable=False,
        default=0
    )

    metodo_pago = db.Column(
        db.String(30)
    )

    estado = db.Column(
        db.String(30),
        default='PAGADO',
        nullable=False
    )

    fecha_hora = db.Column(
        db.DateTime,
        default=datetime.utcnow,
        nullable=False
    )

    usuario = db.Column(
        db.String(100)
    )

    atencion = db.relationship(
        'Atencion',
        back_populates='pagos'
    )

    detalles = db.relationship(
        'PagoDetalle',
        back_populates='pago',
        cascade='all, delete-orphan',
        lazy=True
    )

    def __repr__(self):
        return f'<Pago {self.id}>'


# =====================================================
# DETALLE DE PAGOS
# =====================================================

class PagoDetalle(db.Model):
    __tablename__ = 'pago_detalle'

    id = db.Column(db.Integer, primary_key=True)

    pago_id = db.Column(
        db.Integer,
        db.ForeignKey('pagos.id'),
        nullable=False
    )

    servicio_id = db.Column(
        db.Integer,
        db.ForeignKey('servicios.id'),
        nullable=True
    )

    concepto = db.Column(
        db.String(200),
        nullable=False
    )

    cantidad = db.Column(
        db.Integer,
        default=1,
        nullable=False
    )

    precio_unitario = db.Column(
        db.Numeric(10, 2),
        nullable=False
    )

    subtotal = db.Column(
        db.Numeric(10, 2),
        nullable=False
    )

    pago = db.relationship(
        'Pago',
        back_populates='detalles'
    )

    servicio = db.relationship(
        'Servicio'
    )

    def __repr__(self):
        return f'<PagoDetalle {self.concepto}>'


    # =====================================================
# OPERADORES DEL TURNERO
# =====================================================

from flask_login import UserMixin
from werkzeug.security import (
    generate_password_hash,
    check_password_hash
)


class Rol(db.Model):
    """Catálogo central de roles configurables; codigo es la referencia estable."""
    __tablename__ = 'roles'
    id = db.Column(db.Integer, primary_key=True)
    codigo = db.Column(db.String(50), nullable=False)
    __table_args__ = (db.UniqueConstraint('codigo', name='uq_roles_codigo'),)
    nombre = db.Column(db.String(100), nullable=False)
    descripcion = db.Column(db.Text)
    activo = db.Column(db.Boolean, nullable=False, default=True, server_default='true')
    fecha_creacion = db.Column(db.DateTime, nullable=False, server_default=db.func.now())


class Operador(UserMixin, db.Model):

    __tablename__ = 'operadores'

    # =============================================
    # IDENTIFICACIÓN INTERNA
    # =============================================

    id = db.Column(
        db.Integer,
        primary_key=True
    )

    nombre = db.Column(
        db.String(150),
        nullable=False
    )

    usuario = db.Column(
        db.String(80),
        unique=True,
        nullable=False,
        index=True
    )

    # =============================================
    # AUTENTICACIÓN LOCAL
    # =============================================

    password_hash = db.Column(
        db.String(255),
        nullable=True
    )

    proveedor_identidad = db.Column(
        db.String(30),
        nullable=False,
        default='LOCAL',
        server_default='LOCAL'
    )

    # Identificador del usuario en un sistema externo.
    # No es una llave foránea a Maverick.
    id_usuario_externo = db.Column(
        db.String(100),
        nullable=True
    )

    # =============================================
    # PERMISOS Y SEDE
    # =============================================

    rol = db.Column(
        db.String(30),
        db.ForeignKey('roles.codigo', ondelete='RESTRICT'),
        nullable=False,
        default='AREA'
    )

    rol_detalle = db.relationship('Rol', foreign_keys=[rol])

    sede_id = db.Column(
        db.Integer,
        db.ForeignKey('sedes.id'),
        nullable=False
    )

        # =================================================
    # VINCULACIÓN CON MÉDICO
    # =================================================

    doctor_id = db.Column(
        db.Integer,
        db.ForeignKey('doctores.id'),
        nullable=True,
        index=True
    )

    doctor = db.relationship(
        'Doctor',
        foreign_keys=[doctor_id]
    )

    activo = db.Column(
        db.Boolean,
        nullable=False,
        default=True,
        server_default='true'
    )

    sede = db.relationship('Sede')

    # =============================================
    # CONTRASEÑAS
    # =============================================

    def establecer_password(self, password):

        if not password:
            raise ValueError(
                'La contraseña no puede estar vacía'
            )

        self.password_hash = generate_password_hash(
            password
        )

    def verificar_password(self, password):

        if self.proveedor_identidad != 'LOCAL':
            return False

        if not self.password_hash or not password:
            return False

        return check_password_hash(
            self.password_hash,
            password
        )

    # =============================================
    # ESTADO PARA FLASK-LOGIN
    # =============================================

    @property
    def is_active(self):
        return bool(self.activo and self.rol_detalle and self.rol_detalle.activo)

    def __repr__(self):
        return (
            f'<Operador {self.id}: {self.usuario}>'
        )

    
# =====================================================
# CONSULTORIOS
# =====================================================

class Consultorio(db.Model):
    __tablename__ = 'consultorios'

    id = db.Column(
        db.Integer,
        primary_key=True
    )

    sede_id = db.Column(
        db.Integer,
        db.ForeignKey('sedes.id'),
        nullable=False,
        index=True
    )

    area_id = db.Column(
        db.Integer,
        db.ForeignKey('areas.id'),
        nullable=False,
        index=True
    )

    codigo = db.Column(
        db.String(30),
        nullable=False
    )

    nombre = db.Column(
        db.String(120),
        nullable=False
    )

    activo = db.Column(
        db.Boolean,
        nullable=False,
        default=True
    )

    sede = db.relationship('Sede')
    area = db.relationship('Area')

    __table_args__ = (
        db.UniqueConstraint(
            'sede_id',
            'codigo',
            name='uq_consultorio_sede_codigo'
        ),
    )

    def to_dict(self):
        return {
            'id': self.id,
            'sede_id': self.sede_id,
            'area_id': self.area_id,
            'codigo': self.codigo,
            'nombre': self.nombre,
            'activo': self.activo
        }


# =====================================================
# ASIGNACIONES DE MÉDICOS
# =====================================================

class AsignacionDoctor(db.Model):
    __tablename__ = 'asignaciones_doctores'

    id = db.Column(
        db.Integer,
        primary_key=True
    )

    doctor_id = db.Column(
        db.Integer,
        db.ForeignKey('doctores.id'),
        nullable=False,
        index=True
    )

    consultorio_id = db.Column(
        db.Integer,
        db.ForeignKey('consultorios.id'),
        nullable=False,
        index=True
    )

    dia_semana = db.Column(
        db.Integer,
        nullable=False
    )

    hora_inicio = db.Column(
        db.Time,
        nullable=False
    )

    hora_fin = db.Column(
        db.Time,
        nullable=False
    )

    activo = db.Column(
        db.Boolean,
        nullable=False,
        default=True
    )

    doctor = db.relationship('Doctor')

    consultorio = db.relationship(
        'Consultorio',
        backref='asignaciones'
    )

    __table_args__ = (
        db.CheckConstraint(
            'dia_semana BETWEEN 0 AND 6',
            name='ck_asignacion_dia_semana'
        ),
        db.CheckConstraint(
            'hora_fin > hora_inicio',
            name='ck_asignacion_horario'
        ),
    )

    def to_dict(self):
        return {
            'id': self.id,
            'doctor_id': self.doctor_id,
            'consultorio_id': self.consultorio_id,
            'dia_semana': self.dia_semana,
            'hora_inicio': self.hora_inicio.strftime('%H:%M'),
            'hora_fin': self.hora_fin.strftime('%H:%M'),
            'activo': self.activo
        }

# =====================================================
# NOTIFICACIONES ENTRE ÁREAS
# =====================================================

class Notificacion(db.Model):
    __tablename__ = 'notificaciones'

    id = db.Column(db.Integer, primary_key=True)

    sede_id = db.Column(
        db.Integer,
        db.ForeignKey('sedes.id'),
        nullable=False,
        index=True
    )

    area_destino_id = db.Column(
        db.Integer,
        db.ForeignKey('areas.id'),
        nullable=False,
        index=True
    )

    area_origen_id = db.Column(
        db.Integer,
        db.ForeignKey('areas.id'),
        nullable=True
    )

    operador_origen_id = db.Column(
        db.Integer,
        db.ForeignKey('operadores.id'),
        nullable=True
    )

    atencion_id = db.Column(
        db.Integer,
        db.ForeignKey('atenciones.id'),
        nullable=True,
        index=True
    )

    tipo = db.Column(
        db.String(50),
        nullable=False
    )

    titulo = db.Column(
        db.String(150),
        nullable=False
    )

    mensaje = db.Column(
        db.Text,
        nullable=False
    )

    prioridad = db.Column(
        db.String(20),
        nullable=False,
        default='NORMAL'
    )

    referencia_tipo = db.Column(
        db.String(50),
        nullable=True
    )

    referencia_id = db.Column(
        db.Integer,
        nullable=True
    )

    fecha_creacion = db.Column(
        db.DateTime,
        nullable=False,
        default=datetime.utcnow
    )

    activo = db.Column(
        db.Boolean,
        nullable=False,
        default=True
    )

    __table_args__ = (
        db.CheckConstraint(
            "prioridad IN ('NORMAL', 'ALTA', 'URGENTE')",
            name='ck_notificacion_prioridad'
        ),
    )

    def to_dict(self):
        return {
            'id': self.id,
            'sede_id': self.sede_id,
            'area_destino_id': self.area_destino_id,
            'area_origen_id': self.area_origen_id,
            'atencion_id': self.atencion_id,
            'tipo': self.tipo,
            'titulo': self.titulo,
            'mensaje': self.mensaje,
            'prioridad': self.prioridad,
            'referencia_tipo': self.referencia_tipo,
            'referencia_id': self.referencia_id,
            'fecha_creacion': (
                self.fecha_creacion.isoformat()
                if self.fecha_creacion else None
            ),
            'activo': self.activo
        }


# =====================================================
# LECTURAS DE NOTIFICACIONES POR OPERADOR
# =====================================================

class NotificacionLectura(db.Model):
    __tablename__ = 'notificaciones_lecturas'

    id = db.Column(db.Integer, primary_key=True)

    notificacion_id = db.Column(
        db.Integer,
        db.ForeignKey('notificaciones.id'),
        nullable=False,
        index=True
    )

    operador_id = db.Column(
        db.Integer,
        db.ForeignKey('operadores.id'),
        nullable=False,
        index=True
    )

    fecha_lectura = db.Column(
        db.DateTime,
        nullable=False,
        default=datetime.utcnow
    )

    __table_args__ = (
        db.UniqueConstraint(
            'notificacion_id',
            'operador_id',
            name='uq_notificacion_lectura_operador'
        ),
    )

# =====================================================
# ASIGNACIÓN DE OPERADORES A ÁREAS
# TURNERO OFTALMOLÓGICO V2
# =====================================================

class OperadorArea(db.Model):

    __tablename__ = 'operador_areas'

    id = db.Column(
        db.Integer,
        primary_key=True
    )

    operador_id = db.Column(
        db.Integer,
        db.ForeignKey('operadores.id'),
        nullable=False,
        index=True
    )

    sede_id = db.Column(
        db.Integer,
        db.ForeignKey('sedes.id'),
        nullable=False,
        index=True
    )

    area_id = db.Column(
        db.Integer,
        db.ForeignKey('areas.id'),
        nullable=False,
        index=True
    )

    activo = db.Column(
        db.Boolean,
        nullable=False,
        default=True
    )

    fecha_asignacion = db.Column(
        db.DateTime,
        nullable=False,
        default=datetime.utcnow
    )

    operador = db.relationship(
        'Operador',
        foreign_keys=[operador_id]
    )

    sede = db.relationship(
        'Sede',
        foreign_keys=[sede_id]
    )

    area = db.relationship(
        'Area',
        foreign_keys=[area_id]
    )

    __table_args__ = (
        db.UniqueConstraint(
            'operador_id',
            'sede_id',
            'area_id',
            name='uq_operador_sede_area'
        ),
    )

    def to_dict(self):

        return {
            'id': self.id,

            'operador_id': self.operador_id,

            'operador': (
                self.operador.nombre
                if self.operador
                else None
            ),

            'sede_id': self.sede_id,

            'sede': (
                self.sede.nombre
                if self.sede
                else None
            ),

            'area_id': self.area_id,

            'area_codigo': (
                self.area.codigo
                if self.area
                else None
            ),

            'area_nombre': (
                self.area.nombre
                if self.area
                else None
            ),

            'activo': self.activo,

            'fecha_asignacion': (
                self.fecha_asignacion.isoformat()
                if self.fecha_asignacion
                else None
            )
        }


    # =====================================================
# SISTEMA DE PERMISOS - TURNERO V2
# =====================================================

class Permiso(db.Model):
    __tablename__ = 'permisos'

    id = db.Column(db.Integer, primary_key=True)
    codigo = db.Column(db.String(100), unique=True, nullable=False)
    nombre = db.Column(db.String(150), nullable=False)
    descripcion = db.Column(db.Text)
    activo = db.Column(db.Boolean, nullable=False, default=True)


class RolPermiso(db.Model):
    __tablename__ = 'rol_permisos'

    id = db.Column(db.Integer, primary_key=True)
    rol = db.Column(db.String(50), db.ForeignKey('roles.codigo', ondelete='RESTRICT'), nullable=False)
    permiso_id = db.Column(
        db.Integer,
        db.ForeignKey('permisos.id'),
        nullable=False
    )

    __table_args__ = (
        db.UniqueConstraint(
            'rol',
            'permiso_id',
            name='uq_rol_permiso'
        ),
    )


class OperadorPermiso(db.Model):
    __tablename__ = 'operador_permisos'

    id = db.Column(db.Integer, primary_key=True)

    operador_id = db.Column(
        db.Integer,
        db.ForeignKey('operadores.id'),
        nullable=False
    )

    permiso_id = db.Column(
        db.Integer,
        db.ForeignKey('permisos.id'),
        nullable=False
    )

    permitido = db.Column(
        db.Boolean,
        nullable=False
    )

    __table_args__ = (
        db.UniqueConstraint(
            'operador_id',
            'permiso_id',
            name='uq_operador_permiso'
        ),
    )


    # =====================================================
# RECORRIDOS CONFIGURABLES POR SEDE Y SERVICIO
# =====================================================

class RecorridoServicio(db.Model):
    __tablename__ = 'recorridos_servicio'

    id = db.Column(db.Integer, primary_key=True)

    sede_id = db.Column(
        db.Integer,
        db.ForeignKey('sedes.id'),
        nullable=False,
        index=True
    )

    servicio_id = db.Column(
        db.Integer,
        db.ForeignKey('servicios.id'),
        nullable=False,
        index=True
    )

    version = db.Column(
        db.Integer,
        nullable=False,
        default=1
    )

    estado_publicacion = db.Column(
        db.String(20),
        nullable=False,
        default='BORRADOR',
        server_default='BORRADOR'
    )

    activo = db.Column(
        db.Boolean,
        nullable=False,
        default=False
    )

    fecha_creacion = db.Column(
        db.DateTime,
        nullable=False,
        default=datetime.utcnow
    )

    sede = db.relationship('Sede')
    servicio = db.relationship('Servicio')

    pasos = db.relationship(
        'RecorridoPaso',
        back_populates='recorrido',
        order_by='RecorridoPaso.orden'
    )

    __table_args__ = (
        db.UniqueConstraint(
            'sede_id',
            'servicio_id',
            'version',
            name='uq_recorrido_sede_servicio_version'
        ),

        db.CheckConstraint(
            'version > 0',
            name='ck_recorrido_version_positiva'
        ),

        db.Index(
            'uq_recorrido_activo_sede_servicio',
            'sede_id',
            'servicio_id',
            unique=True,
            postgresql_where=db.text('activo IS TRUE')
        ),
    )


class RecorridoPaso(db.Model):
    __tablename__ = 'recorrido_pasos'

    id = db.Column(db.Integer, primary_key=True)

    recorrido_id = db.Column(
        db.Integer,
        db.ForeignKey('recorridos_servicio.id'),
        nullable=False,
        index=True
    )

    area_id = db.Column(
        db.Integer,
        db.ForeignKey('areas.id'),
        nullable=False,
        index=True
    )

    orden = db.Column(
        db.Integer,
        nullable=False
    )

    tipo_paso = db.Column(
        db.String(30),
        nullable=False,
        default='OBLIGATORIO'
    )

    recorrido = db.relationship(
        'RecorridoServicio',
        back_populates='pasos'
    )

    area = db.relationship('Area')

    __table_args__ = (
        db.UniqueConstraint(
            'recorrido_id',
            'orden',
            name='uq_recorrido_paso_orden'
        ),
        db.CheckConstraint(
            'orden > 0',
            name='ck_recorrido_paso_orden_positivo'
        ),
    )


class EventoLlamado(db.Model):
    """Instantánea del llamado público; no contiene datos personales."""
    __tablename__ = 'eventos_llamado'
    id = db.Column(db.BigInteger, primary_key=True)
    sede_id = db.Column(db.Integer, db.ForeignKey('sedes.id'), nullable=False)
    area_id = db.Column(db.Integer, db.ForeignKey('areas.id'), nullable=False)
    turno_area_id = db.Column(db.Integer, db.ForeignKey('turnos_area.id'), nullable=False)
    fecha_turno = db.Column(db.Date, nullable=False)
    numero_publico = db.Column(db.String(30), nullable=False)
    destino = db.Column(db.String(100), nullable=False)
    fecha_llamado = db.Column(db.DateTime, nullable=False)  # UTC, igual que TurnoArea
    punto_id = db.Column(db.Integer, db.ForeignKey('consultorios.id', name='fk_evento_punto'), nullable=True)
    clave_rellamado = db.Column(db.String(36), nullable=True)

    __table_args__ = (
        db.Index('ix_eventos_llamado_sede_id', 'sede_id', 'id'),
        db.Index('ix_evento_sede_fecha_area_id', 'sede_id', 'fecha_llamado', 'area_id', 'id'),
        db.UniqueConstraint('clave_rellamado', name='uq_evento_clave_rellamado'),
        db.CheckConstraint(
            "numero_publico ~ '^A-[0-9]{3,}$'",
            name='ck_eventos_llamado_numero_publico',
        ),
    )


class PantallaTurnero(db.Model):
    """Configuración de una televisión; no concede acceso al feed."""
    __tablename__ = 'pantallas_turnero'
    id = db.Column(db.Integer, primary_key=True)
    sede_id = db.Column(db.Integer, db.ForeignKey('sedes.id'), nullable=False)
    codigo = db.Column(db.String(30), nullable=False)
    nombre = db.Column(db.String(100), nullable=False)
    activo = db.Column(db.Boolean, nullable=False, default=True)
    voz_activa = db.Column(db.Boolean, nullable=False, default=True)
    version = db.Column(db.Integer, nullable=False, default=1)
    credencial_hash = db.Column(db.String(64), nullable=True)
    visto_utc = db.Column(db.DateTime, nullable=True)
    distribucion = db.Column(db.Integer, nullable=False, default=0, server_default='0')
    escala = db.Column(db.Integer, nullable=False, default=100, server_default='100')
    volumen = db.Column(db.Integer, nullable=False, default=100, server_default='100')
    velocidad = db.Column(db.Integer, nullable=False, default=90, server_default='90')
    repeticiones = db.Column(db.Integer, nullable=False, default=1, server_default='1')
    __table_args__ = (
        db.UniqueConstraint('sede_id', 'codigo', name='uq_pantalla_turnero_codigo'),
        db.UniqueConstraint('id', 'sede_id', name='uq_pantalla_turnero_sede'),
        db.CheckConstraint('version > 0', name='ck_pantalla_turnero_version'),
        db.UniqueConstraint('credencial_hash', name='uq_pantalla_credencial_hash'),
        db.CheckConstraint('distribucion IN (0,1,2,4,6,9)', name='ck_pantalla_distribucion'),
        db.CheckConstraint('escala BETWEEN 80 AND 150', name='ck_pantalla_escala'),
        db.CheckConstraint('volumen BETWEEN 0 AND 100', name='ck_pantalla_volumen'),
        db.CheckConstraint('velocidad BETWEEN 60 AND 140', name='ck_pantalla_velocidad'),
        db.CheckConstraint('repeticiones BETWEEN 1 AND 3', name='ck_pantalla_repeticiones'),
    )


class PantallaTurneroArea(db.Model):
    __tablename__ = 'pantallas_turnero_areas'
    pantalla_id = db.Column(db.Integer, primary_key=True)
    area_id = db.Column(db.Integer, primary_key=True)
    sede_id = db.Column(db.Integer, nullable=False)
    __table_args__ = (
        db.ForeignKeyConstraint(
            ['pantalla_id', 'sede_id'], ['pantallas_turnero.id', 'pantallas_turnero.sede_id'],
            name='fk_pantalla_area_pantalla', ondelete='CASCADE',
        ),
        db.ForeignKeyConstraint(
            ['sede_id', 'area_id'], ['sede_areas.sede_id', 'sede_areas.area_id'],
            name='fk_pantalla_area_sede_area',
        ),
    )


class PlanTurnoAnonimo(db.Model):
    """Congela el itinerario por áreas previo a iniciar el tránsito."""
    __tablename__ = 'planes_turno_anonimo'
    atencion_id = db.Column(db.Integer, db.ForeignKey('atenciones.id'), primary_key=True)
    areas = db.Column(db.JSON, nullable=False)
    __table_args__ = (
        db.CheckConstraint("json_typeof(areas) = 'array' AND json_array_length(areas) > 0",
                           name='ck_plan_anonimo_areas'),
    )
