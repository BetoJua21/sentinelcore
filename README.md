# SentinelCore

SentinelCore registra intentos de acceso mediante tarjetas RFID. El portal permite administrar usuarios, revisar el historial, exportar reportes y analizar la afluencia y los patrones de uso.

## Arquitectura

- **ESP32 y MFRC522.** El lector envía el UID a Spring Boot. El firmware utiliza la respuesta para operar el servomotor y mostrar el mensaje en la pantalla LCD.
- **Spring Boot, Thymeleaf y Chart.js.** Spring Boot valida las tarjetas, registra los intentos, protege el portal y consume el servicio de IA. El navegador consulta exclusivamente al backend de Java para acceder a los datos y resultados.
- **MongoDB Atlas.** Los usuarios operativos se almacenan en `users` y los intentos en `access_logs`. Cada intento conserva un timestamp UTC. El portal usa la zona guardada en Configuración, cuyo valor inicial es `America/Mexico_City`.
- **Flask y scikit-learn.** El servicio local lee el historial de MongoDB, entrena cuando el administrador lo solicita y guarda los resultados en `ai_model_results`, separados por origen de datos, modelo y zona horaria. Spring Boot puede controlar los accesos con Flask apagado.

### Actualizaciones en vivo

Las páginas administrativas se conectan a `/ws/portal` con la autenticación del portal. Spring Boot avisa después de guardar un acceso y las pestañas actualizan sus datos con los filtros vigentes. Un aviso de captura RFID adelanta la consulta de la sesión y, si WebSocket se desconecta, la lectura conserva su consulta periódica. Cuando termina un entrenamiento, las pestañas de IA abiertas con ese origen vuelven a consultar el modelo. Los avisos no incluyen UID ni resultados del entrenamiento.

## Requisitos

- JDK 21 y Gradle Wrapper incluido en el repositorio.
- Python 3.12 y pip. Las dependencias están en [ml/requirements.txt](ml/requirements.txt).
- Atlas con acceso de red desde el equipo y un usuario con permisos de lectura y escritura sobre la base de SentinelCore.
- Un navegador con acceso al CDN de Chart.js para visualizar las gráficas y, para la prueba física, ESP32 en la misma red que el backend.

## Variables de entorno

| Variable | Uso |
| --- | --- |
| `MONGODB_URI` | URI de Atlas para Spring Boot, Flask y el generador. Configúrala en cada proceso. |
| `SENTINEL_ADMIN_PASSWORD` | Contraseña inicial de `admin`, de 10 a 72 bytes UTF-8. Si vienes de una instalación existente, puedes introducir la contraseña que usabas. Después del primer cambio desde el portal, se utiliza el hash BCrypt guardado en MongoDB. |
| `SENTINEL_MONGODB_DATABASE` | Base compartida por Java y Python. Valor predeterminado `SentinelCoreDB`. |
| `SENTINEL_AI_PORT` | Puerto local de Flask. Valor predeterminado `5001`. |
| `SENTINEL_AI_URL` | URL que usa Spring Boot. Valor predeterminado `http://127.0.0.1:5001`. |
| `SENTINEL_AI_TOKEN` | Token opcional. Si lo configuras, usa el mismo valor en ambos procesos. |

Configura los secretos de forma privada y evita agregarlos a Git. Las variables de una configuración de ejecución de IntelliJ están disponibles solo para el proceso que IntelliJ inicia. Si Flask se inicia desde PowerShell, configura allí también la URI.

## Ejecutar en Windows

### Un solo botón en IntelliJ

En **Run → Edit Configurations**, abre `SentinelcoreApplication`, usa la raíz del proyecto como directorio de trabajo y agrega `SENTINEL_START_PYTHON=true` junto a `MONGODB_URI`. Con `.venv` instalado, **Run** inicia Spring Boot y Flask. Flask hereda la URI de Atlas y aparece en la misma consola. Al detener Spring Boot se cierra el Flask de esa ejecución. Si otro servicio ya ocupa el puerto de IA, el proceso existente se conserva.

### Ejecución desde PowerShell

