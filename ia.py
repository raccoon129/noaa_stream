# rev 15.5.0
# rev anterior: rev 15.4.0
# Changelog:
#   15.5.0 — Soporte para modelos Gemini 3.8 y Gemini 4 con razonamiento dinámico:
#            1) Se desactiva/minimiza el thinking vía generationConfig
#               ({"thinkingConfig": {"thinkingBudget": 0}}) en modelos no-lite,
#               reduciendo la latencia de ~50-58 s a ~8-18 s. Se omite en modelos
#               *-lite (que rechazan thinkingBudget=0 con HTTP 400 y ya operan sin
#               thinking), e incluye reintento automático sin generationConfig si un
#               modelo devuelve HTTP 400.
#            2) Timeout por tupla (connect=10s, read) diferenciado: (10, 55) para
#               gemini-4*/gemini-3.8*/pro y (10, 30) para el resto, sin afectar a
#               modelos anteriores ni a OpenRouter.
#            3) _extraer_texto_gemini() filtra cualquier part con thought=True antes
#               de concatenar y limpiar con _strip_thinking().
#   15.4.0 — _generar_openrouter() refactorizada con soporte de nivel (0/1).
#            Si el modelo principal de OpenRouter falla, se intenta automáticamente
#            con MODELO_OPENROUTER_RESPALDO antes de declarar fallo total.
#            Sigue el mismo patrón de cascada que _generar_gemini().
#   15.3.0 — Modelo de emergencia migrado de Groq a OpenRouter.
#            _generar_groq() reemplazado por _generar_openrouter().
#            El razonamiento interno se desactiva vía {"reasoning": {"enabled": False}}
#            para que el thinking nunca llegue al contenido retornado.
#   15.2.0 — Cascada de fallback ampliada a 4 pasos:
#            Gemini principal → Gemini respaldo → Gemini extra (opcional) → Groq.
#            El paso "extra" usa MODELO_GEMINI_EXTRA de config.py; si está vacío
#            o no definido, se omite silenciosamente sin afectar los demás pasos.
#            _generar_gemini() ahora usa un nivel entero (0/1/2) en lugar de un
#            flag booleano, permitiendo escalar limpiamente a N modelos futuros.
#   15.1.0 — Anotaciones de tipo migradas a Optional/Tuple de typing
#            para compatibilidad con Python 3.9 (Raspberry Pi OS).
#   15.0.0 — Extracción de la generación de guiones a módulo independiente.
#            Cascada de fallback intacta: Gemini principal → Gemini respaldo → Groq.
#            Credenciales y nombres de modelos se leen desde config.py.

import re
import time
from typing import Optional, Tuple

import requests

import config
import estado
from bd import _sanitizar_error


# ==========================================
#   LIMPIEZA DE PENSAMIENTO INTERNO
# ==========================================

# Patrón que captura bloques de "thinking" de cualquier modelo.
# Cubre: <think>…</think>, <thinking>…</thinking> y variantes en mayúsculas.
# \s* al inicio también consume el espacio previo al bloque cuando está en
# mitad del texto, evitando que queden palabras pegadas al eliminar el bloque.
_RE_THINKING = re.compile(
    r"\s*<think(?:ing)?>[\s\S]*?</think(?:ing)?>\s*",
    re.IGNORECASE,
)


def _strip_thinking(texto):
    # type: (str) -> str
    """Elimina bloques <think>…</think> / <thinking>…</thinking> del texto generado.
    El razonamiento interno del modelo no debe almacenarse ni mostrarse."""
    limpio = _RE_THINKING.sub(" ", texto)   # reemplaza el bloque por un espacio
    limpio = re.sub(r"^ +", "", limpio)     # elimina espacios al inicio de línea
    limpio = re.sub(r"  +", " ", limpio)    # colapsa espacios dobles
    return limpio.lstrip()


# ==========================================
#   MODELO DE EMERGENCIA: OPENROUTER
# ==========================================

def _modelo_openrouter_para_nivel(nivel):
    # type: (int) -> Optional[str]
    """Retorna el nombre del modelo OpenRouter para el nivel dado, o None si no aplica."""
    if nivel == 0:
        return config.MODELO_OPENROUTER
    if nivel == 1:
        return getattr(config, "MODELO_OPENROUTER_RESPALDO", "") or None
    return None


