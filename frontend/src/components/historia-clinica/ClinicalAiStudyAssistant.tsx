'use client'

import React, { useEffect, useMemo, useRef, useState } from 'react'
import {
  AlertTriangle,
  CheckCircle2,
  Loader2,
  Sparkles,
  XCircle,
} from 'lucide-react'
import { useClinicalAiAnalysis } from '@/hooks/useClinicalAiAnalysis'
import type { ClinicalStudyAnalysisSummary, EyeFindings, StudyType } from '@/types/clinicalAi'

export interface GeclisaStudyOption {
  as_id: number
  titulo: string
  fecha: string
  clase?: string
  formato?: string
}

interface ClinicalAiStudyAssistantProps {
  pacienteId: string
  pacienteNombre?: string
  consultaId?: string | null
  archivos: GeclisaStudyOption[]
  analysesByAsId?: Record<number, ClinicalStudyAnalysisSummary>
  onAnalysesUpdated?: () => void
  onApplyDraftToConsulta?: (draft: { evolution: string; conclusions: string }) => void
}

const STUDY_TYPE_OPTIONS: { value: StudyType; label: string }[] = [
  { value: 'auto', label: 'Auto-detectar' },
  { value: 'biometry', label: 'Biometría óptica (IOL Master)' },
  { value: 'pentacam', label: 'Pentacam' },
  { value: 'oct', label: 'OCT' },
  { value: 'specular_microscopy', label: 'Microscopía especular' },
  { value: 'other', label: 'Otro' },
]

