# Python en SentinelCore

Spring Boot decide si concede un acceso y registra el intento. Python analiza ese historial cuando se solicita un entrenamiento. El proyecto usa dos modelos. La regresión estima cuántos accesos se concederán por día. K-Means identifica modos de uso poco habituales dentro de una ventana de 15 minutos.

## 1. Qué hace cada archivo

| Archivo | Responsabilidad |
| --- | --- |
| [app.py](../ml/app.py) | Atiende las solicitudes de Spring Boot, valida el origen y la zona horaria, llama al entrenamiento y guarda los resultados. |
| [storage.py](../ml/storage.py) | Conecta con Atlas mediante `MONGODB_URI`. Identifica las colecciones de accesos y resultados. |
| [models.py](../ml/models.py) | Prepara los registros, aplica los dos algoritmos y devuelve resultados listos para el portal. |
| [seed_demo.py](../ml/seed_demo.py) | Genera y verifica la carga sintética en colecciones independientes. La demostración ya tiene sus datos guardados. |
| [requirements.txt](../ml/requirements.txt) | Declara Flask, PyMongo, Pandas, NumPy, scikit-learn y las utilidades de hilos y zonas horarias. |
| [test_models.py](../ml/test_models.py) | Verifica con datos en memoria el calendario, el pronóstico, las ventanas y el resultado de los tres grupos. |

## 2. Qué pasa al pulsar Entrenar

1. La página llama a Spring Boot. Java envía a Flask un `POST /models/<origen>/<modelo>` con la zona del portal. El origen puede ser `real` o `demo`. El modelo puede ser `forecast` o `anomalies`.
2. Flask consulta `access_logs` para el historial real o `ai_demo_access_logs` para la demostración. Para el historial real analiza hasta 365 días. Cada solicitud admite hasta 250,000 intentos.
3. `train()` llama a `clean()`. Esta función descarta registros inválidos, convierte el resultado a booleano y crea una columna de fecha y hora local. Un acceso a las 05:59 UTC del 2 de diciembre de 2026 corresponde a las 23:59 del 1 de diciembre en CDMX. El instante guardado en MongoDB se conserva.
4. El modelo devuelve métricas y datos para la gráfica. Flask escribe en `ai_model_results`. Una clave como `demo:forecast:America/Mexico_City:simple-v1` separa el origen, el modelo, la zona y la versión. Las mismas colecciones de accesos sirven como entrada.
5. Spring Boot recibe la respuesta y avisa a otras pestañas mediante WebSocket. Al abrir el portal o cambiar de origen, un `GET` recupera el último resultado guardado. Si falta, el portal ofrece entrenar para ese origen y zona.

`GET /health` comprueba Atlas. Flask usa el puerto local `5001` por defecto. Si se configura un token interno, valida la cabecera `X-Sentinel-AI-Token`. Si Flask se detiene, la validación RFID sigue en Spring Boot mientras Java pueda consultar Atlas.

## 3. Regresión lineal múltiple

**En sencillo.** Es habitual que un sábado y un lunes tengan volúmenes distintos. La regresión combina el patrón del día de la semana con el cambio general de afluencia a lo largo de las semanas.

### Qué entra

- Cada fila es un día de la zona configurada. Pandas suma los valores de `granted`, donde cada acceso concedido cuenta como uno. Un día con intentos y solo rechazos cuenta como cero. Un día sin registros queda fuera porque se desconoce si hubo actividad. El día de hoy se excluye porque está incompleto.
- `calendar_features()` convierte el día de la semana a indicadores. `weekday_1`, por ejemplo, vale uno si es martes y cero en otros días. Lunes es la categoría de referencia y tiene todos los indicadores en cero.
- `weeks` es la diferencia en días desde la primera fecha histórica dividida por siete. Después de catorce días vale 2. El valor puede ser fraccionario.

### Cómo aprende y se evalúa

`LinearRegression` aprende una constante y un peso para cada columna. Hace una suma ponderada de los indicadores y de la tendencia semanal para estimar los accesos del día. Por ejemplo, si la constante fuera 100, el peso de martes fuera 20 y el peso semanal fuera 3, un martes ubicado en la semana 2 daría **100 + 20 + 3 × 2 = 126**. Los pesos del ejemplo son ilustrativos.

El primer 80 % de los días se usa para entrenar y el último 20 % para evaluar. En una serie de 180 días, son 144 y 36 respectivamente. El modelo recibe las fechas de evaluación y predice sus conteos. Recién entonces compara con los conteos observados.

| Métrica | Qué decir |
| --- | --- |
| MAE | Promedio de los errores absolutos en accesos por día. Si los errores fueron 10 y 20, el MAE es 15. |
| R² | Compara el error cuadrático del modelo con la variación cuadrática de los valores reales respecto a su media. Puede ser negativo. Si el conteo evaluado es constante, se muestra sin cálculo. |

