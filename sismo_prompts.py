# sismo_prompts.py — Generación de prompts para reportes sísmicos

import time
import config
from sismo_apis import describir_usgs_para_prompt
from sismo_regex import CIUDADES_SASSLA


def construir_prompt_sismo_inmediato(datos):
    """
    Prompt para el reporte sísmico inmediato (justo después de la alarma).
    SIN cortinilla institucional: se intercalará con el clima que ya la tiene.
    """
    contexto = []
    if datos.get("epicentro"):
        contexto.append(f"Posible epicentro: {datos['epicentro']}")
    if datos.get("ssn_magnitud"):
        contexto.append(f"Magnitud preliminar (SSN/SASSLA): {datos['ssn_magnitud']}")
    if datos.get("ssn_profundidad_km") is not None:
        contexto.append(f"Profundidad del foco: {datos['ssn_profundidad_km']} km")

    # Intensidades por ciudad (dict completo de SASSLA — todas las regiones reportadas)
    intensidades = datos.get("intensidades_sassla", {})
    if intensidades:
        lineas_int = []
        for ciudad_abr, nivel in intensidades.items():
            nombre = CIUDADES_SASSLA.get(ciudad_abr, ciudad_abr)
            lineas_int.append(f"{nombre}: {nivel}")
        contexto.append(
            "Intensidades registradas por SASSLA:\n  " + "\n  ".join(lineas_int)
        )
    else:
        # Retrocompatibilidad si solo vienen los campos planos
        if datos.get("intensidad_cdmx"):
            contexto.append(f"Intensidad en Ciudad de México: {datos['intensidad_cdmx']}")
        if datos.get("intensidad_tol"):
            contexto.append(f"Intensidad en Toluca: {datos['intensidad_tol']}")




    # Datos de APIs internacionales (si ya los tenemos) — con descripción de la fuente
    hay_internacionales = any([
        datos.get("usgs_magnitud"),
        datos.get("emsc_magnitud"),
        datos.get("gfz_magnitud"),
    ])
    if datos.get("usgs_magnitud"):
        contexto.append(describir_usgs_para_prompt(datos))
    if datos.get("usgs_tsunami") == 1:
        contexto.append("USGS ha emitido alerta de tsunami para este evento")
    if datos.get("emsc_magnitud"):
        contexto.append(
            f"EMSC (Centro Sismológico Euro-Mediterráneo, red de monitoreo sismológico en tiempo real de Europa) "
            f"reporta magnitud {datos['emsc_magnitud']}"
        )
    if datos.get("gfz_magnitud"):
        contexto.append(
            f"GFZ Potsdam (Centro Alemán de Investigación en Geociencias, observatorio sismológico global) "
            f"reporta magnitud {datos['gfz_magnitud']}"
        )
    if datos.get("replicas_detectadas"):
        n_rep = datos["replicas_detectadas"]
        palabra_rep = "réplica posterior" if n_rep == 1 else "réplicas posteriores"
        contexto.append(
            f"El SSN (Servicio Sismológico Nacional de México) ha registrado "
            f"{n_rep} {palabra_rep} al evento"
        )

    ctx_str = "\n".join(contexto) if contexto else "Datos aún no disponibles."

    if hay_internacionales:
        bloque_jerarquia = (
            "JERARQUÍA DE FUENTES (importante para interpretar los datos):\n"
            "- FUENTE PRIMARIA Y OFICIAL: SSN (Servicio Sismológico Nacional de México). "
            "Sus datos de magnitud, epicentro y profundidad son los de referencia para México.\n"
            "- FUENTES SECUNDARIAS (confirmación internacional): USGS, EMSC y GFZ Potsdam. "
            "Si sus magnitudes difieren ligeramente del SSN, es normal debido a diferencias metodológicas; "
            "el dato del SSN tiene prioridad.\n\n"
        )
        regla_internacionales = (
            "3. Menciona brevemente las agencias internacionales incluidas arriba como respaldo al reporte del SSN.\n"
        )
    else:
        bloque_jerarquia = (
            "FUENTE OFICIAL: SSN (Servicio Sismológico Nacional de México) y red de alertamiento temprano.\n\n"
        )
        regla_internacionales = (
            "3. NO menciones agencias sismológicas extranjeras o internacionales ni inventes confirmaciones "
            "que no estén explícitamente en 'Datos del evento'.\n"
        )

    return (
        "Eres el locutor de alerta sísmica de una estación meteorológica automatizada. "
        "Redacta un boletín preliminar de sismo.\n\n"
        f"{bloque_jerarquia}"
        f"Datos del evento:\n{ctx_str}\n\n"
        "REGLAS:\n"
        "1. Inicia directamente con 'Boletín de alerta sísmica...' "
        "NO incluyas cortinilla institucional (ya se emite en el reporte del clima que se alterna).\n"
        "2. Informa de los datos disponibles de epicentro e intensidades con una interpretación precisa. Si hay magnitud, dila.\n"
        f"{regla_internacionales}"
        "4. Da recomendaciones básicas de seguridad.\n"
        "5. Indica que la información detallada estará disponible en la próxima actualización.\n"
        "6. Cierra con la frase exacta: 'Este es un reporte especial de alerta sísmica reciente.'\n"
        "7. Expresa los números y horas en letra para locución, sin markdown ni emojis, solo texto plano."
    )

