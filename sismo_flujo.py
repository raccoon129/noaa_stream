# sismo_flujo.py — Orquestación del flujo sísmico (alerta + enriquecimiento)
# rev 15.6.0
# rev anterior: rev 15.5.0
# Changelog:
#   15.6.0 — Sustitución de NOW() - INTERVAL en consultas SQL por umbrales calculados
#            con datetime.datetime.now() del entorno local para evitar desfases con el
#            reloj del servidor MySQL remoto.
#   15.5.0 — Se añade verificar_respaldo_ssn_xml(): revisa el XML del SSN en cada
#            ciclo de reporte climatológico cuando no hay alerta activa de SASSLA.
#            Si detecta un sismo reciente >= SISMO_SSN_RESPALDO_MIN_MAG dentro de
#            SISMO_SSN_RESPALDO_MAX_MIN no atendido previamente (deduplicación en
#            RAM, ultimo_sismo.json y condiciones_especiales en MySQL), ejecuta el
#            enriquecimiento completo (USGS/EMSC/GFZ/réplicas), persiste en BD con
#            fuente_alerta='SSN_XML' y activa CICLOS_ENRIQUECIMIENTO en modo
#            informativo (sin alarma sonora ni intercalado de emergencia).
#   15.4.0 — _consultar_todas_las_apis() pasa lat_ref/lon_ref a consultar_usgs()
#            y almacena usgs_alert, usgs_mmi, usgs_cdi, usgs_felt y usgs_sig en
#            estado.datos_sismo y en datos_investigacion (BD).
#   15.3.1 — Llamadas a bd.guardar_condicion_especial() actualizadas: datos_sassla →
#            datos_fuente_primaria, datos_ssn → datos_fuente_secundaria; se agrega
#            fuente_alerta="SASSLA". usgs_tsunami incluido en datos_investigacion
#            (faltaba en el INSERT del sismo real). Requiere migration_v17.sql en BD.

import datetime
import json
import os
import subprocess
import time

import bd
import config
import estado
import ia
from sismo_apis import (consultar_ssn_xml, consultar_usgs, consultar_emsc,
                         consultar_gfz, buscar_replicas_ssn,
                         obtener_sismos_recientes_ssn)

from sismo_prompts import construir_prompt_sismo_inmediato
from sismo_utils import generar_audio_espera, guardar_datos_locales, cargar_datos_locales


def _sintetizar_sismo(texto_guion):
    """
    Sintetiza el guion sísmico directamente a ARCHIVO_SISMO_REPORTE.
    NO toca clima_actual.wav para proteger el reporte meteorológico en curso.
    """
    try:
        with open("_sismo_guion.txt", "w", encoding="utf-8") as f:
            f.write(texto_guion)

        cmd_tts = (
            f"edge-tts --voice {config.VOZ_TTS} "
            f"-f _sismo_guion.txt "
            f"--write-media _sismo_tmp.mp3"
        )
        subprocess.run(cmd_tts, shell=True, stderr=subprocess.DEVNULL)

        if not os.path.exists("_sismo_tmp.mp3"):
            print(f"[SISMO] - {estado.ts()} ❌ edge-tts no generó el MP3 del sismo.")
            return False

        cmd_sox = (
            f"sox '_sismo_tmp.mp3' "
            f"-t wav -r {config.SAMPLE_RATE} -c 1 "
            f"'{config.ARCHIVO_SISMO_REPORTE}'"
        )
        subprocess.run(cmd_sox, shell=True, stderr=subprocess.DEVNULL)

        # Limpieza
        for tmp in ["_sismo_guion.txt", "_sismo_tmp.mp3"]:
            if os.path.exists(tmp):
                os.remove(tmp)

        return os.path.exists(config.ARCHIVO_SISMO_REPORTE)

    except Exception as e:
        print(f"[SISMO] - {estado.ts()} ❌ Error en síntesis sísmica: {e}")
        return False


# ==========================================
#   HELPERS DE FALLBACK MULTI-FUENTE
# ==========================================

def _mag_str(d: dict) -> str:
    """
    Retorna la mejor magnitud disponible como cadena.
    Orden de prioridad: SSN → USGS → 'N/A'.
    """
    m = d.get("ssn_magnitud") or d.get("usgs_magnitud")
    return str(m) if m is not None else "N/A"


