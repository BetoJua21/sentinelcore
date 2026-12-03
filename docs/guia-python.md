# Python en SentinelCore para la exposición

Spring Boot administra el control de accesos y el portal. Python analiza el historial de intentos para estimar los accesos concedidos por día y detectar periodos de uso de una tarjeta que se alejan del comportamiento habitual. Para seguir el código por primera vez, empieza por una petición del portal y luego sigue el registro hasta cada modelo.

## 1. Mapa del código

| Archivo | Qué hace | Dónde empezar |
| --- | --- | --- |
| [app.py](../ml/app.py) | Recibe solicitudes de Spring Boot, valida parámetros, consulta Atlas y guarda resultados. | `model()` |
| [storage.py](../ml/storage.py) | Lee la URI del entorno y define los nombres de la base y las colecciones. | `connect()` |
| [models.py](../ml/models.py) | Limpia los registros, calcula las variables, entrena y prepara las respuestas. | `train()`, luego `forecast()` y `anomalies()` |
| [seed_demo.py](../ml/seed_demo.py) | Genera, guarda y comprueba el historial sintético. | `generate()`, `upload()` y `verify()` |
| [requirements.txt](../ml/requirements.txt) | Declara las dependencias de Python. | Flask para HTTP, PyMongo para Atlas, Pandas para tablas, NumPy para cálculos y scikit-learn para los modelos. `threadpoolctl` limita los hilos de cálculo y `tzdata` aporta datos de zonas horarias. |

## 2. Del botón de entrenamiento a la gráfica

1. El navegador envía la solicitud a Spring Boot al pulsar **Entrenar predicción** o **Entrenar anomalías**. Spring lo hace con el origen elegido y la zona horaria del portal.
2. `app.py` recibe un `POST /models/<source>/<kind>`. Los orígenes son `real` y `demo`. Los modelos son `forecast` y `anomalies`. La zona viaja en el campo `timezone` del JSON.
3. `storage.connect()` lee `MONGODB_URI`, abre la conexión y elige `SentinelCoreDB` salvo que se configure `SENTINEL_MONGODB_DATABASE`. `SOURCES` apunta a `access_logs` para el origen real y a `ai_demo_access_logs` para el sintético.
4. Flask lee solo los campos que usan los modelos y llama a `train()`. Para el origen real aplica un corte de 365 días. Rechaza un entrenamiento que supere 250,000 registros.
5. Guarda el resultado en `ai_model_results` con una clave como `demo:forecast:America/Mexico_City`. Al entrenar otra vez con esa misma combinación, reemplaza la instantánea anterior. Cada modelo, origen y zona tiene su propia clave.
6. El `POST` devuelve el resultado recién calculado. Al abrir la sección o cambiar de origen, el portal consulta las instantáneas guardadas con `GET /models/<source>/<kind>?timezone=...`. En ambos casos Spring Boot entrega los datos al navegador y Chart.js dibuja las gráficas.

`health()` hace un `ping` a Atlas. `authenticate()` valida la cabecera `X-Sentinel-AI-Token` si se configuró el token opcional. `database_error()` devuelve un mensaje genérico cuando PyMongo falla. El bloqueo de entrenamiento se libera en `finally`, incluso si el modelo devuelve un error. Flask escucha en `127.0.0.1` y usa el puerto `5001` por defecto.

| Respuesta | Cuándo aparece |
| --- | --- |
| 400 | La zona horaria falta o no es válida. |
| 401 | El token configurado falta o no coincide. |
| 404 | La combinación solicitada es inválida o aún no tiene un resultado guardado. |
| 409 | Ya hay un entrenamiento en curso en el proceso de Flask. |
| 422 | Faltan datos suficientes o se supera el límite de registros. |
| 503 | PyMongo informa un fallo en la operación con Atlas. |

## 3. Preparación de los registros

`train()` convierte el nombre de la zona a un objeto `ZoneInfo` y llama a `clean()`. Pandas recibe cuatro campos por intento.

| Campo | Uso |
| --- | --- |
| `timestamp` | Se interpreta en UTC. Se crea una columna `local` para obtener la fecha y hora de la zona seleccionada. |
| `rfidUid` | Identifica la tarjeta y permite agrupar sus intentos. |
| `granted` | Distingue un acceso concedido de un intento denegado. |
| `message` | Ayuda a identificar tarjetas desconocidas mediante el texto «tarjeta no reconocida». |

`clean()` descarta fechas inválidas, registros incompletos y UID vacíos. Después ordena los eventos por fecha. Por ejemplo, un evento del **2 de diciembre de 2026 a las 05:59:59 UTC** pertenece al **1 de diciembre a las 23:59:59 en Ciudad de México**. La conversión se usa al analizar el evento. El timestamp original de Atlas se conserva.

