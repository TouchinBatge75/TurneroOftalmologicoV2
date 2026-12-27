# T4.01–T4.04 — Operación, médicos, kiosco y supervisión

## Activación y alcance

Sólo en el piloto temporal: TURNERO_EMISION_ANONIMA=1,
TURNERO_EVENTOS_LLAMADO=1, TURNERO_PANTALLAS=1, TURNERO_VISOR=1 y
TURNERO_OPERACION_ANONIMA=1. Esta última flag está desactivada por defecto.
La migración t40100000001 agrega planes de tránsito, dos índices, el permiso
supervision_ver y el rol KIOSCO (sin permisos concedidos automáticamente).
No contiene ALTER destructivo ni transforma las visitas anteriores.

La aplicación permanece independiente de Maverick. Un turno es una visita
anónima numerada por sede y fecha. Caja es una área de tránsito, nunca un cobro.
Los permisos del operador y sus áreas se revisan en servidor. No se cambian
los permisos administrativos históricos ni se conceden permisos a todo un rol
automáticamente. El modo nuevo rechaza las rutas antiguas de operación clínica
y envío arbitrario; no habilitarlo en una sede mixta con visitas nominales.
La flag es global por proceso, no un interruptor por sede.

## Configuración por administración

1. Crear/habilitar sedes, áreas con cola, servicios internos y destino inicial
   en los catálogos existentes. Si hay un recorrido publicado se emplea su
   versión; si no, se utiliza la cadena de áreas previas/área final. Configurar
   un único servicio por visita; no se pide nombre, expediente, cita ni pago.
2. Crear operadores y asignarlos a su sede y áreas, con turnos_ver y los
   permisos turnos_llamar, turnos_iniciar, turnos_omitir, turnos_pausar,
   turnos_reanudar, turnos_mover, turnos_finalizar según sus funciones.
3. En Pantallas > Puntos de atención configurar ventanillas y consultorios.
   En Asignaciones médicas (desde Roles), vincular los médicos activos a
   puntos de atención. Vincular además un operador MEDICO activo a su Doctor
   y área; conceder turnos_ver y las acciones necesarias. El servidor no
   deriva a un médico sin cuenta operativa autorizada.
4. Supervisión: ADMIN con admin_acceder puede consultar cualquier sede.
   El permiso supervision_ver habilita sólo sede/áreas activas asignadas
   para otros operadores. El supervisor no recibe acciones operativas por ello.
5. Kiosco: crear operador con rol KIOSCO, asignarlo a CAJA de su sede y
   conceder recepcion_registrar. Sólo dispone de emisión, opciones, sesión y
   recursos estáticos; no consulta colas ni perfiles. Imprime un comprobante
   con el diálogo del navegador (no impresión térmica silenciosa).
6. Pantallas: ver T301CDE_VISOR.md. Vincular cada dispositivo en perfil separado.

## Operación y consistencia

/operacion y /api/operacion trabajan por áreas asignadas: colas de espera,
llamados, en atención, pausados; tiempos, historial reciente y detalle de ruta.
Todos los operadores emplean el mismo panel. Los médicos ven sólo sus turnos;
los no médicos, turnos sin médico asignado. Si existe más de un médico
asignable, la selección es explícita. Se valida el punto del llamado. Los
horarios de asignación existentes se guardan y comprueban por solapamiento,
pero **no** filtran la atención automáticamente: falta aprobar la convención
del día de semana y reglas de guardias, sustituciones y turnos fuera de horario.
Desactivar una asignación con turnos activos no está permitido en modo nuevo.

Máquina de estados histórica: espera -> llamado -> atención; omitir regresa
a espera; pausa/reanudación preservan el turno. Llamar/rellamar emite evento
en la misma transacción; la clave UUID de rellamado evita duplicar reintentos.
Llamar dos veces desde dos operadores no genera dos eventos. El orden de
bloqueo en la operación nueva es atención -> turno -> registro de llamado.
La emisión y numeración se mantienen idempotentes y transaccionales.

Plan congelado al emitir. La ruta publicada se conserva incluso al archivar
su versión; la ruta fallback congela las áreas. El avance sólo permite el
siguiente paso habilitado, conserva el número y actualiza paso actual.
Finalizar sólo en el último paso (servicio completado y visita finalizada).
No se permiten desvíos, retornos opcionales, bifurcaciones, múltiples servicios
ni saltos manuales en este piloto. Para turnos anónimos previos, se adopta un
plan al avanzar sólo cuando todo el historial coincide exactamente; si no,
se bloquea el avance para revisión, sin modificar historial. Desactivar áreas
o médicos con operación en curso requiere coordinación del administrador.
El modelo nominal histórico permanece, no se elimina ni se reescribe.

## Supervisión y significado de los indicadores

/api/supervision/indicadores consulta datos de PostgreSQL: visitas emitidas,
activas y finalizadas, colas por estado, omisiones (cantidad de eventos),
promedios de espera desde entrada a inicio y atención desde inicio a fin
(incluye pausas). Filtro de 1–93 días por fecha de emisión, no por fecha de
cada movimiento, y por área por la que pasó una visita. Una visita puede
aparecer en varias áreas, no sumar áreas como si fueran pacientes únicos.
Ausencia de muestra = sin promedio, no cero ficticio. Cargas por área
orientan sobre cuellos de botella; no se inventa un SLA. Estado de pantalla
según último contacto, con margen de 65 s. No implica que el televisor esté
encendido ni que la voz haya sido audible.

## Validación y piloto

Ejecutar primero la etapa T3 y sus pruebas, después T4.
python scripts/validar_t4_operacion.py: PostgreSQL desechable, emisión/kiosco,
permisos, concurrencia, rellamado, pausa, rollback forzado, avance, médico,
archivo de versión, supervisión y prueba HTTP de carga de referencia.
python scripts/piloto_visual_t4.py: datos sintéticos, ocho áreas, dos médicos,
cuatro llamados previos, pantalla configurada. Imprime URL de puerto efímero y
usuarios/contraseña temporales. Abrir TV en otro perfil. Para oír un llamado,
hacer uno nuevo después de activar audio. Detener con Ctrl+C.
No ejecutar db upgrade, docker compose down/up/build ni cambiar .env real.

La protección del modo nuevo no equivale a una auditoría de seguridad de la
totalidad de rutas legacy. Los catálogos y el editor de recorridos existentes
requieren validación adicional antes de producción. Los límites operativos
de visualización son 200 turnos activos por consulta y 30 de historial
reciente; los conteos siguen siendo completos. No se implementó paginación
operativa completa. Ver informe de auditoría para el estado de pruebas.
