"""Contrato de entrada y destino; no usa Flask ni PostgreSQL."""
import importlib.util
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("emision_t201b", ROOT / "app" / "emision_anonima.py")
mod = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = mod
spec.loader.exec_module(mod)


class EmisionTests(unittest.TestCase):
    def setUp(self):
        self.peticion = {"sede_id": 1, "servicio_id": 2, "idempotencia": str(uuid4())}
        self.config = SimpleNamespace(area_previa_id=6, servicio=SimpleNamespace(area_id=8))

    def test_validacion(self):
        p = mod.validar_peticion(self.peticion)
        self.assertEqual((p.sede_id, p.servicio_id, p.area_id), (1, 2, None))
        self.assertEqual(len(p.folio), 29)
        self.assertEqual(p.folio, mod.validar_peticion(self.peticion).folio)

    def test_clave_completa(self):
        otro = dict(self.peticion, idempotencia=str(uuid4()))
        self.assertNotEqual(mod.validar_peticion(otro).folio, mod.validar_peticion(self.peticion).folio)

    def test_rechaza_datos_personales(self):
        for campo in ("nombre", "paciente_id", "telefono", "cita_id", "observaciones", "afiliado"):
            with self.subTest(campo=campo), self.assertRaises(mod.EmitirError):
                mod.validar_peticion(dict(self.peticion, **{campo: "dato"}))

    def test_rechaza_ids_invalidos(self):
        for valor in (0, -1, True, "1", 1.5, 2**31):
            with self.subTest(valor=valor), self.assertRaises(mod.EmitirError):
                mod.validar_peticion(dict(self.peticion, sede_id=valor))

    def test_rechaza_clave_invalida(self):
        for clave in (None, "x", "00000000-0000-0000-0000-000000000000"):
            with self.subTest(clave=clave), self.assertRaises(mod.EmitirError):
                mod.validar_peticion(dict(self.peticion, idempotencia=clave))

    def test_recorrido_publicado_manda(self):
        self.assertEqual(mod.resolver_area_inicio(self.config, {"success": True, "area_inicial_id": 3},
                                                lambda *_: self.fail("No aplicar fallback"), 1), 3)

    def test_previa_de_servicio(self):
        llamadas = []
        def resolver(sede, area):
            llamadas.append((sede, area))
            return {"valido": True, "recorrido": [{"area_id": 4}, {"area_id": 6}]}
        self.assertEqual(mod.resolver_area_inicio(self.config, {"accion": "SIN_RECORRIDO"}, resolver, 1), 4)
        self.assertEqual(llamadas, [(1, 6)])

    def test_rechaza_recorrido_incompleto(self):
        with self.assertRaises(mod.EmitirError):
            mod.resolver_area_inicio(self.config, {"accion": "RECORRIDO_SIN_PASOS"}, lambda *_: {}, 1)
        with self.assertRaises(mod.EmitirError):
            mod.resolver_area_inicio(self.config, {"accion": "SIN_RECORRIDO"}, lambda *_: {"valido": False}, 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
