'use client'

import React, { useEffect, useState } from 'react'
import { AlertTriangle, Loader2, Sparkles, X } from 'lucide-react'
import type { ClinicalStudyAnalysisSummary, StudyRef, StudyType } from '@/types/clinicalAi'
import { STUDY_TYPE_OPTIONS, type GeclisaStudyOption } from './studyMergeUtils'

const QUICK_CHIPS = [
  'Comparar evolución',
  'Evaluar aptitud preoperatoria',
  'Buscar signos de alarma',
]

interface ClinicalAiLaunchModalProps {
  isOpen: boolean
  studies: GeclisaStudyOption[]
  analysesByAsId: Record<number, ClinicalStudyAnalysisSummary>
  submitting?: boolean
  onClose: () => void
  onLaunch: (studies: StudyRef[], consultaNotes?: string) => Promise<void>
}

export default function ClinicalAiLaunchModal({
  isOpen,
  studies,
  analysesByAsId,
  submitting = false,
  onClose,
  onLaunch,
}: ClinicalAiLaunchModalProps) {
  const [studyTypes, setStudyTypes] = useState<Record<number, StudyType>>({})
  const [consultaNotes, setConsultaNotes] = useState('')
  const [confirmOverwrite, setConfirmOverwrite] = useState(false)

  useEffect(() => {
    if (!isOpen) return
    setConfirmOverwrite(false)
    setStudyTypes(prev => {
      const next: Record<number, StudyType> = {}
      for (const s of studies) {
        next[s.as_id] = prev[s.as_id] || 'auto'
      }
      return next
    })
  }, [isOpen, studies])

  if (!isOpen || studies.length === 0) return null

  const correctedDrafts = studies.filter(s => {
    const summary = analysesByAsId[s.as_id]
    return summary && summary.status === 'no_verificado' && summary.has_human_corrections
  })

  const verifiedStudies = studies.filter(s => {
    const summary = analysesByAsId[s.as_id]
    return summary && summary.status === 'verificado'
  })

  const handleChipClick = (chip: string) => {
    setConsultaNotes(prev => {
      const trimmed = prev.trim()
      if (!trimmed) return chip
      if (trimmed.toLowerCase().includes(chip.toLowerCase())) return prev
      return `${trimmed}. ${chip}`.slice(0, 1000)
    })
  }

  const handleConfirm = async () => {
    if (correctedDrafts.length > 0 && !confirmOverwrite) return
    const refs: StudyRef[] = studies.map(s => ({
      as_id: s.as_id,
      am_id: s.am_id || 1,
      study_type: studyTypes[s.as_id] || 'auto',
    }))
    await onLaunch(refs, consultaNotes.trim() || undefined)
    setConsultaNotes('')
    onClose()
  }

  return (
    <div className="fixed inset-0 z-[75] bg-black/60 backdrop-blur-xs flex items-center justify-center p-3">
      <div className="bg-white rounded-xl shadow-2xl border border-[#cfe3e5] w-full max-w-lg overflow-hidden text-[#16323f]">
        <div className="px-4 py-3 border-b border-[#dde6ec] bg-[#eef7f8] flex items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Sparkles className="w-4 h-4 text-[#0e7c86]" />
            <h3 className="text-sm font-black">
              {studies.length === 1
                ? 'Analizar estudio con IA'
                : `Analizar ${studies.length} estudios con IA`}
            </h3>
          </div>
          <button
            type="button"
            onClick={onClose}
            disabled={submitting}
            className="p-1 text-[#728a99] hover:text-[#16323f]"
            aria-label="Cerrar modal"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <div className="p-4 space-y-3 text-xs">
          <div className="space-y-1.5 max-h-44 overflow-y-auto pr-1">
            {studies.map(s => (
              <div
                key={s.as_id}
                className="flex items-center justify-between gap-2 rounded-lg border border-[#dde6ec] bg-[#f7fafb] px-2.5 py-2"
              >
                <div className="min-w-0 flex-1">
                  <div className="font-bold truncate">{s.titulo}</div>
                  <div className="text-[10px] text-[#728a99]">
                    #{s.as_id} · {s.fecha || 'Sin fecha'}
                  </div>
                </div>
                <select
                  value={studyTypes[s.as_id] || 'auto'}
                  onChange={e =>
                    setStudyTypes(prev => ({ ...prev, [s.as_id]: e.target.value as StudyType }))
                  }
                  className="text-[11px] border border-[#cfe3e5] rounded px-2 py-1 bg-white text-[#16323f] font-semibold"
                >
                  {STUDY_TYPE_OPTIONS.map(opt => (
                    <option key={opt.value} value={opt.value}>
                      {opt.label}
                    </option>
                  ))}
                </select>
              </div>
            ))}
          </div>

          <div className="space-y-1.5">
            <label className="block text-[11px] font-bold text-[#16323f]">
              Nota clínica o indicación previa <span className="font-normal text-[#728a99]">(opcional)</span>
            </label>
            <div className="flex items-center gap-1.5 flex-wrap">
              {QUICK_CHIPS.map(chip => (
                <button
                  key={chip}
                  type="button"
                  onClick={() => handleChipClick(chip)}
                  className="px-2 py-0.5 rounded-full border border-[#cfe3e5] bg-[#eef7f8] hover:bg-[#dceef0] text-[#0e7c86] text-[10px] font-bold transition-colors"
                >
                  + {chip}
                </button>
              ))}
            </div>
            <textarea
              rows={3}
              maxLength={1000}
              value={consultaNotes}
              onChange={e => setConsultaNotes(e.target.value)}
              placeholder="Opcional. Si lo dejás vacío, la IA genera el análisis estándar. No incluyas DNI, nombre ni teléfono."
              className="w-full text-xs border border-[#dde6ec] rounded-lg p-2 focus:outline-none focus:border-[#0e7c86]"
            />
            <div className="text-[10px] text-[#728a99] flex justify-between">
              <span>No incluir datos personales identificatorios.</span>
              <span>{consultaNotes.length}/1000</span>
            </div>
          </div>

          {verifiedStudies.length > 0 && (
            <div className="p-2.5 rounded-lg bg-[#e6f5ec] border border-[#b7e1c6] text-[#1a7f4b] text-[11px] flex items-start gap-2">
              <AlertTriangle className="w-3.5 h-3.5 shrink-0 mt-0.5" />
              <span>
                {verifiedStudies.length === 1 ? 'El estudio seleccionado ya está' : 'Algunos estudios ya están'}{' '}
                <b>verificados</b>. El re-análisis creará un <b>nuevo borrador paralelo</b> sin modificar el registro aprobado.
              </span>
            </div>
          )}

          {correctedDrafts.length > 0 && (
            <label className="p-2.5 rounded-lg bg-amber-50 border border-amber-300 text-amber-900 text-[11px] flex items-start gap-2 cursor-pointer">
              <input
                type="checkbox"
                checked={confirmOverwrite}
                onChange={e => setConfirmOverwrite(e.target.checked)}
                className="mt-0.5"
              />
              <span>
                El estudio #{correctedDrafts.map(s => s.as_id).join(', #')} tiene correcciones manuales en un borrador sin verificar. Confirmo que re-analizar reemplazará ese borrador.
              </span>
            </label>
          )}
        </div>

        <div className="px-4 py-3 border-t border-[#dde6ec] bg-[#f7fafb] flex items-center justify-end gap-2">
          <button
            type="button"
            onClick={onClose}
            disabled={submitting}
            className="px-3 py-1.5 rounded-lg border border-[#dde6ec] bg-white hover:bg-gray-50 text-xs font-bold text-[#4d6675]"
          >
            Cancelar
          </button>
          <button
            type="button"
            disabled={submitting || (correctedDrafts.length > 0 && !confirmOverwrite)}
            onClick={() => void handleConfirm()}
            className="px-3.5 py-1.5 rounded-lg bg-[#0e7c86] hover:bg-[#0b666e] text-white text-xs font-bold flex items-center gap-1.5 disabled:opacity-50"
          >
            {submitting ? (
              <>
                <Loader2 className="w-3.5 h-3.5 animate-spin" />
                Iniciando...
              </>
            ) : (
              <>
                <Sparkles className="w-3.5 h-3.5" />
                Iniciar análisis
              </>
            )}
          </button>
        </div>
      </div>
    </div>
  )
}
