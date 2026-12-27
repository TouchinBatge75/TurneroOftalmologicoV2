# T2.01B.1 — integración HTTP con PostgreSQL temporal
Ejecutar en la raíz con venv activo:
    python scripts/validar_t201b_emision.py

Reutiliza postgres_temporal y migrar de validar_t201a_postgres.py. Sólo crea
la base descartable y datos sintéticos; no reinicia ni modifica web/DB existente.
Activa el piloto únicamente en el proceso temporal. No cambia .env.
Comprueba autenticación real, CSRF, permiso, asignación, sede, flag, entrada sin
datos personales, área previa, reintento secuencial y 8 reintentos concurrentes,
rollback tras fallo de historial, ausencia de pacientes/citas/pagos, emisión
por sede, llamado/inicio/movimiento y permanencia del número público.

Este script no valida todavía pantallas, registro público del kiosco, totalidad
de recorridos publicados, retiro de funciones clínicas, pagos en otros endpoints,
ni todos los estados. No se ha ejecutado en el entorno de generación; se requiere
ejecutar en el equipo con Docker/venv disponibles. No habilitar producción.
