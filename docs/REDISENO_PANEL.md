# Rediseño del panel PIMS

El cambio afecta `app/web/index.html`, `app/web/panel.css` y `app/web/panel.js`. La seguridad permanece en archivos separados y tiene su propia batería de pruebas. No se cambian rutas del backend, modelos, ejecución de agentes, contratos ni persistencia.

## Problemas y decisiones

| Before | After | Por qué |
| --- | --- | --- |
| Cabecera editorial en tres niveles y título de hasta 83 px | Navegación lateral de 224 px, encabezado de 28 px y barra de contexto de 64 px | Dar prioridad a las operaciones y al catálogo |
| Ayudas y controles de 7–11 px, con muchos ajustes por dispositivo | Texto base de 15 px; ayudas de 13 px; títulos de sección de 18 px; controles legibles | Mantener jerarquía sin obligar a ampliar la página |
| Serif de presentación, mayúsculas y numeración decorativa | Public Sans local, etiquetas en estilo oración y texto conciso | Facilitar el uso repetido de una aplicación de trabajo |
| Descripciones largas y estado poco diferenciado en cada fila | Función breve, estado textual con símbolo, integración y conexión explícitas; detalle completo en diálogo | Escanear ocho especialidades sin confundir catálogo con disponibilidad |
| Detalle del agente operativo reemplazado por una acción de solicitud | Detalle disponible para todos, además de preparar solicitudes cuando ya correspondía | Conservar acceso a contratos, comprobaciones y repositorios |
| Formulario con instrucciones dispersas | Datos del caso, proveedor opcional y valoración agrupados; errores asociados al campo y contador | Hacer visibles los requisitos y simplificar la corrección |
| Acción al final de un formulario largo | Acción de envío visible al desplazarse dentro del formulario | Evitar buscar el botón sin ocultar campos al terminar el desplazamiento |
| Historial sin fechas y filas poco estructuradas | Tabla con operación/agente, ID, estado, actualización y acciones; tarjetas semánticas en móvil | Facilitar consulta y trazabilidad con el mismo contenido |
| Consulta de las primeras ejecuciones sin navegación | Páginas de 20 registros y filtro expresamente limitado a la página actual | Acceder al historial sin cambiar la API ni prometer búsqueda global |
| Errores de solicitud poco específicos para sobrecarga | Mensaje de 429 que usa Retry-After sin repetir POST | Evitar reintentos automáticos de operaciones con efectos |
| Mensaje de una solicitud anterior visible al abrir un resultado histórico | Limpiar estado y progreso anteriores al consultar el archivo, cuando no hay trabajo activo | No atribuir errores antiguos al resultado consultado |
| Detener espera sin confirmación | Diálogo que explica efectos remotos y requiere confirmación | Aclarar que cancelar la espera no revierte al agente |
| Scroll suave incluso desde teclado | Navegación y foco inmediatos | No retrasar operaciones frecuentes ni movimiento reducido |

Variables reutilizables: colores de superficie, tinta, texto secundario, acento verde oscuro, navegación azul petróleo y estados; tipografía, espaciado, radio y duración de pulsación. Sin degradados, librerías UI ni iconos externos. El único sombreado es la señal interior de navegación activa; la información se separa sobre todo con espaciado y divisores.

La fuente local usa `font-display: optional`: si no llega a tiempo en la primera visita, el navegador conserva el fallback durante esa visita. Evita el salto tardío de tipografía a cambio de que la primera vista pueda usar la fuente del sistema. La tabla de agentes reserva espacio para ocho entradas; los contadores usan cifras tabulares y los botones de carga conservan su espacio. El historial mantiene sus filas mientras se actualiza. Los indicadores se apilan en móvil para impedir solapamientos a 320 px.

## Skills revisados y realmente aplicados

Instalación confirmada en `/home/diego/.agents/skills/`: 21 skills de Emil y `find-skills`. No se instaló nada durante este trabajo.

| Skill | Uso concreto |
| --- | --- |
| `emil-design-eng` | Jerarquía, estados de control, foco, decisión de no animar navegación ni datos; pulsación discreta |
| `fix-layout-shift`, con `CATALOG.md` | Fuente opcional, espacio reservado, etiquetas de carga estables, conservación del historial al refrescar y medición en frío |
| `break-ui`, con `CATALOG.md` | Fixtures de historial vacío, uno, veinte, estados mixtos, operación larga, UUID y fecha ausente; texto al 200% |
| `review-animations`, con `STANDARDS.md` | Revisión de finalidad, duración, propiedades, teclado, hover y movimiento reducido |
| `animation-performance` | Limitar transiciones a `transform`, sin animar layout ni usar `will-change` indiscriminadamente |

