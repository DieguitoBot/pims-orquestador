# Protección local de autenticación y admisión

El middleware de `app/security.py`, registrado sin cambios en `app/main.py`, mantiene HTTP Basic/scrypt, Bearer/SHA-256 y los roles viewer, operator y admin. No se modifican endpoints, contratos, PostgreSQL, secretos ni configuración privada. `app/security_limits.py` contiene el estado de admisión. No hay dependencias nuevas.

## Límites y respuestas

| Control | Límite inicial | Respuesta |
| --- | --- | --- |
| Valor crudo de Authorization | 4096 bytes antes de decodificar | 431 |
| Authorization repetido | Una sola cabecera | 401 con desafío Basic |
| Usuario Basic | 256 bytes UTF-8 | 401 |
| Contraseña Basic | 1024 bytes UTF-8 | 401 |
| Token Bearer | 2048 bytes UTF-8 | 401 |
| Solicitudes HTTP, incluyendo `/health` | Ráfaga 200, reposición 40/s, 32 simultáneas | 429 |
| Autenticaciones, incluyendo ausentes/incorrectas | Ráfaga 120, reposición 20/s, 32 simultáneas | 429 |
| Verificaciones Basic | Ráfaga 16, reposición 4/s, 4 simultáneas | 429 antes de encolar trabajo |
| Identidad autenticada y autorizada | Ráfaga 120, reposición 10/s, 8 simultáneas | 429 |
| Cuerpo, incluido chunked | 65536 bytes, límite preexistente | 413 |
| Recepción completa del cuerpo | 10 segundos en total | 408 |
| Tabla de identidades verificadas | 1024 entradas; recuperar inactivas tras 120 s al necesitar una nueva | 429 si está llena |

Las cifras se expresan como token buckets: una ráfaga puede consumirse inmediatamente y después se repone a la tasa indicada. No son ventanas fijas por minuto. Las solicitudes rechazadas no generan deuda ni reinician una penalización; el reloj es monótono. Los tokens consumidos no se devuelven cuando termina una solicitud; los cupos simultáneos sí, incluso al fallar o desconectar.

Cada 429 incluye `Retry-After` en segundos enteros y `Cache-Control: no-store`. Por falta de cupos simultáneos indica 1 s como orientación, no garantiza que el trabajo previo haya terminado. No hay cola de espera de autenticación en la aplicación.

Los límites dejan margen para el panel, sus recursos y el sondeo de una ejecución cada segundo, y separan el trabajo criptográfico costoso del tráfico Bearer. Cuatro scrypt simultáneos con los parámetros actuales implican aproximadamente 64 MiB de memoria de trabajo criptográfica, más el proceso y sus demás recursos. La tasa sostenida inicial de cuatro verificaciones por segundo debe medirse en una copia del VPS: no es un resultado de capacidad. Scrypt se ejecuta en el executor de Python; cancelar la petición no cancela su cálculo ni libera prematuramente su cupo.

Estos límites en bytes permiten contraseñas largas y credenciales habituales sin permitir entradas arbitrariamente grandes. Una contraseña ya existente de más de 1024 bytes, un usuario de más de 256 o un token de más de 2048 dejaría de aceptarse. Revisar esa compatibilidad por longitudes en un entorno autorizado, sin imprimir secretos; este cambio no leyó ni modificó credenciales reales.

## Identidad, permisos y proxy

No se consulta `request.client.host`, `X-Forwarded-For`, `Forwarded` ni otras cabeceras de proxy para decidir cuotas. Uvicorn conserva un trabajador y `--no-proxy-headers`, como en Dockerfile. Un cliente no puede cambiar su cuota falsificando esas cabeceras, y usuarios distintos tras una IP compartida no comparten la cuota individual.

La cuota individual se crea solo después de verificar la credencial y comprobar permisos/origen. Basic y Bearer del mismo usuario comparten cuota. Los nombres alegados en intentos fallidos nunca crean estado por cuenta. No hay contador de fallos que congele una cuenta ni bloqueo exponencial que un tercero pueda renovar. No se guardan contraseñas, tokens ni hashes de cabeceras en la tabla de cuotas. Tampoco se añaden registros de autenticación con material sensible. El log de auditoría previo conserva actor/estado de operaciones autorizadas, sin Authorization ni cuerpo.

No se cachean autenticaciones exitosas ni el archivo de identidades: se mantienen los efectos de retirar una credencial sin reiniciar. Los errores normales conservan 401 con `WWW-Authenticate`; los permisos insuficientes y orígenes ajenos conservan 403. Bajo saturación puede prevalecer 429, y una cabecera excesiva devuelve 431 antes de autenticar.