def _epi_str(d: dict) -> str:
    """
    Retorna el mejor texto de epicentro disponible.
    Orden de prioridad: epicentro (SASSLA/SSN) → ssn_ubicacion → usgs_ubicacion → 'Desconocido'.
    """
    return (
        d.get("epicentro")
        or d.get("ssn_ubicacion")
        or d.get("usgs_ubicacion")
        or "Desconocido"
    )


def flujo_alerta_sismica():
    """
    Orquesta el flujo cuando se detecta un sismo o simulacro.
    Corre en hilo separado para no bloquear Telethon.

    SIMULACRO: Solo espera a que termine la alarma, guarda en BD, y sale.
    SISMO REAL:
      1. Genera audio de espera (durante la alarma)
      2. Espera a que termine la alarma (alerta_sismica=False)
      3. Espera a que termine la recolección de clima si coincidió
      4. Consulta APIs externas
      5. Genera guion inmediato con IA → sismo_reporte.wav
      6. Guarda localmente + BD
      7. Señala sismo_guion_listo=True para que el DJ entre en intercalado
    """
    estado.sismo_activo = True
    estado.timestamp_sismo = time.time()

    # --- SIMULACRO: flujo simplificado ---
    if estado.sismo_es_simulacro:
        print(f"[SISMO] - {estado.ts()} ⏳ Simulacro: esperando a que termine la alarma...")

        # Esperar a que el DJ termine de reproducir la alarma
        while estado.alerta_sismica:
            time.sleep(0.5)

        # Registrar en BD
        try:
            bd.guardar_condicion_especial({
                "timestamp_evento":      datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "tipo":                  "SIMULACRO",
                "subtipo":               "Simulacro programado",
                "descripcion":           "Alarma de simulacro reproducida",
                "ubicacion":             None,
                "latitud":               None,
                "longitud":              None,
                "fuente_alerta":         "SASSLA",
                "datos_fuente_primaria":    json.dumps(estado.datos_sismo or {}),
                "datos_fuente_secundaria":  None,
                "datos_investigacion":   None,
                "guion_inmediato":       None,
                "prompt_inmediato":      None,
                "modelo_ia_usado":       None
            })
        except Exception as e:
            print(f"[SISMO] - {estado.ts()} ⚠️ Error guardando simulacro en BD: {e}")

        # Limpiar estado
        estado.sismo_activo = False
        estado.sismo_es_simulacro = False
        print(f"[SISMO] - {estado.ts()} ✅ Simulacro completado.")
        return

    # --- SISMO REAL: flujo completo ---
    print(f"[SISMO] - {estado.ts()} 🚨 Flujo de sismo REAL iniciado.")

    # 1. Generar audio de espera MIENTRAS la alarma suena (en paralelo)
    generar_audio_espera()

    # 2. Esperar a que el DJ termine de reproducir la alarma
    print(f"[SISMO] - {estado.ts()} ⏳ Esperando fin de la alarma sonora...")
    while estado.alerta_sismica:
        time.sleep(0.5)

    # 3. Esperar a que termine la recolección de clima si coincidió
    if estado.actualizando_clima:
        print(f"[SISMO] - {estado.ts()} ⏳ Recolección de clima en curso. Esperando...")
    while estado.actualizando_clima:
        time.sleep(0.5)

    # 4. Consultar APIs externas
    print(f"[SISMO] - {estado.ts()} 🔍 Consultando APIs sismológicas...")
    _consultar_todas_las_apis(forzar_red_ssn=True)

    # Registrar en memoria para evitar re-disparo posterior desde respaldo SSN XML
    _dt_reg = _parsear_hora_evento(estado.datos_sismo.get("hora_evento_sassla")) or datetime.datetime.now()
    _registrar_sismo_procesado(
        _dt_reg,
        estado.datos_sismo.get("ssn_latitud"),
        estado.datos_sismo.get("ssn_longitud"),
    )

    # 5. Generar guion inmediato con IA
    prompt_txt = construir_prompt_sismo_inmediato(estado.datos_sismo)
    texto_guion, modelo, err = ia.generar_guion(prompt_txt)

    if texto_guion:
        # Sintetizar directamente a sismo_reporte.wav (NO pisar clima_actual.wav)
        exito = _sintetizar_sismo(texto_guion)
        if exito:
            print(f"[SISMO] - {estado.ts()} ✅ Reporte sísmico inmediato generado: {config.ARCHIVO_SISMO_REPORTE}")
        else:
            print(f"[SISMO] - {estado.ts()} ❌ Falló la síntesis del reporte sísmico.")
    else:
        print(f"[SISMO] - {estado.ts()} ❌ Falló la generación del guion sísmico.")

    # 6. Guardar localmente y en BD
    guardar_datos_locales(estado.datos_sismo)

    id_bd = None
    try:
        # Snapshot del SSN en el momento del INSERT para datos_fuente_secundaria
        datos_ssn_snap = None
        if estado.datos_sismo.get("ssn_magnitud") or estado.datos_sismo.get("epicentro"):
            datos_ssn_snap = json.dumps({
                "magnitud":       estado.datos_sismo.get("ssn_magnitud"),
                "ubicacion":      estado.datos_sismo.get("epicentro"),
                "latitud":        estado.datos_sismo.get("ssn_latitud"),
                "longitud":       estado.datos_sismo.get("ssn_longitud"),
                "profundidad_km": estado.datos_sismo.get("ssn_profundidad_km"),
                "fecha_hora":     estado.datos_sismo.get("hora_evento_sassla"),
            })

        id_bd = bd.guardar_condicion_especial({
            "timestamp_evento":       datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "tipo":                   "SISMO",
            "subtipo":                f"Magnitud {_mag_str(estado.datos_sismo)}",
            "descripcion":            f"Epicentro: {_epi_str(estado.datos_sismo)}",
            "ubicacion":              _epi_str(estado.datos_sismo),
            "latitud":                estado.datos_sismo.get("ssn_latitud"),
            "longitud":               estado.datos_sismo.get("ssn_longitud"),
            "fuente_alerta":          "SASSLA",
            "datos_fuente_primaria":  json.dumps(estado.datos_sismo),
            "datos_fuente_secundaria": datos_ssn_snap,
            "datos_investigacion":    json.dumps({
                "usgs_magnitud": estado.datos_sismo.get("usgs_magnitud"),
                "usgs_tsunami":  estado.datos_sismo.get("usgs_tsunami"),
                "usgs_alert":    estado.datos_sismo.get("usgs_alert"),
                "usgs_mmi":      estado.datos_sismo.get("usgs_mmi"),
                "usgs_cdi":      estado.datos_sismo.get("usgs_cdi"),
                "usgs_felt":     estado.datos_sismo.get("usgs_felt"),
                "usgs_sig":      estado.datos_sismo.get("usgs_sig"),
                "emsc_magnitud": estado.datos_sismo.get("emsc_magnitud"),
                "gfz_magnitud":  estado.datos_sismo.get("gfz_magnitud"),
                "replicas":      estado.datos_sismo.get("replicas_detectadas", 0)
            }),
            "guion_inmediato":        texto_guion,
            "prompt_inmediato":       prompt_txt,
            "modelo_ia_usado":        modelo
        })
        # Guardar el ID en estado para que los ciclos de enriquecimiento lo usen con certeza
        if id_bd:
            estado.ultimo_id_sismo_bd = id_bd
    except Exception as e:
        print(f"[SISMO] - {estado.ts()} ⚠️ Error guardando sismo en BD: {e}")

    # 7. Señalar al DJ que el reporte está listo
    estado.sismo_guion_listo = True
    estado.sismo_intercalando = True
    estado.ciclos_sismo_restantes = config.CICLOS_ENRIQUECIMIENTO
    print(f"[SISMO] - {estado.ts()} ✅ Intercalado sismo↔clima activado ({config.CICLOS_ENRIQUECIMIENTO} ciclos de enriquecimiento)")


