import os
import re
import logging
from datetime import date
from typing import Optional, Dict, Any, List, Tuple
from urllib.parse import urlparse, parse_qs

from app.services.alcon_catalog_service import alcon_catalog_service

logger = logging.getLogger(__name__)


def _calcular_digito_mod10_gtin14(primeros_13: str) -> int:
    """Calcula el dígito verificador GS1 Mod-10 para los primeros 13 dígitos de un GTIN-14."""
    pesos = (3, 1, 3, 1, 3, 1, 3, 1, 3, 1, 3, 1, 3)
    suma = sum(int(d) * p for d, p in zip(primeros_13, pesos))
    return (10 - (suma % 10)) % 10


def sugerir_gtin_14_por_cero_redundante(codigo_raw: Optional[str]) -> Optional[str]:
    """
    Si un código numérico tiene 15 dígitos (ej. cero extra tipeado en el medio como
    '050298670006203' -> '05029867006203'), prueba quitar un '0' en cada posición.
    Devuelve una sugerencia visual ÚNICAMENTE si existe exactamente una coincidencia
    de 14 dígitos con dígito verificador Mod-10 válido. Nunca auto-corrige.
    """
    if not codigo_raw:
        return None
    s = re.sub(r"\s+", "", str(codigo_raw))
    if len(s) != 15 or not s.isdigit():
        return None

    candidatos = set()
    for i, ch in enumerate(s):
        if ch == "0":
            cand = s[:i] + s[i + 1 :]
            if len(cand) == 14 and _calcular_digito_mod10_gtin14(cand[:13]) == int(cand[13]):
                candidatos.add(cand)

    if len(candidatos) == 1:
        return next(iter(candidatos))
    return None


def validar_gtin_14_mod10(codigo_raw: Optional[str]) -> Tuple[bool, Optional[str], Optional[str], Optional[str]]:
    """
    Valida estrictamente un código GTIN-14 (14 dígitos numéricos + dígito verificador Mod-10 GS1).
    Retorna: (es_valido, gtin_normalizado, motivo_rechazo, sugerencia_visual).
    """
    if codigo_raw is None:
        return False, None, "VACIO", None

    limpio = re.sub(r"\s+", "", str(codigo_raw))
    if not limpio:
        return False, None, "VACIO", None

    if not limpio.isdigit():
        return False, None, "NO_NUMERICO", None

    if len(limpio) == 15:
        return False, None, "LONGITUD_INVALIDA", sugerir_gtin_14_por_cero_redundante(limpio)

    if len(limpio) in (12, 13):
        cand = limpio.zfill(14)
        if _calcular_digito_mod10_gtin14(cand[:13]) == int(cand[13]):
            return False, None, "LONGITUD_INVALIDA", cand
        return False, None, "LONGITUD_INVALIDA", None

    if len(limpio) != 14:
        return False, None, "LONGITUD_INVALIDA", None

    if _calcular_digito_mod10_gtin14(limpio[:13]) != int(limpio[13]):
        return False, None, "CHECK_DIGIT_INVALIDO", None

    return True, limpio, None, None


def parse_dioptria_float(val: Any) -> Optional[float]:
    """
    Convierte una representación de dioptría (+21.50, 21.5, '21.50 D', '-1.0') a float.
    """
    if val is None:
        return None
    s = str(val).strip().upper()
    s = s.replace("D", "").replace("+", "").replace(",", ".").strip()
    try:
        return float(s)
    except (ValueError, TypeError):
        return None


def parse_gs1_date(yymmdd: str) -> Optional[Dict[str, Any]]:
    """
    Convierte fecha GS1 YYMMDD a ISO YYYY-MM-DD y calcula si está vencido.
    """
    if not yymmdd or len(yymmdd) != 6 or not yymmdd.isdigit():
        return None

    yy = int(yymmdd[0:2])
    mm = int(yymmdd[2:4])
    dd = int(yymmdd[4:6])

    year = 1900 + yy if yy >= 51 else 2000 + yy

    if mm < 1 or mm > 12:
        return None

    if dd == 0:
        import calendar
        dd = calendar.monthrange(year, mm)[1]

    iso = f"{year:04d}-{mm:02d}-{dd:02d}"
    try:
        fecha_vto = date(year, mm, dd)
        hoy = date.today()
        esta_vencido = fecha_vto < hoy
        dias = (fecha_vto - hoy).days
        return {
            "iso": iso,
            "esta_vencido": esta_vencido,
            "dias": dias
        }
    except Exception:
        return None