def _generar_openrouter(prompt, nivel=0):
    # type: (str, int) -> Tuple[Optional[str], str, Optional[str]]
    """
    Genera el guion vía OpenRouter (API compatible con OpenAI).
    Cascada por nivel: 0 (principal) → 1 (respaldo, si MODELO_OPENROUTER_RESPALDO está definido).
    Se desactiva el reasoning explícitamente para que el pensamiento interno
    del modelo no llegue ni al campo 'content' ni a 'reasoning_details'.
    Retorna (texto_guion, modelo_usado, mensaje_error).
    """
    modelo_actual = _modelo_openrouter_para_nivel(nivel)

    # Si el nivel solicitado no tiene modelo configurado, declarar fallo total
    if not modelo_actual:
        msg = "No hay más modelos OpenRouter configurados (nivel {0} vacío).".format(nivel)
        print(f"[ERROR] - {estado.ts()} 🚨 {msg}")
        return None, "openrouter-sin-modelo", msg

    url     = "https://openrouter.ai/api/v1/chat/completions"
    headers = {
        "Authorization": "Bearer {0}".format(config.OPENROUTER_API_KEY),
        "Content-Type":  "application/json",
    }
    payload = {
        "model":    modelo_actual,
        "messages": [{"role": "user", "content": prompt}],
        # Desactivar el razonamiento: el thinking no debe aparecer en el
        # contenido retornado ni almacenarse en la base de datos.
        "reasoning": {"enabled": False},
        "temperature":           0.6,
        "max_completion_tokens": 4096,
        "top_p":                 0.95,
    }

    _OR_NIVEL_LABELS = {0: "principal", 1: "respaldo"}

    def _siguiente_openrouter(msg_tecnico=""):
        # type: (str) -> Tuple[Optional[str], str, Optional[str]]
        """Escala al siguiente nivel de OpenRouter o declara fallo total.
        msg_tecnico: mensaje de error ya sanitizado (sin API key ni datos sensibles)
        que se adjunta al mensaje de fallo total para facilitar el diagnóstico.
        """
        siguiente = nivel + 1
        modelo_siguiente = _modelo_openrouter_para_nivel(siguiente)
        if modelo_siguiente:
            label = _OR_NIVEL_LABELS.get(siguiente, str(siguiente))
            print(
                f"[SISTEMA] - {estado.ts()} ⚠️  Activando OpenRouter "
                f"{label} ({modelo_siguiente})..."
            )
            return _generar_openrouter(prompt, nivel=siguiente)
        msg_final = "Todos los modelos OpenRouter fallaron."
        if msg_tecnico:
            msg_final = "{0} Último error: {1}".format(msg_final, msg_tecnico)
        print(f"[ERROR] - {estado.ts()} 🚨 {msg_final}")
        return None, modelo_actual, msg_final

    try:
        respuesta = requests.post(url, headers=headers, json=payload, timeout=60)
        if respuesta.status_code == 200:
            texto = _strip_thinking(
                respuesta.json()["choices"][0]["message"].get("content") or ""
            )
            if not texto.strip():
                print(f"[ERROR] - {estado.ts()} OpenRouter ({modelo_actual}) devolvió contenido vacío")
                return _siguiente_openrouter("Respuesta vacía del modelo")
            label = _OR_NIVEL_LABELS.get(nivel, str(nivel))
            print(
                f"[IA] - {estado.ts()} ✅ Guion generado con éxito por el modelo de "
                f"EMERGENCIA OpenRouter {label}: {modelo_actual}"
            )
            return texto, modelo_actual, None
        else:
            msg = _sanitizar_error(f"HTTP {respuesta.status_code}: {respuesta.text[:300]}")
            print(
                f"[ERROR] - {estado.ts()} OpenRouter ({modelo_actual}) "
                f"devolvió código {respuesta.status_code}"
            )
            return _siguiente_openrouter(msg)
    except Exception as e:
        msg = _sanitizar_error(str(e))
        print(f"[ERROR] - {estado.ts()} Falló la petición a OpenRouter ({modelo_actual}): {e}")
        return _siguiente_openrouter(msg)