def enriquecer_con_apis():
    """
    Función pública llamada por noaa_str.py durante los ciclos de clima post-sismo.
    Re-consulta las APIs externas para obtener datos más consolidados.
    Actualiza estado.datos_sismo, el JSON local y la BD con todos los campos definitivos.
    Retorna el dict actualizado.
    """
    if not estado.datos_sismo:
        return None

    ciclo_actual = config.CICLOS_ENRIQUECIMIENTO - estado.ciclos_sismo_restantes + 1
    print(f"[SISMO] - {estado.ts()} 🔍 Re-consultando APIs para enriquecimiento (Ciclo {ciclo_actual}/{config.CICLOS_ENRIQUECIMIENTO})...")
    _consultar_todas_las_apis()
    guardar_datos_locales(estado.datos_sismo)

    # Actualizar BD con ID certífico (guardado en el INSERT inicial)
    id_evento = getattr(estado, "ultimo_id_sismo_bd", None) or _obtener_ultimo_id_evento()
    if not id_evento:
        return estado.datos_sismo

    try:
        # Snapshot del SSN con datos definitivos para datos_fuente_secundaria
        datos_ssn_snap = json.dumps({
            "magnitud":       estado.datos_sismo.get("ssn_magnitud"),
            "ubicacion":      estado.datos_sismo.get("epicentro"),
            "latitud":        estado.datos_sismo.get("ssn_latitud"),
            "longitud":       estado.datos_sismo.get("ssn_longitud"),
            "profundidad_km": estado.datos_sismo.get("ssn_profundidad_km"),
            "fecha_hora":     estado.datos_sismo.get("hora_evento_sassla"),
        })

        datos_actualizados = {
            # Campos descriptivos con los datos definitivos disponibles
            "subtipo":     f"Magnitud {_mag_str(estado.datos_sismo)}",
            "descripcion": f"Epicentro: {_epi_str(estado.datos_sismo)}",
            "ubicacion":   _epi_str(estado.datos_sismo),
            "latitud":     estado.datos_sismo.get("ssn_latitud"),
            "longitud":    estado.datos_sismo.get("ssn_longitud"),
            # Fuente primaria actualizada con el snapshot completo
            "datos_fuente_primaria":   json.dumps(estado.datos_sismo),
            # Fuente secundaria = confirmación definitiva del SSN
            "datos_fuente_secundaria": datos_ssn_snap,
            # Investigación = APIs internacionales consolidadas
            "datos_investigacion":     json.dumps({
                "usgs_magnitud": estado.datos_sismo.get("usgs_magnitud"),
                "usgs_tsunami":  estado.datos_sismo.get("usgs_tsunami"),
                "usgs_alert":    estado.datos_sismo.get("usgs_alert"),
                "usgs_mmi":      estado.datos_sismo.get("usgs_mmi"),
                "usgs_cdi":      estado.datos_sismo.get("usgs_cdi"),
                "usgs_felt":     estado.datos_sismo.get("usgs_felt"),
                "usgs_sig":      estado.datos_sismo.get("usgs_sig"),
                "emsc_magnitud": estado.datos_sismo.get("emsc_magnitud"),
                "gfz_magnitud":  estado.datos_sismo.get("gfz_magnitud"),
                "replicas":      estado.datos_sismo.get("replicas_detectadas", 0)
            }),
        }

        # 1. Registrar entrada histórica para auditoría y trazabilidad
        bd.guardar_historial_condicion_especial(id_evento, datos_actualizados)

        # 2. Actualizar el registro principal para mantener al día los datos del frontend
        bd.actualizar_condicion_especial(id_evento, datos_actualizados)
    except Exception as e:
        print(f"[SISMO] - {estado.ts()} ⚠️ Error actualizando BD en enriquecimiento: {e}")

    return estado.datos_sismo


