"""Repositorio Supabase para persistencia, edición y verificación médica
de análisis de estudios oftalmológicos (Fase 1: clave Geclisa).
"""

from __future__ import annotations

import asyncio
import logging
import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from fastapi import HTTPException

from app.schemas.clinical_ai import (
    ClinicalStudyAnalysisDetail,
    ClinicalStudyAnalysisPatchRequest,
    ClinicalStudyAnalysisSummary,
    ClinicalStudyMetricItem,
    ClinicalStudyVerifyRequest,
    ExtractedStudyResult,
    VerifiedMetricItem,
)
from app.services.clinical_metric_catalog import (
    is_out_of_plausible_range,
    normalize_metric_code,
    normalize_unit,
    parse_numeric_value,
)

logger = logging.getLogger(__name__)

_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_VALID_PERSISTED_STUDY_TYPES = {
    "biometry",
    "pentacam",
    "oct",
    "specular_microscopy",
    "other",
}


def _get_supabase():
    from app.db import supabase

    return supabase


def _sanitize_study_date(raw_date: Optional[str]) -> Optional[str]:
    if not raw_date:
        return None
    cleaned = str(raw_date).strip()[:10]
    if not _ISO_DATE_RE.match(cleaned):
        return None
    return cleaned


def _parse_iso_dt(value: Optional[str]) -> Optional[datetime]:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except ValueError:
        return None


def _timestamps_match(db_ts: Optional[str], expected_ts: Optional[str]) -> bool:
    if not expected_ts:
        return True
    dt_db = _parse_iso_dt(db_ts)
    dt_exp = _parse_iso_dt(expected_ts)
    if not dt_db or not dt_exp:
        return str(db_ts) == str(expected_ts)
    return int(dt_db.timestamp() * 1000) == int(dt_exp.timestamp() * 1000)


def _normalize_persisted_study_type(raw_type: Optional[str]) -> str:
    candidate = (raw_type or "other").strip().lower()
    if candidate in _VALID_PERSISTED_STUDY_TYPES:
        return candidate
    return "other"


def _build_metrics_json_payload(study: ExtractedStudyResult) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for eye_label, findings in (("OD", study.od), ("OI", study.oi)):
        for m in (findings.metrics if findings else []):
            raw_text = m.value_text if m.value_text is not None else str(m.value)
            num_val = m.value_numeric if m.value_numeric is not None else parse_numeric_value(raw_text)
            rows.append(
                {
                    "eye": eye_label,
                    "metric_code": m.metric_code or "unmapped",
                    "raw_name": m.name,
                    "value_numeric": num_val,
                    "value_text": raw_text,
                    "unit": normalize_unit(m.unit),
                    "page": m.page,
                    "raw_laterality_label_detected": m.raw_laterality_label_detected,
                    "legible": bool(m.legible),
                    "laterality_mismatch": bool(m.laterality_mismatch),
                }
            )
    return rows


