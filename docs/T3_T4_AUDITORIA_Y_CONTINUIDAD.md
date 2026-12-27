# Turnero 2.0 — Auditoría técnica y continuidad T3/T4

## Base real y alcance

Fuente: Turnero_T301B_Actual.zip, entrega del usuario (rama de trabajo
feature/turnero-v2, base histórica d5a6f4f). El ZIP no es un repositorio Git
con historial; los parches se prepararon y comprobaron sobre su contenido,
normalizando finales de línea de texto para producir diffs Git. No se
modificó el ZIP original ni el equipo Windows. Se excluyeron respaldos,
ejecutables, cachés, archivos de entorno y datos ajenos al desarrollo.
El ZIP contenía artefactos que conviene excluir de futuras exportaciones,
y configuración Compose con campos de credenciales: no se reproducen.
Si esos valores fueran credenciales vigentes expuestas, revisar/rotar
por separado con autorización. No se modificaron .env ni Compose.

La fuente base tenía 10 122 líneas en app/routes.py y 35 clases de modelos.
Coexisten lógica nominal anterior, recorrido configurable, paneles propios
por área, permisos, login, numeración anónima, eventos y administración de
pantallas. La base T2.01A/B/C y T3.01A consta como validada en las salidas
del usuario; T3.01B fue aprobado visualmente, falta conservar su salida
técnica. T2.01D ya proporcionaba shell con temas claro/oscuro. No se
reemplaza por una aplicación nueva ni se toca Maverick.

### Hallazgos priorizados

| Nivel | Hallazgo de la base | Respuesta / pendiente |
|---|---|---|
| Alto | Panel médico y rutas según área incluyen flujo nominal/legacy. | Nuevo panel compartido anónimo con permisos y barrera de modo. Pendiente revisión integral de todos los catálogos legacy. |
| Alto | Emisión versionada y avance no tenían un contrato único del trayecto anónimo completo. | Congelar plan, validar prefijo real, avanzar exclusivamente al siguiente paso y terminar sólo al final. |
| Alto | Administración de pantallas sin visor autónomo de acceso restringido. | Código de un solo uso, hash, vínculo revocable, filtro por sede/áreas, snapshot consistente, no-store. |
| Alto | Llamados sin destino específico de ventanilla/consultorio. | Reusar Consultorio como punto genérico y guardar etiqueta al emitir evento. |
| Medio | Lógica extensa en routes.py, muchos controladores acoplados. | Separar visor, puntos, operación, pausas, planes, kiosco, supervisión; reusar transiciones del motor. No reescritura masiva. |
| Medio | Sin voz multizona, continuidad independiente por pantalla. | Cola secuencial y cursor persistente en servidor; estado de locución local, deduplicación por página, reconexión. |
| Medio | Sin indicadores anónimos completos ni estado de TVs integrado. | Consultas agrupadas por cohorte, permisos y heartbeat. Medir queries reales. |
| Medio | Dependencia del dispositivo para audio, sesión y red. | Gesto de activación y prueba local, backoff, ocultar feed obsoleto. Ensayo físico aún pendiente. |
| Medio | Exportación incluye binarios y material ajeno al código. | Excluir en próximas exportaciones; respetar .gitignore y ZIP ajeno. |
| Pendiente | Horarios médicos, bifurcaciones y retornos opcionales, tickets físicos, SLA. | No inventar reglas de negocio; requiere aprobación/validación previa a despliegue. |

## Matriz de evolución

| Funcionalidad | T301B de partida | Entrega |
|---|---|---|
| Numeración diaria por sede, mismo A-001 durante visita | Existe | Reutilizada |
| Emisión recepción anónima, sin cobros | Existe, flag | Reutilizada |
| Login, permisos, áreas y servicios | Existen | Reutilizados |
| Dashboard claro/oscuro | Existe | Extendida navegación |
| Eventos transaccionales | Existe | Punto y rellamado |
| Administración TV | Existe | Distribución, voz, vínculo/revocación |
| Visor multipunto/multiárea | No completo | T3.01C |
| Voz y recuperación | No | T3.01D |
| Comunicación incremental segura | No | T3.01E |
| Operación genérica | Parcial por perfiles | T4.01 |
| Médico sin expediente, asignaciones | Parcial, legacy | T4.02 |
| Supervisión por sede/áreas | Parcial | T4.03 |
| Kiosco independiente | No | T4 adicional |
| Integración, pruebas y optimización | Parcial | T4.04 preparada, ejecución PG pendiente |
| Visor personalizado pixel a pixel, TTS servidor | No | No incluido |
| Editor nuevo de catálogos de recorridos | Existe editor previo | No se rediseña |

## Decisiones arquitectónicas

- ADR-01: conservar Flask/SQLAlchemy, PostgreSQL 16, Gunicorn y Docker actuales.
  No incorporar Redis/Celery, no dependencia de servicio externo.
- ADR-02: polling incremental cada 2 s en lugar de SSE que ocuparía workers
  síncronos, o WebSocket que exigiría otro patrón de servidor. IDs monotónicos
  según registro por sede, snapshot repeatable-read y revalidación.