def _consultar_todas_las_apis(forzar_red_ssn=False):
    """
    Consulta SSN, USGS, EMSC, GFZ y réplicas, actualizando estado.datos_sismo.

    SSN se consulta primero (3 reintentos internos y caché de 20 s por ciclo en sismo_apis).
    - Llamada inmediata SASSLA (forzar_red_ssn=True): fuerza descarga fresca desde red.
    - Ciclos de enriquecimiento (hora_ref + lat_ref disponibles): busca el evento
      específico del sismo por proximidad temporal y geográfica, evitando confundir
      con réplicas u otros eventos posteriores del RSS.
    Las coordenadas lat/lon se toman DESPUÉS del SSN para que EMSC y GFZ las aprovechen.
    """
    datos = estado.datos_sismo
    hora_str = datos.get("hora_evento_sassla", time.strftime("%Y-%m-%d %H:%M:%S"))

    # Referencias para busqueda dirigida (disponibles cuando ya hay datos SSN/SASSLA)
    hora_ref = datos.get("hora_evento_sassla")
    lat_ref  = datos.get("ssn_latitud")
    lon_ref  = datos.get("ssn_longitud")

    # SSN RSS: primero, para obtener lat/lon y hora definitiva antes que EMSC/GFZ
    datos_ssn = consultar_ssn_xml(
        max_minutos_diff=120,  # ventana amplia para cubrir cualquier ciclo de enriquecimiento
        hora_ref=hora_ref,
        lat_ref=lat_ref,
        lon_ref=lon_ref,
        forzar_red=forzar_red_ssn,
    )
    if datos_ssn:
        if datos_ssn.get("magnitud"):
            datos["ssn_magnitud"] = datos_ssn["magnitud"]
        datos["ssn_es_preliminar"] = bool(datos_ssn.get("es_preliminar", False))
        # Actualizar epicentro con el texto definitivo del SSN (ya incluye estado expandido)
        if datos_ssn.get("ubicacion"):
            datos["epicentro"] = datos_ssn["ubicacion"]
            datos["ssn_ubicacion"] = datos_ssn["ubicacion"]
        if datos_ssn.get("fecha_hora"):
            datos["hora_evento_sassla"] = datos_ssn["fecha_hora"]
            hora_str = datos_ssn["fecha_hora"]
        # Guardar coordenadas y profundidad que ahora devuelve el parser del SSN
        if datos_ssn.get("latitud") is not None:
            datos["ssn_latitud"] = datos_ssn["latitud"]
        if datos_ssn.get("longitud") is not None:
            datos["ssn_longitud"] = datos_ssn["longitud"]
        if datos_ssn.get("profundidad_km") is not None:
            datos["ssn_profundidad_km"] = datos_ssn["profundidad_km"]
        print(
            f"[SISMO] - {estado.ts()} \u2139\ufe0f SSN: M{datos_ssn.get('magnitud')} | "
            f"{datos_ssn.get('ubicacion')} | Prof. {datos_ssn.get('profundidad_km')} km"
        )
    else:
        print(f"[SISMO] - {estado.ts()} \u2139\ufe0f SSN: sin datos coincidentes en este momento")

    # Coordenadas obtenidas DESPUES del SSN para aprovechar las actualizadas
    lat = datos.get("ssn_latitud")
    lon = datos.get("ssn_longitud")

    # USGS (con lat_ref/lon_ref si el SSN ya las dio para evitar otro evento;
    # si el SSN está caído, lat/lon son None y busca en todo México por hora UTC)
    usgs = consultar_usgs(hora_str, lat_ref=lat, lon_ref=lon) or {}
    if usgs.get("magnitud"):
        datos["usgs_magnitud"] = usgs["magnitud"]
        datos["usgs_tsunami"]  = usgs.get("tsunami")
        datos["usgs_alert"]    = usgs.get("alert")
        datos["usgs_mmi"]      = usgs.get("mmi")
        datos["usgs_cdi"]      = usgs.get("cdi")
        datos["usgs_felt"]     = usgs.get("felt")
        datos["usgs_sig"]      = usgs.get("sig")
        if usgs.get("ubicacion") and not datos.get("epicentro"):
            datos["epicentro"] = usgs["ubicacion"]
        # Resiliencia: si el SSN está caído, adoptamos las coordenadas y profundidad de USGS
        if usgs.get("latitud") is not None and datos.get("ssn_latitud") is None:
            datos["ssn_latitud"] = usgs["latitud"]
        if usgs.get("longitud") is not None and datos.get("ssn_longitud") is None:
            datos["ssn_longitud"] = usgs["longitud"]
        if usgs.get("profundidad_km") is not None and datos.get("ssn_profundidad_km") is None:
            datos["ssn_profundidad_km"] = usgs["profundidad_km"]
        detalles_log = [f"M{usgs['magnitud']}"]
        if usgs.get("mmi") is not None:
            detalles_log.append(f"MMI {usgs['mmi']}")
        if usgs.get("alert"):
            detalles_log.append(f"PAGER {usgs['alert']}")
        if usgs.get("felt"):
            detalles_log.append(f"felt={usgs['felt']}")
        print(f"[SISMO] - {estado.ts()} ℹ️ USGS: {' | '.join(detalles_log)}")

    # Volver a leer coordenadas para que EMSC y GFZ aprovechen las de USGS si el SSN falló
    lat = datos.get("ssn_latitud")
    lon = datos.get("ssn_longitud")

    # EMSC (requiere lat/lon)
    emsc = consultar_emsc(hora_str, lat, lon) or {}
    if emsc.get("magnitud"):
        datos["emsc_magnitud"] = emsc["magnitud"]
        print(f"[SISMO] - {estado.ts()} \u2139\ufe0f EMSC: M{emsc['magnitud']}")

    # GFZ Potsdam — reemplaza a IRIS (HTTP 404 permanente). Requiere lat/lon.
    gfz = consultar_gfz(hora_str, lat, lon) or {}
    if gfz.get("magnitud"):
        datos["gfz_magnitud"] = gfz["magnitud"]
        print(f"[SISMO] - {estado.ts()} ℹ️ GFZ: M{gfz['magnitud']}")


    # Replicas (filtradas al radio epicentral del evento principal cuando hay coordenadas)
    if datos.get("hora_evento_sassla"):
        try:
            dt_evento = datetime.datetime.strptime(datos["hora_evento_sassla"], "%Y-%m-%d %H:%M:%S")
            replicas = buscar_replicas_ssn(dt_evento, lat_ref=lat, lon_ref=lon)
            datos["replicas_detectadas"] = len(replicas)
            if replicas:
                print(f"[SISMO] - {estado.ts()} \u2139\ufe0f Replicas detectadas: {len(replicas)}")
        except Exception:
            pass



