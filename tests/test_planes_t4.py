"""Contrato puro de planes. Ejecuta la función real sin Flask ni PostgreSQL."""
import ast
from pathlib import Path
from types import SimpleNamespace as NS
import unittest

src=Path(__file__).resolve().parents[1]/"app"/"planes_anonimos.py"
node=next(n for n in ast.parse(src.read_text(encoding="utf-8")).body if isinstance(n,ast.FunctionDef) and n.name=="construir_plan")
ns={}
exec(compile(ast.Module(body=[node],type_ignores=[]),str(src),"exec"),ns)
construir=ns["construir_plan"]


class PlanTests(unittest.TestCase):
    def config(self,previo=None,final=3):
        return NS(area_previa_id=previo,servicio=NS(area_id=final))

    def resolver(self,datos):
        return lambda sede,area:{"valido":area in datos,"recorrido":[{"area_id":x} for x in datos.get(area,[])]}

    def test_directo(self):
        self.assertEqual(construir(self.config(),{"accion":"SIN_RECORRIDO"},self.resolver({3:[3]}),1),[3])

    def test_previa_servicio_y_area_final(self):
        self.assertEqual(construir(self.config(2),{"accion":"SIN_RECORRIDO"},self.resolver({2:[1,2],3:[1,2,3]}),1),[1,2,3])

    def test_previa_extra(self):
        self.assertEqual(construir(self.config(2),{"accion":"SIN_RECORRIDO"},self.resolver({2:[1,2],3:[3]}),1),[1,2,3])

    def test_conflicto(self):
        with self.assertRaises(ValueError):
            construir(self.config(2),{"accion":"SIN_RECORRIDO"},self.resolver({2:[2],3:[1,3]}),1)

    def test_ciclo_o_no_disponible(self):
        with self.assertRaises(ValueError):
            construir(self.config(2),{"accion":"SIN_RECORRIDO"},self.resolver({3:[3]}),1)

    def test_publicado(self):
        pasos=[NS(id=9,area_id=4),NS(id=10,area_id=3)]
        q=NS(filter_by=lambda **kw:NS(order_by=lambda *a:NS(all=lambda:pasos)))
        ns["RecorridoPaso"]=NS(query=q,orden=0,id=0)
        self.assertEqual(construir(self.config(2),{"success":True,"recorrido_id":1,"paso_actual_id":9},
            lambda *_:self.fail("No usar fallback"),1),[4,3])
        with self.assertRaises(ValueError):
            construir(self.config(),{"success":True,"recorrido_id":1,"paso_actual_id":99},self.resolver({}),1)


if __name__=="__main__":
    unittest.main(verbosity=2)
