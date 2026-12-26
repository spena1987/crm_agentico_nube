"""Seed aditivo e idempotente de catálogos HCE extraídos del PDF.

Uso desde la raíz del repo:
  python backend/scripts/seed_hce_catalogos_pdf.py --dry-run
  python backend/scripts/seed_hce_catalogos_pdf.py
"""

from __future__ import annotations

import argparse
import hashlib
import re
import sys
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from scripts.data_hce_catalogos_pdf import (  # noqa: E402
    DEFAULT_CASCADA_CLINICA,
    DEFAULT_MOTIVO_CATEGORIAS_DELTAS,
    LEGACY_MOTIVOS_REFRACTIVOS_SENSORIOMOTOR,
    PDF_ALINEACION,
    PDF_CONDUCTAS_POR_SUBCLASE,
    PDF_DIAGNOSTICOS_POR_SUBCLASE,
    PDF_MOTIVOS_POR_CATEGORIA,
    PDF_VALORES_ASESORIA,
)

DEFAULT_ORDEN_MAESTRO = [
    "motivo_observaciones",
    "datos_cirugia_postop",
    "agudeza_visual",
    "refraccion",
    "lentes_anteriores",
    "arm_cicloplejia",
    "queratometria",
    "presion_intraocular",
    "superficie_ocular",
    "biomicroscopia",
    "fondo_ojo",
    "lentes_contacto",
    "examen_sensoriomotor",
    "complicaciones_postop",
    "satisfaccion_postop",
    "conducta",
]

DEFAULT_CUADROS_BASICOS = [
    "agudeza_visual",
    "refraccion",
    "arm_cicloplejia",
    "queratometria",
    "presion_intraocular",
    "biomicroscopia",
    "fondo_ojo",
    "conducta",
]

DEFAULT_CUADROS_POSTOP = [
    "datos_cirugia_postop",
    "agudeza_visual",
    "refraccion",
    "queratometria",
    "presion_intraocular",
    "biomicroscopia",
    "fondo_ojo",
    "complicaciones_postop",
    "satisfaccion_postop",
    "conducta",
]