# ==========================================
#   GEMINI (principal, respaldo y extra)
# ==========================================

# Tabla de etiquetas por nivel para los mensajes de log.
# nivel 0 → MODELO_GEMINI (principal)
# nivel 1 → MODELO_GEMINI_RESPALDO
# nivel 2 → MODELO_GEMINI_EXTRA (opcional; se salta si está vacío o no definido)
_NIVEL_LABELS = {0: "principal", 1: "respaldo", 2: "extra"}


def _modelo_para_nivel(nivel):
    # type: (int) -> Optional[str]
    """Retorna el nombre del modelo Gemini para el nivel dado, o None si no aplica."""
    if nivel == 0:
        return config.MODELO_GEMINI
    if nivel == 1:
        return config.MODELO_GEMINI_RESPALDO
    if nivel == 2:
        # getattr con default "" para tolerar configs que no definen MODELO_GEMINI_EXTRA
        return getattr(config, "MODELO_GEMINI_EXTRA", "") or None
    return None


def _admite_thinking_budget_cero(modelo):
    # type: (str) -> bool
    """
    Indica si conviene enviar thinkingBudget=0 para suprimir el razonamiento por defecto.
    - Los modelos *-lite y series 1.x/2.0 no usan thinking dinámico y rechazan
      thinkingBudget=0 con HTTP 400.
    - Los modelos *-pro requieren modo thinking activo y también rechazan budget 0.
    """
    m = (modelo or "").lower()
    if "lite" in m or "-pro" in m or m.startswith(("gemini-1.", "gemini-2.0")):
        return False
    return True


def _timeout_gemini(modelo):
    # type: (str) -> Tuple[int, int]
    """
    Retorna (connect_timeout, read_timeout) en segundos según la familia del modelo.
    - connect=10 s para fallar rápido ante problemas de red/DNS.
    - read=55 s en series recientes (gemini-3.6/3.7/3.8, gemini-4) y modelos pro;
      read=30 s para el resto de modelos (2.5-flash, 3-flash, *-lite, etc.).
    """
    m = (modelo or "").lower()
    if any(tag in m for tag in ("gemini-4", "gemini-3.8", "gemini-3.7", "gemini-3.6", "-pro")):
        return (10, 55)
    return (10, 30)


def _extraer_texto_gemini(datos_json):
    # type: (dict) -> str
    """
    Extrae únicamente las partes de texto finales del candidato de Gemini,
    descartando estrictamente cualquier bloque marcado con thought=True.
    Si todas las partes eran de pensamiento interno, retorna cadena vacía
    para que el llamador escale al siguiente modelo sin filtrar el thinking.
    """
    parts = datos_json["candidates"][0]["content"].get("parts") or []
    visibles = [
        p["text"] for p in parts
        if isinstance(p, dict) and not p.get("thought") and "text" in p
    ]
    return _strip_thinking("".join(visibles)) if visibles else ""


