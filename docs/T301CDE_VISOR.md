# T3.01C–E — Visor, voz y sincronización

## Arquitectura

Flask + Gunicorn (dos workers síncronos) + PostgreSQL. Polling incremental
cada 2 s por TV; lotes de hasta 100, reconexión con espera creciente, sin Redis.
Un SSE mantendría ocupado un worker síncrono por cliente; WebSockets requerirían
adaptar servidor y protocolo. Para esta escala el polling es más sencillo.
Medir antes de producción: número de TVs/2 solicitudes por segundo, aparte
de operadores. Prueba de carga HTTP de referencia incluida en T4.

Se reutiliza la tabla consultorios como catálogo general de puntos (ventanilla,
módulo, consultorio). La asignación médica existente sigue siendo la autorización
específica del doctor. El evento guarda ID del punto y un nombre congelado.
En el visor, una zona por punto configurado, también cuando aún no recibe llamados,
y una zona por área sin puntos; los llamados generales se conservan. Distribuciones 1/2/4/6/9/autoadaptable y páginas
rotatorias cada 8 s, con salto al último llamado. No se limita el catálogo.
El tamaño de texto regula el contenido general; el número principal también
escala con ancho de pantalla para conservar legibilidad. No hay editor libre
de geometría; las seis distribuciones cubren el piloto.

## Seguridad

Se requiere habilitar TURNERO_EMISION_ANONIMA, TURNERO_EVENTOS_LLAMADO,
TURNERO_PANTALLAS y TURNERO_VISOR, y SECRET_KEY aleatoria de al menos 32
caracteres. El admin genera un código de 256 bits, de un solo uso, se conserva
sólo su SHA-256; al vincular se rota a un identificador aleatorio nuevo en la
sesión firmada Flask (no se da una cuenta de operador). No enviar el código
en URL. Revocar o generar otro invalida la sesión previa; desactivar también.
Revalidación de sede y áreas activas en cada feed. Sin datos personales, internos
del paciente ni token en respuestas del feed. CSRF en todas las escrituras,
no-store. Usar HTTPS y cookies Secure en despliegue, no exponer piloto a LAN.
La sesión de dispositivo es independiente de los permisos de operador, pero
usar otro perfil del navegador en el piloto para no compartir sesión admin.
No prometer revocación instantánea de una respuesta ya recibida: próxima consulta
en ~2 s en conexión normal; si no hay red, el visor oculta los llamados tras 12 s.

## Sincronización y voz

La marca de agua es el id PostgreSQL por sede (IDs serializados por la
transacción T3.01A); no exigir consecutivos. El snapshot se lee con repeatable
read; filtra por día operativo *del llamado*, incluyendo visitas antiguas
llamadas hoy, con fecha del turno visible. El cursor se transmite como string
para no perder precisión. Cambio de versión, áreas efectivas o día fuerza
snapshot. Un snapshot/recarga no reproduce histórico; durante una desconexión
en la misma pestaña, recuperar del cursor y anunciar únicamente eventos de
hasta 120 s, hasta 50 pendientes. Voz como máximo una secuencia por id dentro
de la sesión del visor, salvo repetición configurada. No se promete entrega
exactamente una vez ante cierre del navegador, fallo del dispositivo o caída
durante una locución. Después de una pérdida prolongada de red se requiere
reactivar audio. No reproducir llamadas antiguas al encender la TV.

Web Speech API local: voz es-MX preferida, luego es; opción de voz en el visor,
volumen/velocidad/repetición por pantalla, prueba con gesto humano, timeout,
cancelación y error visible. Sólo el visor habla. No se ejecuta audio en el
administrador. Fuente técnica: https://developer.mozilla.org/en-US/docs/Web/API/SpeechSynthesis
y https://developer.mozilla.org/en-US/docs/Web/API/SpeechSynthesis/speak
. Verificar voz española y sonido en cada TV; si no existe, usar navegador
de PC/mini-PC conectado por HDMI con voz española instalada. Fallback TTS
de servidor no implementado (requiere decisión operativa/licencias y audio).

Logotipo opcional: colocar archivo institucional autorizado en static/img
y definir TURNERO_LOGO_PANTALLA=img/nombre.png (solo ruta local permitida).
El reloj usa America/Mexico_City.

## Pruebas y piloto

- python scripts/validar_t301a_llamados.py (actualizado a la nueva revisión)
- python scripts/validar_t301b_pantallas.py
- python scripts/validar_t301c_visor.py
- node --test tests/test_visor_t301c.cjs
- python scripts/piloto_visual_t301c.py

Misma base temporal, no migrar base real. Abrir admin y TV en perfiles
distintos, generar código, vincular, activar audio, emitir y llamar. Ctrl+C
elimina datos demo. Una desactivación de la flag deshabilita la funcionalidad;
downgrade bloqueado si existen datos extendidos; no usar downgrade productivo.