Se leyeron `find-animation-opportunities`, `improve-animations`, `learn-taste` y `find-skills` para seleccionar su alcance. No se ejecutaron como workflows adicionales: el primero propone oportunidades; el segundo es un planificador de auditorías; `learn-taste` guarda preferencias tras aprobación y no es un generador de composición; `find-skills` no era necesario para instalar o buscar más paquetes. No se generaron reglas persistentes, planes ni delegaciones a partir de ellos.

Revisión de movimiento:

| Before | After | Por qué |
| --- | --- | --- |
| Scroll suave al cambiar sección | Cambio y foco inmediatos | Es una operación frecuente y puede proceder del teclado |
| Sin respuesta de pulsación consistente | `scale(.97)` durante 100 ms, recuperación 120 ms con `cubic-bezier(.23,1,.32,1)` | Confirmar pulsación de ratón sin desplazar el layout |
| Posible hover táctil persistente | Efectos limitados a `hover:hover` y `pointer:fine` | Evitar estados falsos en touch |
| Movimiento de pulsación | Se elimina con `prefers-reduced-motion`; foco y estados siguen visibles | Conservar respuesta sin movimiento |

No se añadieron entradas escalonadas, barras con progreso inventado, fundidos de datos ni animaciones al abrir secciones. El avance sigue usando estados de llamadas reales. La revisión del código no encontró animación de propiedades de layout; la fluidez en hardware móvil real sigue sin comprobarse.

## Validación reproducible sin producción

Pruebas Python:

```bash
source .venv/bin/activate
python -m unittest discover -s tests -p 'test_security_limits.py' -v
python -m unittest discover -s tests -v
node --check app/web/panel.js
node --check scripts/validar_panel.mjs
```

Vista previa aislada, en una terminal:

```bash
.venv/bin/python scripts/previsualizar_panel.py
```

El script elimina el entorno heredado antes de importar la app y desactiva la carga de `.env`. Usa el modo local existente con historial en memoria, sin archivo de autenticación ni BD ni URLs de agentes. Escucha solo en `127.0.0.1:9019`. No utilizarlo para desplegar. Acceder a esa dirección sirve para revisar la interfaz sin habilitar integraciones.

Para repetir las capturas con un Chromium ya instalado, iniciar un perfil **temporal nuevo** con depuración solo en loopback. Ejemplo con Brave en esta máquina:

```bash
/opt/brave.com/brave/brave --headless --disable-background-networking \
  --disable-component-update --disable-sync --no-first-run \
  --user-data-dir=/tmp/pims-ui-browser-review \
  --remote-debugging-address=127.0.0.1 --remote-debugging-port=9229 about:blank
node scripts/validar_panel.mjs
```

No usar un perfil personal ni exponer el puerto de depuración. En el contenedor de validación utilizado fue necesario `--no-sandbox`; eso es una limitación del navegador de ensayo, no una configuración propuesta para la aplicación. Node 22+ proporciona WebSocket nativo. No se instala Playwright, Selenium, npm ni otra dependencia. Si `ffmpeg` ya existe se generan vídeos; si falta, el script informa que no están disponibles.

El script usa CDP, comprueba las cinco vistas a 1440, 1024, 768, 390 y 320 px, desactiva caché, aplica 150 ms de latencia y unos 200 kB/s de descarga, y reduce la CPU 4× en las dos anchuras menores. Es una prueba de distribución y carga, no un dispositivo físico ni un benchmark.

Los estados poblados del historial y del resultado son **fixtures ficticios**, inyectados solo en la página de prueba, no en el producto. El historial de prueba se identifica con un control visible y permite alternar vacío/uno/veinte/extremo. Los POST se interceptan en esa página para comprobar contratos y 429 sin ejecutar servicios. Los ocho agentes del catálogo normal proceden de la aplicación local; ninguno se presenta como desplegado por la prueba.

La opción `--baseline` compara contra otra vista previa aislada en el puerto 9018 que sirve los archivos originales de `ba7f62a`. No es necesaria para validar el cambio. Para reconstruirla, exportar únicamente `app/web/index.html`, `panel.css` y `panel.js` desde ese commit a `/tmp`, servirlos en una copia del proceso de vista previa y reutilizar las fuentes locales. No hacer checkout ni sustituir archivos del workspace.

La evidencia queda en `/tmp/pims-ui-evidence/`: PNG de vistas, JSON de mediciones y comprobaciones, y vídeos de carga de la vista general antes/después. Los artefactos temporales no se versionan y deben copiarse a un destino de revisión si se quieren conservar.