Si el historial queda vacío, `train()` lanza `InsufficientData`. En caso de éxito añade la fecha de entrenamiento en UTC, la cantidad de registros válidos y la zona usada.

## 4. Regresión lineal múltiple paso a paso

Cada fila de análisis representa un día local. El modelo estima cuántos accesos se conceden durante ese día.

1. `forecast()` agrupa los intentos por fecha local. Como `True` suma uno, la suma de `granted` da los accesos concedidos. Un día con denegaciones y sin concedidos vale cero. Si no existe ningún intento registrado, el código omite el día porque desconoce si el sistema estuvo operativo. El día actual también se excluye porque está incompleto.
2. `forecast_row()` construye las entradas para una fecha. Incluye día de la semana, mes, fin de semana, días transcurridos desde el inicio del historial, promedio de los siete días previos y cantidad del día anterior. Si el día anterior falta, usa el promedio reciente cuando existe.
3. `fit()` codifica el día de la semana y el mes con `OneHotEncoder`. Esto permite asignar efectos distintos a categorías como martes o noviembre. Lunes y sábado comparten el código base y se distinguen por la variable de fin de semana. El modelo deja fuera las filas sin observaciones recientes y ajusta una `LinearRegression`.
4. El primer 80 % de los días se destina al ajuste y el último 20 % a la evaluación. `predict()` usa el historial disponible antes del corte y sus propias predicciones como rezagos durante la evaluación. Así, el modelo no conoce los valores reales del periodo que intenta predecir.
5. Después de calcular las métricas, el código reajusta el modelo con todo el historial elegible. Estima primero el día actual para alimentar los rezagos y muestra solo los **siete días siguientes**. Cada resultado se redondea y se limita a un mínimo de cero.

Por ejemplo, si en los siete días previos se observaron **100**, **120** y **80** accesos en tres fechas, el promedio reciente es **100**. Si ayer se registraron **80**, el rezago es **80**. Estas cifras son dos entradas del modelo. La predicción resulta de combinarlas con el calendario y la tendencia usando coeficientes aprendidos. El mínimo de entrada es de **28 días completos con intentos** y cada ajuste exige al menos **14 filas con historial reciente**.

| Métrica | Cómo explicarla |
| --- | --- |
| MAE | Error absoluto promedio en accesos diarios. Un MAE de 26.36 se lee como un error promedio de unos 26 accesos en los días evaluados. |
| RMSE | Error en las mismas unidades que MAE, con mayor peso para los errores grandes. |
| R² | Mide el ajuste frente a usar una media constante como referencia en la evaluación. Puede ser negativo. Si todos los valores reales del tramo evaluado son iguales, el código deja el valor sin calcular. |

Los datos de demostración produjeron MAE **26.36**, RMSE **30.10** y R² **0.948** el 2 de diciembre de 2026. Esas cifras describen aquella evaluación sintética. En el portal, la capacidad diaria sirve para mostrar la demanda estimada. El objetivo del modelo sigue siendo el conteo de accesos concedidos, que puede incluir varios de una misma persona.

## 5. K-Means y alertas paso a paso

Cada fila de análisis representa una ventana de 15 minutos por tarjeta. Cinco intentos de la misma tarjeta entre 09:00 y 09:14 forman una fila. Un intento a partir de las 09:15 pertenece a otra ventana.

1. `anomaly_windows()` agrupa por UID e inicio de ventana. Obtiene intentos, concedidos, denegados, intentos con tarjeta desconocida, proporción denegada y tiempo medio entre intentos. Para una ventana de un solo intento usa **900 segundos** como valor convencional porque allí no hay un par del que calcular el tiempo. Representa la hora y el día semanal con seno y coseno para respetar su ciclo. Así, medianoche y las 23:45 quedan cerca en la representación.
2. `anomalies()` toma un tramo cronológico inicial de aproximadamente el 75 % de las ventanas. Ajusta allí `StandardScaler` para poner las variables en escalas comparables y aplica la misma transformación al periodo completo. El UID sirve para agrupar y localizar la alerta. Las entradas de K-Means son los diez valores numéricos, incluidos los cuatro de calendario cíclico.
3. El modelo prueba de **2 a 5 grupos**, según cuántos patrones distintos estén disponibles. K-Means asigna cada fila al centro más cercano y recalcula los centros a partir del promedio de los miembros. El código elige la cantidad de grupos con el mejor **Silhouette** en una muestra de entrenamiento. **Inercia** es la suma de las distancias cuadradas de las filas de entrenamiento a sus centros.
4. Calcula la distancia de cada ventana a su centro y la compara con el percentil **98** de las distancias del tramo de entrenamiento. Una distancia por encima del umbral genera una alerta. La puntuación es la distancia dividida por el umbral. Riesgo **bajo** para una puntuación mayor que uno y menor que 1.35, **medio** desde 1.35 y **alto** desde 2. Se requieren al menos **40 ventanas** en total y **25** antes del corte, además de variedad suficiente.
5. `explain()` añade un motivo legible. Tres o más intentos de tarjeta desconocida producen esa descripción. Si hay tres o más rechazos, puede mostrar «Ráfaga de rechazos». Para otras alertas utiliza la variable con mayor diferencia respecto al centro. La detección ocurre antes de aplicar estas reglas. `PCA` proyecta una muestra en dos ejes para dibujarla. La alerta se calcula con las variables originales estandarizadas.

