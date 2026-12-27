# T2.01A.1 — Integración PostgreSQL desechable
Ejecutar desde raíz con el venv activo (Python 3.11):
  python scripts/validar_t201a_postgres.py

Requiere Docker activo, imagen postgres:16 local y dependencias del proyecto
existente. El script genera un contenedor único con contraseña aleatoria,
puerto local dinámico y base turnero_t201a_test. No lee una URL de base real,
no usa docker compose, no publica un puerto accesible desde la red, no conecta
a la base actual, no toca su volumen y no instala paquetes. Las migraciones
se ejecutan con DATABASE_URL explícita del contenedor temporal.
El registro histórico y las sedes son datos sintéticos.
La prueba elimina exclusivamente su propio contenedor (etiqueta aleatoria), y
su volumen anónimo, al concluir. No detiene contenedores previos.

Comprueba cadena completa de migraciones, preservación de datos preexistentes,
16 emisiones concurrentes únicas, reinicio diario, aislamiento por sede,
rollback, restricciones, y protección de downgrade. Si cambia el día durante
la prueba debe repetirse. Emisión aquí significa reserva + atención sintética
en una transacción: aún no existe el endpoint, turno de área ni kiosco.

Debe validarse en el equipo del usuario; no ejecutado en el entorno de creación.
No ejecutar upgrade sobre la base habitual hasta nueva confirmación.
