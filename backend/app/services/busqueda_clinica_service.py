import logging
import re
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Dict, List, Optional, Tuple

from app.services.geclisa_client import _redis_get_json, _redis_set_json

logger = logging.getLogger(__name__)

MIN_PARTIAL_CHARS = 4
MAX_RESULTS = 20
GECLISA_PAGE_SIZE = 15
CRM_QUERY_LIMIT = 30
CACHE_TTL_SECONDS = 45

CRM_PATIENT_COLUMNS = (
    "id, nombre, dni, telefono, telefono_fijo, email, obra_social, "
    "plan_cobertura, nro_afiliado, nro_hc, geclisa_ficha_id, "
    "fecha_nacimiento, sexo, direccion, medico_cabecera, medico_cabecera_nombre, created_at"
)

_SEARCH_EXECUTOR = ThreadPoolExecutor(max_workers=4, thread_name_prefix="busqueda_clinica")

_GECLISA_WARNING_BY_STATUS = {
    "timeout": "Geclisa tardó demasiado en responder; mostrando solo resultados del CRM.",
    "bulkhead_full": "Geclisa está momentáneamente ocupado; mostrando solo resultados del CRM.",
    "circuit_open": "Geclisa no está disponible temporalmente; mostrando solo resultados del CRM.",
    "degraded": "No se pudo consultar Geclisa en este momento; mostrando solo resultados del CRM.",
}


def _sanitizar_postgrest(valor: str) -> str:
    """Remueve metacaracteres de filtros PostgREST y comodines LIKE."""
    return re.sub(r"[,()*%_]", "", str(valor or "")).strip()


def _normalizar_dni_clave(dni: Any) -> str:
    """Extrae dígitos y quita ceros a la izquierda para comparar DNIs."""
    digits = "".join(ch for ch in str(dni or "") if ch.isdigit())
    return digits.lstrip("0")


def _es_dni_valido_para_dedup(dni_norm: str) -> bool:
    """Evita colapsar pacientes distintos por DNIs vacíos, muy cortos o centinela (ej. 00000000)."""
    if not dni_norm or len(dni_norm) < 6:
        return False
    if len(set(dni_norm)) == 1:
        return False
    return True


def _normalizar_hc_clave(nro_hc: Any) -> str:
    """Normaliza nro_hc para deduplicación y comparación exacta."""
    s = str(nro_hc or "").strip()
    if not s:
        return ""
    if s.isdigit():
        return s.lstrip("0") or "0"
    return s.upper()


def normalizar_termino(q: str) -> Dict[str, Any]:
    """
    Normaliza el término de búsqueda y clasifica el modo operativo:
      - muy_corto: vacío o texto alfabético/mixto con menos de 4 caracteres
      - hc_exacta: 1 a 3 dígitos numéricos (solo coincidencia exacta de nro_hc)
      - completo: >= 4 dígitos o >= 4 caracteres de texto
    """
    raw = str(q or "").strip()
    normalized_text = " ".join(raw.replace(",", " ").split()).strip()
    digits = "".join(ch for ch in raw if ch.isdigit())
    is_numeric = bool(digits) and bool(re.fullmatch(r"[\d.\-\s]+", raw))
    tokens = [_sanitizar_postgrest(t) for t in normalized_text.split(" ") if t]
    tokens = [t for t in tokens if t][:4]

    if not normalized_text:
        modo = "muy_corto"
    elif is_numeric:
        modo = "hc_exacta" if 1 <= len(digits) <= 3 else "completo"
    elif len(normalized_text) < MIN_PARTIAL_CHARS:
        modo = "muy_corto"
    else:
        modo = "completo"

    return {
        "raw": raw,
        "normalized_text": normalized_text,
        "digits": digits,
        "is_numeric": is_numeric,
        "tokens": tokens,
        "modo": modo,
    }


def _formatear_paciente_crm(p: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "id": p.get("id"),
        "nombre": p.get("nombre") or "Sin Nombre",
        "dni": p.get("dni"),
        "telefono": p.get("telefono"),
        "telefono_fijo": p.get("telefono_fijo"),
        "email": p.get("email"),
        "obra_social": p.get("obra_social"),
        "plan_cobertura": p.get("plan_cobertura"),
        "nro_afiliado": p.get("nro_afiliado"),
        "nro_hc": p.get("nro_hc"),
        "geclisa_ficha_id": p.get("geclisa_ficha_id"),
        "fecha_nacimiento": p.get("fecha_nacimiento"),
        "sexo": p.get("sexo"),
        "direccion": p.get("direccion"),
        "medico_cabecera": p.get("medico_cabecera") or p.get("medico_cabecera_nombre"),
        "origen": "crm",
        "ya_en_crm": True,
        "requiere_enriquecimiento": False,
        "created_at": p.get("created_at"),
    }