**Ejemplo ilustrativo.** Si el umbral es 6 y una ventana queda a distancia 12.6 de su centro, su puntuación es **2.1** y el sistema marca riesgo alto. Una ráfaga de intentos puede explicar el resultado. El número asignado al clúster es solo un identificador y la alerta requiere revisión humana.

En la carga sintética se verificaron **2 clústeres**, Silhouette **0.941** y **1,182 alertas** sobre **59,280 ventanas**. Los resultados del origen real dependen de su propio historial.

## 6. Cómo se generó la demostración

- `generate(end)` recorre **180 días** con semilla **4728**. Varía el volumen por día semanal, concentra actividad en horarios laborales y agrega denegaciones y ráfagas de UID con prefijo `DEMO-X`. `yield` entrega cada evento conforme se genera.
- `upload(db)` guarda la fecha final en `ai_demo_metadata` al crear la carga. Usa esa misma fecha y la misma semilla en ejecuciones posteriores. Convierte cada hora local a UTC, asigna identificadores deterministas y escribe lotes de **1,000 eventos**. Con `upsert=True`, una ejecución posterior actualiza el registro con el mismo ID o lo crea si faltaba. También guarda **200 usuarios de prueba** en `ai_demo_users`.
- `verify(db)` consulta Atlas para contar accesos y usuarios, contar las fechas locales distintas y comprobar el periodo. La carga verificada contiene **62,438 accesos**, de los cuales **55,882** fueron concedidos y **6,556** denegados. En el portal se conserva el selector para distinguir el historial sintético del real.

Desde la raíz del repositorio, en PowerShell y con el entorno virtual instalado:

```powershell
if (-not $env:MONGODB_URI) { $env:MONGODB_URI = Read-Host -MaskInput 'URI de Atlas' }
.\.venv\Scripts\python.exe ml/seed_demo.py --verify
.\.venv\Scripts\python.exe ml/app.py
```

El primer comando de Python verifica la carga existente. Para preparar una base nueva o reanudar una carga interrumpida, ejecuta `.\.venv\Scripts\python.exe ml/seed_demo.py` sin `--verify`. La demostración actual ya tiene sus datos cargados.

## 7. Guion de exposición de cinco minutos

1. **Minuto 1 · Arquitectura.** «Spring Boot recibe los intentos y administra el portal. Flask ejecuta los modelos. Ambos usan Atlas y los resultados se guardan por origen». Abre **Inteligencia Artificial** y elige **Demostración · datos sintéticos**.
2. **Minutos 2 y 3 · Predicción.** Señala una fecha histórica y una futura. «Cada fila de entrenamiento representa un día. Uso calendario y datos anteriores, reservo los últimos días para evaluar y después calculo el pronóstico». Interpreta el MAE en accesos por día.
3. **Minuto 4 · Anomalías.** Filtra el UID por `DEMO-X` y abre una fila. «La unidad es una tarjeta en 15 minutos. La distancia al centro produce la alerta y esta columna explica el patrón observado».
4. **Minuto 5 · Alcance.** Cambia entre ambos orígenes. Explica que el modelo proyecta accesos, que las alertas sirven para revisión humana y que Spring Boot sigue validando tarjetas con Flask apagado.

| Si preguntan | Respuesta breve |
| --- | --- |
| ¿Por qué usar dos modelos? | La regresión estima un número diario a partir de ejemplos históricos. K-Means agrupa comportamientos sin requerir etiquetas de incidentes. |
| ¿Cómo evitas que el modelo vea el futuro? | Divido los días cronológicamente. En evaluación, uso las predicciones previas para actualizar los rezagos después del corte. |
| ¿Por qué estandarizar las variables de K-Means? | Porque compara distancias. Una variable medida en segundos podría dominar otra medida como proporción aunque su comportamiento fuera igual de relevante. |
| ¿Por qué hay dos ejes en la gráfica si hay diez variables? | PCA resume las diez variables en dos ejes para visualizarlas. La distancia que dispara la alerta se calcula en el espacio de las diez variables estandarizadas. |
| ¿Un pico demuestra una intrusión? | Un pico señala ventanas alejadas de los patrones aprendidos. Un operador revisa el contexto antes de tomar una decisión. |