`/health` exacto sigue siendo liveness público mínimo: no verifica credenciales ni demuestra disponibilidad de BD/agentes. Está sujeto a admisión global, tamaño de Authorization y recepción del cuerpo. Puede devolver 429 bajo sobrecarga; tenerlo presente al revisar healthchecks para evitar reinicios innecesarios. `/health/`, `/`, `/assets`, `/docs`, `/openapi.json` y las API siguen protegidos cuando hay autenticación configurada. Sin archivo de auth solo se conserva el modo local de desarrollo; producción sigue fallando si falta configuración.

## Riesgos que permanecen

- Estado en memoria por instancia de middleware/proceso. Reiniciar repone todos los presupuestos. Varios workers o réplicas multiplican cuotas; requieren coordinación externa antes de cambiar la topología. Los locks protegen las actualizaciones entre hilos, pero no coordinan procesos.
- Un atacante sostenido puede monopolizar los presupuestos globales y provocar 429 a usuarios legítimos. No hay identidad confiable antes de autenticar ni garantía de disponibilidad frente a una campaña distribuida. La separación scrypt/Bearer reduce interferencia, no elimina esa posibilidad.
- Basic verifica en cada petición: clientes con mucho paralelismo pueden recibir 429, incluso al cargar recursos. No se ha ensayado capacidad en el VPS ni dispositivos reales. Bearer evita scrypt, pero sigue sujeto a los demás límites.
- Las entradas de cuota solo crecen por identidades válidas y tienen tope; una identidad eliminada puede permanecer hasta la siguiente limpieza. El cupo por identidad es compartido entre sesiones de esa identidad.
- Los errores no revelan credenciales, pero no se igualan los tiempos de usuarios Basic conocidos/desconocidos. No se ha añadido MFA, SSO ni detección distribuida de abuso.
- El límite de cabecera se aplica después de que el servidor HTTP la reciba; no protege el parser de Caddy/Uvicorn ni la conexión TLS. Tampoco limita otras cabeceras, sockets abiertos o ancho de banda. Los 10 segundos comienzan al leer el cuerpo en el middleware, después de autenticar.
- La admisión HTTP no sustituye límites sobre tareas de agentes que continúan después de devolver 202. Se conservan el control de ejecución activa y las reglas actuales, sin modificarlos.
- No se inspeccionó un Caddyfile privado ni se instaló rate limiting en Caddy. La configuración pública del repo y el contexto indican Caddy 2 y un Uvicorn de un worker. Límites de conexiones, tiempos y tamaño total de cabeceras en la frontera siguen siendo responsabilidad del despliegue y requieren ensayo aparte.

## Validación sin producción

Desde la raíz, usar el entorno existente, sin activar variables de producción ni la prueba PostgreSQL opt-in:

```bash
source .venv/bin/activate
python -m unittest discover -s tests -p 'test_security_limits.py' -v
python -m unittest discover -s tests -v
```

Las pruebas nuevas reemplazan `users()` por identidades ficticias en memoria; no leen archivos de credenciales. Incluyen bytes máximos y excedidos, Basic/Bearer válidos e inválidos, 401/403, 429 y `Retry-After`, recuperación por reloj controlado, IP reenviada falsa, cuentas sin bloqueo por fallos, revocación, cuatro Basic concurrentes, cancelación durante scrypt, tope de tabla, cuerpo chunked, timeout y liberación de cupos.

El Python global 3.10.12 de esta máquina no tiene `httpx`; se utiliza `.venv` con Python 3.10.12, FastAPI 0.162.5 y Starlette 1.7.0. El sandbox local bloqueó la comunicación de hilos de TestClient: incluso una petición aislada a `/health` quedó esperando, y la misma prueba fuera del sandbox devolvió 200. La línea base original pasó fuera del sandbox (42, 40 satisfactorias, 2 omitidas). Esto se resuelve ejecutando la validación local con el permiso correspondiente; no se cambió TestClient ni se debilitaron las pruebas para ocultarlo. Si sucede en otro entorno, comprobar esa solicitud mínima con un límite de tiempo antes de atribuirlo a la app.

Pasar estas pruebas no acredita seguridad ni aptitud para producción. No se realizó push, merge, commit, despliegue, acceso a producción ni modificación de PostgreSQL o secretos.

## Resultado observado en esta revisión

Comando solicitado, con `.venv` activado: `python -m unittest discover -s tests -v`.
Resultado final: **65 pruebas, 63 satisfactorias, 2 omitidas, sin errores ni fallos**, en 1.071 s. Las dos omisiones son las mismas pruebas opt-in de PostgreSQL 17 efímero. La nueva batería contiene 23 pruebas. Aparece una advertencia de deprecación de Starlette por usar httpx con TestClient; no se cambian dependencias en este alcance.
