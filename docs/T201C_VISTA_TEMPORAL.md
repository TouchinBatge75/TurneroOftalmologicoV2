# T2.01C.1 — revisión visual de recepción
T2.01C validado por el operador en PostgreSQL temporal el 2026-12-27:
plantilla anterior/piloto, recursos estáticos, opciones, cola anónima,
idempotencia, acciones y aislamiento.

Ejecutar desde raíz con venv activo:
    python scripts/piloto_visual_t201c.py

El script reutiliza las migraciones, contenedor descartable y fixtures ya
validados. La base de datos y el servidor se crean en puertos dinámicos
locales. No utiliza el puerto original 5001 ni el .env para conectar a la DB.
Imprime URL de navegador y credenciales efímeras sintéticas. No compartir
la contraseña ni introducir datos de pacientes. Cerrar con Ctrl+C cuando
termine la revisión; elimina el contenedor de prueba y su volumen anónimo.

Checklist visual:
- Login y carga de recepción sin campos de nombre/afiliación.
- Seleccionar Consulta general o Estudios: destino Caja.
- Emitir A-001 y A-002, comprobar el ticket y cola.
- Llamar A-001, omitirlo, llamarlo de nuevo e iniciar.
- Cambiar tamaño de ventana, comprobar legibilidad.
- No es todavía sistema completo: no derivación, pausa, cierre, kiosco,
  impresión ni pantallas. La recuperación del intento es por sesión de
  pestaña, no durable entre dispositivos.
No reiniciar el web original ni ejecutar migración en su base.
