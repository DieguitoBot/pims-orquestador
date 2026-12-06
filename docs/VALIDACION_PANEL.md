# Validación del panel — actualización 06/12/2026

## Revisión visual final

La revisión final está documentada en [Rediseño del panel](REDISENO_PANEL.md#pulido-visual-final--6-de-diciembre-de-2026): 64 pruebas Python correctas y 2 omitidas, suite DOM aprobada y 58 comprobaciones de navegador en escritorio, tablet y móvil. Se conserva la navegación lateral en escritorio, con menú plegable en anchos de hasta 860 px. La revisión de resoluciones emuladas no sustituye una prueba en hardware móvil real.

## Estado actual v0.4

- La suite original de 21 pruebas se conserva. La validación ampliada y sus
  resultados están en [INFORME_FINAL](arquitectura/INFORME_FINAL.md).
- El panel añade DSAR, historial y claves de idempotencia; el DOM ampliado prueba
  también su funcionamiento con ocho agentes desconectados.
- Prueba DOM aprobada con inicio del objetivo, consulta de progreso, cuatro
  resultados, intercambios de contexto e informe integrado.
- La prueba HTTP simulada comprueba que Riesgos recibe datos de Incidentes,
  Terceros y Evidencias, sin claves internas ni contactos del proveedor.
- Se comprueban fallos parciales, datos ausentes, no duplicación de flujos,
  contratos de proveedores y acceso autorizado del puente.
- El puente rechaza operaciones destructivas y destinos que no sean localhost.
- Las fichas de conexión se crean e importan en directorios temporales; los
  tests no modifican la configuración de ningún compañero.

No se han conectado las laptops reales mediante Tailscale ni se han ejecutado
los agentes de los compañeros desde este entorno. La prueba distribuida real se
realiza siguiendo [la guía del equipo](CONECTAR_GRUPOS.md). Chromium headless permitió revisar visualmente los estados y sus regresiones
en esta revisión; no se verificaron servicios remotos.

## Aceptación en la red del equipo

1. Incidentes, Terceros, Evidencias y Riesgos activos en sus respectivas máquinas.
2. Los puentes remotos responden y sus fichas están importadas en el orquestador.
3. El catálogo de proveedores se consulta desde el formulario central.
4. Una solicitud produce cuatro etapas reales y tres intercambios hacia Riesgos.
5. El informe conserva el ID que puede recuperarse en el historial de V3.
6. Al apagar un compañero, la siguiente ejecución queda parcial y señala ese
   servicio; no lo marca como completado ni inventa su resultado.
7. Los documentos y decisiones siguen en sus agentes; Evidencias no registra el
   informe automáticamente y los contratos no se aprueban desde este flujo.

## Base visual anterior

Se conservan los archivos de fuentes locales y sus licencias; el panel usa
Public Sans, catálogo en filas y navegación lateral adaptable. Las pruebas DOM no sustituyen inspección
visual en Firefox ni una evaluación de accesibilidad completa.