def _consumir_stream_gs1(clean: str, result: Dict[str, Any]) -> None:
    """
    Consume AIs GS1-128 en formato stream continuo (con o sin FNC1 / ASCII 29).
    Soporta streams completos o fragmentos independientes: (01), (21)+(17), (10)+(17).
    """
    GS = "\x1d"
    rem = clean

    while rem:
        if rem.startswith(GS):
            rem = rem[1:]
            continue

        # AI 01: GTIN-14 (14 dígitos)
        if rem.startswith("01") and len(rem) >= 16 and rem[2:16].isdigit() and not result["gtin"]:
            result["gtin"] = rem[2:16]
            rem = rem[16:]
            continue

        # AI 17: Expiración (6 dígitos YYMMDD)
        if rem.startswith("17") and len(rem) >= 8 and rem[2:8].isdigit():
            if parse_gs1_date(rem[2:8]):
                result["vencimiento_raw"] = rem[2:8]
                result["vencimiento_origen"] = "GS1_DIRECTO"
                rem = rem[8:]
                continue

        # AI 10: Lote (longitud variable)
        if rem.startswith("10"):
            rem = rem[2:]
            next_gs = rem.find(GS)
            if next_gs != -1:
                result["lote"] = rem[:next_gs]
                rem = rem[next_gs + 1 :]
            else:
                m_next = re.search(r"(17\d{6}|21[a-zA-Z0-9]+)$", rem)
                if m_next and m_next.start() > 0:
                    result["lote"] = rem[: m_next.start()]
                    if m_next.group(1).startswith("17") and parse_gs1_date(m_next.group(1)[2:8]):
                        result["vencimiento_raw"] = m_next.group(1)[2:8]
                        result["vencimiento_origen"] = "INFERIDO_SIN_FNC1"
                        rem = ""
                    else:
                        rem = rem[m_next.start() :]
                else:
                    result["lote"] = rem
                    rem = ""
            continue

        # AI 21: Serie (longitud variable)
        if rem.startswith("21"):
            rem = rem[2:]
            next_gs = rem.find(GS)
            if next_gs != -1:
                result["serie"] = rem[:next_gs]
                rem = rem[next_gs + 1 :]
            else:
                # Si el lector USB HID omitió FNC1 (\x1d), detectar AI 17 al final
                # y marcar explícitamente INFERIDO_SIN_FNC1 para exigir confirmación manual.
                m_vto_end = re.search(r"17(\d{6})$", rem)
                if m_vto_end and m_vto_end.start() > 0 and parse_gs1_date(m_vto_end.group(1)):
                    result["serie"] = rem[: m_vto_end.start()]
                    result["vencimiento_raw"] = m_vto_end.group(1)
                    result["vencimiento_origen"] = "INFERIDO_SIN_FNC1"
                    rem = ""
                else:
                    result["serie"] = rem
                    rem = ""
            continue

        # No avanzar ciegamente si no coincide con ningún AI al inicio
        break