def _construir_variantes_dni(digits: str) -> List[str]:
    """
    Construye variantes exactas de DNI deduplicadas y no vacías
    (preservando compatibilidad con DNIs almacenados con ceros a la izquierda).
    """
    variantes: List[str] = []
    seen = set()

    def _add(v: str) -> None:
        clean = _sanitizar_postgrest(v)
        if clean and clean not in seen:
            seen.add(clean)
            variantes.append(clean)

    _add(digits)
    sin_ceros = digits.lstrip("0")
    if sin_ceros:
        _add(sin_ceros)
        _add(sin_ceros.zfill(8))
        _add(sin_ceros.zfill(9))
    return variantes


def _buscar_en_crm(supabase_client: Any, term_info: Dict[str, Any]) -> List[Dict[str, Any]]:
    """
    Consulta Supabase con proyección explícita de columnas.
    Nunca filtra por geclisa_ficha_id. Usa LIKE en nro_hc para aprovechar idx_pacientes_nro_hc_pattern.
    """
    modo = term_info["modo"]
    digits = term_info["digits"]
    is_numeric = term_info["is_numeric"]
    tokens = term_info["tokens"]

    if modo == "muy_corto":
        return []

    base_query = supabase_client.table("pacientes").select(CRM_PATIENT_COLUMNS)

    if modo == "hc_exacta":
        hc_clean = _sanitizar_postgrest(digits)
        resp = base_query.eq("nro_hc", hc_clean).limit(10).execute()
        return [_formatear_paciente_crm(row) for row in (resp.data or [])]

    if is_numeric:
        hc_clean = _sanitizar_postgrest(digits)
        dni_variants = _construir_variantes_dni(digits)
        sin_ceros = digits.lstrip("0")

        clauses: List[str] = [
            f"nro_hc.eq.{hc_clean}",
            f"nro_hc.like.{hc_clean}%",
        ]
        for v in dni_variants:
            clauses.append(f"dni.eq.{v}")
        clauses.append(f"dni.like.{hc_clean}%")
        if sin_ceros and sin_ceros != hc_clean:
            clauses.append(f"dni.like.{_sanitizar_postgrest(sin_ceros)}%")

        resp = base_query.or_(",".join(clauses)).limit(CRM_QUERY_LIMIT).execute()
        return [_formatear_paciente_crm(row) for row in (resp.data or [])]

    if not tokens:
        return []

    query = base_query
    for token in tokens:
        query = query.ilike("nombre", f"%{token}%")
    resp = query.order("created_at", desc=True).limit(CRM_QUERY_LIMIT).execute()
    return [_formatear_paciente_crm(row) for row in (resp.data or [])]


