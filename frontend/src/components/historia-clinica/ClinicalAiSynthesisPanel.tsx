'use client'

import React, { useEffect, useMemo, useState } from 'react'
import {
  AlertTriangle,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Loader2,
  Sparkles,
  XCircle,
} from 'lucide-react'
import type {
  ClinicalAiJobProgress,
  ClinicalAiStatus,
  ClinicalAnalysisResponse,
} from '@/types/clinicalAi'

interface ClinicalAiSynthesisPanelProps {
  status: ClinicalAiStatus
  progress: ClinicalAiJobProgress | null
  data: ClinicalAnalysisResponse | null
  error: string | null
  onCancel: () => void
  canApplyDraft: boolean
  applyDisabledReason?: string
  onApplyDraftToConsulta?: (draft: { evolution: string; conclusions: string }) => void
}

export default function ClinicalAiSynthesisPanel({
  status,
  progress,
  data,
  error,
  onCancel,
  canApplyDraft,
  applyDisabledReason,
  onApplyDraftToConsulta,
}: ClinicalAiSynthesisPanelProps) {
  const [expanded, setExpanded] = useState(true)
  const [draftEvolution, setDraftEvolution] = useState('')
  const [draftConclusions, setDraftConclusions] = useState('')
  const [acknowledgedWarnings, setAcknowledgedWarnings] = useState(false)

  useEffect(() => {
    if (data) {
      setDraftEvolution(data.draft_evolution || '')
      setDraftConclusions(data.draft_conclusions || '')
      setAcknowledgedWarnings(false)
      setExpanded(true)
    }
  }, [data])

  const requiresAcknowledge = useMemo(() => {
    if (!data) return false
    if (data.degraded_fallback) return true
    if (data.failed_studies.length > 0) return true
    if (Boolean(data.reasoning_error)) return true
    return data.extracted_studies.some(
      s =>
        s.legibility_warnings.length > 0 ||
        s.od.status === 'ilegible' ||
        s.oi.status === 'ilegible' ||
        s.od.metrics.some(m => m.laterality_mismatch || !m.legible) ||
        s.oi.metrics.some(m => m.laterality_mismatch || !m.legible)
    )
  }, [data])

  if (status === 'idle' && !data && !error) {
    return null
  }

  const applyReady =
    canApplyDraft &&
    Boolean(onApplyDraftToConsulta) &&
    status === 'success' &&
    (!requiresAcknowledge || acknowledgedWarnings) &&
    (draftEvolution.trim().length > 0 || draftConclusions.trim().length > 0)

  return (
    <div className="bg-white border border-[#cfe3e5] rounded-xl shadow-sm overflow-hidden text-xs">
      <div className="px-3.5 py-2.5 bg-[#eef7f8] flex items-center justify-between gap-2">
        <button
          type="button"
          onClick={() => setExpanded(prev => !prev)}
          className="flex items-center gap-2 text-left min-w-0 flex-1"
        >
          {status === 'loading' ? (
            <Loader2 className="w-4 h-4 text-[#0e7c86] animate-spin shrink-0" />
          ) : (
            <Sparkles className="w-4 h-4 text-[#0e7c86] shrink-0" />
          )}
          <div className="min-w-0">
            <div className="text-xs font-extrabold text-[#16323f] truncate">
              Síntesis Clínica IA (Etapa 2)
              {data && (
                <span className="ml-1.5 text-[10px] font-semibold text-[#0e7c86]">
                  · {data.extracted_studies.length} estudio(s)
                </span>
              )}
            </div>
            {status === 'loading' && progress?.message && (
              <div className="text-[10px] text-[#0e7c86] font-semibold truncate">
                {progress.message}
              </div>
            )}
          </div>
          {expanded ? (
            <ChevronUp className="w-4 h-4 text-[#728a99] ml-auto shrink-0" />
          ) : (
            <ChevronDown className="w-4 h-4 text-[#728a99] ml-auto shrink-0" />
          )}
        </button>

        {status === 'loading' && (
          <button
            type="button"
            onClick={onCancel}
            className="text-[10px] font-bold text-red-600 hover:underline shrink-0"
          >
            Cancelar
          </button>
        )}
      </div>

      {expanded && (
        <div className="p-3.5 space-y-3">
          {status === 'error' && error && (
            <div className="p-2.5 rounded-lg bg-red-50 border border-red-200 text-red-700 text-xs flex items-center gap-2">
              <XCircle className="w-4 h-4 shrink-0" />
              <span>{error}</span>
            </div>
          )}

          {data && (
            <>
              <div className="flex items-center justify-between gap-2">
                <span className="text-[10px] text-[#728a99]">
                  Los indicadores individuales por estudio (OD/OI) se abren desde la tarjeta de cada archivo.
                </span>
                {data.degraded_fallback && (
                  <span className="text-[9px] font-bold bg-amber-100 text-amber-800 px-2 py-0.5 rounded whitespace-nowrap">
                    Fallback ({data.model_used_reasoning})
                  </span>
                )}
              </div>

              {data.failed_studies.length > 0 && (
                <div className="p-2 rounded bg-red-50 border border-red-200 text-[10px] text-red-700 space-y-0.5">
                  {data.failed_studies.map(f => (
                    <div key={`${f.as_id}-${f.am_id}`}>
                      Estudio #{f.as_id} falló en etapa <b>{f.stage}</b>: {f.reason}
                    </div>
                  ))}
                </div>
              )}

              {data.reasoning_error && (
                <div className="p-2 rounded bg-amber-50 border border-amber-200 text-[11px] text-amber-900">
                  {data.reasoning_error}
                </div>
              )}

              {data.differential_diagnoses.length > 0 && (
                <div className="space-y-1">
                  <div className="text-[10px] font-bold uppercase text-[#728a99]">
                    Diagnósticos diferenciales sugeridos
                  </div>
                  <ul className="space-y-1">
                    {data.differential_diagnoses.map((d, idx) => (
                      <li
                        key={idx}
                        className="text-[11px] bg-[#f7fafb] border border-[#dde6ec] rounded px-2 py-1"
                      >
                        <span className="font-bold text-[#16323f]">{d.diagnosis}</span>{' '}
                        <span className="text-[10px] text-[#0e7c86]">({d.confidence})</span>
                        {d.supporting_evidence.length > 0 && (
                          <div className="text-[10px] text-[#728a99]">
                            Evidencia: {d.supporting_evidence.join('; ')}
                          </div>
                        )}
                      </li>
                    ))}
                  </ul>
                </div>
              )}

              {data.therapeutic_approaches.length > 0 && (
                <div className="space-y-1">
                  <div className="text-[10px] font-bold uppercase text-[#728a99]">
                    Conductas sugeridas
                  </div>
                  <ul className="space-y-1">
                    {data.therapeutic_approaches.map((t, idx) => (
                      <li
                        key={idx}
                        className="text-[11px] bg-[#f7fafb] border border-[#dde6ec] rounded px-2 py-1"
                      >
                        <span className="font-bold text-[#16323f]">{t.action}:</span> {t.rationale}
                      </li>
                    ))}
                  </ul>
                </div>
              )}

              <div className="space-y-1.5">
                <label className="block text-[10px] font-bold text-[#16323f]">
                  Borrador de evolución
                </label>
                <textarea
                  rows={3}
                  value={draftEvolution}
                  onChange={e => setDraftEvolution(e.target.value)}
                  className="w-full text-xs border border-[#dde6ec] rounded-lg p-2 focus:outline-none focus:border-[#0e7c86]"
                />
                <label className="block text-[10px] font-bold text-[#16323f]">
                  Borrador de conclusiones
                </label>
                <textarea
                  rows={2}
                  value={draftConclusions}
                  onChange={e => setDraftConclusions(e.target.value)}
                  className="w-full text-xs border border-[#dde6ec] rounded-lg p-2 focus:outline-none focus:border-[#0e7c86]"
                />
              </div>

              {requiresAcknowledge && (
                <label className="flex items-start gap-2 p-2 rounded bg-amber-50 border border-amber-200 text-[11px] text-amber-900 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={acknowledgedWarnings}
                    onChange={e => setAcknowledgedWarnings(e.target.checked)}
                    className="mt-0.5 rounded border-amber-400"
                  />
                  <span>
                    <AlertTriangle className="w-3 h-3 inline mr-1 -mt-0.5" />
                    Verifiqué las advertencias de legibilidad, lateralidad o análisis parcial contra los PDFs originales.
                  </span>
                </label>
              )}

              <div className="flex items-center justify-end gap-2">
                {!canApplyDraft && applyDisabledReason && (
                  <span className="text-[10px] text-[#728a99] mr-auto">
                    {applyDisabledReason}
                  </span>
                )}
                <button
                  type="button"
                  disabled={!applyReady}
                  onClick={() =>
                    onApplyDraftToConsulta?.({
                      evolution: draftEvolution.trim(),
                      conclusions: draftConclusions.trim(),
                    })
                  }
                  className="px-3 py-1.5 rounded-lg bg-[#1a7f4b] text-white font-bold text-xs hover:bg-[#15693d] disabled:opacity-40 flex items-center gap-1.5"
                >
                  <CheckCircle2 className="w-3.5 h-3.5" />
                  Aplicar borrador a la consulta
                </button>
              </div>
            </>
          )}
        </div>
      )}
    </div>
  )
}
