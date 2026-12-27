"""Contrato de regresión aislado del motor existente; no usa una BD."""
import ast
import unittest
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]


class SessionDouble:
    def __init__(self):
        self.historial = []

    def add(self, row):
        self.historial.append(row)


def cargar_core(session):
    source = ROOT / "app" / "routes.py"
    module = ast.parse(source.read_text(encoding="utf-8-sig"))
    fn = next(n for n in module.body if isinstance(n, ast.FunctionDef)
              and n.name == "aplicar_accion_turno")
    namespace = {
        "datetime": datetime,
        "HistorialTurno": SimpleNamespace,
        "db": SimpleNamespace(session=session),
    }
    exec(compile(ast.Module(body=[fn], type_ignores=[]), str(source), "exec"),
         namespace)
    return namespace["aplicar_accion_turno"]


class ContratoTurnos(unittest.TestCase):
    def setUp(self):
        self.session = SessionDouble()
        self.core = cargar_core(self.session)
        self.turno = SimpleNamespace(id=10, atencion_id=20, estado="ESPERA",
                                     veces_omitido=0)

    def test_llamar(self):
        self.assertIs(self.core(self.turno, "LLAMAR", "operador"), self.turno)
        self.assertEqual(self.turno.estado, "LLAMADO")
        self.assertIsInstance(self.turno.fecha_llamado, datetime)
        h = self.session.historial[0]
        self.assertEqual((h.turno_area_id, h.atencion_id), (10, 20))
        self.assertEqual((h.estado_anterior, h.estado_nuevo), ("ESPERA", "LLAMADO"))
        self.assertEqual((h.accion, h.usuario), ("TURNO_LLAMADO", "operador"))

    def test_iniciar(self):
        self.turno.estado = "LLAMADO"
        self.core(self.turno, "INICIAR")
        self.assertEqual(self.turno.estado, "EN_ATENCION")
        self.assertIsInstance(self.turno.fecha_inicio, datetime)
        self.assertEqual(self.session.historial[0].accion, "ATENCION_INICIADA")

    def test_omitir(self):
        self.turno.estado = "LLAMADO"
        self.core(self.turno, "OMITIR")
        self.assertEqual(self.turno.estado, "ESPERA")
        self.assertEqual(self.turno.veces_omitido, 1)
        self.assertIsInstance(self.turno.ultima_omision, datetime)
        self.assertEqual(self.session.historial[0].accion, "TURNO_OMITIDO")

    def test_transiciones_invalidas_no_escriben(self):
        casos = [("LLAMADO", "LLAMAR"), ("ESPERA", "INICIAR"),
                 ("ESPERA", "OMITIR"), ("FINALIZADO", "LLAMAR"),
                 ("ESPERA", "DESCONOCIDA")]
        for estado, accion in casos:
            with self.subTest(estado=estado, accion=accion):
                self.turno.estado = estado
                with self.assertRaises(ValueError):
                    self.core(self.turno, accion)
                self.assertEqual(self.turno.estado, estado)
                self.assertEqual(self.session.historial, [])

    def test_ciclo_llamar_omitir_llamar_iniciar(self):
        for accion in ("LLAMAR", "OMITIR", "LLAMAR", "INICIAR"):
            self.core(self.turno, accion)
        self.assertEqual(self.turno.estado, "EN_ATENCION")
        self.assertEqual(self.turno.veces_omitido, 1)
        self.assertEqual(len(self.session.historial), 4)

    def test_turno_inexistente(self):
        with self.assertRaises(ValueError):
            self.core(None, "LLAMAR")
        self.assertEqual(self.session.historial, [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