def parse_gs1_string(raw_input: str) -> Dict[str, Any]:
    """
    Parsea una cadena de un escáner de código de barras GS1 (DataMatrix, QR o GS1-128 lineal).
    Soporta lecturas completas y fragmentos independientes: (01), (21)+(17) y (10)+(17).
    """
    result: Dict[str, Any] = {
        "gtin": None,
        "gtin_14": None,
        "gtin_valido": False,
        "gtin_motivo_rechazo": None,
        "gtin_sugerencia": None,
        "lote": None,
        "vencimiento": None,
        "vencimiento_raw": None,
        "vencimiento_origen": None,
        "serie": None,
        "esta_vencido": False,
        "dias_para_vencer": None,
        "raw": raw_input or "",
        "es_valido": False,
        "formato": "desconocido",
        "tipo_fragmento": "DESCONOCIDO",
    }

    if not raw_input or not isinstance(raw_input, str):
        return result

    raw = raw_input.strip()
    try:
        from app.db import normalizar_distorsion_teclado_escaner
        raw = normalizar_distorsion_teclado_escaner(raw)
    except Exception:
        pass

    # 1. GS1 Digital Link (URL)
    if raw.startswith("http://") or raw.startswith("https://"):
        result["formato"] = "digital_link"
        try:
            parsed_url = urlparse(raw)
            parts = [p for p in parsed_url.path.split("/") if p]
            for i in range(0, len(parts) - 1, 2):
                ai = parts[i]
                val = parts[i + 1]
                if ai == "01":
                    result["gtin"] = val
                elif ai == "10":
                    result["lote"] = val
                elif ai == "17":
                    result["vencimiento_raw"] = val
                    result["vencimiento_origen"] = "GS1_DIRECTO"
                elif ai == "21":
                    result["serie"] = val

            qs = parse_qs(parsed_url.query)
            for k, v in qs.items():
                val = v[0] if v else ""
                if k in ("01", "gtin"):
                    result["gtin"] = val
                elif k in ("10", "lot"):
                    result["lote"] = val
                elif k in ("17", "exp"):
                    result["vencimiento_raw"] = val
                    result["vencimiento_origen"] = "GS1_DIRECTO"
                elif k in ("21", "ser"):
                    result["serie"] = val
        except Exception as e:
            logger.warning(f"Falla parseando Digital Link: {e}")

    # 2. Formato con identificadores entre paréntesis (completo o fragmento: (01), (21)+(17), (10)+(17))
    if result["formato"] == "desconocido" and any(tag in raw for tag in ("(01)", "(10)", "(17)", "(21)")):
        result["formato"] = "parentesis"
        m_gtin = re.search(r"\(01\)\s*([\d\s]+)", raw)
        if m_gtin:
            result["gtin"] = re.sub(r"\s+", "", m_gtin.group(1))

        m_vto = re.search(r"\(17\)\s*(\d{6})", raw)
        if m_vto:
            result["vencimiento_raw"] = m_vto.group(1)
            result["vencimiento_origen"] = "GS1_DIRECTO"

        m_lote = re.search(r"\(10\)\s*([^()]+)", raw)
        if m_lote:
            result["lote"] = m_lote.group(1).strip()

        m_serie = re.search(r"\(21\)\s*([^()]+)", raw)
        if m_serie:
            result["serie"] = m_serie.group(1).strip()

    # 3. Stream GS1 continuo (completo o barra 2 independiente empezando por 21, 10 o 17)
    if result["formato"] == "desconocido":
        GS = "\x1d"
        clean = raw.replace("<GS>", GS).replace("^]", GS)
        if (
            re.match(r"^01\d{14}", clean)
            or re.match(r"^17\d{6}", clean)
            or re.match(r"^21[A-Za-z0-9]", clean)
            or re.match(r"^10[A-Za-z0-9]", clean)
        ):
            result["formato"] = "stream_fnc1"
            _consumir_stream_gs1(clean, result)

    # 4. Fallback: GTIN / código numérico directo (8 a 15 dígitos para poder reportar motivo y sugerencia)
    if not result["gtin"] and not result["lote"] and not result["serie"] and not result["vencimiento_raw"]:
        solo_num = re.sub(r"\s+", "", raw)
        if solo_num.isdigit() and 8 <= len(solo_num) <= 15:
            result["formato"] = "gtin_puro"
            result["gtin"] = solo_num

    # Validación estricta de GTIN-14 y Mod-10
    if result["gtin"]:
        ok_gtin, g14_norm, motivo, sugerencia = validar_gtin_14_mod10(result["gtin"])
        result["gtin_valido"] = ok_gtin
        result["gtin_14"] = g14_norm
        result["gtin_motivo_rechazo"] = motivo
        result["gtin_sugerencia"] = sugerencia

    # Validar fecha de expiración
    if result["vencimiento_raw"]:
        f_info = parse_gs1_date(result["vencimiento_raw"])
        if f_info:
            result["vencimiento"] = f_info["iso"]
            result["esta_vencido"] = f_info["esta_vencido"]
            result["dias_para_vencer"] = f_info["dias"]

    tiene_gtin_valido = bool(result["gtin"] and result["gtin_valido"])
    tiene_tracking = bool(result["vencimiento"] and (result["serie"] or result["lote"]))

    if tiene_gtin_valido and tiene_tracking:
        result["tipo_fragmento"] = "COMPLETO"
    elif tiene_gtin_valido:
        result["tipo_fragmento"] = "SOLO_GTIN"
    elif tiene_tracking or result["serie"] or result["lote"] or result["vencimiento"]:
        result["tipo_fragmento"] = "SOLO_TRACKING"
    else:
        result["tipo_fragmento"] = "DESCONOCIDO"

    result["es_valido"] = bool(tiene_gtin_valido or tiene_tracking)
    return result