def _generar_gemini(prompt, nivel=0):
    # type: (str, int) -> Tuple[Optional[str], str, Optional[str]]
    """
    Genera el guion vía la API REST de Gemini.
    Cascada por nivel: 0 (principal) → 1 (respaldo) → 2 (extra, opcional) → OpenRouter.

    El nivel 2 (extra) se salta automáticamente si MODELO_GEMINI_EXTRA está
    vacío o no definido en config.py, sin necesidad de modificar esta función.

    Retorna (texto_guion, modelo_usado, mensaje_error).
    """
    modelo_actual = _modelo_para_nivel(nivel)

    # Si el nivel solicitado no tiene modelo configurado (ej. extra vacío), avanzar
    if not modelo_actual:
        siguiente = nivel + 1
        modelo_siguiente = _modelo_para_nivel(siguiente)
        if modelo_siguiente:
            label = _NIVEL_LABELS.get(siguiente, str(siguiente))
            print(f"[SISTEMA] - {estado.ts()} ⚠️  Nivel {nivel} sin modelo configurado. Activando Gemini {label}...")
            return _generar_gemini(prompt, nivel=siguiente)
        print(f"[SISTEMA] - {estado.ts()} 🚨 Sin más modelos Gemini disponibles. Activando modelo de EMERGENCIA OpenRouter...")
        return _generar_openrouter(prompt)

    url = (
        "https://generativelanguage.googleapis.com/v1beta/models/"
        "{0}:generateContent?key={1}".format(modelo_actual, config.GEMINI_API_KEY)
    )
    headers = {"Content-Type": "application/json"}
    payload_base = {"contents": [{"parts": [{"text": prompt}]}]}
    usar_thinking_cero = _admite_thinking_budget_cero(modelo_actual)
    if usar_thinking_cero:
        payload = {
            "contents": payload_base["contents"],
            "generationConfig": {"thinkingConfig": {"thinkingBudget": 0}},
        }
    else:
        payload = payload_base

    timeout_cfg = _timeout_gemini(modelo_actual)

    def _siguiente_escalon():
        # type: () -> Tuple[Optional[str], str, Optional[str]]
        """Escala al siguiente nivel Gemini o a OpenRouter si ya no hay más."""
        siguiente = nivel + 1
        modelo_siguiente = _modelo_para_nivel(siguiente)
        if modelo_siguiente:
            label = _NIVEL_LABELS.get(siguiente, str(siguiente))
            print(f"[SISTEMA] - {estado.ts()} ⚠️  Activando Gemini {label} ({modelo_siguiente})...")
            return _generar_gemini(prompt, nivel=siguiente)
        print(f"[SISTEMA] - {estado.ts()} 🚨 Todos los modelos Gemini fallaron. Activando modelo de EMERGENCIA OpenRouter...")
        return _generar_openrouter(prompt)

    try:
        respuesta = requests.post(url, headers=headers, json=payload, timeout=timeout_cfg)
        # Salvaguarda 1: si un modelo rechaza thinkingBudget=0 con HTTP 400,
        # reintentar una sola vez sin generationConfig antes de descartarlo.
        if respuesta.status_code == 400 and usar_thinking_cero:
            respuesta = requests.post(url, headers=headers, json=payload_base, timeout=timeout_cfg)
        # Salvaguarda 2: ante un pico momentáneo de demanda (HTTP 503), esperar 2 s
        # y hacer un único reintento antes de escalar al respaldo.
        elif respuesta.status_code == 503:
            time.sleep(2)
            respuesta = requests.post(url, headers=headers, json=payload, timeout=timeout_cfg)

        if respuesta.status_code == 200:
            texto = _extraer_texto_gemini(respuesta.json())
            if not texto.strip():
                print(f"[ERROR] - {estado.ts()} API Gemini ({modelo_actual}) devolvió texto vacío")
                return _siguiente_escalon()
            label = _NIVEL_LABELS.get(nivel, str(nivel))
            print(f"[IA] - {estado.ts()} ✅ Guion generado con éxito por Gemini {label}: {modelo_actual}")
            return texto, modelo_actual, None
        else:
            msg = _sanitizar_error(f"HTTP {respuesta.status_code}: {respuesta.text[:300]}")
            print(f"[ERROR] - {estado.ts()} API Gemini ({modelo_actual}) devolvió código {respuesta.status_code}")
            return _siguiente_escalon()

    except Exception as e:
        msg = _sanitizar_error(str(e))
        print(f"[ERROR] - {estado.ts()} Falló la petición a Gemini ({modelo_actual}): {e}")
        return _siguiente_escalon()


# ==========================================
#   PUNTO DE ENTRADA PÚBLICO
# ==========================================

def generar_guion(prompt):
    # type: (str) -> Tuple[Optional[str], str, Optional[str]]
    """
    Genera el guion meteorológico a partir del prompt dado.
    Ejecuta la cascada completa:
        Gemini principal → Gemini respaldo → Gemini extra (si configurado)
        → OpenRouter principal → OpenRouter respaldo (si configurado).

    El paso 'Gemini extra' se activa solo si MODELO_GEMINI_EXTRA está definido
    y no vacío en config.py. De lo contrario se salta sin afectar el resto.

    El paso 'OpenRouter respaldo' se activa solo si MODELO_OPENROUTER_RESPALDO
    está definido y no vacío en config.py.

    Retorna (texto_guion, modelo_usado, mensaje_error).
    En éxito: (str, str, None).
    En fallo total: (None, str, str).
    """
    return _generar_gemini(prompt, nivel=0)
