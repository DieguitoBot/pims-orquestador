# Despliegue privado posterior — no ejecutado en el VPS

## Revisión previa

Usar PostgreSQL 17 existente, base pims, contenedor pims-postgres y red externa pims_backend. No crear otra BD/instancia ni usar pims_admin en la aplicación. Confirmar permisos core con el administrador designado; probar primero en copia aislada. No se modifican esquemas de agentes, el Compose de PostgreSQL ni volúmenes.

1. Revisar y respaldar core si ya contiene objetos. migrations/001_core.up.sql crea solo schema_migrations, executions, execution_events e índices, **dentro de core ya existente**. Ejecutar manualmente con identidad migradora autorizada, en una transacción. Falla ante objetos existentes para evitar sobrescribir.
2. Revisar migrations/001_core.grants.sql: runtime recibe USAGE de core, SELECT/INSERT/UPDATE de ejecuciones, SELECT/INSERT de eventos, SELECT de versiones y USAGE de secuencia; sin DDL/DELETE/TRUNCATE ni acceso cruzado. Revisar también grants previos/heredados: este SQL no revoca permisos desconocidos ni cambia ownership.
3. Preparar archivo protegido de conexión, legible por UID 10001 del contenedor: host=pims-postgres port=5432 dbname=pims user=pims_orquestador password=<secreto administrado fuera del repositorio>. Se admite formato URI libpq con escape correcto o conninfo. No poner el secreto en argumentos de shell, imágenes, logs o Git.
4. Crear identidades locales con scripts/crear_identidad.py en archivos nuevos. Formato JSON username → role/password_hash (scrypt salt:hash) o token_sha256. Unir identidades mediante revisión fuera de Git. viewer consulta; operator ejecuta/cancela; admin además consulta /api/admin/configuracion. No sustituye SSO ni segregación por caso: los roles habilitados comparten historial del PIMS.
5. Copiar deploy/runtime.env.example a un **archivo nuevo** protegido. Completar solo agentes ensayados; dejar los demás vacíos. Inyectar secretos por variables de ese archivo o *_FILE montados como secrets adicionales mediante override local. No sobreescribir .env existentes.

## Variables de despliegue

| Variable | Uso |
|---|---|
| PIMS_ENV | production exige auth, BD PostgreSQL y allowlists |
| PIMS_DATABASE_SECRET_FILE | Ruta host del archivo de conexión montado por Compose |
| PIMS_AUTH_SECRET_FILE | Ruta host del JSON de identidades montado por Compose |
| PIMS_RUNTIME_ENV_FILE | Ruta host de variables de agentes; nunca versionar |
| PIMS_ALLOWED_HOSTS | Hosts exactos de agentes autorizados, separados por coma, sin comodines |
| PIMS_TRUSTED_HOSTS | Hosts HTTP aceptados para panel/API; añadir dominio del proxy y conservar 127.0.0.1 para healthcheck |
| PIMS_ALLOWED_ORIGINS | Orígenes HTTPS exactos del panel, sin comodines; necesario detrás del proxy porque no se confían cabeceras reenviadas |
| PIMS_REGISTRY_FILE / PIMS_FLOWS_FILE | Opcionales; montar archivos revisados de configuración |
| AGENT_TIMEOUT_SECONDS | Tope heredado de POST, además del timeout por agente (máximo 300) |
| *_URL / *_TOKEN / *_TOKEN_FILE | Identidad por agente; el catálogo no devuelve tokens |
| EVIDENCIAS_USUARIO / EVIDENCIAS_CLAVE[_FILE] | Sesión nativa si no la gestiona un puente |

Compose de producción no publica puertos. Proxy futuro en la misma red, upstream http://orquestador:9000, HTTPS, autenticación adicional si procede y rate limits. Preservar Host; configurar sus valores exactos. /health es liveness público mínimo; no acredita disponibilidad de DB/agentes. Resto del panel, assets, docs y API requiere auth cuando PIMS_AUTH_FILE está configurado. Basic solo sobre HTTPS o loopback privado; Bearer para clientes. El navegador usa autenticación HTTP sin guardar tokens en localStorage.