def buscar_info_lio_por_gtin(gtin: str) -> Optional[Dict[str, Any]]:
    """
    Busca los datos de un lente por GTIN con prioridad estricta:
    1. Tabla Supabase `catalogo_maestro_gtin` (fuente única de verdad).
       Si existe una fila en estado != 'VALIDO' (DESCARTADO, PENDIENTE_REVISION,
       PENDIENTE_DATOS_CLINICOS), NO cae al fallback para impedir aprobar códigos bloqueados.
    2. Fallback temporal `modelos_lio_items` (solo si ALLOW_LEGACY_LIO_ITEMS_FALLBACK=true).
    3. Enriquecimiento opcional `alcon_catalog_service`.
    """
    if not gtin:
        return None

    from app.db import supabase
    from app.services.logger_service import log_event

    digits = re.sub(r"\D", "", str(gtin))
    if not digits:
        return None
    g14 = digits if len(digits) == 14 else digits.zfill(14) if len(digits) < 14 else digits
    g12 = digits.lstrip("0")

    # 1. Consulta en catalogo_maestro_gtin (fuente primaria)
    if supabase:
        try:
            res = (
                supabase.table("catalogo_maestro_gtin")
                .select("*, modelos_lio(id, modelo, marca, tipo_optica, constante_a)")
                .or_(f"gtin_14.eq.{g14},gtin_12.eq.{g12},geclisa_ele_cod.eq.{g14},geclisa_ele_cod.eq.{g12}")
                .limit(1)
                .execute()
            )
            if res.data:
                row = res.data[0]
                mod = row.get("modelos_lio") or {}
                estado_val = row.get("estado_validacion") or "VALIDO"
                return {
                    "id": row.get("id"),
                    "gtin_14": row.get("gtin_14") or g14,
                    "gtin_12": row.get("gtin_12") or g12,
                    "marca": row.get("marca") or mod.get("marca") or "Sin marca",
                    "modelo": mod.get("modelo") or row.get("familia_nombre") or row.get("nombre_producto"),
                    "nombre_producto": row.get("nombre_producto") or mod.get("modelo"),
                    "tipo_optica": row.get("tipo_optica") or mod.get("tipo_optica"),
                    "dioptria": row.get("dioptria"),
                    "es_torico": bool(row.get("es_torico")),
                    "torico_valor": row.get("torico_valor"),
                    "constante_a": row.get("constante_a") if row.get("constante_a") is not None else mod.get("constante_a"),
                    "estado_validacion": estado_val,
                    "bloqueado": estado_val != "VALIDO" or not bool(row.get("activo", True)),
                    "origen": "catalogo_maestro_gtin",
                }
        except Exception as e:
            logger.warning(f"Error consultando catalogo_maestro_gtin por GTIN {gtin}: {e}")

    # 2. Fallback temporal en modelos_lio_items (controlado por flag)
    allow_legacy = os.getenv("ALLOW_LEGACY_LIO_ITEMS_FALLBACK", "true").lower() == "true"
    if supabase and allow_legacy:
        try:
            res_item = (
                supabase.table("modelos_lio_items")
                .select("*, modelos_lio(id, modelo, marca, tipo_optica, constante_a)")
                .or_(f"geclisa_ele_cod.eq.{g14},geclisa_ele_cod.eq.{g12}")
                .limit(1)
                .execute()
            )
            if res_item.data:
                row_item = res_item.data[0]
                mod = row_item.get("modelos_lio") or {}
                log_event(
                    modulo="DATABASE",
                    evento="LIO_LEGACY_FALLBACK_HIT",
                    nivel="warning",
                    mensaje=f"Lectura de fallback en modelos_lio_items para GTIN {g14}",
                    detalles={"gtin_14": g14, "modelo_lio_item_id": row_item.get("id")},
                )
                return {
                    "gtin_14": g14,
                    "gtin_12": g12,
                    "marca": mod.get("marca") or "Sin marca",
                    "modelo": mod.get("modelo") or row_item.get("geclisa_nombre"),
                    "nombre_producto": row_item.get("geclisa_nombre") or mod.get("modelo"),
                    "tipo_optica": mod.get("tipo_optica"),
                    "dioptria": row_item.get("dioptria"),
                    "es_torico": bool(row_item.get("es_torico")),
                    "torico_valor": row_item.get("torico_valor"),
                    "constante_a": mod.get("constante_a"),
                    "estado_validacion": "VALIDO",
                    "bloqueado": False,
                    "origen": "modelos_lio_items",
                }
        except Exception as e:
            logger.warning(f"Error consultando modelos_lio_items por GTIN {gtin}: {e}")

    # 3. Enriquecimiento opcional Alcon (solo cuando no existe en catalogo_maestro_gtin)
    match_alcon = alcon_catalog_service.buscar_por_gtin(g14)
    if match_alcon:
        return {
            "gtin_14": match_alcon.get("gtin_14") or g14,
            "gtin_12": match_alcon.get("gtin_12") or g12,
            "marca": match_alcon.get("marca", "Alcon"),
            "modelo": match_alcon.get("familia_nombre") or match_alcon.get("nombre_producto"),
            "nombre_producto": match_alcon.get("nombre_producto"),
            "tipo_optica": match_alcon.get("tipo_optica"),
            "dioptria": match_alcon.get("dioptria"),
            "es_torico": bool(match_alcon.get("es_torico")),
            "torico_valor": match_alcon.get("torico_valor"),
            "constante_a": match_alcon.get("constante_a"),
            "estado_validacion": "PENDIENTE_DATOS_CLINICOS",
            "bloqueado": True,
            "origen": "alcon_catalog_service",
        }

    return None