async def persist_analysis_results(
    paciente_id: str,
    extracted_results: List[ExtractedStudyResult],
    *,
    model_used_extraction: Optional[str] = None,
    model_used_reasoning: Optional[str] = None,
    degraded_fallback: bool = False,
    job_id: Optional[str] = None,
    supabase_client: Any = None,
) -> List[ExtractedStudyResult]:
    """
    Persiste cada estudio extraído vía RPC `upsert_clinical_study_analysis`.
    Ante fallo de base de datos en un estudio, registra `persistence_error` en
    ese ítem y continúa con los demás.
    """
    sb = supabase_client or _get_supabase()
    for study in extracted_results:
        study_type = _normalize_persisted_study_type(study.study_type)
        study_date = _sanitize_study_date(study.study_date)
        date_source = "pdf" if study_date else None
        payload = {
            "p_paciente_id": paciente_id,
            "p_geclisa_as_id": int(study.as_id),
            "p_geclisa_am_id": int(study.am_id or 1),
            "p_study_type": study_type,
            "p_study_date": study_date,
            "p_study_date_source": date_source,
            "p_conclusion_individual": study.conclusion_individual or "",
            "p_legibility_warnings": list(study.legibility_warnings or []),
            "p_model_used_extraction": model_used_extraction,
            "p_model_used_reasoning": model_used_reasoning,
            "p_degraded_fallback": bool(degraded_fallback),
            "p_job_id": job_id,
            "p_metrics": _build_metrics_json_payload(study),
        }
        try:
            res = await asyncio.to_thread(
                lambda p=payload: sb.rpc("upsert_clinical_study_analysis", p).execute()
            )
            analysis_id = res.data
            if isinstance(analysis_id, list):
                analysis_id = analysis_id[0] if analysis_id else None
            if analysis_id:
                study.analysis_id = str(analysis_id)
                study.study_date = study_date
                study.study_date_source = date_source  # type: ignore[assignment]
            else:
                study.persistence_error = "No se recibió ID de análisis al persistir."
        except Exception as err:
            logger.warning(
                f"[ClinicalAI] Error persistiendo estudio as_id={study.as_id}: {type(err).__name__}: {err}"
            )
            study.persistence_error = "No se pudo guardar el análisis en la base de datos."

    return extracted_results


def _build_metric_item(row: Dict[str, Any], study_type: str) -> ClinicalStudyMetricItem:
    val_num = row.get("value_numeric")
    code = row.get("metric_code") or "unmapped"
    return ClinicalStudyMetricItem(
        id=str(row["id"]),
        analysis_id=str(row["analysis_id"]),
        eye=row["eye"],
        metric_code=code,
        raw_name=row.get("raw_name") or "",
        value_numeric=val_num,
        value_text=row.get("value_text") or "",
        unit=row.get("unit"),
        page=row.get("page"),
        raw_laterality_label_detected=row.get("raw_laterality_label_detected"),
        legible=bool(row.get("legible", True)),
        laterality_mismatch=bool(row.get("laterality_mismatch", False)),
        out_of_range=is_out_of_plausible_range(val_num, code, study_type),
        source_origin=row.get("source_origin") or "ai",
        original_ai_value_text=row.get("original_ai_value_text"),
        original_ai_unit=row.get("original_ai_unit"),
        original_ai_eye=row.get("original_ai_eye"),
        corrected_by=str(row["corrected_by"]) if row.get("corrected_by") else None,
        corrected_at=row.get("corrected_at"),
    )