El operador fija hosts confiables. Transporte valida URL, rechaza credenciales/rutas base/query/fragmentos, metadata/link-local y puertos administrativos, no sigue redirects, desactiva proxies heredados y fija la IP resuelta en producción conservando Host/SNI. No permitir nombres DNS controlados por terceros no confiables. CORS no habilita acceso entre orígenes; mutaciones rechazan Origin ajeno. El proxy debe limitar conexiones/velocidad además del límite de cuerpo de 64 KiB de la aplicación.

El middleware incorpora admisión local global, por identidad verificada y para scrypt, con HTTP 429/Retry-After; no confía en IP ni cabeceras reenviadas. Revisar [límites, compatibilidad y riesgos de autenticación](SEGURIDAD_AUTENTICACION.md), incluido que `/health` puede devolver 429 bajo saturación. Son controles en memoria para un único trabajador y no sustituyen la protección de conexiones en Caddy ni un ensayo de capacidad.

## Construcción y arranque (solo tras aprobación de despliegue)

```bash
# Definir previamente las rutas y hosts de la tabla, sin secretos en la consola.
docker compose -f compose.yaml config --quiet
docker compose -f compose.yaml build
docker compose -f compose.yaml up -d orquestador
docker compose -f compose.yaml ps
```

No ejecutar migraciones al arrancar: la aplicación comprueba versión 1, PostgreSQL 17, cuenta y exclusión de otra instancia. Un worker obligatorio. El contenedor usa UID 10001, filesystem de solo lectura, tmpfs 16 MB, sin capabilities, no-new-privileges, 512 MB/1 CPU y logs rotados 3×10 MB. Estos límites son iniciales, ajustar tras medir. No carga LLM.

Para desarrollo local independiente: docker compose -f compose.dev.yaml up --build. Publica únicamente 127.0.0.1:9000, sin BD adicional. Es un modo de memoria, no configuración productiva. No combinar ambos Compose.

## Ensayo, monitoreo y datos

Probar salud, login viewer/operator, rechazo de credenciales, ocho agentes ausentes, flujo parcial, historial tras reinicio e Idempotency-Key repetida. Después activar agentes uno por uno con commits de la matriz y ejemplos ficticios. La prueba PostgreSQL local no sustituye comprobar autenticación TCP/pg_hba y permisos reales del VPS.

Los eventos registran identidad/estado/tiempo sin payload en logs. Los snapshots de core contienen entradas/resultados autorizados y pueden contener datos personales; acceso por roles, backups cifrados y política de retención deben aprobarse institucionalmente. Se redactan secretos conocidos y claves sensibles, pero no se promete anonimización automática de texto libre. No enviar documentos completos al flujo. Retención PostgreSQL no borra nada automáticamente; definir purga revisada y respaldo externo antes de uso real.

Monitorear reinicios, HTTP 5xx/409, tiempo de operaciones, uso de memoria/CPU y crecimiento core. Los errores de storage fallan de forma cerrada antes de un nuevo efecto externo. No hay cola, Redis, n8n ni modelos nuevos.

## Rollback y autorizaciones pendientes

Guardar digest de imagen y copia privada de configuración antes de promover. Detener nuevas ejecuciones, revisar tareas e historiales remotos; detener únicamente el servicio orquestador y volver a imagen compatible con schema v1. Conservar tablas core y datos. Reinicio marca tareas activas interrupted; nunca repite POST. Cancelación no revierte escrituras remotas.

001_core.down.sql elimina historial: solo ensayo vacío o autorización expresa tras respaldo/restauración verificados. No es el procedimiento normal de rollback. No ejecutar down -v, prune de volúmenes, ni tocar instancias de agentes.

Requieren autorización posterior: SQL/grants en VPS, creación/montaje de secretos productivos, proxy/DNS/HTTPS, despliegue/promoción, acceso real a agentes y cualquier migración de sus datos. Copias externas automáticas y prueba de restauración siguen pendientes según contexto del usuario.