def verificar_serie_duplicada_quirofano(gtin_14: Optional[str], serie: Optional[str], turno_actual_id: Optional[str] = None) -> bool:
    """Verifica si el número de serie ya fue registrado en otro turno quirúrgico activo u operado."""
    if not serie or str(serie).strip() in ("", "N/D"):
        return False
    try:
        from app.db import supabase
        if not supabase:
            return False
        q = (
            supabase.table("turnos_quirofano")
            .select("id, lente_serie, lente_gtin, estado")
            .eq("lente_serie", str(serie).strip())
            .neq("estado", "cancelado")
        )
        if turno_actual_id:
            q = q.neq("id", turno_actual_id)
        rows = q.limit(5).execute().data or []
        for r in rows:
            if not gtin_14 or not r.get("lente_gtin") or str(r.get("lente_gtin")).strip() == str(gtin_14).strip():
                return True
        return False
    except Exception as e:
        logger.warning(f"Error verificando serie duplicada {serie}: {e}")
        return False


def validar_lente_blister_contra_turno(turno: Dict[str, Any], datos_gs1: Dict[str, Any]) -> Dict[str, Any]:
    """
    Efectúa la validación cruzada entre los datos del turno quirúrgico (plan biométrico previsto)
    y los datos decodificados del blíster físico (DataMatrix, QR o doble barra GS1-128).
    """
    gtin = datos_gs1.get("gtin_14") or datos_gs1.get("gtin")
    info_catalogo = buscar_info_lio_por_gtin(gtin) if gtin else None

    # Datos planificados del turno
    plan_modelo = str(turno.get("lente_tipo") or "").strip()
    plan_dioptria_float = parse_dioptria_float(turno.get("lente_dioptria"))
    plan_es_torico = bool(turno.get("es_torico"))
    plan_torico_valor = str(turno.get("lente_torico_valor") or "").strip().upper().replace("T", "")

    # Datos escaneados del blíster
    scan_marca = (info_catalogo.get("marca") if info_catalogo else None) or "Desconocida"
    scan_modelo = (info_catalogo.get("modelo") if info_catalogo else None) or "LIO Genérico"
    scan_nombre = (info_catalogo.get("nombre_producto") if info_catalogo else None) or scan_modelo
    scan_dioptria_raw = info_catalogo.get("dioptria") if info_catalogo else None
    scan_dioptria_float = parse_dioptria_float(scan_dioptria_raw)
    scan_es_torico = bool(info_catalogo.get("es_torico")) if info_catalogo else False
    scan_torico_valor = str(info_catalogo.get("torico_valor") or "").strip().upper().replace("T", "") if info_catalogo else ""

    lote = datos_gs1.get("lote") or "N/D"
    serie = datos_gs1.get("serie") or "N/D"
    vencimiento = datos_gs1.get("vencimiento")
    vencimiento_origen = datos_gs1.get("vencimiento_origen")
    esta_vencido = bool(datos_gs1.get("esta_vencido"))
    serie_duplicada = verificar_serie_duplicada_quirofano(gtin, datos_gs1.get("serie"), turno.get("id"))

    discrepancias: List[str] = []

    # 1. Chequeo de caducidad / ausencia de vencimiento
    if esta_vencido:
        discrepancias.append(f"⛔ LENTE VENCIDO: La fecha de caducidad del blíster es {vencimiento}.")
    elif not vencimiento:
        discrepancias.append("⚠️ VENCIMIENTO NO LEÍDO: Confirme manualmente la fecha de vencimiento de la caja.")
    elif vencimiento_origen == "INFERIDO_SIN_FNC1":
        discrepancias.append(
            f"⚠️ VENCIMIENTO INFERIDO SIN FNC1 ({vencimiento}): El lector no envió separador GS1 tras la serie. Verifique visualmente serie y vencimiento."
        )

    # 2. Chequeo de serie duplicada
    if serie_duplicada:
        discrepancias.append(f"⛔ SERIE DUPLICADA: El número de serie '{serie}' ya fue registrado en otro turno quirúrgico.")

    # 3. Chequeo de existencia y estado en catálogo
    if not info_catalogo:
        discrepancias.append(
            f"El código GTIN '{gtin}' no se encuentra catalogado en el catálogo maestro del CRM. "
            f"Verifique manualmente los parámetros antes de proceder."
        )
    elif info_catalogo.get("bloqueado"):
        est = info_catalogo.get("estado_validacion") or "BLOQUEADO"
        discrepancias.append(
            f"⛔ LENTE BLOQUEADO ({est}): El GTIN '{gtin}' no está habilitado para uso en quirófano."
        )

    # 4. Chequeo de dioptría
    if plan_dioptria_float is not None and scan_dioptria_float is not None:
        if abs(plan_dioptria_float - scan_dioptria_float) > 0.05:
            discrepancias.append(
                f"Dioptría DISCREPANTE: Planificado {plan_dioptria_float:+.2f} D vs Blíster Escaneado {scan_dioptria_float:+.2f} D"
            )

    # 5. Chequeo de toricidad
    if plan_es_torico != scan_es_torico and info_catalogo:
        tipo_plan = "TÓRICO" if plan_es_torico else "NO TÓRICO"
        tipo_scan = "TÓRICO" if scan_es_torico else "NO TÓRICO"
        discrepancias.append(f"Diseño Óptico DISCREPANTE: El plan estipula lente {tipo_plan}, pero el blíster es {tipo_scan}.")
    elif plan_es_torico and scan_es_torico and plan_torico_valor and scan_torico_valor:
        if plan_torico_valor != scan_torico_valor:
            discrepancias.append(
                f"Cilindro Tórico DISCREPANTE: Planificado T{plan_torico_valor} vs Blíster Escaneado T{scan_torico_valor}"
            )

    # 6. Chequeo multimarca normalizado de modelo
    if plan_modelo and scan_modelo and info_catalogo:
        norm_plan = re.sub(r"[^a-zA-Z0-9]", "", plan_modelo.lower())
        norm_scan = re.sub(r"[^a-zA-Z0-9]", "", scan_modelo.lower())
        norm_prod = re.sub(r"[^a-zA-Z0-9]", "", scan_nombre.lower())
        if norm_plan and norm_scan and norm_plan not in norm_scan and norm_scan not in norm_plan and norm_plan not in norm_prod:
            discrepancias.append(
                f"Modelo DISCREPANTE: Planificado '{plan_modelo}' vs Blíster Escaneado '{scan_marca} {scan_nombre}'"
            )

    es_elemento_generico = (
        turno.get("requiere_biometria") is False
        or str(turno.get("naturaleza_clinica") or "").lower() in ("faquico_icl", "no_biometrico")
    )
    requiere_confirmacion_manual = False

    if esta_vencido:
        estado_validacion = "LENTE_VENCIDO"
        coincide = False
    elif serie_duplicada:
        estado_validacion = "SERIE_DUPLICADA"
        coincide = False
    elif not info_catalogo:
        estado_validacion = "GTIN_NO_CATALOGADO"
        coincide = False
    elif info_catalogo.get("bloqueado"):
        estado_validacion = info_catalogo.get("estado_validacion") or "BLOQUEADO"
        coincide = False
    elif not vencimiento:
        estado_validacion = "VENCIMIENTO_NO_LEIDO"
        coincide = False
        requiere_confirmacion_manual = True
    elif vencimiento_origen == "INFERIDO_SIN_FNC1":
        estado_validacion = "INFERIDO_SIN_FNC1"
        coincide = False
        requiere_confirmacion_manual = True
    elif len(discrepancias) > 0:
        estado_validacion = "DISCREPANCIA"
        coincide = False
    elif es_elemento_generico and plan_dioptria_float is None:
        estado_validacion = "CONCILIACION_ELEMENTO_GENERICO"
        coincide = False
        requiere_confirmacion_manual = True
    else:
        estado_validacion = "COINCIDENCIA_TOTAL"
        coincide = True

    mensaje_validacion = (
        "✔ Lente Verificado y Conforme con el Plan Quirúrgico."
        if coincide
        else (
            "⚠️ Fecha de vencimiento no leída. Confirme manualmente la fecha impresa en la caja."
            if estado_validacion == "VENCIMIENTO_NO_LEIDO"
            else (
                "⚠️ Fecha inferida sin separador FNC1. Confirme manualmente serie y vencimiento."
                if estado_validacion == "INFERIDO_SIN_FNC1"
                else (
                    "⚠️ Lente vinculado a elemento genérico (sin dioptría biométrica previa). Confirme manualmente el blíster antes de implantar."
                    if estado_validacion == "CONCILIACION_ELEMENTO_GENERICO"
                    else "🚨 Se detectaron discrepancias o advertencias críticas con el lente escaneado."
                )
            )
        )
    )

    return {
        "success": True,
        "coincide": coincide,
        "estado_validacion": estado_validacion,
        "requiere_confirmacion_manual": requiere_confirmacion_manual,
        "mensaje": mensaje_validacion,
        "discrepancias": discrepancias,
        "escaneado": {
            "gtin": gtin,
            "marca": scan_marca,
            "modelo": scan_modelo,
            "nombre_producto": scan_nombre,
            "dioptria": scan_dioptria_float,
            "dioptria_str": f"{scan_dioptria_float:+.2f} D" if scan_dioptria_float is not None else "N/D",
            "es_torico": scan_es_torico,
            "torico_valor": f"T{scan_torico_valor}" if scan_torico_valor else None,
            "lote": lote,
            "serie": serie,
            "vencimiento": vencimiento,
            "vencimiento_origen": vencimiento_origen,
            "esta_vencido": esta_vencido,
            "serie_duplicada": serie_duplicada,
            "dias_para_vencer": datos_gs1.get("dias_para_vencer"),
            "origen_catalogo": info_catalogo.get("origen") if info_catalogo else None,
            "raw": datos_gs1.get("raw"),
        },
        "planificado": {
            "modelo": plan_modelo,
            "dioptria": f"{plan_dioptria_float:+.2f} D" if plan_dioptria_float is not None else str(turno.get("lente_dioptria") or "N/D"),
            "dioptria_float": plan_dioptria_float,
            "es_torico": plan_es_torico,
            "torico_valor": f"T{plan_torico_valor}" if plan_torico_valor else None,
            "ojo": turno.get("ojo", "OD")
        }
    }
