# rev 15.4.0
# rev anterior: rev 15.3.0
# Changelog:
#   15.4.0 — Diagnóstico y recuperación de caídas de Icecast sin hilos ni logs:
#            verificar_stream() (llamada por el DJ en cada reporte y pista de espera;
#            corre en hilo corto, sin bloquear el audio) revisa pipeline + mountpoint,
#            imprime una línea en consola y, si la falla se confirma (2 intentos), explica la causa (internet, stderr de ffmpeg) y reinicia al
#            momento. El stderr de sox/ffmpeg se captura en memoria (10 líneas)
#            en vez de DEVNULL. Reinicio con lock + backoff (varios hilos podían
#            reiniciar a la vez, y sin límite si ffmpeg moría al instante).
#            Se elimina el hilo watchdog y las opciones -reconnect* (inútiles
#            en una salida Icecast).
#   15.3.0 — Salida de audio local migrada de Bluetooth (BlueALSA) a tarjeta de
#            sonido USB externa (cable auxiliar). config.BT_* → config.AUX_*.
#            Pipeline tee bifurcado conserva la misma estructura; aplay ahora
#            apunta al dispositivo ALSA de la tarjeta USB (plughw). Bucle de
#            resiliencia while/aplay mantenido para recuperación automática.
#   15.2.0 — Reemplazo de pi_fm_rds por salida de audio local vía Bluetooth.
#            _construir_comando_stream() ahora soporta dos modos:
#              BT_HABILITADO = True : tee bifurca el PCM crudo antes de sox.
#                Rama BT: sox (PCM→PCM resampled) | aplay en bucle autónomo.
#                Rama Icecast: sox (PCM→WAV) | ffmpeg → Icecast (idéntico al modo anterior).
#                La bifurcación en PCM crudo permite que aplay se reinicie
#                limpiamente tras desconexión BT sin depender del header WAV.
#              BT_HABILITADO = False: pipeline idéntico al anterior (sin FM ni BT).
#            iniciar_o_reiniciar_stream(): pkill pi_fm_rds reemplazado por pkill aplay.
#   15.1.4 — Watchdog reforzado: ahora verifica el mountpoint en Icecast via
#            HTTP (/status-json.xsl) además de poll(). Detecta cuando ffmpeg
#            muere internamente pero bash/sox siguen vivos. Requiere 2 fallos
#            consecutivos antes de reiniciar (evita falsos positivos por red).
#            ffmpeg ahora incluye -reconnect/-reconnect_streamed/-reconnect_delay_max
#            para reconexión automática a Icecast sin reiniciar el pipeline.
#   15.1.3 — Watchdog inicial con poll() solamente.
#   15.1.2 — Corrección bug de silencio entre pistas en modo sin FM:
#            sox se restaura como buffer de entrada en el pipeline sin FM
#            (sox PCM→WAV | ffmpeg→Icecast). El buffer interno de sox
#            suaviza las transiciones entre pistas y evita underruns
#            en ffmpeg al cambiar de archivo.
#   15.1.1 — pkill ffmpeg corregido a sudo pkill. Pausa 1s post-pkill.
#            Modo sin FM: ffmpeg leía PCM raw directo (revertido en 15.1.2).
#   15.1.0 — Anotaciones de tipo migradas a Optional de typing
#            para compatibilidad con Python 3.9 (Raspberry Pi OS).
#   15.0.0 — Extracción del motor de audio a módulo independiente.

import glob
import json
import os
import random
import socket
import subprocess
import threading
import time
import wave
from collections import deque
from typing import Optional
try:
    import urllib.request as _urllib
except ImportError:
    _urllib = None

import config
import estado
_lock_reinicio = threading.Lock()
_verificando = threading.Lock()   # una verificación a la vez
_ultimo_inicio = 0.0        # monotonic del último arranque del pipeline
_reinicios_rapidos = 0      # reinicios con <60 s entre sí (backoff)
_stderr_reciente = deque(maxlen=10)   # últimas líneas de stderr de sox/ffmpeg


# ==========================================
#   CONSTRUCCIÓN DEL COMANDO DE STREAM
# ==========================================

