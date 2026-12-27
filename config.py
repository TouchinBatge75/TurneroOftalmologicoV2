import os
from dotenv import load_dotenv

load_dotenv()


class Config:
    SECRET_KEY = os.getenv(
        'SECRET_KEY',
        'clave-desarrollo-temporal'
    )

    SQLALCHEMY_DATABASE_URI = os.getenv('DATABASE_URL')

    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = 'Lax'
    SESSION_COOKIE_SECURE = os.getenv('TURNERO_COOKIE_SECURE', '0') == '1'

    # Piloto deshabilitado por defecto. No activar antes de migrar una BD de pruebas.
    TURNERO_EMISION_ANONIMA = os.getenv('TURNERO_EMISION_ANONIMA', '0') == '1'
    TURNERO_EVENTOS_LLAMADO = os.getenv('TURNERO_EVENTOS_LLAMADO', '0') == '1'
    TURNERO_PANTALLAS = os.getenv('TURNERO_PANTALLAS', '0') == '1'
    TURNERO_VISOR = os.getenv('TURNERO_VISOR', '0') == '1'
    TURNERO_OPERACION_ANONIMA = os.getenv('TURNERO_OPERACION_ANONIMA', '0') == '1'
    TURNERO_LOGO_PANTALLA = os.getenv('TURNERO_LOGO_PANTALLA', '')

    ESTACIONES = {
        1: 'Recepción',
        2: 'Trabajo Social',
        3: 'Gabinete',
        4: 'Consulta Médica',
        5: 'Farmacia',
        6: 'Asesoría Visual',
        7: 'Salida'
    }

    SUBESTACIONES_GABINETE = {
        'TOMA_CALCULOS': 'Toma de Cálculos',
        'AGUDEZA_VISUAL': 'Agudeza Visual',
        'PRESION_INTRAOCULAR': 'Presión Intraocular',
        'QUERATOMETRIA': 'Queratometría',
        'REFRACCION': 'Refracción',
        'CALCULO_LIO': 'Cálculo de LIO'
    }