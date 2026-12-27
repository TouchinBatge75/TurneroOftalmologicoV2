# T2.01B — Emisión anónima autenticada (piloto backend)
Base T2.01A validada contra PostgreSQL temporal (2026-12-27): cadena de
migraciones, preservación, 16 reservas concurrentes, aislamiento, rollback,
restricciones y protección del downgrade. Ninguna migración en BD habitual.

## Contrato
POST /api/turnos/anonimos; activar sólo en entorno de prueba con
TURNERO_EMISION_ANONIMA=1 y migración T2.01A aplicada. Por defecto deshabilitado.
El Blueprint central exige sesión, CSRF, permiso recepcion_registrar,
sede propia y asignación activa a CAJA, como la recepción histórica.
No abrir esta ruta de forma pública ni utilizarla todavía en el kiosco.

JSON: sede_id (int), servicio_id (int), idempotencia (UUID v4 generado por
el cliente una vez por intento), area_id opcional. Se rechaza cualquier campo extra.
201 emisión nueva; 200 repetición de la misma emisión. El folio interno codifica
el UUID completo, sin datos de paciente. Se comprueba sede, operador, servicio y
área explícita; los reintentos equivalentes devuelven el identificador y número
originales. El lock de PostgreSQL y la unicidad del folio impiden dos visitas
con la misma clave. No confundir clave aleatoria con un token de autorización.
La respuesta incluye fecha, número público estable, identificadores de visita,
turno inicial, sede y área inicial. No devuelve expediente, nombre ni cobros.

## Límites deliberados
- Piloto sólo de recepción autenticada, un servicio interno por visita; el
  kiosco y selector múltiple quedan para etapas posteriores.
- Primer paso de recorrido publicado o área previa del servicio/área destino.
  Un area_id manual sólo confirma el inicio configurado; no puede saltarlo.
  La selección libre de destinos compatibles aún se diseñará/validará.
- Reutiliza Atencion, TurnoArea, AtencionServicio e historial; alias público en
  nombre_paciente (columna antigua obligatoria), sin Paciente, Cita ni Pago.
  SIN_CITA y afiliado=False son compatibilidad interna, no datos recolectados.
- Cada servicio anónimo inicial se crea sin requisito de cobro.
  Flujos antiguos de servicios adicionales, cobro y afiliación aún existen:
  no habilitar producción hasta revisar y bloquear esos caminos para anónimos.
- El numero_turno por área conserva su formato interno. La API añade
  numero_publico en serializers principales y cola de área. Aún no hay UI,
  integración de pantallas, kiosco ni adaptación integral de paneles.
- No cambia la migración ni se ejecuta en entorno existente. Si se reconstruye
  la aplicación con modelos T2.01A, requiere aplicar migraciones primero
  en una base aislada. NO reiniciar ni reconstruir el web existente.

## Validación
py -3.11 tests/test_emision_anonima_t201b.py
py -3.11 tests/test_numeracion_t201a.py
py -3.11 tests/test_contrato_turnos_t102.py

Pruebas aisladas de contrato, no una certificación del endpoint.
Siguiente etapa: integración Flask/PostgreSQL en contenedor desechable;
verificar permisos, CSRF, reintentos concurrentes, destino, transacción e historial.