function EyePanel({ label, findings }: { label: 'OD' | 'OI'; findings: EyeFindings }) {
  return (
    <div className="rounded-lg border border-[#dde6ec] bg-[#f7fafb] p-2.5 space-y-1.5">
      <div className="flex items-center justify-between">
        <span className="text-[11px] font-extrabold text-[#16323f]">{label}</span>
        <span
          className={`text-[10px] font-bold px-2 py-0.5 rounded ${
            findings.status === 'ok'
              ? 'bg-[#e6f5ec] text-[#1a7f4b]'
              : findings.status === 'ilegible'
              ? 'bg-red-100 text-red-700'
              : 'bg-gray-200 text-gray-700'
          }`}
        >
          {findings.status === 'ok'
            ? 'OK'
            : findings.status === 'ilegible'
            ? 'Ilegible'
            : 'No informado'}
        </span>
      </div>
      {findings.metrics.length === 0 ? (
        <div className="text-[10px] text-[#728a99] italic">Sin métricas extraídas.</div>
      ) : (
        <ul className="space-y-1">
          {findings.metrics.map((m, idx) => (
            <li
              key={`${m.name}-${idx}`}
              className={`text-[11px] flex items-start justify-between gap-2 rounded px-1.5 py-0.5 ${
                m.laterality_mismatch || !m.legible
                  ? 'bg-amber-50 border border-amber-200 text-amber-900'
                  : 'text-[#16323f]'
              }`}
            >
              <div>
                <span className="font-semibold">{m.name}:</span>{' '}
                <span>
                  {m.value}
                  {m.unit ? ` ${m.unit}` : ''}
                </span>
                {m.laterality_mismatch && (
                  <span className="ml-1 text-[9px] font-bold text-red-700">
                    (revisar lateralidad)
                  </span>
                )}
              </div>
              <span className="text-[9px] text-[#728a99] whitespace-nowrap">
                p.{m.page}
                {m.raw_laterality_label_detected ? ` · ${m.raw_laterality_label_detected}` : ''}
              </span>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

export default function ClinicalAiStudyAssistant({
  pacienteId,
  pacienteNombre,
  consultaId,
  archivos,
  analysesByAsId,
  onAnalysesUpdated,
  onApplyDraftToConsulta,
}: ClinicalAiStudyAssistantProps) {
  const isEnabled = process.env.NEXT_PUBLIC_CLINICAL_AI_ENABLED === 'true'
  const { jobId, status, progress, data, error, analyze, cancel } = useClinicalAiAnalysis(
    pacienteId,
    consultaId,
    pacienteNombre
  )
  const notifiedJobIdsRef = useRef<Set<string>>(new Set())

  const [selectedIds, setSelectedIds] = useState<number[]>([])
  const [studyTypes, setStudyTypes] = useState<Record<number, StudyType>>({})
  const [consultaNotes, setConsultaNotes] = useState('')
  const [draftEvolution, setDraftEvolution] = useState('')
  const [draftConclusions, setDraftConclusions] = useState('')
  const [acknowledgedWarnings, setAcknowledgedWarnings] = useState(false)

  useEffect(() => {
    setSelectedIds([])
    setDraftEvolution('')
    setDraftConclusions('')
    setAcknowledgedWarnings(false)
  }, [pacienteId])

  useEffect(() => {
    if (status === 'success' && jobId && !notifiedJobIdsRef.current.has(jobId)) {
      notifiedJobIdsRef.current.add(jobId)
      onAnalysesUpdated?.()
    }
  }, [status, jobId, onAnalysesUpdated])

  useEffect(() => {
    if (data) {
      setDraftEvolution(data.draft_evolution || '')
      setDraftConclusions(data.draft_conclusions || '')
      setAcknowledgedWarnings(false)
      const analyzedIds = Array.from(
        new Set([
          ...data.extracted_studies.map(s => s.as_id),
          ...data.failed_studies.map(f => f.as_id),
        ])
      )
      if (analyzedIds.length > 0) {
        setSelectedIds(analyzedIds)
      }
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

  if (!isEnabled) {
    return null
  }

  const toggleStudy = (asId: number) => {
    setSelectedIds(prev => {
      if (prev.includes(asId)) return prev.filter(id => id !== asId)
      if (prev.length >= 4) return prev
      return [...prev, asId]
    })
  }

  const handleAnalyze = async () => {
    if (selectedIds.length === 0) return
    const correctedDrafts = selectedIds.filter(id => {
      const s = analysesByAsId?.[id]
      return s && s.status === 'no_verificado' && s.has_human_corrections
    })
    if (correctedDrafts.length > 0) {
      const ok = window.confirm(
        `El estudio #${correctedDrafts.join(', #')} tiene correcciones manuales en un borrador sin verificar. Re-analizar reemplazará ese borrador. ¿Deseás continuar?`
      )
      if (!ok) return
    }
    await analyze({
      paciente_id: pacienteId,
      studies: selectedIds.map(asId => ({
        as_id: asId,
        am_id: 1,
        study_type: studyTypes[asId] || 'auto',
      })),
      consulta_notes: consultaNotes.trim() || undefined,
    })
  }

  const canApplyDraft =
    Boolean(onApplyDraftToConsulta) &&
    status === 'success' &&
    (!requiresAcknowledge || acknowledgedWarnings) &&
    (draftEvolution.trim().length > 0 || draftConclusions.trim().length > 0)

  const pdfArchivos = archivos.filter(a => {
    const fmt = (a.formato || '').toLowerCase()
    const tit = (a.titulo || '').toLowerCase()
    return !fmt || fmt.includes('pdf') || tit.endsWith('.pdf')
  })

  return (
    <div className="bg-white border border-[#cfe3e5] rounded-xl p-3.5 space-y-3 shadow-sm">
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Sparkles className="w-4 h-4 text-[#0e7c86]" />
          <div>
            <h4 className="text-xs font-extrabold text-[#16323f]">
              Asistente IA de Estudios Oftalmológicos (Beta)
            </h4>
            <p className="text-[10px] text-[#728a99]">
              Seleccione hasta 4 PDFs (máx. 50 MB / 50 págs c/u). Puede cerrar el modal mientras procesa.
            </p>
            {status === 'loading' && progress?.message && (
              <p className="text-[10px] font-semibold text-[#0e7c86] mt-0.5">
                {progress.message}
              </p>
            )}
          </div>
        </div>
        {status === 'loading' && (
          <button
            type="button"
            onClick={cancel}
            className="text-[10px] font-bold text-red-600 hover:underline"
          >
            Cancelar
          </button>
        )}
      </div>

      {/* Selector de PDFs */}
      <div className="space-y-1.5 max-h-40 overflow-y-auto pr-1">
        {pdfArchivos.length === 0 ? (
          <div className="text-[11px] text-[#728a99] italic">
            No hay PDFs disponibles en Geclisa para analizar.
          </div>
        ) : (
          pdfArchivos.map(arch => {
            const checked = selectedIds.includes(arch.as_id)
            return (
              <div
                key={arch.as_id}
                className={`flex items-center justify-between gap-2 rounded-lg border px-2.5 py-1.5 text-xs ${
                  checked ? 'border-[#0e7c86] bg-[#eef7f8]' : 'border-[#dde6ec] bg-white'
                }`}
              >
                <label className="flex items-center gap-2 flex-1 min-w-0 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={checked}
                    disabled={!checked && selectedIds.length >= 4}
                    onChange={() => toggleStudy(arch.as_id)}
                    className="rounded border-gray-300 text-[#0e7c86]"
                  />
                  <span className="truncate font-semibold text-[#16323f]">{arch.titulo}</span>
                  <span className="text-[10px] text-[#728a99] whitespace-nowrap">{arch.fecha}</span>
                </label>
                {checked && (
                  <select
                    value={studyTypes[arch.as_id] || 'auto'}
                    onChange={e =>
                      setStudyTypes(prev => ({ ...prev, [arch.as_id]: e.target.value as StudyType }))
                    }
                    className="text-[10px] border border-[#cfe3e5] rounded px-1.5 py-0.5 bg-white text-[#16323f]"
                  >
                    {STUDY_TYPE_OPTIONS.map(opt => (
                      <option key={opt.value} value={opt.value}>
                        {opt.label}
                      </option>
                    ))}
                  </select>
                )}
              </div>
            )
          })
        )}
      </div>

      <div className="flex flex-col sm:flex-row gap-2">
        <input
          type="text"
          value={consultaNotes}
          onChange={e => setConsultaNotes(e.target.value)}
          placeholder="Nota breve clínica sin datos personales (ej. control miopía, evaluación preop)..."
          className="flex-1 text-xs border border-[#dde6ec] rounded-lg px-2.5 py-1.5 focus:outline-none focus:border-[#0e7c86]"
        />
        <button
          type="button"
          onClick={handleAnalyze}
          disabled={selectedIds.length === 0 || status === 'loading'}
          className="px-3 py-1.5 rounded-lg bg-[#0e7c86] text-white font-bold text-xs hover:bg-[#0b666e] disabled:opacity-50 flex items-center justify-center gap-1.5 whitespace-nowrap"
        >
          {status === 'loading' ? (
            <>
              <Loader2 className="w-3.5 h-3.5 animate-spin" />
              Analizando...
            </>
          ) : (
            <>
              <Sparkles className="w-3.5 h-3.5" />
              Analizar con IA ({selectedIds.length})
            </>
          )}
        </button>
      </div>

      {status === 'error' && error && (
        <div className="p-2.5 rounded-lg bg-red-50 border border-red-200 text-red-700 text-xs flex items-center gap-2">
          <XCircle className="w-4 h-4 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {data && (
        <div className="space-y-3 pt-2 border-t border-[#eef3f6]">
          {/* Panel 1: Datos extraídos verificables (OD / OI) */}
          <div className="space-y-2">
            <h5 className="text-[11px] font-extrabold uppercase tracking-wide text-[#0e7c86]">
              1. Datos extraídos verificables (OD / OI)
            </h5>
            {data.extracted_studies.map(st => (
              <div key={`${st.as_id}-${st.am_id}`} className="space-y-1.5">
                <div className="text-[11px] font-bold text-[#16323f]">
                  Estudio #{st.as_id} ({st.study_type})
                </div>
                <div className="grid grid-cols-1 md:grid-cols-2 gap-2">
                  <EyePanel label="OD" findings={st.od} />
                  <EyePanel label="OI" findings={st.oi} />
                </div>
                {st.legibility_warnings.length > 0 && (
                  <div className="p-2 rounded bg-amber-50 border border-amber-200 text-[10px] text-amber-900 space-y-0.5">
                    {st.legibility_warnings.map((w, i) => (
                      <div key={i} className="flex items-start gap-1">
                        <AlertTriangle className="w-3 h-3 mt-0.5 shrink-0" />
                        <span>{w}</span>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            ))}

            {data.failed_studies.length > 0 && (
              <div className="p-2 rounded bg-red-50 border border-red-200 text-[10px] text-red-700 space-y-0.5">
                {data.failed_studies.map(f => (
                  <div key={`${f.as_id}-${f.am_id}`}>
                    Estudio #{f.as_id} falló en etapa <b>{f.stage}</b>: {f.reason}
                  </div>
                ))}
              </div>
            )}
          </div>

          {/* Panel 2: Diagnósticos diferenciales, conductas y borrador editable */}
          <div className="space-y-2">
            <div className="flex items-center justify-between">
              <h5 className="text-[11px] font-extrabold uppercase tracking-wide text-[#0e7c86]">
                2. Sugerencias clínicas y borrador editable
              </h5>
              {data.degraded_fallback && (
                <span className="text-[9px] font-bold bg-amber-100 text-amber-800 px-2 py-0.5 rounded">
                  Fallback rápido ({data.model_used_reasoning})
                </span>
              )}
            </div>

            {data.reasoning_error && (
              <div className="p-2 rounded bg-amber-50 border border-amber-200 text-[11px] text-amber-900">
                {data.reasoning_error}
              </div>
            )}

            {data.differential_diagnoses.length > 0 && (
              <div className="space-y-1">
                <div className="text-[10px] font-bold text-[#728a99]">Diagnósticos diferenciales sugeridos:</div>
                <ul className="space-y-1">
                  {data.differential_diagnoses.map((d, idx) => (
                    <li key={idx} className="text-[11px] bg-[#f7fafb] border border-[#dde6ec] rounded px-2 py-1">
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
                <div className="text-[10px] font-bold text-[#728a99]">Conductas sugeridas:</div>
                <ul className="space-y-1">
                  {data.therapeutic_approaches.map((t, idx) => (
                    <li key={idx} className="text-[11px] bg-[#f7fafb] border border-[#dde6ec] rounded px-2 py-1">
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
                  Verifiqué las advertencias de legibilidad, lateralidad o análisis parcial contra los PDFs originales.
                </span>
              </label>
            )}

            {onApplyDraftToConsulta && (
              <div className="flex justify-end">
                <button
                  type="button"
                  disabled={!canApplyDraft}
                  onClick={() =>
                    onApplyDraftToConsulta({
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
            )}
          </div>
        </div>
      )}
    </div>
  )
}
