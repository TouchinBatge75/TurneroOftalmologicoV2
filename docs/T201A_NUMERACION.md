# T2.01A — Numeración de visitas anónimas
Base: feature/turnero-v2 (derivada de d5a6f4f). Alcance confirmado el 26-12-2026:
reinicio diario por sede, número estable durante recorrido, recepción y kiosco,
destino inicial seleccionado o configurado por servicio.

Esta subetapa sólo prepara esquema y generador. No activa recepción anónima,
kiosco, llamadas, migraciones ni cambios de interfaz. No se modifica ningún dato.

## Diseño
- El folio interno Atencion.folio sigue siendo globalmente único.
- La identidad pública se compone de sede, fecha_turno y consecutivo_turno.
  Ejemplo: A-001. A partir de 999 se amplía naturalmente (A-1000).
- La fecha operativa se obtiene de PostgreSQL, zona America/Mexico_City. Es una
  decisión de implementación inicial para todas las sedes de Veracruz;
  parametrizar si se incorporan sedes con otras zonas. El día se fija al
  comenzar la sentencia de reserva, nunca al desplazarse a otra área.
- La restricción única impide repetir el número para sede y fecha.
- Las columnas nuevas son nulas para registros anteriores: no hay backfill ni
  eliminación de nombres. El check impide ligar numeración anónima a paciente o cita.
  En T2.01B se deberá llenar nombre_paciente únicamente con el alias A-XXX para
  compatibilidad del campo no nulo, sin almacenar nombres personales.
- El generador utiliza UPSERT atómico por sede/día y no hace commit. En T2.01B,
  reserva + atención + turno inicial + historial se confirmarán juntos.
- Los turnos de cada área conservan su ID interno y numero_turno histórico;
  la interfaz y pantalla usarán Atencion.numero_publico, no el número del área.
- La emisión tendrá protección de reintentos/idempotencia en T2.01B; la secuencia
  por sí sola no evita crear dos visitas legítimas por petición repetida.

## Validación
Ejecutar desde la raíz:
  py -3.11 tests/test_numeracion_t201a.py
  py -3.11 tests/test_contrato_turnos_t102.py
  py -3.11 -m compileall -q app migrations/versions tests

Revisión estática e integración aislada del servicio mediante dobles.
La migración requiere PostgreSQL y parte de d2686ead492d.
NO ejecutar flask db upgrade sobre una BD real hasta identificar ambiente y
confirmar respaldo. No ejecutar downgrade si hubo numeración: queda bloqueado.

Próximo: probar migración y concurrencia en BD descartable, luego endpoint anónimo
con autorización, idempotencia y destino configurable, seguido por UI y kiosco.
