# T3.01A — Registro persistente de llamados

Conserva el endpoint, los permisos, CSRF, las transiciones y el historial actuales.
La tabla nueva registra únicamente llamados a visitas con número público anónimo.
Incluye sede, área, turno interno de referencia, fecha operativa, número público,
nombre configurado del área y hora UTC del llamado. Los IDs son internos, no
constituyen aún un contrato público para las televisiones.

- Llamar desde ESPERA crea un evento en la misma transacción que el estado y el historial.
- Omitir y llamar de nuevo crea otro evento; emitir, mover e iniciar no anuncian.
- El bloqueo de fila evita llamados simultáneos duplicados en el endpoint.
- El bloqueo asesor PostgreSQL (731210, sede_id) serializa la inserción por sede.
  Los IDs pueden tener saltos por rollback u otras sedes: no exigir IDs consecutivos.
- Los llamados nominales históricos conservan su flujo sin producir eventos.
- TURNERO_EVENTOS_LLAMADO está deshabilitado por defecto. Solo actúa junto con
  TURNERO_EMISION_ANONIMA. No activar sin migrar la BD de pruebas a t301a0000001.
- No existe todavía entrega a pantallas, audio, reprocesamiento ni configuración
  de dispositivos. No hay cambios en perfiles, kiosco o cobros.
- El downgrade se bloquea si ya hay eventos. No aplicar a la BD operativa.

## Validación local

Desde el venv y la raíz del repositorio:
```powershell
python scripts\validar_t301a_llamados.py
```
Usa el contenedor PostgreSQL temporal de T2.01A, con datos sintéticos y puerto
aleatorio. No modifica los contenedores del Compose habitual. El error de log
durante la prueba de rollback es intencional.

Las pruebas T2.01B/C anteriores siguen usando la revisión t201a0000001 y la
flag nueva deshabilitada; mantienen su independencia.
