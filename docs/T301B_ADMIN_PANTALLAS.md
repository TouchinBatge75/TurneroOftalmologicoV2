# T3.01B — Administración de pantallas

Configuración de televisiones por sede, con selección explícita de una o varias
áreas activas que generan cola, código único por sede, nombre, estado activo
y preferencia de anuncios por voz. No hay feed público, reproducción de audio
ni conexión a dispositivos en esta fase.

- Acceso: ADMIN con permiso existente permisos_gestionar; se respeta la
  denegación individual. Es una administración general multisede, como roles.
- CSRF de Flask-WTF; el listado no se almacena en caché.
- No se cambia la sede de una pantalla existente; se desactiva y crea otra.
- Guardado transaccional y versión para rechazar formularios obsoletos.
- FK compuestas garantizan que una asignación pertenezca a la misma sede
  de la pantalla y exista en sede_areas.
- Las áreas/sedes desactivadas no se pueden seleccionar; la futura entrega
  debe revalidar en cada consulta que pantalla, sede y área sigan activas.
  Si hay áreas antiguas no disponibles, se informa al editar.
- Una pantalla inactiva puede quedar sin áreas; el downgrade se bloquea
  si hay pantallas. No hay borrado desde la interfaz.
- TURNERO_PANTALLAS=0 por defecto. No activar en producción ni ejecutar
  migraciones contra la base habitual.
- La opción de voz no provoca audio todavía.

## Pruebas aisladas

Desde la raíz y con el venv activo:
```powershell
python scripts\validar_t301b_pantallas.py
```

Para ver el diseño en un servidor local temporal:
```powershell
python scripts\piloto_visual_t301b.py
```

Usa la URL y las credenciales temporales impresas; no compartirlas. Entrar
al menú Pantallas desde Roles y permisos. Ctrl+C elimina el contenedor temporal.
Los datos de demostración se descartan.