def _construir_comando_stream():
    """
    Construye el comando de pipeline de audio según la configuración.

    Cuando AUX_HABILITADO = True:
        El PCM crudo se bifurca con tee antes de cualquier conversión de formato,
        lo que permite que cada rama tenga su propio sox independiente:

        Rama AUX (best-effort):
            sox (PCM→PCM, resamplea si AUX_SAMPLE_RATE_SALIDA != SAMPLE_RATE)
            | while true; do aplay -t raw ...; sleep 2; done
            El bucle while permite que aplay se reinicie automáticamente si la
            tarjeta USB se desconecta temporalmente. El formato explícito
            (-t raw) elimina la dependencia del header WAV, por lo que cada
            reinicio de aplay retoma el stream sin artefactos.

        Rama Icecast:
            sox (PCM→WAV) | ffmpeg → Icecast
            Idéntica al modo sin AUX; no se ve afectada por el estado de la tarjeta USB.

    Cuando AUX_HABILITADO = False:
        sox raw → WAV → ffmpeg → Icecast   (sin bifurcación; idéntico al modo anterior)

    El pipeline siempre recibe PCM raw signed-16bit mono a SAMPLE_RATE Hz por stdin.
    """
    icecast_url = (
        "icecast://{user}:{pwd}@{host}:{port}{mount}".format(
            user=config.ICECAST_USER,
            pwd=config.ICECAST_PASSWORD,
            host=config.ICECAST_HOST,
            port=config.ICECAST_PORT,
            mount=config.ICECAST_MOUNTPOINT,
        )
    )

    # Conversión PCM→WAV para la rama Icecast (buffer de sox suaviza transiciones)
    sox_a_wav = (
        "sox -t raw -r {rate} -e signed -b 16 -c 1 - -t wav -".format(
            rate=config.SAMPLE_RATE
        )
    )
    # Nota: ffmpeg NO puede reconectar una salida Icecast (-reconnect* es de
    # entradas HTTP y aquí no hacía nada). Si se cae, el DJ lo detecta al escribir
    # (Broken Pipe) y reinicia el pipeline al momento. El stderr se captura en
    # memoria (_leer_stderr) para poder explicar la causa en consola.
    ffmpeg_a_icecast = (
        "ffmpeg -hide_banner -nostats -loglevel warning "
        "-re -i - "
        "-c:a libmp3lame -b:a {bitrate}k "
        "-ac 1 -content_type audio/mpeg -f mp3 "
        "{url}".format(bitrate=config.ICECAST_BITRATE_K, url=icecast_url)
    )

    if config.AUX_HABILITADO:
        # -------------------------------------------------------
        # Modo AUX + Icecast:
        #   tee bifurca el PCM crudo (antes de sox) en dos ramas independientes.
        #   La bifurcación en crudo evita que un reinicio de aplay necesite
        #   el header WAV; sox de la rama AUX entrega PCM con formato explícito.
        # -------------------------------------------------------

        # sox de la rama AUX: PCM→PCM (resamplea solo si el rate difiere)
        sox_a_pcm_aux = (
            "sox -t raw -r {sr_in} -e signed -b 16 -c 1 - "
            "-t raw -r {sr_out} -e signed -b 16 -c 1 -".format(
                sr_in=config.SAMPLE_RATE,
                sr_out=config.AUX_SAMPLE_RATE_SALIDA,
            )
        )
        # aplay con formato explícito: no depende del header WAV para iniciar
        aplay_aux = (
            "aplay -D {dispositivo} -t raw -f S16_LE -r {rate} -c 1".format(
                dispositivo=config.AUX_DISPOSITIVO,
                rate=config.AUX_SAMPLE_RATE_SALIDA,
            )
        )
        # Bucle de resiliencia NO BLOQUEANTE: si aplay falla (tarjeta ausente,
        # ocupada, desconectada) se drena la entrada durante 2 s en lugar de
        # dormir. Si nadie lee el pipe de esta rama, tee se bloquea y deja sin
        # datos a ffmpeg (Icecast cae). cat termina con código 124 (timeout)
        # => reintentar; con EOF (código 0) => salir, evitando bucles huérfanos.
        rama_aux = (
            "{sox_aux} | while true; do {aplay} 2>/dev/null; "
            "timeout 2 cat >/dev/null; [ $? -eq 124 ] || break; done".format(
                sox_aux=sox_a_pcm_aux,
                aplay=aplay_aux,
            )
        )
        # --output-error=warn-nopipe: tee no muere si la rama AUX se cierra
        return (
            "tee --output-error=warn-nopipe >({rama_aux}) | "
            "{sox_wav} | "
            "{ffmpeg}".format(
                rama_aux=rama_aux,
                sox_wav=sox_a_wav,
                ffmpeg=ffmpeg_a_icecast,
            )
        )
    else:
        # -------------------------------------------------------
        # Modo solo Icecast (sin AUX):
        #   sox actúa como buffer de entrada (PCM raw → WAV stdout).
        #   ffmpeg toma el WAV y publica en Icecast.
        #   El buffer interno de sox (~32KB por defecto) suaviza
        #   las transiciones entre pistas y evita underruns en
        #   ffmpeg cuando el DJ cambia de archivo.
        # -------------------------------------------------------
        return "{sox} | {ffmpeg}".format(sox=sox_a_wav, ffmpeg=ffmpeg_a_icecast)