def _buscar_en_geclisa_con_cache(geclisa_client: Any, term_info: Dict[str, Any]) -> Dict[str, Any]:
    """
    Ejecuta búsquedas en Geclisa reutilizando _redis_get_json/_redis_set_json (pass-through sin Redis).
    Las llamadas en modo numérico se ejecutan SECUENCIALMENTE dentro del mismo hilo para consumir
    un único slot del mamparo compartido (_geclisa_bulkhead).
    """
    modo = term_info["modo"]
    digits = term_info["digits"]
    is_numeric = term_info["is_numeric"]
    normalized_text = term_info["normalized_text"]

    if modo == "muy_corto":
        return {
            "items": [],
            "total_geclisa": None,
            "hay_mas_geclisa": False,
            "geclisa_status": "skipped",
            "geclisa_warning": None,
            "from_cache": False,
        }

    cache_term = digits if is_numeric else normalized_text.lower()
    cache_key = f"busqueda_clinica:v1:{modo}:{cache_term}"
    cached = _redis_get_json(cache_key)
    if isinstance(cached, dict) and cached.get("geclisa_status") == "ok":
        return {**cached, "from_cache": True}

    if modo == "hc_exacta":
        res_exacto = geclisa_client.buscar_paciente_por_nro_hc_exacto(digits)
        status = res_exacto.get("status", "degraded")
        payload = {
            "items": res_exacto.get("items", []) if status == "ok" else [],
            "total_geclisa": res_exacto.get("total_items") if status == "ok" else None,
            "hay_mas_geclisa": False,
            "geclisa_status": status,
            "geclisa_warning": _GECLISA_WARNING_BY_STATUS.get(status),
            "from_cache": False,
        }
        if status == "ok":
            _redis_set_json(cache_key, payload, CACHE_TTL_SECONDS)
        return payload

    if is_numeric:
        # Secuencial para consumir 1 solo slot del mamparo compartido
        res_exacto = geclisa_client.buscar_paciente_por_nro_hc_exacto(digits)
        res_pag = geclisa_client.buscar_pacientes_paginado(digits, page_size=GECLISA_PAGE_SIZE)

        st_exacto = res_exacto.get("status", "degraded")
        st_pag = res_pag.get("status", "degraded")

        items: List[Dict[str, Any]] = []
        if st_exacto == "ok":
            items.extend(res_exacto.get("items", []))
        if st_pag == "ok":
            items.extend(res_pag.get("items", []))

        total_geclisa = res_pag.get("total_items") if st_pag == "ok" else None
        hay_mas_geclisa = bool(res_pag.get("has_more")) if st_pag == "ok" else False

        if st_exacto == "ok" and st_pag == "ok":
            status = "ok"
            warning = None
        elif st_pag != "ok":
            status = st_pag
            warning = _GECLISA_WARNING_BY_STATUS.get(st_pag)
        else:
            status = st_exacto
            warning = _GECLISA_WARNING_BY_STATUS.get(st_exacto)

        payload = {
            "items": items,
            "total_geclisa": total_geclisa,
            "hay_mas_geclisa": hay_mas_geclisa,
            "geclisa_status": status,
            "geclisa_warning": warning,
            "from_cache": False,
        }
        if status == "ok":
            _redis_set_json(cache_key, payload, CACHE_TTL_SECONDS)
        return payload

    # Modo completo texto
    res_pag = geclisa_client.buscar_pacientes_paginado(normalized_text, page_size=GECLISA_PAGE_SIZE)
    status = res_pag.get("status", "degraded")
    payload = {
        "items": res_pag.get("items", []) if status == "ok" else [],
        "total_geclisa": res_pag.get("total_items") if status == "ok" else None,
        "hay_mas_geclisa": bool(res_pag.get("has_more")) if status == "ok" else False,
        "geclisa_status": status,
        "geclisa_warning": _GECLISA_WARNING_BY_STATUS.get(status),
        "from_cache": False,
    }
    if status == "ok":
        _redis_set_json(cache_key, payload, CACHE_TTL_SECONDS)
    return payload