## Alcance y pendientes

Sin cambios de endpoints, modelos, procesos de ejecución, tablas SQL, archivos privados ni credenciales. Se conservan JSON completo, descargas, proveedor, cinco tipos de solicitud, recorrido, progreso, plan de integración y enlaces de contrato/repositorio. La fecha mostrada es la última actualización que ya devuelve la API, no una fecha de creación inventada. Los pasos/errores y los identificadores request/execution/correlation se muestran, y la respuesta completa permite revisar el resto de datos existentes.

La validación básica de accesibilidad comprende estructura, etiquetas, foco de teclado, Escape en menú/diálogo, estados con texto/símbolo y reducción de movimiento. Las parejas principales de color tienen contraste calculado superior a 4.5:1 (texto principal 13.91, secundario 5.62, botón primario 7.27, estados 5.57–6.22). No sustituye un lector de pantalla, una auditoría WCAG completa ni comprobaciones en Safari, Firefox o teléfonos físicos.

Las pruebas de cambio de layout se concentran en cargas de la vista general y capturas del resto de vistas. No se afirma haber eliminado todos los saltos posibles, auditado toda interacción en vídeo ni medido rendimiento en un teléfono real. La paginación carece de total global porque la API no lo devuelve; puede ofrecer una última página vacía cuando la anterior contiene exactamente veinte registros. El filtro es local a la página y lo indica la interfaz.

## Resultados observados

- Python: 65 pruebas, 63 satisfactorias, 2 omitidas por PostgreSQL 17 efímero; sin fallos. El bloqueo de TestClient se aisló al sandbox, y la suite se ejecutó fuera de esa restricción con el entorno virtual existente.
- Navegador: 58 comprobaciones satisfactorias, sin errores JavaScript sin capturar. Incluye cinco vistas por cinco anchuras, ocho agentes, errores de campos, payloads de los cinco tipos de solicitud, idempotencia, 429 sin reintento, descarga JSON, diálogo de cancelación, estados vacíos y extremos, texto ampliado y reducción de movimiento.
- Sintaxis JavaScript y `git diff --check`: correctos.
- Contraste calculado de ocho parejas principales: todas superan 4.5:1. No implica conformidad WCAG del conjunto.

| Vista general, carga fría | Original | Rediseño |
| --- | --- | --- |
| 1440 px, suma de layout shifts sin entrada reciente | 0.426646 | 0.000039 |
| 390 px, suma de layout shifts sin entrada reciente | 0.101229 | 0.000203 |

Son valores de la captura local bajo las condiciones descritas, no datos de campo ni una garantía de Core Web Vitals. Se revisaron capturas de las cinco vistas y secuencias extraídas de los cuatro vídeos de carga; no se afirma haber revisado cada fotograma ni toda interacción en vídeo.

Evidencia destacada en `/tmp/pims-ui-evidence/`:

- `before-panel-1440.png`, `after-panel-1440.png`, `after-panel-320.png`.
- `after-evaluar-1440.png`, `after-evaluar-390.png`.
- `after-history-fixtures-1440.png`, `after-history-fixtures-320.png`, `after-history-large-text.png`.
- `after-error-429-320.png`, `after-result-fixture.png`.
- `before-panel-1440.mp4`, `after-panel-1440.mp4`, `before-panel-390.mp4`, `after-panel-390.mp4`.
- `before.json` y `after.json`: condiciones, medidas y nombres de comprobaciones.

Los vídeos finales se construyen a partir de capturas temporizadas de aproximadamente 5 fps, incluido el estado final. No sirven para medir fotogramas perdidos ni evaluar fluidez a 60/120 Hz. Se utilizó este mecanismo porque el stream de screencast de este Chromium headless omitía imágenes tras navegar. Las capturas y métricas finales se regeneraron con la misma configuración para ambas versiones.

## Inventario del cambio

| Grupo | Archivos modificados o nuevos |
| --- | --- |
| Seguridad | `app/security.py`, `app/security_limits.py`, `tests/test_security_limits.py` |
| Interfaz | `app/web/index.html`, `app/web/panel.css`, `app/web/panel.js` |
| Validación local | `scripts/previsualizar_panel.py`, `scripts/validar_panel.mjs` |
| Documentación | `docs/SEGURIDAD_AUTENTICACION.md`, `docs/REDISENO_PANEL.md`, `docs/DESPLIEGUE_VPS.md` |

Los archivos nuevos se dejan sin staging, igual que las modificaciones; no se creó ningún commit.