# ==========================================
#   INICIALIZACIÓN / AUTO-RECUPERACIÓN DEL STREAM
# ==========================================

def _leer_stderr(proc):
    """Guarda en memoria las últimas líneas que sox/ffmpeg escriben por stderr."""
    try:
        for linea in proc.stderr:
            texto = linea.decode("utf-8", errors="ignore").strip()
            if texto:
                _stderr_reciente.append(texto)
    except Exception:
        pass


def _vigilar_proceso(proc, t_inicio):
    """Avisa en consola, al instante, si el pipeline termina por su cuenta."""
    rc = proc.wait()
    if getattr(proc, "_deliberado", False):
        return
    time.sleep(0.3)   # dejar que _leer_stderr termine de vaciar el pipe
    print(f"[STREAM] - {estado.ts()} ⚠️  El pipeline sox|ffmpeg terminó solo "
          f"(rc={rc}) tras {time.monotonic() - t_inicio:.0f}s.")
    for linea in list(_stderr_reciente)[-3:]:
        print(f"[STREAM]   ffmpeg: {linea}")


def _escribir_pcm(datos):
    """
    Escribe PCM al stdin del pipeline. Si el pipeline fue reemplazado mientras
    se escribía (otro hilo ya lo reinició), el error se ignora.
    """
    proc = estado.flujo_radio
    try:
        proc.stdin.write(datos)
        proc.stdin.flush()
    except Exception:
        if proc is not estado.flujo_radio:
            return
        raise


def iniciar_o_reiniciar_stream(motivo="inicio"):
    """
    Crea o reinicia la tubería de audio completa.
    Mata los procesos previos y abre un nuevo Popen.
    Actualiza estado.flujo_radio con la nueva referencia.

    Seguro entre hilos: un lock serializa los reinicios, ignora peticiones que
    llegan <3 s después de un arranque y aplica backoff (1,3,5…15 s) si el
    pipeline muere repetidamente, para no martillar a Icecast.
    """
    global _ultimo_inicio, _reinicios_rapidos

    with _lock_reinicio:
        ahora = time.monotonic()
        if _ultimo_inicio and (ahora - _ultimo_inicio) < 3 and motivo != "inicio":
            time.sleep(1)   # evita bucles calientes en el hilo llamador
            return

        if _ultimo_inicio and (ahora - _ultimo_inicio) < 60:
            _reinicios_rapidos += 1
        else:
            _reinicios_rapidos = 0
        pausa = min(1 + 2 * _reinicios_rapidos, 15)

        print(f"\n[SISTEMA] - {estado.ts()} 🔄 Reiniciando tubería de transmisión "
              f"(motivo: {motivo}; pausa {pausa}s)...")

        # Terminar pipeline anterior si existe
        try:
            if estado.flujo_radio:
                estado.flujo_radio._deliberado = True
                estado.flujo_radio.terminate()
        except Exception:
            pass

        # Matar procesos huérfanos.
        # Se usa sudo en ambos pkill porque el script se ejecuta como root
        # (sudo python3) y los procesos hijo heredan ese UID. Sin sudo,
        # pkill no puede señalar procesos root desde un contexto no root.
        if config.AUX_HABILITADO:
            subprocess.run("sudo pkill -f aplay", shell=True, stderr=subprocess.DEVNULL)
        subprocess.run("sudo pkill -f ffmpeg", shell=True, stderr=subprocess.DEVNULL)

        # Pausa para que Icecast libere el mountpoint antes de reconectar
        time.sleep(pausa)
        _stderr_reciente.clear()

        proc = subprocess.Popen(
            _construir_comando_stream(),
            shell=True,
            executable="/bin/bash",
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )
        estado.flujo_radio = proc
        _ultimo_inicio = time.monotonic()

        threading.Thread(target=_leer_stderr, args=(proc,), daemon=True).start()
        threading.Thread(target=_vigilar_proceso, args=(proc, _ultimo_inicio),
                         daemon=True).start()


# ==========================================
#   TRANSMISIÓN DE SILENCIO
# ==========================================

