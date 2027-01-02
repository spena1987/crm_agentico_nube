'use client'

import React from 'react'
import { CheckCircle2, Loader2, Sparkles, X, XCircle } from 'lucide-react'
import { useClinicalAi } from '@/context/ClinicalAiContext'
import { useGlobalHceModal } from '@/context/GlobalHceModalContext'

export default function ClinicalAiFloatingBar() {
  const { enabled, jobs, cancelJob, dismissJob } = useClinicalAi()
  const { openPatientHce } = useGlobalHceModal()

  if (!enabled || jobs.length === 0) {
    return null
  }

  // Mostrar primero trabajos activos o completados/fallidos pendientes de revisar
  const visibleJob = jobs[0]
  if (!visibleJob || visibleJob.status === 'cancelled') {
    return null
  }

  const isRunning = visibleJob.status === 'queued' || visibleJob.status === 'processing'
  const isCompleted = visibleJob.status === 'completed'
  const isFailed = visibleJob.status === 'failed'

  const handleOpenHce = () => {
    void openPatientHce(visibleJob.paciente_id, undefined, {
      initialTab: 'estudios',
      initialConsultaId: visibleJob.consulta_id || undefined,
    })
  }

  return (
    <div
      className="fixed bottom-4 right-4 z-[60] max-w-[92vw] sm:max-w-md bg-[#16323f] text-white border border-[#2c5364] rounded-xl shadow-2xl px-3.5 py-2.5 flex items-center gap-3 text-xs"
      role="status"
      aria-live="polite"
    >
      {isRunning && <Loader2 className="w-4 h-4 text-[#4fd1c5] animate-spin shrink-0" />}
      {isCompleted && <CheckCircle2 className="w-4 h-4 text-emerald-400 shrink-0" />}
      {isFailed && <XCircle className="w-4 h-4 text-rose-400 shrink-0" />}

      <div className="min-w-0 flex-1">
        <div className="font-bold truncate flex items-center gap-1.5">
          <Sparkles className="w-3.5 h-3.5 text-[#4fd1c5] shrink-0" />
          <span className="truncate">{visibleJob.paciente_nombre}</span>
        </div>
        <div className="text-[11px] text-[#cfe3e5] truncate">
          {isRunning
            ? visibleJob.progress?.message ||
              `Analizando estudios (${visibleJob.progress?.completed_studies || 0}/${
                visibleJob.progress?.total_studies || 0
              })...`
            : isCompleted
            ? 'Análisis de estudios listo para revisar'
            : visibleJob.error || 'Error al analizar estudios'}
        </div>
      </div>

      {isCompleted && (
        <button
          type="button"
          onClick={handleOpenHce}
          className="px-2.5 py-1 rounded-lg bg-[#0e7c86] hover:bg-[#129aa6] text-white font-bold text-[11px] shrink-0 whitespace-nowrap transition-colors"
        >
          <span className="hidden sm:inline">Abrir HCE · Estudios</span>
          <span className="sm:hidden">Estudios</span>
        </button>
      )}

      {isRunning ? (
        <button
          type="button"
          onClick={() => void cancelJob(visibleJob.job_id)}
          title="Cancelar análisis"
          className="text-[#cfe3e5] hover:text-white p-1 shrink-0"
        >
          <X className="w-3.5 h-3.5" />
        </button>
      ) : (
        <button
          type="button"
          onClick={() => dismissJob(visibleJob.job_id)}
          title="Cerrar notificación"
          className="text-[#cfe3e5] hover:text-white p-1 shrink-0"
        >
          <X className="w-3.5 h-3.5" />
        </button>
      )}
    </div>
  )
}
