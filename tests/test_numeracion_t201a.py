"""Pruebas aisladas: no importa Flask ni conecta a PostgreSQL."""
from datetime import date, datetime
import importlib.util
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("numeracion_t201a", ROOT / "app" / "numeracion_turnos.py")
mod = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = mod
spec.loader.exec_module(mod)


class NumeracionTests(unittest.TestCase):
    def test_formato(self):
        for n, esperado in [(1, "A-001"), (12, "A-012"), (999, "A-999"), (1000, "A-1000")]:
            with self.subTest(n=n):
                self.assertEqual(mod.formatear_numero_publico(n), esperado)

    def test_rechaza_consecutivo_invalido(self):
        for n in (0, -1, True, 1.2, "1", None):
            with self.subTest(n=n), self.assertRaises(ValueError):
                mod.formatear_numero_publico(n)

    def test_identidad_inmutable(self):
        numero = mod.NumeroTurno(date(2026, 12, 26), 7)
        self.assertEqual(numero.numero_publico, "A-007")
        self.assertEqual(numero.fecha_operativa, date(2026, 12, 26))
        with self.assertRaises(AttributeError):
            numero.consecutivo = 8

    def test_rechaza_fecha_no_operativa(self):
        for fecha in ("2026-12-26", datetime(2026, 12, 26), None):
            with self.subTest(fecha=fecha), self.assertRaises(ValueError):
                mod.NumeroTurno(fecha, 1)

    def test_rechaza_sede_invalida_antes_de_consultar(self):
        for sede in (None, 0, -2, True, "3"):
            with self.subTest(sede=sede), self.assertRaises(ValueError):
                mod.reservar_numero_turno(None, sede)

    def test_reserva_no_confirma_transaccion(self):
        llamadas = []
        class SesionDoble:
            def execute(self, sentencia, parametros):
                llamadas.append((sentencia, parametros))
                return SimpleNamespace(one=lambda: (date(2026, 12, 26), 3))
        # Doble de TextClause; no simula concurrencia ni SQL ejecutado.
        with patch.dict(sys.modules, {"sqlalchemy": SimpleNamespace(text=lambda sql: sql)}):
            numero = mod.reservar_numero_turno(SesionDoble(), 18)
        self.assertEqual(numero.numero_publico, "A-003")
        self.assertEqual(llamadas, [(mod.SQL_RESERVA, {"sede_id": 18})])

    def test_sql_usa_fecha_de_postgresql_y_upsert(self):
        self.assertIn("statement_timestamp()", mod.SQL_RESERVA)
        self.assertIn(mod.ZONA_OPERATIVA, mod.SQL_RESERVA)
        self.assertIn("ON CONFLICT (sede_id, fecha_operativa)", mod.SQL_RESERVA)
        self.assertIn("ultimo_numero + 1", mod.SQL_RESERVA)
        self.assertIn("RETURNING fecha_operativa, ultimo_numero", mod.SQL_RESERVA)


if __name__ == "__main__":
    unittest.main(verbosity=2)
