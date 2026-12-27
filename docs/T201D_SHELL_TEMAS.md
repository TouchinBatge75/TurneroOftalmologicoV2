# T2.01D — interfaz común del Turnero 2.0
Diseño confirmado 2026-12-27: dashboard con menú lateral, claro/oscuro
seleccionable, voz solamente en televisiones y pantallas por sede/área.

Esta entrega crea una plantilla base reutilizable para futuros perfiles,
rediseña únicamente la recepción anónima piloto y agrega indicadores derivados
de la cola real de Caja. No toca rutas, permisos, base, motor ni endpoints.
El tema se conserva en localStorage del navegador, no en el perfil de servidor.
La navegación apunta sólo a funciones disponibles; sin módulos simulados.
La recepción legacy permanece intacta con el flag desactivado.

Siguiente etapa: eventos de llamado y pantallas autenticadas con alcance
configurable, cola de voz, reconexión y supervisión. No se reproduce voz aún.
Pruebas: sintaxis JavaScript, revisión visual local con datos ficticios y
renderizado real posterior mediante scripts/validar_t201c_recepcion.py.
El ambiente temporal se abre con scripts/piloto_visual_t201c.py.

Resultado local: node --check de ambos JS y 3 pruebas unitarias de tema:
node --test tests/test_tema_t201d.cjs. El intento de navegador automatizado
no arrancó porque Chromium no está instalado completamente; falta inspección
visual real. No se cambiaron componentes ni se abrió una instancia de producción.