async def list_patient_analyses(
    paciente_id: str,
    supabase_client: Any = None,
) -> List[ClinicalStudyAnalysisSummary]:
    sb = supabase_client or _get_supabase()
    res = await asyncio.to_thread(
        lambda: sb.table("clinical_study_analyses")
        .select(
            "id, paciente_id, geclisa_as_id, geclisa_am_id, study_type, study_date, "
            "study_date_source, status, is_current, supersedes_analysis_id, "
            "legibility_warnings, degraded_fallback, verified_by, verified_at, updated_at"
        )
        .eq("paciente_id", paciente_id)
        .eq("is_current", True)
        .order("updated_at", desc=True)
        .execute()
    )
    rows = res.data or []
    if not rows:
        return []

    analysis_ids = [str(r["id"]) for r in rows]
    m_res = await asyncio.to_thread(
        lambda: sb.table("clinical_study_metrics")
        .select("analysis_id, legible, laterality_mismatch, source_origin")
        .in_("analysis_id", analysis_ids)
        .execute()
    )
    stats: Dict[str, Dict[str, Any]] = {}
    for m in m_res.data or []:
        aid = str(m["analysis_id"])
        st = stats.setdefault(
            aid,
            {"metrics_count": 0, "alerts_count": 0, "has_human_corrections": False},
        )
        st["metrics_count"] += 1
        if not m.get("legible", True) or m.get("laterality_mismatch", False):
            st["alerts_count"] += 1
        if m.get("source_origin") == "human_corrected":
            st["has_human_corrections"] = True

    by_key: Dict[tuple, Dict[str, Any]] = {}
    for r in rows:
        key = (int(r["geclisa_as_id"]), int(r.get("geclisa_am_id") or 1))
        bucket = by_key.setdefault(key, {"verified": None, "draft": None})
        if r["status"] == "verificado":
            bucket["verified"] = r
        else:
            bucket["draft"] = r

    summaries: List[ClinicalStudyAnalysisSummary] = []
    for bucket in by_key.values():
        verified = bucket["verified"]
        draft = bucket["draft"]
        primary = verified or draft
        if not primary:
            continue
        pid = str(primary["id"])
        st = stats.get(pid, {"metrics_count": 0, "alerts_count": 0, "has_human_corrections": False})
        warnings = primary.get("legibility_warnings") or []
        summaries.append(
            ClinicalStudyAnalysisSummary(
                id=pid,
                paciente_id=str(primary["paciente_id"]),
                geclisa_as_id=int(primary["geclisa_as_id"]),
                geclisa_am_id=int(primary.get("geclisa_am_id") or 1),
                study_type=primary["study_type"],
                study_date=primary.get("study_date"),
                study_date_source=primary.get("study_date_source"),
                status=primary["status"],
                is_current=bool(primary["is_current"]),
                metrics_count=st["metrics_count"],
                alerts_count=st["alerts_count"] + len(warnings),
                has_human_corrections=st["has_human_corrections"],
                has_pending_draft=bool(verified and draft),
                pending_draft_analysis_id=str(draft["id"]) if (verified and draft) else None,
                degraded_fallback=bool(primary.get("degraded_fallback", False)),
                verified_by=str(primary["verified_by"]) if primary.get("verified_by") else None,
                verified_at=primary.get("verified_at"),
                updated_at=primary["updated_at"],
            )
        )
    return summaries


async def get_analysis_detail(
    analysis_id: str,
    supabase_client: Any = None,
) -> ClinicalStudyAnalysisDetail:
    sb = supabase_client or _get_supabase()
    res = await asyncio.to_thread(
        lambda: sb.table("clinical_study_analyses")
        .select("*")
        .eq("id", analysis_id)
        .limit(1)
        .execute()
    )
    if not res.data:
        raise HTTPException(status_code=404, detail="Análisis de estudio no encontrado.")
    row = res.data[0]

    m_res = await asyncio.to_thread(
        lambda: sb.table("clinical_study_metrics")
        .select("*")
        .eq("analysis_id", analysis_id)
        .order("eye")
        .order("page")
        .execute()
    )
    study_type = row["study_type"]
    metrics = [_build_metric_item(m, study_type) for m in (m_res.data or [])]

    return ClinicalStudyAnalysisDetail(
        id=str(row["id"]),
        paciente_id=str(row["paciente_id"]),
        geclisa_as_id=int(row["geclisa_as_id"]),
        geclisa_am_id=int(row.get("geclisa_am_id") or 1),
        study_type=study_type,
        study_date=row.get("study_date"),
        study_date_source=row.get("study_date_source"),
        status=row["status"],
        is_current=bool(row["is_current"]),
        supersedes_analysis_id=str(row["supersedes_analysis_id"]) if row.get("supersedes_analysis_id") else None,
        conclusion_individual=row.get("conclusion_individual") or "",
        legibility_warnings=row.get("legibility_warnings") or [],
        model_used_extraction=row.get("model_used_extraction"),
        model_used_reasoning=row.get("model_used_reasoning"),
        degraded_fallback=bool(row.get("degraded_fallback", False)),
        original_ai_study_type=row.get("original_ai_study_type"),
        original_ai_study_date=row.get("original_ai_study_date"),
        original_ai_conclusion_individual=row.get("original_ai_conclusion_individual"),
        corrected_by=str(row["corrected_by"]) if row.get("corrected_by") else None,
        corrected_at=row.get("corrected_at"),
        verified_by=str(row["verified_by"]) if row.get("verified_by") else None,
        verified_at=row.get("verified_at"),
        laterality_acknowledged_by=(
            str(row["laterality_acknowledged_by"]) if row.get("laterality_acknowledged_by") else None
        ),
        laterality_acknowledged_at=row.get("laterality_acknowledged_at"),
        created_at=row["created_at"],
        updated_at=row["updated_at"],
        metrics=metrics,
    )


