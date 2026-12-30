# ADR-001 - Arquitectura hibrida de Turnero 2.0

## 1. Estado

- Decision arquitectonica: aceptada.
- Implementacion: pendiente.
- Hito: H1.01B.
- Base de referencia: 197e926.
- Fecha: 2026-12-29.
- Alcance: exclusivamente documental.

## 2. Contexto

Turnero 2.0 debe permitir la operacion independiente
de las sedes de la Fundacion y su futura integracion
con una infraestructura central.

La arquitectura no debe exigir conectividad permanente
a Internet para realizar las operaciones locales.

El horizonte inicial contempla 13 sedes.

## 3. Alternativas consideradas

### A. Arquitectura autonoma

Cada sede dispone de su propia aplicacion y base de datos.

Ventajas:
- Independencia operativa.
- Baja latencia local.
- Aislamiento de fallos.

Desventajas:
- Administracion distribuida.
- Ausencia de supervision central nativa.

### B. Arquitectura centralizada

Todas las sedes utilizan una instancia central.

Ventajas:
- Administracion simplificada.
- Informacion consolidada.
- Actualizaciones centralizadas.

Desventajas:
- Dependencia de conectividad.
- Mayor impacto de fallos centrales.

### C. Arquitectura hibrida

Cada sede opera localmente y puede integrarse
con un servidor central mediante sincronizacion.

Esta es la alternativa seleccionada.

## 4. Decision

Mantener un unico producto Turnero 2.0 con capacidad
de despliegue autonomo y futura integracion central.

La arquitectura hibrida sera el objetivo principal.

El soporte multisede existente no sera eliminado.

## 5. Componentes locales

Cada instalacion local podra disponer de:

- Aplicacion Turnero 2.0.
- PostgreSQL local.
- Recepcion y kioscos.
- Operadores y medicos.
- Pantallas y anuncios de voz.
- Configuracion de areas y recorridos.
- Historial operativo.
- Cola persistente de sincronizacion futura.

## 6. Componentes centrales propuestos

- API de integracion.
- Registro de instalaciones autorizadas.
- Base de datos central.
- Consolidacion de eventos.
- Dashboard global.
- Monitoreo de conectividad.
- Control de versiones.
- Gestion de configuraciones autorizadas.

Estos componentes no se consideran implementados.

## 7. Principios obligatorios

- La operacion local no dependera del servidor central.
- La perdida de Internet no detendra los turnos locales.
- Cada instalacion tendra una identidad global unica.
- Los identificadores locales no se asumiran globales.
- La sincronizacion sera asincrona.
- Los eventos pendientes seran persistentes.
- Los reintentos no generaran duplicados.
- La comunicacion externa sera autenticada y cifrada.
- Cada sede tendra aislamiento de datos y permisos.
- No se expondran directamente las bases de datos locales
  a Internet.

## 8. Autoridad de los datos

La instancia local sera la autoridad sobre:

- Emision de turnos.
- Estado operativo de los pacientes.
- Colas y llamados.
- Recorridos y atenciones.
- Eventos operativos locales.

El servidor central consolidara informacion recibida.

No se permitira modificar directamente los estados
operativos locales desde el servidor central sin
un mecanismo especifico, autorizado y validado.

Las reglas de configuracion centralizada deberan
definirse en un hito posterior.

## 9. Sincronizacion propuesta

Se evaluara el patron Transactional Outbox.

Los cambios operativos y sus eventos de sincronizacion
deberan persistirse de manera atomica cuando corresponda.

Cada evento debera contar con identidad unica,
origen, version de esquema y datos suficientes
para su procesamiento idempotente.

La entrega podra repetirse.

El receptor debera impedir efectos duplicados.

Los eventos no confirmados deberan conservarse
y reenviarse conforme a una politica de reintentos.

El orden, los conflictos, la retencion y la
compatibilidad de versiones requieren diseno posterior.

## 10. Comportamiento ante fallos

### Perdida de Internet

La sede continua operando mediante su red local.

Los eventos pendientes se conservan localmente.

### Caida del servidor central

La operacion local permanece independiente.

La sincronizacion se reanuda cuando exista conectividad.

### Caida del servidor local

La sede afectada requiere recuperacion local.

Las demas instalaciones no deben verse afectadas.

La alta disponibilidad local no se considera resuelta
por esta decision arquitectonica.

### Recuperacion de conectividad

Los eventos pendientes se transmiten nuevamente.

La recepcion repetida no debe duplicar sus efectos.

## 11. Seguridad

- Credenciales independientes por instalacion.
- Comunicaciones externas mediante HTTPS.
- Autorizacion por sede e instalacion.
- Rotacion y revocacion de credenciales.
- Auditoria de operaciones de integracion.
- Minimizacion de informacion sincronizada.
- Respaldos protegidos y recuperacion validada.
- Configuracion segura de acceso mediante LAN.

Los mecanismos concretos se definiran posteriormente.

## 12. Consecuencias

Beneficios:

- Autonomia operativa.
- Aislamiento de fallos entre sedes.
- Posibilidad de supervision global.
- Despliegue gradual.

Costos y riesgos:

- Mayor complejidad de infraestructura.
- Mantenimiento de instalaciones distribuidas.
- Consistencia eventual de informacion central.
- Gestion de versiones y migraciones.
- Necesidad de monitoreo y recuperacion.

## 13. Validacion mediante TurneroLab

TurneroLab permanecera como proyecto independiente.

Debera contemplar escenarios de:

- Una sede autonoma.
- Una instancia centralizada.
- Multiples instalaciones independientes.
- Perdida y recuperacion de conectividad.
- Caida del servidor central.
- Reintentos y eventos duplicados.
- Reinicio durante la sincronizacion.
- Aislamiento entre instalaciones.
- Integracion de hasta 13 sedes.

Los resultados de carga centralizada no sustituyen
las pruebas de una arquitectura distribuida.

## 14. Restricciones del hito

Este documento no autoriza:

- Cambios funcionales.
- Migraciones de PostgreSQL.
- Modificaciones de Docker.
- Despliegues en produccion.
- Eliminacion de funcionalidades existentes.
- Fusion de ramas de desarrollo.
- Modificaciones de TurneroLab.

Existen cambios de desarrollo en otro equipo
pendientes de inventario e integracion.

Los hitos T existentes conservan su continuidad.

## 15. Decisiones pendientes

- Hardware local por sede.
- Infraestructura del servidor central.
- Identidad y aprovisionamiento de instalaciones.
- Contrato y versionado de eventos.
- Politicas de retencion y reconciliacion.
- Actualizaciones y compatibilidad entre versiones.
- Objetivos de recuperacion y disponibilidad.
- Volumen real de pacientes por sede.
- Requisitos de privacidad y seguridad.
- Estrategia de respaldo y restauracion.