Después de evaluar, `forecast()` reajusta el modelo con todos los días disponibles. Crea las siete fechas desde mañana, calcula sus dos tipos de variables y predice las siete en una llamada. Redondea las cantidades y les aplica un mínimo de cero. Para entrenar se requieren al menos **28 días completos con intentos**. La capacidad diaria del portal sirve para interpretar el resultado.

## 4. K-Means

**En sencillo.** Si una tarjeta normalmente hace un intento y de pronto hace muchos intentos denegados, ese comportamiento puede quedar lejos de lo aprendido. El sistema usa esa distancia para señalarlo.

### Qué entra

`anomaly_windows()` agrupa por UID y por inicio de ventana. Si una tarjeta hace cinco intentos entre las 09:00 y las 09:14 y tres son denegados, la ventana aporta el punto **(5, 3)**. Un intento a las 09:15 pasa a la ventana siguiente. El UID identifica la tarjeta. El modelo recibe dos números por fila.

| Eje de la gráfica | Variable |
| --- | --- |
| Horizontal | Cantidad total de intentos. |
| Vertical | Cantidad de accesos denegados. |

### Cómo aprende y decide

1. `StandardScaler` calcula la media y la desviación con las primeras ventanas, hasta un corte cronológico cercano al 75 %. Se aplica la misma escala al periodo analizado para que una variable no domine la distancia por su magnitud.
2. `KMeans` utiliza **tres grupos fijos**. Alterna entre asignar cada ventana al centro más cercano y mover los centros al promedio de sus miembros. **Silhouette** mide si los grupos quedaron compactos y separados en una muestra de entrenamiento. El mínimo son 40 ventanas totales, 25 de ajuste y tres combinaciones distintas en el tramo de ajuste.
3. El umbral es el **percentil 98** de las distancias de las ventanas de entrenamiento a su centro más cercano. Si el percentil es cero, se usa un mínimo técnico para calcular la puntuación. Una ventana es anómala cuando supera el umbral.
4. La puntuación divide la distancia por el umbral. Por ejemplo, con distancia 3 y umbral 1.5, la puntuación es **2** y su nivel es alto. El nivel medio empieza en 1.35. Los números de grupo identifican los clústeres. Las etiquetas «Tarjeta desconocida» y «Ráfaga de rechazos» describen alertas ya detectadas.
5. El portal dibuja las dos variables originales. Al pasar el cursor sobre un punto se ve cuántas ventanas comparten esos conteos. Las distancias se calculan con los valores estandarizados.

Una alerta señala rareza y requiere revisión humana. Silhouette describe los grupos. Validar si las alertas ayudan en una instalación requiere revisar casos reales con contexto.

## 5. Datos de demostración y ejecución

`seed_demo.py` genera actividad con semilla fija y un periodo de 180 días. Usa IDs reproducibles para escribir por lotes en las colecciones de demostración. Atlas ya contiene **62,438 intentos y 200 usuarios simulados**. El entrenamiento utiliza ese historial existente. El módulo de IA nunca escribe en las colecciones de accesos.

Desde la raíz del repositorio, con el entorno virtual creado y la URI configurada:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s ml -v
.\.venv\Scripts\python.exe ml/seed_demo.py --verify
```

En la demostración del **4 de diciembre de 2026**, la regresión obtuvo **MAE 19.06** y **R² 0.965** sobre 36 días evaluados. K-Means obtuvo **Silhouette 0.938** y marcó **179 ventanas** de **59,280** como anómalas. Estas cifras corresponden a datos sintéticos. Si vuelves a entrenar, usa las cifras que muestre el portal.

Para ver los modelos, inicia `SentinelcoreApplication` en IntelliJ con `SENTINEL_START_PYTHON=true` y abre **Inteligencia Artificial → Demostración · datos sintéticos**. Si necesitas recalcular el horizonte o incorporar datos nuevos, usa el botón de entrenamiento correspondiente.

## 6. Guion breve para exponer con otra persona

1. Una persona sigue un intento desde el ESP32 hasta Atlas. La otra muestra los dos orígenes del portal y explica que la demostración usa datos sintéticos.
2. Para la regresión, abran `calendar_features()` y `forecast()`. Expliquen qué representa un día, qué entradas usa el modelo y por qué se evalúa con días posteriores al entrenamiento. Lean MAE y R² en pantalla.
3. Para K-Means, abran `anomaly_windows()` y `anomalies()`. Señalen un punto en la gráfica, lean sus conteos y expliquen la distancia y el umbral. Lean Silhouette y describan una alerta sin presentarla como un incidente confirmado.
4. Cierren con una mejora medible. Para la regresión, comparen el MAE contra usar el conteo del mismo día de la semana anterior. Para K-Means, revisen alertas junto con un operador para saber cuántas merecen atención.