def _parsear_hora_evento(valor):
    """Convierte cadena 'YYYY-MM-DD HH:MM:SS' o datetime a datetime; None si falla."""
    if isinstance(valor, datetime.datetime):
        return valor
    if not valor:
        return None
    texto = str(valor).strip()
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"):
        try:
            return datetime.datetime.strptime(texto[:19], fmt)
        except ValueError:
            continue
    return None


def _coincide_evento(dt1, lat1, lon1, dt2, lat2, lon2, margen_min=20.0):
    """
    Determina si dos registros corresponden al mismo evento sísmico comparando
    ventana temporal (±margen_min) y distancia geográfica (<= SISMO_RADIO_COINCIDENCIA_KM
    cuando ambos cuentan con coordenadas).
    """
    if dt1 is None or dt2 is None:
        return False
    if abs((dt1 - dt2).total_seconds()) / 60.0 > margen_min:
        return False
    if (
        lat1 is not None and lon1 is not None
        and lat2 is not None and lon2 is not None
    ):
        try:
            dist_km = (((float(lat1) - float(lat2)) ** 2 + (float(lon1) - float(lon2)) ** 2) ** 0.5) * 111.0
            if dist_km > config.SISMO_RADIO_COINCIDENCIA_KM:
                return False
        except (TypeError, ValueError):
            pass
    return True