async def patch_analysis(
    analysis_id: str,
    payload: ClinicalStudyAnalysisPatchRequest,
    physician_id: str,
    supabase_client: Any = None,
) -> ClinicalStudyAnalysisDetail:
    """
    Muta el registro en el lugar (tanto `no_verificado` como `verificado`).
    Valida `expected_updated_at`, pertenencia de `metric.id` al análisis,
    re-parsea `value_numeric`/`unit`, re-mapea `metric_code` en filas `ai` si
    cambia `study_type`, y re-valida `laterality_mismatch` en registros `verificado`.
    """
    sb = supabase_client or _get_supabase()
    current = await get_analysis_detail(analysis_id, supabase_client=sb)

    if not _timestamps_match(current.updated_at, payload.expected_updated_at):
        raise HTTPException(
            status_code=409,
            detail="El análisis fue modificado por otro usuario. Recargá antes de guardar.",
        )

    now_iso = datetime.now(timezone.utc).isoformat()
    header_update: Dict[str, Any] = {"updated_at": now_iso}
    new_study_type = current.study_type
    study_type_changed = False

    if payload.study_type is not None:
        normalized_type = _normalize_persisted_study_type(payload.study_type)
        if normalized_type != current.study_type:
            study_type_changed = True
            new_study_type = normalized_type
            header_update["study_type"] = normalized_type
            if current.original_ai_study_type is None:
                header_update["original_ai_study_type"] = current.study_type
            header_update["corrected_by"] = physician_id
            header_update["corrected_at"] = now_iso

    if payload.study_date_provided:
        cleaned_date = _sanitize_study_date(payload.study_date)
        header_update["study_date"] = cleaned_date
        header_update["study_date_source"] = "manual" if cleaned_date else None
        if current.original_ai_study_date is None and current.study_date is not None:
            header_update["original_ai_study_date"] = current.study_date
        header_update["corrected_by"] = physician_id
        header_update["corrected_at"] = now_iso

    if payload.conclusion_individual is not None and payload.conclusion_individual != current.conclusion_individual:
        header_update["conclusion_individual"] = payload.conclusion_individual
        if current.original_ai_conclusion_individual is None:
            header_update["original_ai_conclusion_individual"] = current.conclusion_individual
        header_update["corrected_by"] = physician_id
        header_update["corrected_at"] = now_iso

    metrics_by_id = {m.id: m for m in current.metrics}
    ack_ids = set(payload.acknowledged_laterality_metric_ids or [])

    # Validar pertenencia de todos los metric_ids y ack_ids antes de mutar
    for mp in payload.metrics or []:
        if mp.id not in metrics_by_id:
            raise HTTPException(
                status_code=403,
                detail=f"La métrica {mp.id} no pertenece al análisis {analysis_id}.",
            )
    for aid in ack_ids:
        if aid not in metrics_by_id:
            raise HTTPException(
                status_code=403,
                detail=f"La métrica confirmada {aid} no pertenece al análisis {analysis_id}.",
            )

    # Preparar mutaciones de métricas
    metric_updates: List[tuple[str, Dict[str, Any]]] = []
    if payload.metrics:
        for mp in payload.metrics:
            existing = metrics_by_id[mp.id]
            upd: Dict[str, Any] = {}
            next_eye = mp.eye if mp.eye is not None else existing.eye
            next_value_text = mp.value_text if mp.value_text is not None else existing.value_text
            next_unit = normalize_unit(mp.unit) if mp.unit is not None else existing.unit

            changed = (
                next_eye != existing.eye
                or next_value_text != existing.value_text
                or next_unit != existing.unit
            )
            if mp.laterality_mismatch is not None and mp.laterality_mismatch != existing.laterality_mismatch:
                upd["laterality_mismatch"] = mp.laterality_mismatch
                if not mp.laterality_mismatch:
                    upd["legible"] = True

            if changed:
                upd["eye"] = next_eye
                upd["value_text"] = next_value_text
                upd["value_numeric"] = parse_numeric_value(next_value_text)
                upd["unit"] = next_unit
                upd["source_origin"] = "human_corrected"
                upd["corrected_by"] = physician_id
                upd["corrected_at"] = now_iso
                if existing.original_ai_value_text is None:
                    upd["original_ai_value_text"] = existing.value_text
                if existing.original_ai_unit is None:
                    upd["original_ai_unit"] = existing.unit
                if existing.original_ai_eye is None:
                    upd["original_ai_eye"] = existing.eye

            if upd:
                metric_updates.append((mp.id, upd))

    # Re-validar lateralidad si el registro ya está verificado
    if current.status == "verificado":
        for m in current.metrics:
            pending_upd = dict(next((u for mid, u in metric_updates if mid == m.id), {}))
            effective_mismatch = pending_upd.get("laterality_mismatch", m.laterality_mismatch)
            if effective_mismatch and m.id not in ack_ids:
                raise HTTPException(
                    status_code=422,
                    detail="No se puede guardar un estudio verificado con alertas de lateralidad sin resolver o confirmar.",
                )
        if ack_ids:
            header_update["laterality_acknowledged_by"] = physician_id
            header_update["laterality_acknowledged_at"] = now_iso

    # Actualizar primero la cabecera con control optimista
    h_res = await asyncio.to_thread(
        lambda: sb.table("clinical_study_analyses")
        .update(header_update)
        .eq("id", analysis_id)
        .eq("updated_at", current.updated_at)
        .execute()
    )
    if not h_res.data:
        raise HTTPException(
            status_code=409,
            detail="El análisis fue modificado concurrentemente. Recargá antes de guardar.",
        )

    for metric_id, upd in metric_updates:
        await asyncio.to_thread(
            lambda mid=metric_id, u=upd: sb.table("clinical_study_metrics")
            .update(u)
            .eq("id", mid)
            .eq("analysis_id", analysis_id)
            .execute()
        )

    # Si cambió study_type, re-mapear metric_code en filas `ai` sin llamar al LLM
    if study_type_changed:
        updated_ids = {mid for mid, _ in metric_updates}
        for m in current.metrics:
            if m.source_origin == "ai" and m.id not in updated_ids:
                new_code, spec = normalize_metric_code(m.raw_name, new_study_type)
                remap_upd: Dict[str, Any] = {"metric_code": new_code}
                if m.unit is None and spec and spec.canonical_unit:
                    remap_upd["unit"] = spec.canonical_unit
                await asyncio.to_thread(
                    lambda mid=m.id, u=remap_upd: sb.table("clinical_study_metrics")
                    .update(u)
                    .eq("id", mid)
                    .eq("analysis_id", analysis_id)
                    .execute()
                )

    return await get_analysis_detail(analysis_id, supabase_client=sb)