def _deduplicar_y_rankear(
    crm_items: List[Dict[str, Any]],
    geclisa_items: List[Dict[str, Any]],
    term_info: Dict[str, Any],
) -> List[Dict[str, Any]]:
    """
    Deduplica en cascada (geclisa_ficha_id -> dni válido -> nro_hc) priorizando CRM.
    Ordena por: (0) exacto nro_hc, (1) exacto dni, (2) prefijo nro_hc, (3) resto;
    desempate determinístico: CRM antes que Geclisa, luego nombre ASC, id ASC.
    """
    digits = term_info["digits"]
    is_numeric = term_info["is_numeric"]
    hc_query_norm = _normalizar_hc_clave(digits) if is_numeric else ""
    dni_query_norm = _normalizar_dni_clave(digits) if is_numeric else ""

    combinados: List[Dict[str, Any]] = []
    idx_by_ficha: Dict[int, int] = {}
    idx_by_dni: Dict[str, int] = {}
    idx_by_hc: Dict[str, int] = {}

    for item in [*crm_items, *geclisa_items]:
        ficha_id = item.get("geclisa_ficha_id")
        try:
            ficha_int = int(ficha_id) if ficha_id is not None else None
        except (TypeError, ValueError):
            ficha_int = None

        dni_norm = _normalizar_dni_clave(item.get("dni"))
        hc_norm = _normalizar_hc_clave(item.get("nro_hc"))

        match_idx: Optional[int] = None
        if ficha_int is not None and ficha_int in idx_by_ficha:
            match_idx = idx_by_ficha[ficha_int]
        elif _es_dni_valido_para_dedup(dni_norm) and dni_norm in idx_by_dni:
            cand_idx = idx_by_dni[dni_norm]
            cand_ficha = combinados[cand_idx].get("geclisa_ficha_id")
            if ficha_int is None or cand_ficha is None or int(cand_ficha) == ficha_int:
                match_idx = cand_idx
        elif hc_norm and hc_norm in idx_by_hc:
            cand_idx = idx_by_hc[hc_norm]
            cand_ficha = combinados[cand_idx].get("geclisa_ficha_id")
            if ficha_int is None or cand_ficha is None or int(cand_ficha) == ficha_int:
                match_idx = cand_idx

        if match_idx is not None:
            existente = combinados[match_idx]
            if existente.get("origen") == "crm" and not existente.get("nro_hc") and item.get("nro_hc"):
                existente["nro_hc"] = item.get("nro_hc")
                if hc_norm and hc_norm not in idx_by_hc:
                    idx_by_hc[hc_norm] = match_idx
            continue

        new_idx = len(combinados)
        copia = dict(item)
        combinados.append(copia)
        if ficha_int is not None:
            idx_by_ficha[ficha_int] = new_idx
        if _es_dni_valido_para_dedup(dni_norm) and dni_norm not in idx_by_dni:
            idx_by_dni[dni_norm] = new_idx
        if hc_norm and hc_norm not in idx_by_hc:
            idx_by_hc[hc_norm] = new_idx

    def _rank_key(it: Dict[str, Any]) -> Tuple[int, int, str, str]:
        hc_str = str(it.get("nro_hc") or "").strip()
        hc_norm = _normalizar_hc_clave(hc_str)
        dni_norm = _normalizar_dni_clave(it.get("dni"))

        if is_numeric and hc_norm and hc_norm == hc_query_norm:
            prio = 0
        elif is_numeric and dni_norm and dni_query_norm and dni_norm == dni_query_norm:
            prio = 1
        elif is_numeric and hc_str and (hc_str.startswith(digits) or (hc_query_norm and hc_norm.startswith(hc_query_norm))):
            prio = 2
        else:
            prio = 3

        origin_rank = 0 if it.get("origen") == "crm" else 1
        nombre_key = str(it.get("nombre") or "").upper()
        id_key = str(it.get("id") or "")
        return (prio, origin_rank, nombre_key, id_key)

    combinados.sort(key=_rank_key)
    return combinados[:MAX_RESULTS]


def buscar_pacientes_clinico(q: str, supabase_client: Any, geclisa_client: Any) -> Dict[str, Any]:
    """
    Orquesta búsqueda clínica unificada en paralelo contra Supabase (CRM) y Geclisa.
    """
    term_info = normalizar_termino(q)
    modo = term_info["modo"]

    if modo == "muy_corto":
        return {
            "query": term_info["raw"],
            "modo": "muy_corto",
            "total": 0,
            "total_geclisa": None,
            "hay_mas_geclisa": False,
            "geclisa_status": "skipped",
            "geclisa_warning": None,
            "mensaje": (
                "Ingrese al menos 4 caracteres para buscar por apellido, nombre o HC parcial. "
                "Para apellidos cortos, agregue el nombre o busque por DNI/HC."
            ),
            "from_cache": False,
            "resultados": [],
        }

    future_crm = _SEARCH_EXECUTOR.submit(_buscar_en_crm, supabase_client, term_info)
    future_geclisa = _SEARCH_EXECUTOR.submit(_buscar_en_geclisa_con_cache, geclisa_client, term_info)

    crm_items = future_crm.result()
    geclisa_res = future_geclisa.result()

    resultados = _deduplicar_y_rankear(crm_items, geclisa_res.get("items", []), term_info)

    if geclisa_res.get("hay_mas_geclisa") or geclisa_res.get("geclisa_status") != "ok":
        logger.info(
            "[BusquedaClinica] modo=%s status=%s from_cache=%s crm=%d geclisa=%d total_geclisa=%s hay_mas=%s",
            modo,
            geclisa_res.get("geclisa_status"),
            geclisa_res.get("from_cache"),
            len(crm_items),
            len(geclisa_res.get("items", [])),
            geclisa_res.get("total_geclisa"),
            geclisa_res.get("hay_mas_geclisa"),
        )

    return {
        "query": term_info["raw"],
        "modo": modo,
        "total": len(resultados),
        "total_geclisa": geclisa_res.get("total_geclisa"),
        "hay_mas_geclisa": bool(geclisa_res.get("hay_mas_geclisa")),
        "geclisa_status": geclisa_res.get("geclisa_status", "degraded"),
        "geclisa_warning": geclisa_res.get("geclisa_warning"),
        "mensaje": None,
        "from_cache": bool(geclisa_res.get("from_cache")),
        "resultados": resultados,
    }
