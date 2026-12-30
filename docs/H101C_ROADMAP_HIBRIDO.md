# H1.01C - Roadmap de arquitectura hibrida

## Estado

- Fecha: 2026-12-29.
- Base: 197e926.
- Naturaleza: documental.
- Referencia: H101B_ADR_ARQUITECTURA_HIBRIDA.md.
- Implementacion funcional: pendiente.

## 1. Objetivo

Evolucionar Turnero 2.0 hacia una arquitectura
hibrida con autonomia operativa por sede e
integracion central opcional.

Conservar un unico codigo fuente y evitar
versiones independientes por clinica.

## 2. Requisitos funcionales

RF-01: Emitir turnos sin conexion a Internet.
RF-02: Gestionar recorridos mediante la red local.
RF-03: Mantener llamados y televisiones locales.
RF-04: Conservar configuraciones por sede.
RF-05: Registrar eventos pendientes de sincronizacion.
RF-06: Reanudar automaticamente la sincronizacion.
RF-07: Evitar efectos duplicados por reintentos.
RF-08: Consolidar informacion en el servidor central.
RF-09: Consultar el estado de las instalaciones.
RF-10: Permitir instalaciones sin servidor central.

## 3. Requisitos no funcionales

RNF-01: Aislamiento entre instalaciones.
RNF-02: Identidad global unica.
RNF-03: Persistencia transaccional.
RNF-04: Comunicacion autenticada y cifrada.
RNF-05: Recuperacion ante interrupciones.
RNF-06: Compatibilidad entre versiones.
RNF-07: Trazabilidad de eventos.
RNF-08: Minimizacion de datos sincronizados.
RNF-09: Respaldos verificables.
RNF-10: Instalacion reproducible.
RNF-11: Actualizaciones controladas.
RNF-12: Independencia del servidor central.

Los objetivos cuantitativos de rendimiento,
disponibilidad y recuperacion quedan pendientes
de medicion y aprobacion.

## 4. Fase H1 - Autonomia local

### H1.01 - Arquitectura

Documentar decisiones, requisitos y restricciones.

### H1.02 - Identidad de instalaciones

Definir identificadores globales, identidad de
sede y procedimiento de aprovisionamiento.

Evaluar comportamiento ante clonacion y restauracion.

### H1.03 - Configuracion autonoma

Definir perfiles de instalacion, configuracion
local y aislamiento operativo.

### H1.04 - Despliegue LAN

Configurar acceso seguro desde estaciones,
kioscos y televisiones de la sede.

No publicar PostgreSQL directamente.

### H1.05 - Respaldos y recuperacion

Definir respaldo, restauracion, proteccion
de credenciales y procedimientos de recuperacion.

### H1.06 - Validacion autonoma

Validar una instalacion independiente mediante
TurneroLab y pruebas funcionales.

## 5. Fase H2 - Integracion central

### H2.01 - Eventos persistentes

Evaluar e implementar una cola transaccional
de eventos compatible con el motor existente.

### H2.02 - Protocolo de sincronizacion

Definir contratos, versionado, autenticacion,
confirmaciones, reintentos e idempotencia.

### H2.03 - Servidor central

Implementar registro de instalaciones,
recepcion de eventos y almacenamiento consolidado.

### H2.04 - Dashboard central

Consultar indicadores globales y por sede.

Identificar informacion desactualizada y
sedes sin conectividad.

### H2.05 - Monitoreo

Registrar conectividad, versiones, errores
y estado de sincronizacion.

### H2.06 - Actualizaciones

Definir distribucion controlada de versiones,
compatibilidad, migraciones y recuperacion.

## 6. Fase H3 - Validacion y despliegue

### H3.01 - Validacion hibrida

Evaluar multiples instalaciones independientes
mediante TurneroLab.

Incluir desconexiones, reinicios, reintentos,
duplicados y recuperacion.

### H3.02 - Piloto real

Seleccionar una sede autorizada.

Validar infraestructura, operacion, seguridad,
pantallas y procedimientos de soporte.

### H3.03 - Despliegue gradual

Planificar incorporacion progresiva de hasta
13 sedes, sujeto a resultados y autorizacion.

## 7. Criterios generales de aceptacion

- Operacion local sin acceso a Internet.
- Operacion local sin servidor central.
- Ausencia de perdida de eventos confirmados.
- Ausencia de efectos duplicados por reintentos.
- Aislamiento entre instalaciones.
- Recuperacion verificable de respaldos.
- Actualizaciones controladas.
- Pruebas reproducibles.
- Documentacion tecnica y operativa actualizada.

## 8. Relacion con TurneroLab

TurneroLab es un proyecto independiente.

Debera validar tres perfiles:

1. Instalacion autonoma.
2. Instalacion centralizada multisede.
3. Instalaciones distribuidas con integracion central.

Las pruebas deberan distinguir rendimiento HTTP,
capacidad operativa y rendimiento de sincronizacion.

La carga virtual no equivale automaticamente
a capacidad real de atencion clinica.

## 9. Continuidad de hitos existentes

Los hitos T existentes conservan su validez.

Este roadmap no sustituye los pendientes
de voz, televisiones, administracion ni otros
requisitos funcionales existentes.

El orden definitivo de implementacion debera
reconciliarse con el estado de desarrollo
del otro equipo.

## 10. Restricciones

No se autorizan mediante este documento:

- Cambios funcionales.
- Migraciones.
- Despliegues.
- Fusion automatica de ramas.
- Modificaciones de TurneroLab.
- Eliminacion de archivos existentes.

## 11. Siguiente punto de control

H1.01D:

- Revisar los documentos H101B y H101C.
- Verificar que no existan cambios funcionales.
- Registrar commit exclusivamente documental.
- Publicar la rama independiente.
- Reconciliar avances de ambos equipos antes
  de iniciar modificaciones funcionales.
