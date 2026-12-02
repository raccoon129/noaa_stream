# Configuración del sistema — `config.py`

> [!CAUTION]
> **Este archivo contiene información sensible (API keys, contraseñas, credenciales de base de datos).**
> `config.py` está excluido del repositorio mediante `.gitignore`. **Nunca lo subas a Git.**

Debes crear manualmente el archivo `config.py` en la raíz del proyecto copiando la plantilla de abajo y sustituyendo cada valor según las instrucciones de cada sección.

---

## Plantilla completa

```python
# ==========================================
#   IDENTIFICACIÓN DE LA ESTACIÓN
# ==========================================

# Nombre de la ciudad tal como lo entiende la API de OpenWeatherMap (ej. "Ciudad, MX")
CIUDAD               = "CIUDAD, XX"          # Ver sección 1

# Nombre del municipio tal como aparece en los datos de CONAGUA (sin coma ni sufijo de país)
MUNICIPIO_CONAGUA    = "MUNICIPIO"           # Ver sección 1

# Clave de estado CONAGUA (ej. 13 = Hidalgo)
CLAVE_ESTADO_CONAGUA = "00"                  # Ver sección 1

# Coordenadas geográficas de la estación (usadas por Open-Meteo AQI y Forecast)
LATITUD              = "00.0000"             # Ver sección 1
LONGITUD             = "-00.0000"            # Ver sección 1

# Altitud de la estación en metros sobre el nivel del mar (afecta isoterma 0°C y escala CAPE)
ALTITUD_M            = 2100                  # Ver sección 1

# Frecuencia y potencia de la transmisión FM (informativos; se incluyen en el guion)
FRECUENCIA_FM        = "87.9"                # Ver sección 1
POTENCIA_MW          = "10"                  # Ver sección 1

# ==========================================
#   CREDENCIALES DE APIs METEOROLÓGICAS
# ==========================================

OWM_API_KEY = "TU_API_KEY_OWM"               # Ver sección 2

# ==========================================
#   CREDENCIALES Y MODELOS DE IA
# ==========================================

GEMINI_API_KEY        = "TU_API_KEY_GEMINI"  # Ver sección 3
MODELO_GEMINI          = "gemini-4-hydrogen"
MODELO_GEMINI_RESPALDO = "gemini-3.8-flash"
# Tercer intento Gemini (opcional). Si se deja como cadena vacía (""), se omite en la cascada.
MODELO_GEMINI_EXTRA    = "gemini-3.5-flash-lite"

OPENROUTER_API_KEY        = "TU_API_KEY_OPENROUTER"  # Ver sección 3
MODELO_OPENROUTER          = "nvidia/nemotron-3-nano-omni-30b-a3b-reasoning:free"
# Modelo de reserva para OpenRouter. Dejar como cadena vacía ("") para deshabilitarlo.
MODELO_OPENROUTER_RESPALDO = "inclusionai/ling-3.0-flash-sante:free"

# ==========================================
#   BASE DE DATOS MySQL
# ==========================================

BD_CONFIG = {
    "host":               "TU_HOST_MYSQL",   # Ver sección 4
    "port":               3306,
    "database":           "NOMBRE_BD",
    "user":               "USUARIO_BD",
    "password":           "CONTRASEÑA_BD",
    "charset":            "utf8mb4",
    "connection_timeout": 10,
}

# ==========================================
#   SÍNTESIS DE VOZ (TTS)
# ==========================================

VOZ_TTS     = "es-MX-DaliaNeural"            # Ver sección 5
SAMPLE_RATE = 22050

# ==========================================
#   RUTAS DE ARCHIVOS
# ==========================================

CARPETA_MUSICA    = "pistas_musicales"       # Ver sección 5
ARCHIVO_CLIMA     = "clima_actual.wav"       # WAV maestro que el DJ inyecta en bucle
ARCHIVO_TEMP_MP3  = "temp_clima.mp3"         # Temporal de síntesis MP3
ARCHIVO_TEMP_WAV  = "temp_clima.wav"         # Temporal de conversión WAV
ARCHIVO_TEXTO     = "guion.txt"              # Guion de texto previo a sintetizar
ARCHIVO_DATOS_WEB = "datos.json"             # JSON para el monitor web en vivo

# ==========================================
#   STREAM DE AUDIO
# ==========================================

# --- Icecast (transmisión a internet — permanente) ---
ICECAST_HOST        = "localhost"            # Ver sección 6
ICECAST_PORT        = 8000
ICECAST_MOUNTPOINT  = "/stream"
ICECAST_PASSWORD    = "TU_CONTRASEÑA_ICECAST"
ICECAST_USER        = "source"
ICECAST_BITRATE_K   = 16

# --- Auxiliar (salida de audio local por tarjeta USB hacia transmisor FM) ---
AUX_HABILITADO         = False               # Ver sección 7
AUX_DISPOSITIVO        = "plughw:1,0"
AUX_SAMPLE_RATE_SALIDA = 22050

# ==========================================
#   SCHEDULER DE ACTUALIZACIONES
# ==========================================

HORAS_PROGRAMADAS = [                        # Ver sección 8
    "01:00", "01:30", "02:00", "02:30", "03:00", "03:30", "04:00", "04:30",
    "05:00", "05:30", "06:01", "06:30", "07:00", "07:30", "08:00", "08:30",
    "09:00", "09:30", "10:00", "10:30", "11:00", "11:30", "12:00",
    "12:30", "13:00", "13:30", "14:00", "14:30", "15:00", "15:30",
    "16:00", "16:30", "17:00", "17:30", "18:00", "18:30", "19:00",
    "19:30", "20:00", "20:30", "21:00", "21:30", "22:00", "22:30",
    "23:00", "23:30", "00:01"
]

# ==========================================
#   CONFIGURACIÓN SÍSMICA
# ==========================================

# --- Telegram (Telethon) ---
TELEGRAM_API_ID   = 12345678                 # Ver sección 9 (entero, sin comillas)
TELEGRAM_API_HASH = "TU_API_HASH"
TELEGRAM_CANAL    = "sassla"

# --- Alerta sonora ---
ARCHIVO_ALERTA_SISMICA  = "alerta_sismica.wav"
ARCHIVO_SILENCIO        = "silencio.wav"
ARCHIVO_SISMO_REPORTE   = "sismo_reporte.wav"   # WAV del reporte sísmico (NO pisa clima_actual)
ARCHIVO_SISMO_ESPERA    = "sismo_espera.wav"     # TTS corto de espera mientras se recolecta info
ARCHIVO_SISMO_LOCAL     = "ultimo_sismo.json"    # Datos del último sismo guardados localmente
REPETICIONES_SISMO_REAL = 15
REPETICIONES_SIMULACRO  = 9
CICLOS_ENRIQUECIMIENTO  = 4

# --- Consultas post-evento y efemérides astronómicas ---
SSN_RSS_URL                = "http://www.ssn.unam.mx/rss/ultimos-sismos.xml"
SISMO_SSN_RESPALDO_MIN_MAG = 5.0
SISMO_SSN_RESPALDO_MAX_MIN = 180
SISMO_SSN_RESPALDO_ESTADOS = [
    "HGO", "MEX", "CDMX", "MOR", "PUE", "TLAX", "QRO", "GTO", "SLP",
    "GRO", "OAX", "MICH", "CHIS", "VER", "COL", "JAL",
]
USNO_SEASONS_URL           = "https://aa.usno.navy.mil/api/seasons"
VENTANA_EVENTO_SOLAR_DIAS  = 3

# --- Bounding box México completo para consultas USGS ---
SISMO_MIN_LAT = 14.0
SISMO_MAX_LAT = 32.5
SISMO_MIN_LON = -118.5
SISMO_MAX_LON = -86.0
SISMO_MIN_MAG = 3.5

# --- Coincidencia espacial y temporal entre agencias (SSN vs. USGS/EMSC/GFZ) ---
SISMO_RADIO_COINCIDENCIA_KM = 150
SISMO_VENTANA_ANTES_MIN     = 10
SISMO_VENTANA_DESPUES_MIN   = 15

# --- Calendario local de simulacros ---
ARCHIVO_SIMULACROS = "simulacros.json"
```

