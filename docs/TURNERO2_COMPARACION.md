# Turnero 2.0 — T1.02: línea base
Fecha: 2026-12-26
Base del proyecto: Turnero, feature/recorridos-configurables, d5a6f4f.
Referencia: Maverick, m1-03-seguridad, 8a7b6bf.
No reemplazar el repositorio ni reiniciar el historial.

## Comparación estática
- routes.py: 69 funciones compartidas de nivel superior; 48 con AST idéntico.
  Entre ellas aplicar_accion_turno, mover_turno_a_area, obtener_turnos_area_sede,
  llamar, iniciar, omitir, pausar, reanudar, finalizar y transicionar.
- models.py: 31 clases compartidas; 27 con AST idéntico. Atencion, TurnoArea,
  PausaTurno, HistorialTurno, Servicio, SolicitudArea, RecorridoServicio y
  RecorridoPaso son idénticos en su definición.
- recorridos.py (12 funciones) y card_atencion.py son idénticos al comparar
  el texto normalizado. La lógica base YA EXISTE.
- Turnero: 24 migraciones en el ZIP, cabeza d2686ead492d.
  Maverick: 46, cabeza d103d04d26c4. No importar migraciones clínicas.
- Maverick incorpora seguridad de sesión, auditoría, gestión de personal médico,
  ocupaciones de consultorios y otras funciones que requieren revisión selectiva.
- No se ha ejecutado el servidor, ni accedido a una base de datos.

## Alcance confirmado
Turnos sin identidad de paciente, independientes de Maverick; áreas y recorridos
configurables por sede; Caja sin cobros; pantallas de llamados por voz.
No eliminar de inmediato datos existentes ni tablas, ni reutilizar su información
en el ambiente de validación. Usar una base independiente de pruebas.

## Hallazgos
- registrar_control exige nombre o paciente y crea/actualiza Paciente; la UI
  de recepción pide nombre, apellidos y afiliación. Sustituir el ingreso y revisar
  listados y serializadores antes de retirar los datos nominales.
- crear_turno legacy crea Atencion e historial, pero no TurnoArea. No usarlo
  para la emisión anónima como está.
- TurnoArea.numero_turno se genera por área y por id; acordar si el folio público
  único debe mantenerse en toda la visita y reiniciarse por día/sede.
- Verificar concurrencia en PostgreSQL: lectura/validación/escritura de estado,
  llamadas simultáneas y una historia consistente en la misma transacción.
- Conservar permisos y aislamiento por sede; desacoplar decisiones clínicas
  y cobro sin abrir endpoints. No copiar auth de Maverick sin dependencias.
- Revisar requerimientos de emisión, prioridad, cancelación y cierre antes
  de programar T2.

## Entrega T1.02
Sólo documentación y contrato aislado de tres acciones existentes. No cambios
en código aplicativo, configuración, migraciones, datos ni secretos.
Ejecutar desde raíz: py -3.11 tests/test_contrato_turnos_t102.py
El test compila sólo la función original con dobles de ORM e historial;
no prueba Flask, seguridad, concurrencia ni PostgreSQL.