async def delete_draft_analysis(
    analysis_id: str,
    supabase_client: Any = None,
) -> Dict[str, Any]:
    sb = supabase_client or _get_supabase()
    current = await get_analysis_detail(analysis_id, supabase_client=sb)
    if current.status != "no_verificado":
        raise HTTPException(
            status_code=409,
            detail="Solo se pueden descartar borradores en estado no_verificado.",
        )
    await asyncio.to_thread(
        lambda: sb.table("clinical_study_analyses")
        .delete()
        .eq("id", analysis_id)
        .eq("status", "no_verificado")
        .execute()
    )
    return {"deleted": True, "analysis_id": analysis_id}


async def verify_analysis(
    analysis_id: str,
    payload: ClinicalStudyVerifyRequest,
    physician_id: str,
    supabase_client: Any = None,
) -> ClinicalStudyAnalysisDetail:
    sb = supabase_client or _get_supabase()
    current = await get_analysis_detail(analysis_id, supabase_client=sb)
    metrics_ids = {m.id for m in current.metrics}
    ack_ids = list(payload.acknowledged_laterality_metric_ids or [])
    for aid in ack_ids:
        if aid not in metrics_ids:
            raise HTTPException(
                status_code=403,
                detail=f"La métrica confirmada {aid} no pertenece al análisis {analysis_id}.",
            )

    try:
        await asyncio.to_thread(
            lambda: sb.rpc(
                "verify_clinical_study_analysis",
                {
                    "p_analysis_id": analysis_id,
                    "p_physician_id": physician_id,
                    "p_expected_updated_at": payload.expected_updated_at,
                    "p_acknowledged_metric_ids": ack_ids,
                },
            ).execute()
        )
    except Exception as err:
        msg = str(err)
        if "NOT_FOUND" in msg:
            raise HTTPException(status_code=404, detail="Análisis no encontrado.")
        if "CONFLICT" in msg:
            raise HTTPException(
                status_code=409,
                detail="No se pudo aprobar porque el borrador cambió o ya no está vigente.",
            )
        if "UNPROCESSABLE" in msg:
            raise HTTPException(
                status_code=422,
                detail="Existen métricas con alerta de lateralidad sin resolver o confirmar.",
            )
        logger.exception(f"[ClinicalAI] Error verificando analysis_id={analysis_id}")
        raise HTTPException(status_code=500, detail="Error interno al aprobar el análisis.")

    return await get_analysis_detail(analysis_id, supabase_client=sb)