---

## Sección 1 — Identificación de la estación

| Parámetro | Descripción | Ejemplo |
|---|---|---|
| `CIUDAD` | Nombre de la ciudad tal como lo espera **OpenWeatherMap** (ciudad + código ISO del país). | `"Pachuca, MX"` |
| `MUNICIPIO_CONAGUA` | Nombre del municipio **exacto** que usa CONAGUA (sin coma ni sufijo de país). | `"Pachuca de Soto"` |
| `CLAVE_ESTADO_CONAGUA` | Clave numérica de dos dígitos del estado en CONAGUA. Consulta la [tabla de claves](https://smn.conagua.gob.mx/es/climatologia/informacion-climatologica/informacion-estadistica-climatologica). | `"13"` (Hidalgo) |
| `LATITUD` / `LONGITUD` | Coordenadas decimales de la estación (usadas por **Open-Meteo AQI** y **Forecast**). Puedes obtenerlas en [latlong.net](https://www.latlong.net/). | `"20.1011"` / `"-98.7591"` |
| `ALTITUD_M` | Altitud en metros sobre el nivel del mar. Afecta el umbral de alarma de helada (isoterma de 0 °C) y la escala de CAPE calibrada por altitud en `meteorologo.py` y `prompt.py`. | `2100` |
| `FRECUENCIA_FM` | Frecuencia FM en MHz (informativa; se incluye en la cortinilla del guion). | `"87.9"` |
| `POTENCIA_MW` | Potencia radiada en mW (informativa; se incluye en la cortinilla del guion). | `"10"` |

---

## Sección 2 — API de OpenWeatherMap (OWM)

| Parámetro | Descripción |
|---|---|
| `OWM_API_KEY` | Clave de la API REST de OpenWeatherMap. |

**Cómo obtenerla:**
1. Regístrate en [openweathermap.org](https://openweathermap.org/api).
2. Ve a *My API Keys* y copia la clave predeterminada (o crea una nueva).
3. El plan **gratuito** (*Free*) es suficiente para el sistema; incluye hasta 1 000 llamadas/día.

> [!NOTE]
> Las claves nuevas pueden tardar hasta 10 minutos en activarse.

---

## Sección 3 — IA generativa (Gemini y OpenRouter)

### Google Gemini

| Parámetro | Descripción |
|---|---|
| `GEMINI_API_KEY` | Clave de la API de Google Gemini. |
| `MODELO_GEMINI` | Modelo principal a usar. |
| `MODELO_GEMINI_RESPALDO` | Modelo de respaldo si el principal falla o está saturado. |
| `MODELO_GEMINI_EXTRA` | Tercer intento Gemini (opcional). Si se deja como cadena vacía (`""`), se omite en la cascada. |

**Cómo obtener la clave:**
1. Accede a [Google AI Studio](https://aistudio.google.com/app/apikey).
2. Haz clic en **Create API Key** y copia el valor.

**Modelos disponibles comunes:**

| Modelo | Velocidad | Calidad | Uso recomendado |
|---|---|---|---|
| `gemini-4-hydrogen` | Rápido (con `thinkingBudget=0`) | Muy alta | Producción (principal, activo en *Free Tier*) |
| `gemini-3.8-flash` | Rápido (~8 s con `thinkingBudget=0`) | Alta | Respaldo principal |
| `gemini-3.5-flash-lite` | Muy rápido (~2.5 s) | Media-Alta | Tercer escalón (`MODELO_GEMINI_EXTRA`) |
| `gemini-4-neon` / `argon` / `carbon` | Variable | Muy alta | Requieren plan con facturación (*Paid Tier*) |

### OpenRouter (modelos de emergencia)

| Parámetro | Descripción |
|---|---|
| `OPENROUTER_API_KEY` | Clave de la API de OpenRouter. Se usa solo si **todos** los modelos Gemini fallan. |
| `MODELO_OPENROUTER` | Modelo principal de emergencia servido por OpenRouter. |
| `MODELO_OPENROUTER_RESPALDO` | Modelo de reserva dentro de OpenRouter. Si el principal falla, se intenta con este antes de declarar fallo total. Dejar como cadena vacía (`""`) para deshabilitarlo. |

**Cascada de fallback completa:**
```text
Gemini principal → Gemini respaldo → Gemini extra (opt.)
  → OpenRouter principal → OpenRouter respaldo (opt.)
```

**Cómo obtener la clave:**
1. Regístrate en [openrouter.ai](https://openrouter.ai/settings/keys).
2. Crea una API Key y cópiala.

> [!TIP]
> OpenRouter ofrece acceso a docenas de modelos de distintos proveedores, incluyendo opciones gratuitas. El modelo predeterminado (`nvidia/nemotron-3-nano-omni-30b-a3b-reasoning:free`) y el de respaldo (`inclusionai/ling-3.0-flash-sante:free`) son ambos gratuitos. Puedes explorar más modelos en el [catálogo de OpenRouter](https://openrouter.ai/models?q=:free).

> [!NOTE]
> El razonamiento interno se desactiva vía API tanto en Gemini (`"thinkingConfig": {"thinkingBudget": 0}` en modelos no-*lite*, filtrando además bloques `thought=True`) como en OpenRouter (`"reasoning": {"enabled": false}`), para que el pensamiento del modelo nunca aparezca en el guion generado ni se almacene en la base de datos. El módulo `ia.py` también aplica un filtro regex (`_strip_thinking`) como línea adicional de defensa.

---

## Sección 4 — Base de datos MySQL

```python
BD_CONFIG = {
    "host":               "hostname o IP del servidor MySQL",
    "port":               3306,               # Puerto estándar; cambia si es diferente
    "database":           "nombre_de_la_bd",
    "user":               "usuario_mysql",
    "password":           "contraseña_mysql",
    "charset":            "utf8mb4",          # No modificar
    "connection_timeout": 10,                 # Segundos antes de abortar la conexión
}
```

> [!IMPORTANT]
> El usuario MySQL debe tener permisos `SELECT`, `INSERT`, `UPDATE`, `DELETE` sobre la base de datos especificada. El esquema consolidado de tablas se encuentra en `noaa_streamDB.sql`.

---

## Sección 5 — Síntesis de voz (TTS) y rutas de archivos

| Parámetro | Descripción |
|---|---|
| `VOZ_TTS` | Nombre de la voz de **edge-tts** que se usará para narrar el guion. |
| `SAMPLE_RATE` | Frecuencia de muestreo objetivo de todo el pipeline de audio en Hz (`22050`). **No modificar** salvo que cambies el pipeline. |
| `CARPETA_MUSICA` | Carpeta donde el DJ busca archivos `.wav` aleatorios para intercalar entre reportes y durante el modo espera. |
| `ARCHIVO_CLIMA` | Archivo WAV maestro (`clima_actual.wav`) que el DJ inyecta al stream en bucle. |
| `ARCHIVO_TEMP_MP3` / `ARCHIVO_TEMP_WAV` | Archivos temporales generados por `edge-tts` y `sox` en cada ciclo antes del reemplazo atómico de `ARCHIVO_CLIMA`. |
| `ARCHIVO_TEXTO` | Archivo de texto (`guion.txt`) con el guion actual requerido por `edge-tts` en cada síntesis (el historial permanente vive en la BD). |
| `ARCHIVO_DATOS_WEB` | Archivo JSON (`datos.json`) actualizado en cada ciclo para el monitor web en vivo. |

**Voces en español disponibles (edge-tts):**

| Identificador | Variante | Género |
|---|---|---|
| `es-MX-DaliaNeural` | México | Femenino |
| `es-MX-JorgeNeural` | México | Masculino |
| `es-ES-ElviraNeural` | España | Femenino |
| `es-ES-AlvaroNeural` | España | Masculino |
| `es-AR-ElenaNeural` | Argentina | Femenino |

Para ver todas las voces disponibles ejecuta:
```bash
edge-tts --list-voices | grep "^es-"
```

---

## Sección 6 — Stream de audio (Icecast)

| Parámetro | Descripción | Valor típico |
|---|---|---|
| `ICECAST_HOST` | Hostname o IP donde corre Icecast2. | `"localhost"` |
| `ICECAST_PORT` | Puerto TCP de Icecast2. | `8000` |
| `ICECAST_MOUNTPOINT` | Punto de montaje del stream. | `"/stream"` |
| `ICECAST_USER` | Usuario fuente (*source*). | `"source"` |
| `ICECAST_PASSWORD` | Contraseña del *source* definida en `icecast.xml`. | *(la que configuraste)* |
| `ICECAST_BITRATE_K` | Bitrate del stream MP3 hacia Icecast en kbps. A menor bitrate, menor carga de CPU y ancho de banda. | `16` |

> [!NOTE]
> La contraseña debe coincidir exactamente con `<source-password>` en tu `icecast.xml`. Si Icecast corre en otro equipo, cambia `ICECAST_HOST` a su IP o nombre de host.

---

## Sección 7 — Salida auxiliar por USB (para transmisor FM)

| Parámetro | Descripción |
|---|---|
| `AUX_HABILITADO` | `True` para activar la salida de audio a una tarjeta de sonido USB externa vía ALSA; `False` para desactivarla. |
| `AUX_DISPOSITIVO` | Nombre del dispositivo ALSA de la tarjeta de sonido USB. Formato típico: `"plughw:1,0"`. Verificar el índice real con `aplay -l`. |
| `AUX_SAMPLE_RATE_SALIDA` | Frecuencia de muestreo para la rama auxiliar. Se recomienda usar `22050` (mismo que el pipeline) para evitar resampleo, o cambiar a `44100` si la tarjeta USB no acepta `22050` Hz. |

> [!NOTE]
> El prefijo `plughw:` permite que ALSA realice conversión automática de formato si la tarjeta no soporta 22050 Hz directamente. Para identificar el dispositivo correcto, ejecuta `aplay -l` y busca la tarjeta USB.

---

## Sección 8 — Scheduler de actualizaciones

```python
HORAS_PROGRAMADAS = ["HH:MM", "HH:MM", ...]
```

Lista maestra de horarios en formato `"HH:MM"` (24 h) usada tanto por el programador automático como por la pregunta de arranque interactivo. Por defecto cubre intervalos de 30 minutos durante todo el día (usando `"00:01"` y `"06:01"` en puntos específicos). Puedes agregar o eliminar entradas libremente.

> [!TIP]
> Si deseas reducir el consumo de cuotas de APIs durante la madrugada, puedes espaciar los horarios nocturnos (por ejemplo, conservar solo `"03:00"` y `"05:00"` entre medianoche y las 06:00).

---

## Sección 9 — Configuración sísmica y astronómica

| Parámetro | Descripción |
|---|---|
| `TELEGRAM_API_ID` | Tu API ID de Telegram (entero, sin comillas). Obtener en https://my.telegram.org → *API development tools*. |
| `TELEGRAM_API_HASH` | Tu API Hash de Telegram (cadena de texto). |
| `TELEGRAM_CANAL` | Canal público de Telegram a monitorear para alertas sísmicas (ej. `"sassla"`). |
| `ARCHIVO_ALERTA_SISMICA` | Archivo WAV con el sonido oficial de la alarma sísmica (`"alerta_sismica.wav"`). |
| `ARCHIVO_SILENCIO` | Archivo WAV de silencio usado en transiciones (`"silencio.wav"`). |
| `ARCHIVO_SISMO_REPORTE` | Archivo WAV donde se sintetiza el reporte sísmico inmediato (`"sismo_reporte.wav"`), separado de `ARCHIVO_CLIMA` para no sobrescribir el boletín meteorológico. |
| `ARCHIVO_SISMO_ESPERA` | Audio TTS corto reproducido mientras se recolecta información post-alarma (`"sismo_espera.wav"`). |
| `ARCHIVO_SISMO_LOCAL` | Archivo JSON local con el respaldo del último evento sísmico (`"ultimo_sismo.json"`). |
| `REPETICIONES_SISMO_REAL` | Número de repeticiones del sonido de alerta para sismos reales (`15`). |
| `REPETICIONES_SIMULACRO` | Número de repeticiones del sonido de alerta para simulacros (`9`). |
| `CICLOS_ENRIQUECIMIENTO` | Número de ciclos de clima posteriores al sismo en los que se re-consultan las APIs sísmicas para consolidar datos (`4`). |
| `SSN_RSS_URL` | URL del feed RSS/XML del Servicio Sismológico Nacional (`"http://www.ssn.unam.mx/rss/ultimos-sismos.xml"`). |
| `SISMO_SSN_RESPALDO_MIN_MAG` | Magnitud mínima (`5.0`) en el XML del SSN para activar seguimiento informativo y enriquecimiento (`USGS`/`EMSC`/`GFZ`/réplicas) cuando SASSLA no disparó alerta previa. |
| `SISMO_SSN_RESPALDO_MAX_MIN` | Antigüedad máxima en minutos (`180`) para considerar reciente un sismo del XML del SSN al recuperar datos para la locución (con deduplicación en BD y `ultimo_sismo.json`). |
| `SISMO_SSN_RESPALDO_ESTADOS` | Lista de abreviaturas SSN de los estados cuya sismicidad es de interés para CDMX, Hidalgo y EdoMex (ej. `"HGO"`, `"MEX"`, `"CDMX"`, `"GRO"`, `"OAX"`, `"MICH"`, `"CHIS"`, `"PUE"`, `"MOR"`, `"VER"`, etc.), descartando regiones lejanas como `"BC"`, `"BCS"`, `"SON"` o `"SIN"`. |
| `USNO_SEASONS_URL` | URL de la API de la USNO (`/api/seasons`) para consultar estaciones solares (solsticios, equinoccios, perihelio y afelio). No requiere API key; se consulta al arrancar y se cachea por año. |
| `VENTANA_EVENTO_SOLAR_DIAS` | Número de días antes y después de un evento solar para incluirlo en el reporte (`3`). |
| `SISMO_MIN_LAT` / `SISMO_MAX_LAT` / `SISMO_MIN_LON` / `SISMO_MAX_LON` / `SISMO_MIN_MAG` | *Bounding box* geográfico de la República Mexicana y magnitud mínima (`3.5`) para filtrar consultas sísmicas en USGS. |
| `SISMO_RADIO_COINCIDENCIA_KM` | Radio máximo en km (`150`) entre el epicentro del SSN y el evento reportado por una agencia internacional (`USGS`/`EMSC`/`GFZ`) para considerarlos el mismo sismo. |
| `SISMO_VENTANA_ANTES_MIN` / `SISMO_VENTANA_DESPUES_MIN` | Ventana de tiempo en minutos antes (`10`) y después (`15`) de la hora del sismo para buscar coincidencias en las agencias internacionales. |
| `ARCHIVO_SIMULACROS` | Archivo JSON local con las fechas y horas de simulacros programados (`"simulacros.json"`). |

---

## Verificación rápida

Una vez creado el archivo, ejecuta el siguiente comando para comprobar que Python lo importa sin errores:

```bash
python -c "import config; print('config.py cargado correctamente')"
```

Si ves el mensaje de éxito, el sistema está listo para arrancar.