def transmitir_silencio(segundos, es_espera=False, es_alarma=False):
    """
    Inyecta muestras de silencio PCM al stream durante los segundos indicados
    respetando el tempo real mediante rate-limiting explícito.
    Se interrumpe si cambia el modo (espera <-> transmisión normal) o si hay alerta sísmica.
    """
    try:
        frames_totales  = int(config.SAMPLE_RATE * segundos)
        chunk           = config.SAMPLE_RATE // 2   # bloques de 0.5 s
        frames_escritos = 0

        while frames_escritos < frames_totales:
            if not es_alarma and estado.alerta_sismica:
                break
            if not es_alarma and not es_espera and estado.actualizando_clima:
                break
            if es_espera and not es_alarma and not estado.actualizando_clima:
                break
            if es_espera and es_alarma and estado.sismo_guion_listo:
                break

            t_inicio          = time.monotonic()
            frames_a_escribir = min(chunk, frames_totales - frames_escritos)
            _escribir_pcm(b"\x00" * (frames_a_escribir * 2))
            frames_escritos  += frames_a_escribir

            # Rate-limiting: respetar el tempo real del silencio
            duracion_chunk = frames_a_escribir / config.SAMPLE_RATE
            transcurrido   = time.monotonic() - t_inicio
            pausa          = duracion_chunk - transcurrido
            if pausa > 0:
                time.sleep(pausa)

    except Exception as e:
        if _es_broken_pipe(e):
            print(f"[ERROR] - {estado.ts()} ⚠️  Stream roto (Broken Pipe). Intentando auto-recuperación...")
            iniciar_o_reiniciar_stream(motivo="Broken Pipe al transmitir silencio")
        else:
            print(f"[ERROR] - {estado.ts()} Stream cortado: {e}")


# ==========================================
#   INYECCIÓN DE ARCHIVO WAV AL STREAM
# ==========================================

def inyectar_audio_al_stream(ruta_archivo, es_espera=False, es_alarma=False):
    """
    Lee un archivo WAV y escribe sus frames PCM al stdin del stream
    respetando el tempo real del audio mediante rate-limiting explícito.

    Sin rate-limiting, Python escribe todos los frames al pipe del SO
    en microsegundos (I/O de memoria), lo que hace que sox/ffmpeg los
    consuman y transmitan a velocidad descontrolada. El rate-limiting
    garantiza que cada chunk de audio se escribe aproximadamente en el
    tiempo que le correspondería reproducirse en tiempo real.

    Se interrumpe si cambia el modo o si entra alerta sísmica.
    Gestiona Broken Pipe con auto-recuperación.
    """
    if not os.path.exists(ruta_archivo):
        print(f"[DJ] - {estado.ts()} ⚠️  Archivo no encontrado: {ruta_archivo}")
        transmitir_silencio(2)
        return

    try:
        with wave.open(ruta_archivo, "rb") as w:
            framerate = w.getframerate()   # sample rate real del archivo
            ncanales  = w.getnchannels()
            sampwidth = w.getsampwidth()
            chunk     = framerate // 2     # bloques de 0.5 s en la frecuencia real del archivo

            while True:
                if not es_alarma and estado.alerta_sismica:
                    break
                if not es_alarma and not es_espera and estado.actualizando_clima:
                    break
                if es_espera and not es_alarma and not estado.actualizando_clima:
                    break
                if es_espera and es_alarma and estado.sismo_guion_listo:
                    break

                t_inicio = time.monotonic()
                pcm_data = w.readframes(chunk)
                if not pcm_data:
                    break

                _escribir_pcm(pcm_data)

                # Calcular cuánto tiempo debería haber durado este chunk
                # frames_leidos = bytes / (canales * bytes_por_muestra)
                frames_leidos   = len(pcm_data) // (ncanales * sampwidth)
                duracion_chunk  = frames_leidos / framerate
                transcurrido    = time.monotonic() - t_inicio
                pausa           = duracion_chunk - transcurrido
                if pausa > 0:
                    time.sleep(pausa)

    except Exception as e:
        if _es_broken_pipe(e):
            print(
                f"[DJ] - {estado.ts()} ⚠️  Error crítico de tubería (Broken Pipe) "
                f"con {ruta_archivo}. Reiniciando stream..."
            )
            iniciar_o_reiniciar_stream(motivo="Broken Pipe al inyectar audio")
        else:
            print(f"[DJ] - {estado.ts()} ⚠️  Error al inyectar {ruta_archivo}: {e}")
            transmitir_silencio(2)



# ==========================================
#   VERIFICACIÓN PUNTUAL DEL STREAM
# ==========================================
# Sin hilos ni logs: el DJ llama verificar_stream() en momentos clave (cada
# reporte, cada pista de espera). Si algo falla, lo explica en consola y
# reinicia el pipeline al momento.