- ADR-03: catálogo existente de consultorios como puntos; áreas configurables
  por sede, médicos con asignaciones y permisos. Evitar duplicar tablas.
- ADR-04: voz del navegador sólo en la TV, cola local y activación humana.
  No afirmar reproducción exactamente una vez frente a caída/crash.
  Más de una TV con voz en la misma sala puede causar anuncios superpuestos;
  activar una sola por zona acústica hasta definir coordinación global.
- ADR-05: credencial aleatoria de un solo uso, hash en base, sesión firmada
  separada de identidad de operador; HTTPS y cookies seguras requeridos
  para una futura LAN/internet. Pilotos sólo loopback.
- ADR-06: plan inmutable y avance controlado, no permitir rutas inventadas,
  no borrar datos previos ni reconstruir visitas históricas inconsistentes.
- ADR-07: panel compartido con blueprints, permisos existentes y motor común.
  Refactorización gradual. No tocar negocio nominal fuera de flag.
- ADR-08: supervisión por cohorte de emisión; no inventar promedio o SLA,
  ni sumar visitas de áreas como pacientes únicos.
- ADR-09: kiosco con cuenta restringida, impresión estándar del navegador.
  Sin autoimpresión ni integración con cobro.

## Secuencia de entrega/roadmap

1. Base: ejecutar validar_t301b_pantallas.py del código recibido.
2. Parche T301CDE acumulativo (C/D/E juntos por dependencia del feed):
   migración t301c0000001, visor multizona, voz, autenticación, pruebas.
   Validar T301A/B y CDE, luego piloto físico con televisores.
3. Parche T4 (requiere T3): migración t40100000001, panel genérico, médicos,
   supervisión, kiosco, pruebas y piloto. Validar regresión completa.
4. Definir disponibilidad real de médicos, gestión de desvíos/retornos,
   límites de carga y experiencia para televisor sin Web Speech. Revisar
   editor de recorridos, configuración de roles y administración de catálogos.
5. T4.04 cierre: ejecutar en Windows toda la suite con PG temporal, pruebas
   manuales de accesibilidad (teclado, contraste, distancia, resoluciones),
   carga representativa, navegador/TV real, auditoría de seguridad restante.
6. Sólo con aprobación: plan independiente de despliegue, respaldo cifrado
   verificado, prueba de migración de copia ficticia/anonimizada, HTTPS,
   secretos nuevos, monitoreo, segmentación de red y plan de recuperación.

## Validación real de esta entrega

En el entorno de elaboración: ejecutadas 27 pruebas Python (contrato 6,
numeración 7, emisión 8 y planes 6; módulos de prueba aislados) y 10 Node
(tema 3, visor/voz 7). Compilación sintáctica Python y comprobación JS.
18 plantillas Jinja parseadas; 8 renderizadas con datos sintéticos y stubs
de contexto (no navegador ni Flask completo). Inspección estática del grafo
Alembic: 29 revisiones, una sola cabeza t40100000001. Comprobar parches en
una copia independiente de la base incluida. Ver resultados y manifiesto
del paquete para la salida final de verificación.

No se dispone de Docker/PostgreSQL/Flask/SQLAlchemy instalados aquí.
Por tanto, las pruebas HTTP, concurrencia y rollback reales, aplicación de
migraciones, compatibilidad histórica en PG, SQL de indicadores, rendimiento
HTTP y pilotos de navegación/sonido están **PENDIENTES DE EJECUCIÓN**. Se
incluyen scripts reales para probarlos localmente en el entorno del usuario,
no resultados ficticios. No se afirma que un televisor concreto soporte voz.

## Rollback y checkpoints

Antes de aplicar: verificar rama, revisar git status, guardar checkpoint del
código propio con rutas específicas y conservar por separado los cambios
ajenos. No usar git add ., reset --hard, clean, ni revertir archivos ajenos.
No hacer push automático ni incorporar .gitignore, ZIP de Fundación,
credenciales, dumps o archivos de entorno. Ver instrucciones del paquete.

Si un parche no aplica, detener y compartir diagnóstico, sin --reject,
sin forzar ni descartar cambios. Si falla una prueba, mantener cambios
locales y corregir antes de continuar. Para regresar el código sin haber
hecho cambios posteriores, comprobar git apply --reverse --check del último
parche aplicado; revertir en orden inverso sólo con aprobación. Si ya hay
commits, preferir revert específico tras revisar dependencias. No revertir
migraciones con datos. Las flags nuevas vienen apagadas; restaurar flags en
un despliegue futuro requiere coordinar proceso, especialmente si existen
visitas activas con plan. Las migraciones tienen guardas contra downgrade
con datos: no automatizar downgrade. Los pilotos eliminan su propio contenedor
temporal y nunca manipulan turnero-web-1/turnero_postgres.

Los archivos creados/modificados constan en ARCHIVOS_CAMBIADOS.txt del paquete.