def normalize_label(text: str) -> str:
    nfkd = unicodedata.normalize("NFD", str(text or ""))
    no_acc = "".join(ch for ch in nfkd if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", no_acc).strip().lower()


def deterministic_seed_id(clave: str, label: str, grupo: Optional[str] = None) -> str:
    base = normalize_label(label)
    slug = re.sub(r"[^a-z0-9]+", "_", base).strip("_")[:24] or "item"
    digest = hashlib.sha1(f"{clave}|{grupo or ''}|{base}".encode("utf-8")).hexdigest()[:6]
    return f"seed_{clave}_{slug}_{digest}"


def _sort_by_orden_maestro(keys: List[str], orden_maestro: List[str]) -> List[str]:
    rank = {k: idx for idx, k in enumerate(orden_maestro)}
    dedup = list(dict.fromkeys(keys))
    return sorted(dedup, key=lambda k: rank.get(k, len(orden_maestro)))


def compute_effective_cuadros_for_seed(
    label: str,
    grupo: Optional[str],
    cuadros_basicos: List[str],
    categorias_deltas: Dict[str, Dict[str, Any]],
    orden_maestro: List[str],
) -> List[str]:
    norm_lbl = normalize_label(label)
    if "postop" in norm_lbl:
        return _sort_by_orden_maestro(DEFAULT_CUADROS_POSTOP, orden_maestro)
    result = list(cuadros_basicos)
    if grupo and grupo in categorias_deltas:
        delta = categorias_deltas[grupo]
        for k in delta.get("cuadros_extra", []):
            if k not in result:
                result.append(k)
        excl = set(delta.get("cuadros_excluir", []))
        result = [k for k in result if k not in excl]
    return _sort_by_orden_maestro([k for k in result if k != "motivo_observaciones"], orden_maestro)


def merge_catalogo_items(
    clave: str,
    existing_items: List[Dict[str, Any]],
    pdf_entries: List[Tuple[str, Optional[str]]],
    cuadros_basicos: Optional[List[str]] = None,
    categorias_deltas: Optional[Dict[str, Dict[str, Any]]] = None,
    orden_maestro: Optional[List[str]] = None,
) -> Tuple[List[Dict[str, Any]], Dict[str, int]]:
    """Fusiona de forma aditiva e idempotente ítems del PDF con ítems existentes.

    - Deduplica por texto normalizado contra TODOS los ítems (activos e inactivos).
    - Preserva id, activo, orden y alerta de ítems existentes; completa grupo si estaba vacío.
    - Para motivos legacy sin herencia_modo: materializa en cuadros_default los cuadros que
      anteriormente inyectaba FormConsulta.tsx (conducta, refractivos/sensoriomotor, postop).
    - Para motivos nuevos: asigna herencia_modo='inherit' (o 'custom' si postop) y cuadros_default
      fallback calculado para rollback seguro al frontend anterior.
    """
    basicos = cuadros_basicos if cuadros_basicos is not None else DEFAULT_CUADROS_BASICOS
    deltas = categorias_deltas if categorias_deltas is not None else DEFAULT_MOTIVO_CATEGORIAS_DELTAS
    orden = orden_maestro if orden_maestro is not None else DEFAULT_ORDEN_MAESTRO
    legacy_refractivos = {normalize_label(x) for x in LEGACY_MOTIVOS_REFRACTIVOS_SENSORIOMOTOR}

    merged = [dict(it) for it in (existing_items or [])]
    by_norm: Dict[str, int] = {}
    for idx, it in enumerate(merged):
        n = normalize_label(it.get("label", ""))
        if n and n not in by_norm:
            by_norm[n] = idx

    stats = {"existing": len(merged), "updated_group": 0, "materialized_legacy": 0, "added": 0, "skipped_existing": 0}
    max_orden = max([int(it.get("orden") or 0) for it in merged], default=0)

    # 1. Materializar reglas legacy implícitas en motivos existentes
    if clave == "motivos":
        for it in merged:
            if it.get("herencia_modo") is not None:
                continue
            curr_cuadros = list(it.get("cuadros_default") or [])
            if not curr_cuadros:
                continue
            updated = False
            norm_lbl = normalize_label(it.get("label", ""))
            if norm_lbl in legacy_refractivos:
                for req in ("lentes_anteriores", "examen_sensoriomotor"):
                    if req not in curr_cuadros:
                        curr_cuadros.append(req)
                        updated = True
            if "postop" in norm_lbl and "datos_cirugia_postop" not in curr_cuadros:
                curr_cuadros.insert(0, "datos_cirugia_postop")
                updated = True
            if "conducta" not in curr_cuadros:
                curr_cuadros.append("conducta")
                updated = True
            if updated:
                it["cuadros_default"] = curr_cuadros
                stats["materialized_legacy"] += 1

    # 2. Enriquecer grupo o agregar ítems nuevos del PDF
    seen_pdf: set[str] = set()
    for label, grupo in pdf_entries:
        norm_lbl = normalize_label(label)
        if not norm_lbl or norm_lbl in seen_pdf:
            continue
        seen_pdf.add(norm_lbl)

        if norm_lbl in by_norm:
            idx = by_norm[norm_lbl]
            existing = merged[idx]
            if grupo and not str(existing.get("grupo") or "").strip():
                existing["grupo"] = grupo
                stats["updated_group"] += 1
            else:
                stats["skipped_existing"] += 1
            continue

        max_orden += 1
        new_item: Dict[str, Any] = {
            "id": deterministic_seed_id(clave, label, grupo),
            "label": label,
            "activo": True,
            "orden": max_orden,
        }
        if grupo:
            new_item["grupo"] = grupo
        if clave == "motivos":
            fallback_cuadros = compute_effective_cuadros_for_seed(label, grupo, basicos, deltas, orden)
            new_item["herencia_modo"] = "custom" if "postop" in norm_lbl else "inherit"
            new_item["cuadros_default"] = fallback_cuadros
        merged.append(new_item)
        by_norm[norm_lbl] = len(merged) - 1
        stats["added"] += 1

    return merged, stats


def build_pdf_entries() -> Dict[str, List[Tuple[str, Optional[str]]]]:
    def flatten(mapping: Dict[str, List[str]]) -> List[Tuple[str, Optional[str]]]:
        out: List[Tuple[str, Optional[str]]] = []
        for grp, labels in mapping.items():
            for lbl in labels:
                out.append((lbl, grp))
        return out

    return {
        "motivos": flatten(PDF_MOTIVOS_POR_CATEGORIA),
        "diagnosticos_presuntivos": flatten(PDF_DIAGNOSTICOS_POR_SUBCLASE),
        "conductas": flatten(PDF_CONDUCTAS_POR_SUBCLASE),
        "alineacion": [(lbl, "Alineación") for lbl in PDF_ALINEACION],
        "valores": flatten(PDF_VALORES_ASESORIA),
    }


def run_seed(dry_run: bool = True) -> None:
    from app.db import supabase  # noqa: E402

    now_iso = datetime.now(timezone.utc).isoformat()
    print(f"[seed_hce_catalogos_pdf] Modo: {'DRY-RUN (sin escrituras)' if dry_run else 'APLICANDO CAMBIOS'}")

    ajustes_defaults = {
        "hce_cuadros_base": {
            "orden_maestro": DEFAULT_ORDEN_MAESTRO,
            "cuadros_basicos": DEFAULT_CUADROS_BASICOS,
        },
        "hce_motivo_categorias": {
            "categorias": DEFAULT_MOTIVO_CATEGORIAS_DELTAS,
        },
        "hce_cascada_clinica": DEFAULT_CASCADA_CLINICA,
    }

    for clave, valor in ajustes_defaults.items():
        res = supabase.table("hce_ajustes_globales").select("clave").eq("clave", clave).limit(1).execute()
        if res.data:
            print(f"  [ajustes] {clave}: ya existe (se conserva sin sobrescribir)")
            continue
        print(f"  [ajustes] {clave}: insertar default")
        if not dry_run:
            supabase.table("hce_ajustes_globales").insert({
                "clave": clave,
                "valor": valor,
                "updated_at": now_iso,
                "updated_by": None,
            }).execute()

    pdf_map = build_pdf_entries()
    for clave, entries in pdf_map.items():
        res = supabase.table("hce_config_catalogos").select("clave, items").eq("clave", clave).limit(1).execute()
        existing_items = (res.data[0].get("items") or []) if res.data else []
        merged_items, stats = merge_catalogo_items(clave, existing_items, entries)
        print(
            f"  [catalogo] {clave}: existentes={stats['existing']}, agregados={stats['added']}, "
            f"grupo_completado={stats['updated_group']}, legacy_materializados={stats['materialized_legacy']}, "
            f"omitidos={stats['skipped_existing']}"
        )
        if not dry_run and (stats["added"] > 0 or stats["updated_group"] > 0 or stats["materialized_legacy"] > 0):
            payload = {
                "clave": clave,
                "items": merged_items,
                "updated_at": now_iso,
                "updated_by": None,
            }
            if res.data:
                supabase.table("hce_config_catalogos").update(payload).eq("clave", clave).execute()
            else:
                supabase.table("hce_config_catalogos").insert(payload).execute()


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed aditivo e idempotente de catálogos HCE desde el PDF.")
    parser.add_argument("--dry-run", action="store_true", help="Muestra los cambios sin escribir en Supabase.")
    args = parser.parse_args()
    run_seed(dry_run=args.dry_run)


if __name__ == "__main__":
    main()
