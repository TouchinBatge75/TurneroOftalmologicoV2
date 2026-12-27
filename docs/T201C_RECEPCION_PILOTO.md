# T2.01C — Recepción anónima (piloto)
Validación T2.01B exitosa (2026-12-27) en PostgreSQL temporal: sesión, CSRF,
permisos, destino, reintentos concurrentes, rollback, anonimato y número estable.
La ruta /recepcion conserva el HTML original si TURNERO_EMISION_ANONIMA=0.
Con flag activo muestra un panel anónimo en el mismo proyecto. La emisión
requiere recepcion_registrar; la página y cola requieren recepcion_ver y CAJA.
Las consultas nuevas devuelven opciones válidas y cola anónima de Caja sin
datos personales ni precios. Se conserva el destino configurado por servicio.

La clave pendiente se guarda en sessionStorage por sede/operador y se reutiliza
en reintentos. Cerrarla o perder la sesión del navegador puede perder esa clave;
se necesita recuperación durable para producción y kiosco. No descartar en errores
de red o 500. No permitir dos emisiones pendientes en la misma pestaña.
Acciones piloto: llamar, iniciar, omitir; todavía no mover, finalizar,
pausar/reanudar, impresión, voz, kiosco ni cobros. No es operación completa.
No activar en producción, reiniciar/reconstruir web existente ni migrar BD real.
Se comprobará renderizado Flask y respuestas de las consultas en base temporal.

Validación HTTP: python scripts/validar_t201c_recepcion.py con venv activo.
Utiliza el contenedor desechable de T2.01A y fixtures de T2.01B. Prueba ambas
plantillas según flag, recursos estáticos, opciones sin precios, exclusión de
fila nominal ficticia, reintento y acciones de cola. No ejecuta el JavaScript
en navegador: revisar visualmente y probar recuperación de red en un piloto
aislado antes de desplegar.
