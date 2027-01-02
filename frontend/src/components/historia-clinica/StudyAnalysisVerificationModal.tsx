'use client'

import React, { useEffect, useMemo, useState } from 'react'
import {
  AlertTriangle,
  CheckCircle2,
  Eye,
  Loader2,
  Save,
  Trash2,
  X,
  XCircle,
} from 'lucide-react'
import {
  deleteStudyAnalysisDraft,
  getStudyAnalysisDetail,
  patchStudyAnalysis,
  verifyStudyAnalysis,
} from '@/lib/clinicalStudyAnalysesApi'
import type {
  ClinicalStudyAnalysisDetail,
  ClinicalStudyMetricItem,
  ClinicalStudyMetricPatch,
  PersistedStudyType,
} from '@/types/clinicalAi'

interface StudyAnalysisVerificationModalProps {
  analysisId: string | null
  onClose: () => void
  onChanged: () => void
  onOpenPdf?: (geclisaAsId: number) => void
}

const PERSISTED_STUDY_TYPE_OPTIONS: { value: PersistedStudyType; label: string }[] = [
  { value: 'biometry', label: 'Biometría óptica (IOL Master)' },
  { value: 'pentacam', label: 'Pentacam' },
  { value: 'oct', label: 'OCT' },
  { value: 'specular_microscopy', label: 'Microscopía especular' },
  { value: 'other', label: 'Otro' },
]

interface MetricDraft {
  value_text: string
  unit: string
}