Desde la raíz del repositorio, prepara el entorno de Python una vez.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r ml/requirements.txt
```

En una terminal para Flask, si la variable todavía no existe, introdúcela de forma privada.

```powershell
if (-not $env:MONGODB_URI) { $env:MONGODB_URI = Read-Host -MaskInput 'URI de Atlas' }
.\.venv\Scripts\python.exe ml/app.py
```

En una segunda terminal para Spring Boot, configura el JDK 21 en `JAVA_HOME` y ejecuta estos comandos. Si ya cambiaste la contraseña desde el portal, puedes omitir la inicialización de `SENTINEL_ADMIN_PASSWORD`.

```powershell
if (-not $env:MONGODB_URI) { $env:MONGODB_URI = Read-Host -MaskInput 'URI de Atlas' }
if (-not $env:SENTINEL_ADMIN_PASSWORD) { $env:SENTINEL_ADMIN_PASSWORD = Read-Host -MaskInput 'Contraseña inicial de admin' }
.\gradlew.bat bootRun
```

Abre [el dashboard de SentinelCore](http://localhost:8080/dashboard) e inicia sesión como `admin`. En **Configuración** puedes actualizar la instalación, organización, zona horaria, capacidad diaria y contraseña. La actividad reciente indica cuándo se recibió un intento. La conexión en tiempo real requiere telemetría adicional del firmware.

Para compilar y ejecutar las pruebas Java con las variables ya configuradas:

```powershell
.\gradlew.bat test bootJar
```

En Windows, si el repositorio está dentro de OneDrive, Gradle guarda los archivos generados en `%LOCALAPPDATA%\SentinelCore\gradle-build` para que la sincronización de OneDrive no bloquee la recompilación. Cada copia del repositorio tiene su propio directorio.

## Cargar y demostrar los modelos

Los datos de demostración se guardan en `ai_demo_access_logs` y `ai_demo_users`. El generador usa una semilla, un periodo de 180 días fijado en `ai_demo_metadata` e identificadores reproducibles. Las escrituras por lotes usan reemplazo con inserción cuando el identificador es nuevo. Una segunda ejecución conserva la misma población y el mismo periodo. Usa `--verify` para consultar el conteo y el periodo de la carga existente sin escribir.

```powershell
if (-not $env:MONGODB_URI) { $env:MONGODB_URI = Read-Host -MaskInput 'URI de Atlas' }
.\.venv\Scripts\python.exe ml/seed_demo.py --verify
# Ejecuta este comando solo para preparar una base nueva o reanudar una carga interrumpida.
.\.venv\Scripts\python.exe ml/seed_demo.py
```

1. Inicia Flask y Spring Boot. Abre **Inteligencia Artificial** y elige **Demostración · datos sintéticos**. Puedes consultar el último entrenamiento guardado sin generar datos nuevos.
2. Pulsa **Entrenar predicción** para actualizar las estimaciones de los siguientes siete días. Explica los puntos históricos, la validación cronológica y la proyección. Muestra cómo la capacidad de Configuración determina la demanda alta (100 % o más), media (desde 70 %) y baja (menos de 70 %).
3. Pulsa **Entrenar anomalías**. La gráfica de dispersión muestra intentos en el eje X y accesos denegados en el eje Y. La gráfica de alertas muestra su distribución semanal. Usa el filtro de UID con `DEMO-X` para revisar tarjetas desconocidas y filtra por riesgo o fecha.
4. Cambia a **Registros reales**. Cada origen conserva sus propios resultados. El sistema indica si faltan registros para entrenar.

La [guía de Python para la exposición](docs/guia-python.md) recorre los archivos, los modelos y una demostración de cinco minutos.

## Cómo funcionan los modelos

### Regresión lineal múltiple

Cada fila representa un día local y su objetivo es el total de accesos concedidos. Pandas agrupa por fecha. Si hubo intentos pero ninguno fue concedido, el total es cero. Las fechas sin intentos carecen de evidencia de actividad y el día actual sigue incompleto.

- Las entradas son el **día de la semana**, codificado con indicadores y lunes como referencia, y las **semanas transcurridas** desde el primer día histórico. El ajuste usa `LinearRegression`.
- El modelo se ajusta con el primer 80 % de los días y se evalúa con el último 20 %. Las dos métricas son **MAE**, el error absoluto promedio en accesos por día, y **R²**, que compara el ajuste con la media del tramo evaluado.
- Tras evaluar, se vuelve a ajustar con todo el historial disponible. Para predecir directamente los próximos siete días basta con conocer sus fechas. Las estimaciones se redondean y se limitan a un mínimo de cero.

### K-Means

Cada fila representa una tarjeta en una ventana de 15 minutos y tiene dos entradas: **intentos totales** y **accesos denegados**. El UID sirve para agrupar. La información de tarjetas desconocidas permite describir alertas.

- `StandardScaler` y `KMeans` con **tres grupos fijos** se ajustan con el tramo cronológico inicial, cercano al 75 %. **Silhouette** describe la separación y compactación en una muestra reproducible de entrenamiento.
- Una alerta aparece al superar el percentil 98 de las distancias de entrenamiento al centro más cercano. El nivel se obtiene de la distancia dividida por el umbral, con nivel medio desde 1.35 y alto desde 2.
- La gráfica dibuja los conteos originales. Las ventanas con las mismas coordenadas se muestran juntas y el cursor indica cuántas representan.

Los nuevos resultados se guardan por origen, modelo y zona con el sufijo `simple-v1` en `ai_model_results`. Los resultados anteriores quedan separados. Si todavía no existe una instantánea de esta versión para el origen y zona elegidos, pulsa **Entrenar** para crearla.

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s ml -v
```

## Límites del prototipo

- El conteo mide eventos de acceso. Obtener personas únicas u ocupación simultánea requiere mediciones adicionales. La predicción refleja el historial y puede cambiar ante días festivos, horarios nuevos o cierres.
- La detección produce indicadores para revisión humana. Una anomalía por sí sola carece de valor probatorio. El modelo mantiene intactos los permisos y el estado de los usuarios.
- La ventana de IA para el origen real es de 365 días. Cada entrenamiento admite hasta 250,000 intentos. Los resultados guardados son una instantánea del último entrenamiento. Entrena de nuevo para actualizar el horizonte o incorporar registros recientes.
- Los endpoints de firmware `POST /api/access/verify?rfid=UID` y `POST /api/rfid/scan?uid=UID` siguen accesibles para el dispositivo y están exentos de CSRF. El prototipo local usa HTTP sin cifrado y todavía requiere autenticación del dispositivo y HTTPS antes de exponerlo fuera de una red controlada.
- Spring Security exige rol de administrador para el portal y sus operaciones. Los formularios y las solicitudes JavaScript administrativas envían el token CSRF. El servicio Flask escucha únicamente en la interfaz de bucle local.
- La comprobación HTTP del firmware puede realizarse sin el dispositivo. La lectura física, la pantalla LCD y el movimiento del servomotor requieren el equipo.