def _registrar_sismo_procesado(dt_ev, lat=None, lon=None):
    """Guarda en estado.sismos_procesados la huella del evento para no repetirlo."""
    if dt_ev is None:
        return
    for prev in estado.sismos_procesados:
        if _coincide_evento(dt_ev, lat, lon, prev.get("dt"), prev.get("lat"), prev.get("lon")):
            return
    estado.sismos_procesados.append({"dt": dt_ev, "lat": lat, "lon": lon})


def _sismo_ya_atendido(dt_cand, lat_cand, lon_cand):
    """
    Verifica en 3 capas si un sismo del XML ya fue atendido (por SASSLA o por respaldo XML):
      1. Memoria RAM (estado.sismos_procesados)
      2. Archivo local (ultimo_sismo.json)
      3. Base de datos MySQL (tabla condiciones_especiales, últimas 12 h)
    """
    # 1. RAM
    for prev in estado.sismos_procesados:
        if _coincide_evento(dt_cand, lat_cand, lon_cand, prev.get("dt"), prev.get("lat"), prev.get("lon")):
            return True

    # 2. Respaldo local en disco (sobrevive reinicios sin depender de red)
    local = cargar_datos_locales()
    if isinstance(local, dict):
        dt_loc = _parsear_hora_evento(local.get("hora_evento_sassla"))
        lat_loc = local.get("ssn_latitud")
        lon_loc = local.get("ssn_longitud")
        if _coincide_evento(dt_cand, lat_cand, lon_cand, dt_loc, lat_loc, lon_loc):
            _registrar_sismo_procesado(dt_loc, lat_loc, lon_loc)
            return True

    # 3. Base de datos MySQL (condiciones_especiales)
    try:
        conexion = bd.obtener_conexion_bd()
        if conexion:
            umbral_12h = (datetime.datetime.now() - datetime.timedelta(hours=12)).strftime("%Y-%m-%d %H:%M:%S")
            cursor = conexion.cursor()
            cursor.execute(
                "SELECT timestamp_evento, latitud, longitud, "
                "       datos_fuente_secundaria, datos_fuente_primaria "
                "FROM condiciones_especiales "
                "WHERE tipo = 'SISMO' AND timestamp_evento >= %s "
                "ORDER BY id DESC LIMIT 15",
                (umbral_12h,),
            )
            filas = cursor.fetchall() or []
            cursor.close()
            conexion.close()

            for ts_ev, lat_bd, lon_bd, sec_json, prim_json in filas:
                dt_bd = None
                if sec_json:
                    try:
                        sec = json.loads(sec_json) if isinstance(sec_json, str) else sec_json
                        dt_bd = _parsear_hora_evento(sec.get("fecha_hora"))
                    except Exception:
                        pass
                if dt_bd is None and prim_json:
                    try:
                        prim = json.loads(prim_json) if isinstance(prim_json, str) else prim_json
                        dt_bd = _parsear_hora_evento(prim.get("hora_evento_sassla"))
                    except Exception:
                        pass
                if dt_bd is None:
                    dt_bd = _parsear_hora_evento(ts_ev)

                if _coincide_evento(dt_cand, lat_cand, lon_cand, dt_bd, lat_bd, lon_bd):
                    _registrar_sismo_procesado(dt_bd, lat_bd, lon_bd)
                    return True
    except Exception:
        pass

    return False