async def list_verified_metrics(
    paciente_id: str,
    *,
    study_type: Optional[str] = None,
    metric_codes: Optional[List[str]] = None,
    latest_only: bool = False,
    exclude_unmapped: bool = False,
    limit: int = 200,
    supabase_client: Any = None,
) -> List[VerifiedMetricItem]:
    sb = supabase_client or _get_supabase()
    safe_limit = max(1, min(int(limit or 200), 1000))

    def _query():
        q = (
            sb.table("v_verified_clinical_metrics")
            .select("*")
            .eq("paciente_id", paciente_id)
        )
        if study_type:
            q = q.eq("study_type", study_type)
        if metric_codes:
            q = q.in_("metric_code", metric_codes)
        if exclude_unmapped:
            q = q.neq("metric_code", "unmapped")
        return q.limit(safe_limit).execute()

    res = await asyncio.to_thread(_query)
    rows = res.data or []

    # Orden determinista: study_date DESC NULLS LAST, verified_at DESC
    def _sort_key(r: Dict[str, Any]):
        s_date = r.get("study_date") or ""
        v_at = r.get("verified_at") or ""
        return (1 if s_date else 0, s_date, v_at)

    rows.sort(key=_sort_key, reverse=True)

    if latest_only:
        latest_analysis_by_type: Dict[str, str] = {}
        filtered: List[Dict[str, Any]] = []
        for r in rows:
            st = r["study_type"]
            aid = str(r["analysis_id"])
            if st not in latest_analysis_by_type:
                latest_analysis_by_type[st] = aid
            if latest_analysis_by_type[st] == aid:
                filtered.append(r)
        rows = filtered

    return [
        VerifiedMetricItem(
            metric_id=str(r["metric_id"]),
            analysis_id=str(r["analysis_id"]),
            paciente_id=str(r["paciente_id"]),
            geclisa_as_id=int(r["geclisa_as_id"]),
            geclisa_am_id=int(r.get("geclisa_am_id") or 1),
            study_type=r["study_type"],
            study_date=r.get("study_date"),
            eye=r["eye"],
            metric_code=r["metric_code"],
            raw_name=r.get("raw_name") or "",
            value_numeric=r.get("value_numeric"),
            value_text=r.get("value_text") or "",
            unit=r.get("unit"),
            page=r.get("page"),
            source_origin=r.get("source_origin") or "ai",
            verified_by=str(r["verified_by"]) if r.get("verified_by") else None,
            verified_at=r.get("verified_at"),
        )
        for r in rows
    ]