export default function StudyAnalysisVerificationModal({
  analysisId,
  onClose,
  onChanged,
  onOpenPdf,
}: StudyAnalysisVerificationModalProps) {
  const [detail, setDetail] = useState<ClinicalStudyAnalysisDetail | null>(null)
  const [loading, setLoading] = useState(false)
  const [saving, setSaving] = useState(false)
  const [verifying, setVerifying] = useState(false)
  const [deleting, setDeleting] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [successMsg, setSuccessMsg] = useState<string | null>(null)

  const [studyType, setStudyType] = useState<PersistedStudyType>('other')
  const [studyDate, setStudyDate] = useState<string>('')
  const [conclusion, setConclusion] = useState<string>('')
  const [metricDrafts, setMetricDrafts] = useState<Record<string, MetricDraft>>({})
  const [ackedLateralityIds, setAckedLateralityIds] = useState<string[]>([])

  const hydrateFromDetail = (d: ClinicalStudyAnalysisDetail) => {
    setDetail(d)
    setStudyType(d.study_type)
    setStudyDate(d.study_date || '')
    setConclusion(d.conclusion_individual || '')
    const drafts: Record<string, MetricDraft> = {}
    for (const m of d.metrics) {
      drafts[m.id] = {
        value_text: m.value_text,
        unit: m.unit || '',
      }
    }
    setMetricDrafts(drafts)
    setAckedLateralityIds([])
  }

  useEffect(() => {
    if (!analysisId) {
      setDetail(null)
      return
    }
    let cancelled = false
    setLoading(true)
    setError(null)
    setSuccessMsg(null)
    getStudyAnalysisDetail(analysisId)
      .then(d => {
        if (!cancelled) hydrateFromDetail(d)
      })
      .catch(err => {
        if (!cancelled) setError(err?.message || 'No se pudo cargar el análisis.')
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [analysisId])

  const mismatchMetrics = useMemo(() => {
    return (detail?.metrics || []).filter(m => m.laterality_mismatch)
  }, [detail])

  const hasUnackedMismatch = useMemo(() => {
    return mismatchMetrics.some(m => !ackedLateralityIds.includes(m.id))
  }, [mismatchMetrics, ackedLateralityIds])

  const groupedRows = useMemo(() => {
    const metrics = detail?.metrics || []
    const odList = metrics.filter(m => m.eye === 'OD')
    const oiList = metrics.filter(m => m.eye === 'OI')
    const keys: string[] = []
    const odMap: Record<string, ClinicalStudyMetricItem[]> = {}
    const oiMap: Record<string, ClinicalStudyMetricItem[]> = {}

    const keyFor = (m: ClinicalStudyMetricItem) =>
      m.metric_code === 'unmapped' ? `unmapped::${m.raw_name.toLowerCase()}` : m.metric_code

    for (const m of odList) {
      const k = keyFor(m)
      if (!odMap[k]) {
        odMap[k] = []
        if (!keys.includes(k)) keys.push(k)
      }
      odMap[k].push(m)
    }
    for (const m of oiList) {
      const k = keyFor(m)
      if (!oiMap[k]) {
        oiMap[k] = []
        if (!keys.includes(k)) keys.push(k)
      }
      oiMap[k].push(m)
    }

    const rows: {
      rowKey: string
      label: string
      od?: ClinicalStudyMetricItem
      oi?: ClinicalStudyMetricItem
    }[] = []

    for (const k of keys) {
      const ods = odMap[k] || []
      const ois = oiMap[k] || []
      const maxLen = Math.max(ods.length, ois.length)
      for (let i = 0; i < maxLen; i++) {
        const od = ods[i]
        const oi = ois[i]
        const sample = od || oi
        const label =
          sample?.metric_code === 'unmapped'
            ? sample.raw_name
            : `${sample?.metric_code?.toUpperCase()} · ${sample?.raw_name}`
        rows.push({ rowKey: `${k}-${i}`, label, od, oi })
      }
    }
    return rows
  }, [detail])

  if (!analysisId) return null

  const toggleAck = (metricId: string) => {
    setAckedLateralityIds(prev =>
      prev.includes(metricId) ? prev.filter(id => id !== metricId) : [...prev, metricId]
    )
  }

  const buildMetricPatches = (): ClinicalStudyMetricPatch[] => {
    if (!detail) return []
    const patches: ClinicalStudyMetricPatch[] = []
    for (const m of detail.metrics) {
      const draft = metricDrafts[m.id]
      if (!draft) continue
      const nextUnit = draft.unit.trim()
      const prevUnit = (m.unit || '').trim()
      if (draft.value_text !== m.value_text || nextUnit !== prevUnit) {
        patches.push({
          id: m.id,
          value_text: draft.value_text,
          unit: nextUnit || undefined,
        })
      }
    }
    return patches
  }

  const handleSave = async () => {
    if (!detail) return
    setSaving(true)
    setError(null)
    setSuccessMsg(null)
    try {
      const updated = await patchStudyAnalysis(detail.id, {
        expected_updated_at: detail.updated_at,
        study_type: studyType,
        study_date: studyDate.trim() || null,
        study_date_provided: studyDate.trim() !== (detail.study_date || ''),
        conclusion_individual: conclusion,
        metrics: buildMetricPatches(),
        acknowledged_laterality_metric_ids: ackedLateralityIds,
      })
      hydrateFromDetail(updated)
      setSuccessMsg(
        updated.status === 'verificado'
          ? 'Cambios guardados en el registro verificado.'
          : 'Cambios guardados (sigue pendiente de verificación).'
      )
      onChanged()
    } catch (err: any) {
      setError(err?.message || 'Error guardando los cambios.')
    } finally {
      setSaving(false)
    }
  }

  const handleVerify = async () => {
    if (!detail) return
    setVerifying(true)
    setError(null)
    setSuccessMsg(null)
    try {
      let target = detail
      const metricPatches = buildMetricPatches()
      const headerChanged =
        studyType !== detail.study_type ||
        studyDate.trim() !== (detail.study_date || '') ||
        conclusion !== (detail.conclusion_individual || '')

      if (metricPatches.length > 0 || headerChanged) {
        target = await patchStudyAnalysis(detail.id, {
          expected_updated_at: detail.updated_at,
          study_type: studyType,
          study_date: studyDate.trim() || null,
          study_date_provided: studyDate.trim() !== (detail.study_date || ''),
          conclusion_individual: conclusion,
          metrics: metricPatches,
          acknowledged_laterality_metric_ids: ackedLateralityIds,
        })
      }

      const verified = await verifyStudyAnalysis(target.id, {
        expected_updated_at: target.updated_at,
        acknowledged_laterality_metric_ids: ackedLateralityIds,
      })
      hydrateFromDetail(verified)
      setSuccessMsg('Análisis aprobado y marcado como verificado.')
      onChanged()
    } catch (err: any) {
      setError(err?.message || 'Error al aprobar el análisis.')
    } finally {
      setVerifying(false)
    }
  }

  const handleDeleteDraft = async () => {
    if (!detail || detail.status !== 'no_verificado') return
    if (!confirm('¿Descartar este borrador de análisis IA?')) return
    setDeleting(true)
    setError(null)
    try {
      await deleteStudyAnalysisDraft(detail.id)
      onChanged()
      onClose()
    } catch (err: any) {
      setError(err?.message || 'No se pudo descartar el borrador.')
    } finally {
      setDeleting(false)
    }
  }

  const renderMetricCell = (m?: ClinicalStudyMetricItem) => {
    if (!m) {
      return <span className="text-[10px] text-[#9db0bc] italic">—</span>
    }
    const draft = metricDrafts[m.id] || { value_text: m.value_text, unit: m.unit || '' }
    const hasWarning = !m.legible || m.laterality_mismatch || m.out_of_range || m.metric_code === 'unmapped'
    return (
      <div
        className={`space-y-1 p-1.5 rounded border ${
          m.laterality_mismatch
            ? 'bg-red-50 border-red-200'
            : hasWarning
            ? 'bg-amber-50 border-amber-200'
            : 'bg-white border-[#eef3f6]'
        }`}
      >
        <div className="flex items-center gap-1">
          <input
            type="text"
            value={draft.value_text}
            onChange={e =>
              setMetricDrafts(prev => ({
                ...prev,
                [m.id]: { ...draft, value_text: e.target.value },
              }))
            }
            className="w-24 text-xs font-semibold border border-[#dde6ec] rounded px-1.5 py-0.5 bg-white focus:outline-none focus:border-[#0e7c86]"
          />
          <input
            type="text"
            value={draft.unit}
            placeholder="unid."
            onChange={e =>
              setMetricDrafts(prev => ({
                ...prev,
                [m.id]: { ...draft, unit: e.target.value },
              }))
            }
            className="w-16 text-[11px] border border-[#dde6ec] rounded px-1 py-0.5 bg-white focus:outline-none focus:border-[#0e7c86]"
          />
          <span className="text-[9px] text-[#728a99] ml-auto whitespace-nowrap">
            p.{m.page ?? 1}
          </span>
        </div>

        <div className="flex items-center gap-1.5 flex-wrap text-[9px]">
          {m.source_origin === 'human_corrected' && (
            <span
              className="px-1 py-0.5 rounded bg-sky-100 text-sky-800 font-bold"
              title={`Original IA: ${m.original_ai_value_text ?? '—'}${
                m.original_ai_unit ? ` ${m.original_ai_unit}` : ''
              }`}
            >
              Corregido
            </span>
          )}
          {m.metric_code === 'unmapped' && (
            <span className="px-1 py-0.5 rounded bg-gray-200 text-gray-700 font-semibold">
              Sin mapear
            </span>
          )}
          {m.out_of_range && (
            <span className="px-1 py-0.5 rounded bg-amber-200 text-amber-900 font-bold">
              Fuera de rango
            </span>
          )}
          {!m.legible && (
            <span className="px-1 py-0.5 rounded bg-red-100 text-red-700 font-bold">
              Revisar lectura
            </span>
          )}
          {m.laterality_mismatch && (
            <label className="inline-flex items-center gap-1 text-red-700 font-bold cursor-pointer">
              <input
                type="checkbox"
                checked={ackedLateralityIds.includes(m.id)}
                onChange={() => toggleAck(m.id)}
              />
              Confirmo lateralidad ({m.raw_laterality_label_detected || '?'})
            </label>
          )}
        </div>
      </div>
    )
  }

  return (
    <div className="fixed inset-0 z-[70] bg-black/60 backdrop-blur-xs flex items-center justify-center p-3">
      <div className="bg-white rounded-xl shadow-2xl border border-[#dde6ec] w-full max-w-4xl max-h-[90vh] flex flex-col overflow-hidden text-[#16323f]">
        <div className="px-4 py-3 border-b border-[#dde6ec] bg-[#f7fafb] flex items-center justify-between gap-2">
          <div className="flex items-center gap-2 min-w-0">
            <h3 className="text-sm font-black truncate">
              {detail ? `Estudio Geclisa #${detail.geclisa_as_id}` : 'Análisis de Estudio'}
            </h3>
            {detail && (
              <span
                className={`text-[10px] font-bold px-2 py-0.5 rounded-full ${
                  detail.status === 'verificado'
                    ? 'bg-[#e6f5ec] text-[#1a7f4b]'
                    : 'bg-amber-100 text-amber-900'
                }`}
              >
                {detail.status === 'verificado' ? 'Verificado' : 'IA · Sin verificar'}
              </span>
            )}
          </div>
          <div className="flex items-center gap-2">
            {detail && onOpenPdf && (
              <button
                type="button"
                onClick={() => onOpenPdf(detail.geclisa_as_id)}
                className="px-2.5 py-1 rounded-lg bg-[#e4f3f4] text-[#0e7c86] hover:bg-[#c3e2e4] text-xs font-bold flex items-center gap-1"
              >
                <Eye className="w-3.5 h-3.5" />
                Ver PDF
              </button>
            )}
            <button
              type="button"
              onClick={onClose}
              className="p-1 text-[#728a99] hover:text-[#16323f]"
              aria-label="Cerrar modal"
            >
              <X className="w-5 h-5" />
            </button>
          </div>
        </div>

        <div className="flex-1 overflow-y-auto p-4 space-y-4">
          {loading ? (
            <div className="py-12 flex items-center justify-center gap-2 text-xs text-[#728a99]">
              <Loader2 className="w-4 h-4 animate-spin text-[#0e7c86]" />
              Cargando análisis guardado...
            </div>
          ) : !detail ? (
            <div className="p-3 rounded-lg bg-red-50 border border-red-200 text-red-700 text-xs">
              {error || 'No se pudo cargar el análisis.'}
            </div>
          ) : (
            <>
              {error && (
                <div className="p-2.5 rounded-lg bg-red-50 border border-red-200 text-red-700 text-xs flex items-center gap-2">
                  <XCircle className="w-4 h-4 shrink-0" />
                  <span>{error}</span>
                </div>
              )}
              {successMsg && (
                <div className="p-2.5 rounded-lg bg-[#e6f5ec] border border-[#b7e1c6] text-[#1a7f4b] text-xs flex items-center gap-2">
                  <CheckCircle2 className="w-4 h-4 shrink-0" />
                  <span>{successMsg}</span>
                </div>
              )}

              <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                <div>
                  <label className="block text-[10px] font-bold uppercase text-[#728a99] mb-1">
                    Tipo de estudio
                  </label>
                  <select
                    value={studyType}
                    onChange={e => setStudyType(e.target.value as PersistedStudyType)}
                    className="w-full text-xs font-semibold border border-[#dde6ec] rounded-lg px-2.5 py-1.5 bg-white focus:outline-none focus:border-[#0e7c86]"
                  >
                    {PERSISTED_STUDY_TYPE_OPTIONS.map(opt => (
                      <option key={opt.value} value={opt.value}>
                        {opt.label}
                      </option>
                    ))}
                  </select>
                </div>
                <div>
                  <label className="block text-[10px] font-bold uppercase text-[#728a99] mb-1">
                    Fecha real del estudio
                  </label>
                  <input
                    type="date"
                    value={studyDate}
                    onChange={e => setStudyDate(e.target.value)}
                    className="w-full text-xs border border-[#dde6ec] rounded-lg px-2.5 py-1.5 bg-white focus:outline-none focus:border-[#0e7c86]"
                  />
                </div>
              </div>

              <div>
                <label className="block text-[10px] font-bold uppercase text-[#728a99] mb-1">
                  Conclusión individual del estudio
                </label>
                <textarea
                  rows={3}
                  value={conclusion}
                  onChange={e => setConclusion(e.target.value)}
                  className="w-full text-xs border border-[#dde6ec] rounded-lg p-2.5 focus:outline-none focus:border-[#0e7c86]"
                />
              </div>

              {detail.legibility_warnings.length > 0 && (
                <div className="p-2.5 rounded-lg bg-amber-50 border border-amber-200 text-amber-900 text-[11px] space-y-1">
                  {detail.legibility_warnings.map((w, i) => (
                    <div key={i} className="flex items-start gap-1.5">
                      <AlertTriangle className="w-3.5 h-3.5 shrink-0 mt-0.5" />
                      <span>{w}</span>
                    </div>
                  ))}
                </div>
              )}

              <div className="space-y-1.5">
                <h4 className="text-[11px] font-extrabold uppercase tracking-wide text-[#0e7c86]">
                  Indicadores extraídos (OD / OI)
                </h4>
                {groupedRows.length === 0 ? (
                  <div className="text-xs text-[#728a99] italic">Sin métricas registradas.</div>
                ) : (
                  <div className="overflow-x-auto border border-[#dde6ec] rounded-lg">
                    <table className="w-full text-xs border-collapse">
                      <thead>
                        <tr className="bg-[#f7fafb] border-b border-[#dde6ec] text-[10px] uppercase text-[#728a99]">
                          <th className="text-left px-2.5 py-1.5 font-bold">Indicador</th>
                          <th className="text-left px-2.5 py-1.5 font-bold">OD (Ojo Derecho)</th>
                          <th className="text-left px-2.5 py-1.5 font-bold">OI (Ojo Izquierdo)</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-[#eef3f6]">
                        {groupedRows.map(r => (
                          <tr key={r.rowKey} className="align-top">
                            <td className="px-2.5 py-1.5 font-semibold text-[#16323f] max-w-[200px]">
                              {r.label}
                            </td>
                            <td className="px-2.5 py-1.5">{renderMetricCell(r.od)}</td>
                            <td className="px-2.5 py-1.5">{renderMetricCell(r.oi)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </div>
            </>
          )}
        </div>

        {detail && (
          <div className="px-4 py-3 border-t border-[#dde6ec] bg-[#f7fafb] flex items-center justify-between gap-2 flex-wrap">
            <div>
              {detail.status === 'no_verificado' && (
                <button
                  type="button"
                  disabled={deleting}
                  onClick={() => void handleDeleteDraft()}
                  className="px-3 py-1.5 rounded-lg border border-red-200 bg-white hover:bg-red-50 text-red-700 text-xs font-bold flex items-center gap-1.5 disabled:opacity-50"
                >
                  <Trash2 className="w-3.5 h-3.5" />
                  Descartar borrador
                </button>
              )}
            </div>
            <div className="flex items-center gap-2">
              <button
                type="button"
                disabled={saving || verifying || (detail.status === 'verificado' && hasUnackedMismatch)}
                onClick={() => void handleSave()}
                className="px-3 py-1.5 rounded-lg bg-[#0e7c86] hover:bg-[#0b666e] text-white text-xs font-bold flex items-center gap-1.5 disabled:opacity-50"
              >
                {saving ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Save className="w-3.5 h-3.5" />}
                Guardar cambios
              </button>
              {detail.status === 'no_verificado' && (
                <button
                  type="button"
                  disabled={verifying || saving || hasUnackedMismatch}
                  onClick={() => void handleVerify()}
                  className="px-3 py-1.5 rounded-lg bg-[#1a7f4b] hover:bg-[#15693d] text-white text-xs font-bold flex items-center gap-1.5 disabled:opacity-50"
                >
                  {verifying ? (
                    <Loader2 className="w-3.5 h-3.5 animate-spin" />
                  ) : (
                    <CheckCircle2 className="w-3.5 h-3.5" />
                  )}
                  Aprobar y verificar
                </button>
              )}
            </div>
          </div>
        )}
      </div>
    </div>
  )
}
