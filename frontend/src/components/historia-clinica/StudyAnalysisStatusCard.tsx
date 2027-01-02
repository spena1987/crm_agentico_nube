'use client'

import React from 'react'
import { AlertTriangle, CheckCircle2, Sparkles } from 'lucide-react'
import type { ClinicalStudyAnalysisSummary, PersistedStudyType } from '@/types/clinicalAi'

const STUDY_TYPE_LABELS: Record<PersistedStudyType, string> = {
  biometry: 'Biometría',
  pentacam: 'Pentacam',
  oct: 'OCT',
  specular_microscopy: 'Microscopía esp.',
  other: 'Otro',
}

interface StudyAnalysisStatusCardProps {
  summary: ClinicalStudyAnalysisSummary
  onOpenAnalysis: (analysisId: string) => void
}

export default function StudyAnalysisStatusCard({
  summary,
  onOpenAnalysis,
}: StudyAnalysisStatusCardProps) {
  const isVerified = summary.status === 'verificado'
  const typeLabel = STUDY_TYPE_LABELS[summary.study_type] || summary.study_type

  return (
    <div className="flex items-center gap-1.5 flex-wrap">
      <button
        type="button"
        onClick={() => onOpenAnalysis(summary.id)}
        className={`inline-flex items-center gap-1.5 px-2 py-1 rounded-md border text-[10px] font-bold transition-colors ${
          isVerified
            ? 'bg-[#e6f5ec] border-[#b7e1c6] text-[#1a7f4b] hover:bg-[#d7f0e0]'
            : 'bg-amber-50 border-amber-300 text-amber-900 hover:bg-amber-100'
        }`}
        title={
          isVerified
            ? `Análisis verificado · ${typeLabel} · ${summary.metrics_count} métricas`
            : `Análisis IA pendiente de verificación · ${typeLabel} · ${summary.metrics_count} métricas`
        }
      >
        {isVerified ? (
          <CheckCircle2 className="w-3 h-3 shrink-0" />
        ) : (
          <Sparkles className="w-3 h-3 shrink-0" />
        )}
        <span>{isVerified ? 'Verificado' : 'IA · Sin verificar'}</span>
        <span className="opacity-75 font-semibold">
          {typeLabel} ({summary.metrics_count})
        </span>
        {summary.alerts_count > 0 && (
          <span className="inline-flex items-center gap-0.5 px-1 rounded bg-red-100 text-red-700 font-black">
            <AlertTriangle className="w-2.5 h-2.5" />
            {summary.alerts_count}
          </span>
        )}
      </button>

      {isVerified && summary.has_pending_draft && summary.pending_draft_analysis_id && (
        <button
          type="button"
          onClick={() => onOpenAnalysis(summary.pending_draft_analysis_id!)}
          className="inline-flex items-center gap-1 px-2 py-1 rounded-md border border-amber-300 bg-amber-50 hover:bg-amber-100 text-amber-900 text-[10px] font-bold transition-colors"
          title="Existe un re-análisis de IA pendiente de revisión para este estudio"
        >
          <Sparkles className="w-3 h-3 shrink-0" />
          Nuevo borrador
        </button>
      )}
    </div>
  )
}
