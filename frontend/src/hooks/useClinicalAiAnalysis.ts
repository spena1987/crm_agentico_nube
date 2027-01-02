'use client'

import { useCallback, useState } from 'react'
import { useClinicalAi } from '@/context/ClinicalAiContext'
import type {
  ClinicalAiJobProgress,
  ClinicalAiStatus,
  ClinicalAnalysisRequest,
  ClinicalAnalysisResponse,
} from '@/types/clinicalAi'

export interface UseClinicalAiAnalysisReturn {
  jobId: string | null
  status: ClinicalAiStatus
  progress: ClinicalAiJobProgress | null
  data: ClinicalAnalysisResponse | null
  error: string | null
  analyze: (payload: ClinicalAnalysisRequest) => Promise<ClinicalAnalysisResponse | null>
  cancel: () => void
  reset: () => void
}

export function useClinicalAiAnalysis(
  pacienteId: string,
  consultaId?: string | null,
  pacienteNombre?: string
): UseClinicalAiAnalysisReturn {
  const { startJob, cancelJob, dismissJob, getJobForTarget } = useClinicalAi()
  const [submitError, setSubmitError] = useState<string | null>(null)
  const [submitting, setSubmitting] = useState(false)

  const job = getJobForTarget(pacienteId, consultaId)

  const status: ClinicalAiStatus = submitting
    ? 'loading'
    : job?.status === 'queued' || job?.status === 'processing'
    ? 'loading'
    : job?.status === 'completed'
    ? 'success'
    : job?.status === 'failed' || submitError
    ? 'error'
    : 'idle'

  const analyze = useCallback(
    async (payload: ClinicalAnalysisRequest): Promise<ClinicalAnalysisResponse | null> => {
      setSubmitError(null)
      setSubmitting(true)
      try {
        await startJob(
          {
            ...payload,
            consulta_id: payload.consulta_id ?? consultaId ?? undefined,
          },
          pacienteNombre || 'Paciente'
        )
        return null
      } catch (err: any) {
        setSubmitError(err?.message || 'Error de conexión al iniciar el análisis.')
        return null
      } finally {
        setSubmitting(false)
      }
    },
    [startJob, consultaId, pacienteNombre]
  )

  const cancel = useCallback(() => {
    if (job && (job.status === 'queued' || job.status === 'processing')) {
      void cancelJob(job.job_id)
    }
  }, [job, cancelJob])

  const reset = useCallback(() => {
    setSubmitError(null)
    if (job) {
      dismissJob(job.job_id)
    }
  }, [job, dismissJob])

  return {
    jobId: job?.job_id ?? null,
    status,
    progress: job?.progress ?? null,
    data: job?.result ?? null,
    error: submitError || job?.error || null,
    analyze,
    cancel,
    reset,
  }
}