def verificar_respaldo_ssn_xml():
    """
    Revisa el XML del SSN cuando NO se disparó alerta en Telegram/SASSLA.
    Si existe un sismo reciente (>= SISMO_SSN_RESPALDO_MIN_MAG y dentro de
    SISMO_SSN_RESPALDO_MAX_MIN minutos) aún no atendido:
      1. Inicializa estado.datos_sismo con los datos del SSN.
      2. Ejecuta _consultar_todas_las_apis() (USGS, EMSC, GFZ, réplicas SSN).
      3. Guarda en ultimo_sismo.json y en condiciones_especiales (fuente_alerta='SSN_XML').
      4. Activa estado.sismo_activo = True y estado.ciclos_sismo_restantes = CICLOS_ENRIQUECIMIENTO
         SIN activar alerta_sismica ni sismo_intercalando (solo mención informativa en clima).
      5. Retorna el dict estado.datos_sismo para inyectarlo de inmediato en el prompt actual.
    Retorna None si no hay sismos nuevos que reportar.
    """
    if estado.alerta_sismica or estado.sismo_activo:
        return None

    min_mag = getattr(config, "SISMO_SSN_RESPALDO_MIN_MAG", 5.0)
    max_min = getattr(config, "SISMO_SSN_RESPALDO_MAX_MIN", 180)
    estados = getattr(config, "SISMO_SSN_RESPALDO_ESTADOS", None)

    candidatos = obtener_sismos_recientes_ssn(
        min_mag=min_mag,
        max_minutos=max_min,
        estados_permitidos=estados,
    )
    elegido = None
    for cand in candidatos:
        if not _sismo_ya_atendido(cand["dt"], cand.get("latitud"), cand.get("longitud")):
            elegido = cand
            break

    if elegido is None:
        return None

    print(
        f"[SISMO] - {estado.ts()} ⚠️  Sismo relevante detectado en XML del SSN "
        f"(sin alerta previa de SASSLA): M{elegido['magnitud']} — "
        f"{elegido['ubicacion']} ({elegido['fecha_hora']}). "
        f"Recolectando información complementaria..."
    )

    estado.datos_sismo = {
        "origen_deteccion":   "SSN_XML_SIN_ALERTA",
        "ssn_magnitud":       elegido["magnitud"],
        "ssn_es_preliminar":  bool(elegido.get("es_preliminar", False)),
        "epicentro":          elegido["ubicacion"],
        "ssn_ubicacion":      elegido["ubicacion"],
        "hora_evento_sassla": elegido["fecha_hora"],
        "ssn_latitud":        elegido.get("latitud"),
        "ssn_longitud":       elegido.get("longitud"),
        "ssn_profundidad_km": elegido.get("profundidad_km"),
    }
    estado.timestamp_sismo = time.time()

    _registrar_sismo_procesado(
        elegido["dt"],
        elegido.get("latitud"),
        elegido.get("longitud"),
    )

    # Enriquecimiento completo (SSN definitivo + USGS ShakeMap/PAGER/DYFI + EMSC + GFZ + réplicas)
    _consultar_todas_las_apis()
    guardar_datos_locales(estado.datos_sismo)

    # Registrar evento madre en condiciones_especiales (sin guion_inmediato de alarma)
    try:
        datos_ssn_snap = json.dumps({
            "magnitud":       estado.datos_sismo.get("ssn_magnitud"),
            "ubicacion":      estado.datos_sismo.get("epicentro"),
            "latitud":        estado.datos_sismo.get("ssn_latitud"),
            "longitud":       estado.datos_sismo.get("ssn_longitud"),
            "profundidad_km": estado.datos_sismo.get("ssn_profundidad_km"),
            "fecha_hora":     estado.datos_sismo.get("hora_evento_sassla"),
        }, ensure_ascii=False)

        id_bd = bd.guardar_condicion_especial({
            "timestamp_evento":        datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "tipo":                    "SISMO",
            "subtipo":                 f"Magnitud {_mag_str(estado.datos_sismo)}",
            "descripcion":             f"Epicentro: {_epi_str(estado.datos_sismo)} (detectado vía SSN XML sin alerta SASSLA)",
            "ubicacion":               _epi_str(estado.datos_sismo),
            "latitud":                 estado.datos_sismo.get("ssn_latitud"),
            "longitud":                estado.datos_sismo.get("ssn_longitud"),
            "fuente_alerta":           "SSN_XML",
            "datos_fuente_primaria":   json.dumps(estado.datos_sismo, ensure_ascii=False),
            "datos_fuente_secundaria": datos_ssn_snap,
            "datos_investigacion":     json.dumps({
                "usgs_magnitud": estado.datos_sismo.get("usgs_magnitud"),
                "usgs_tsunami":  estado.datos_sismo.get("usgs_tsunami"),
                "usgs_alert":    estado.datos_sismo.get("usgs_alert"),
                "usgs_mmi":      estado.datos_sismo.get("usgs_mmi"),
                "usgs_cdi":      estado.datos_sismo.get("usgs_cdi"),
                "usgs_felt":     estado.datos_sismo.get("usgs_felt"),
                "usgs_sig":      estado.datos_sismo.get("usgs_sig"),
                "emsc_magnitud": estado.datos_sismo.get("emsc_magnitud"),
                "gfz_magnitud":  estado.datos_sismo.get("gfz_magnitud"),
                "replicas":      estado.datos_sismo.get("replicas_detectadas", 0),
            }, ensure_ascii=False),
            "guion_inmediato":         None,
            "prompt_inmediato":        None,
            "modelo_ia_usado":         None,
        })
        if id_bd:
            estado.ultimo_id_sismo_bd = id_bd
    except Exception as e:
        print(f"[SISMO] - {estado.ts()} ⚠️ Error guardando sismo de respaldo XML en BD: {e}")

    # Activar ciclos de enriquecimiento informativo (SIN alarma sonora ni intercalado)
    estado.alerta_sismica = False
    estado.sismo_es_simulacro = False
    estado.sismo_intercalando = False
    estado.sismo_activo = True
    estado.ciclos_sismo_restantes = config.CICLOS_ENRIQUECIMIENTO
    print(
        f"[SISMO] - {estado.ts()} ✅ Seguimiento informativo activado sin alarma "
        f"({config.CICLOS_ENRIQUECIMIENTO} ciclos de locución con enriquecimiento)."
    )
    return estado.datos_sismo


def _obtener_ultimo_id_evento():
    """Intenta obtener el ID del último evento SISMO en BD dentro de las últimas 3 horas. Retorna None si falla."""
    try:
        conexion = bd.obtener_conexion_bd()
        if conexion:
            umbral_3h = (datetime.datetime.now() - datetime.timedelta(hours=3)).strftime("%Y-%m-%d %H:%M:%S")
            cursor = conexion.cursor()
            cursor.execute(
                "SELECT id FROM condiciones_especiales "
                "WHERE tipo = 'SISMO' AND timestamp_evento >= %s "
                "ORDER BY id DESC LIMIT 1",
                (umbral_3h,),
            )
            row = cursor.fetchone()
            cursor.close()
            conexion.close()
            return row[0] if row else None
    except Exception:
        pass
    return None