def _icecast_estado():
    """Consulta /status-json.xsl. Retorna (ok, detalle)."""
    if _urllib is None:
        return True, "sin verificar"
    url = "http://{h}:{p}/status-json.xsl".format(h=config.ICECAST_HOST, p=config.ICECAST_PORT)
    mount = config.ICECAST_MOUNTPOINT
    try:
        with _urllib.urlopen(url, timeout=4) as r:
            texto = r.read().decode("utf-8", errors="ignore")
    except Exception as e:
        return False, "Icecast no responde ({})".format(type(e).__name__)
    if mount not in texto:
        return False, "mountpoint {} ausente (Icecast soltó la fuente)".format(mount)

    oyentes = "?"
    try:
        fuentes = json.loads(texto)["icestats"].get("source") or []
        if isinstance(fuentes, dict):
            fuentes = [fuentes]
        for s in fuentes:
            if str(s.get("listenurl", "")).rstrip("/").endswith(mount):
                oyentes = s.get("listeners", "?")
    except Exception:
        pass   # status-json.xsl a veces devuelve JSON inválido; el mount sí está
    return True, "{} oyente(s)".format(oyentes)


def _hay_internet():
    for host in ("1.1.1.1", "8.8.8.8"):
        try:
            socket.create_connection((host, 53), timeout=2).close()
            return True
        except OSError:
            continue
    return False


def _diagnosticar():
    """Retorna (ok, detalle) del pipeline + Icecast."""
    proc = estado.flujo_radio
    if proc is None or proc.poll() is not None:
        return False, "pipeline sox|ffmpeg muerto"
    return _icecast_estado()


def _verificar(contexto):
    ok, detalle = _diagnosticar()
    if ok:
        print(f"[STREAM] - {estado.ts()} ✅ {contexto}: Icecast OK · {detalle}")
        return

    # Confirmar antes de actuar: la Pi con CPU saturada (TTS/sox) o un Icecast
    # reiniciándose pueden fallar una consulta sin que el stream esté caído, y
    # reiniciar el pipeline corta también la salida AUX/FM.
    time.sleep(2)
    ok, detalle = _diagnosticar()
    if ok:
        print(f"[STREAM] - {estado.ts()} ✅ {contexto}: falla transitoria, Icecast OK · {detalle}")
        return

    internet = "sí" if _hay_internet() else "NO"
    print(f"[STREAM] - {estado.ts()} ❌ {contexto}: {detalle} · internet: {internet}")
    for linea in list(_stderr_reciente)[-3:]:
        print(f"[STREAM]   ffmpeg: {linea}")
    iniciar_o_reiniciar_stream(motivo=detalle)


def verificar_stream(contexto=""):
    """
    Comprueba que el pipeline esté vivo y que Icecast tenga montada la fuente.
    NO bloquea al DJ (corre en un hilo corto): una consulta lenta no puede
    provocar un hueco de audio en AUX/Icecast. Imprime una línea breve; si la
    falla se confirma, muestra la causa (incluye si hay internet y lo último que
    dijo ffmpeg) y reinicia el pipeline de inmediato. Solo corre una a la vez.
    """
    if not _verificando.acquire(blocking=False):
        return

    def _tarea():
        try:
            _verificar(contexto)
        except Exception as e:
            print(f"[STREAM] - {estado.ts()} ⚠️  Error al verificar: {e}")
        finally:
            _verificando.release()

    threading.Thread(target=_tarea, daemon=True, name="verificar-stream").start()


# ==========================================
#   SELECCIÓN MUSICAL ALEATORIA
# ==========================================

def obtener_pista_aleatoria():
    # type: () -> Optional[str]
    """
    Retorna la ruta de un archivo WAV aleatorio de la carpeta de música.
    Retorna None si la carpeta no existe o está vacía.
    """
    if not os.path.exists(config.CARPETA_MUSICA):
        os.makedirs(config.CARPETA_MUSICA)
        return None
    pistas = glob.glob("{0}/*.wav".format(config.CARPETA_MUSICA))
    return random.choice(pistas) if pistas else None


# ==========================================
#   UTILIDAD INTERNA
# ==========================================

def _es_broken_pipe(exc):
    """Detecta si una excepción corresponde a un Broken Pipe (errno 32)."""
    return (
        isinstance(exc, BrokenPipeError)
        or getattr(exc, "errno", None) == 32
        or "Broken pipe" in str(exc)
    )