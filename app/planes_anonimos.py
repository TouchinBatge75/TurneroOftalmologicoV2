"""Plan de tránsito anónimo: publicado versionado o cadena de previas congelada."""
from app import db
from app.models import AtencionServicio, PlanTurnoAnonimo, RecorridoPaso, TurnoArea


def construir_plan(config, asignacion, resolver, sede_id):
    if asignacion.get("success"):
        pasos = RecorridoPaso.query.filter_by(recorrido_id=asignacion["recorrido_id"]).order_by(
            RecorridoPaso.orden, RecorridoPaso.id).all()
        if not pasos or pasos[0].id != asignacion["paso_actual_id"]:
            raise ValueError("Recorrido publicado incompleto")
        return [p.area_id for p in pasos]
    if asignacion.get("accion") != "SIN_RECORRIDO":
        raise ValueError("Recorrido publicado no disponible")
    final = config.servicio.area_id
    previo = config.area_previa_id
    def cadena(area):
        resultado = resolver(sede_id, area)
        if not resultado.get("valido") or not resultado.get("recorrido"):
            raise ValueError("Cadena de áreas no válida")
        return [p["area_id"] for p in resultado["recorrido"]]
    destino = cadena(final)
    if not previo:
        return destino
    anteriores = cadena(previo)
    # Una previa de servicio añade tránsito, pero jamás salta previas del área final.
    if final in anteriores or (len(destino)>1 and anteriores[-len(destino[:-1]):] != destino[:-1]):
        raise ValueError("Las áreas previas del servicio y del destino son incompatibles")
    return anteriores+[final]


def plan_visita(atencion, motor):
    items = AtencionServicio.query.filter_by(atencion_id=atencion.id).order_by(AtencionServicio.id).all()
    if len(items)!=1 or items[0].requiere_pago or items[0].modalidad!="INTERNO" or items[0].estado!="PENDIENTE":
        raise ValueError("La visita no tiene un único servicio interno pendiente sin cobro")
    item=items[0]
    plan=db.session.get(PlanTurnoAnonimo,atencion.id)
    if item.recorrido_id:
        pasos=RecorridoPaso.query.filter_by(recorrido_id=item.recorrido_id).order_by(RecorridoPaso.orden,RecorridoPaso.id).all()
        if not pasos or item.recorrido.sede_id!=atencion.sede_id or item.recorrido.servicio_id!=item.servicio_id:
            raise ValueError("Recorrido versionado inconsistente")
        ruta=[p.area_id for p in pasos]
    else:
        pasos=[]
        if plan:
            ruta=plan.areas
        else:
            config=motor.obtener_servicio_en_sede(atencion.sede_id,item.servicio_id)
            if config is None or config.modalidad!="INTERNO":
                raise ValueError("Servicio ya no disponible")
            ruta=construir_plan(config,{"accion":"SIN_RECORRIDO"},
                                motor.resolver_recorrido_area_sede,atencion.sede_id)
    if plan and plan.areas!=ruta:
        raise ValueError("El itinerario congelado no coincide con la versión del recorrido")
    visitas=TurnoArea.query.filter_by(atencion_id=atencion.id).order_by(TurnoArea.id).all()
    reales=[v.area_id for v in visitas]
    if not reales or reales!=ruta[:len(reales)] or any(v.estado!="FINALIZADO" for v in visitas[:-1]):
        raise ValueError("El tránsito histórico no coincide con el itinerario; requiere revisión")
    pos=len(reales)-1
    if pasos and item.paso_actual_id!=pasos[pos].id:
        raise ValueError("Paso actual inconsistente; requiere revisión")
    siguiente=ruta[pos+1] if pos+1<len(ruta) else None
    if siguiente is not None and not motor.area_disponible_en_sede(atencion.sede_id,siguiente):
        raise ValueError("La siguiente área no está habilitada")
    return item, plan, ruta, pos, pasos, siguiente
