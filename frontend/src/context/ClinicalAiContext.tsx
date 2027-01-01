'use client'

import React, {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useRef,
  useState,
} from 'react'
import { useAuth } from '@/context/AuthContext'
import { BACKEND_URL, getAuthHeaders } from '@/lib/api'
import type {
  ClinicalAiJobCreateResponse,
  ClinicalAiJobStatusResponse,
  ClinicalAiTrackedJob,
  ClinicalAnalysisRequest,
  StoredClinicalAiJobRef,
} from '@/types/clinicalAi'

const STORAGE_KEY = 'crm_clinical_ai_jobs_v1'
const POLL_INTERVAL_MS = 3000

interface ClinicalAiContextValue {
  enabled: boolean
  jobs: ClinicalAiTrackedJob[]
  startJob: (
    payload: ClinicalAnalysisRequest,
    pacienteNombre?: string
  ) => Promise<ClinicalAiTrackedJob | null>
  cancelJob: (jobId: string) => Promise<void>
  dismissJob: (jobId: string) => void
  getJobForTarget: (
    pacienteId: string,
    consultaId?: string | null
  ) => ClinicalAiTrackedJob | null
}

const ClinicalAiContext = createContext<ClinicalAiContextValue>({
  enabled: false,
  jobs: [],
  startJob: async () => null,
  cancelJob: async () => {},
  dismissJob: () => {},
  getJobForTarget: () => null,
})

export function useClinicalAi(): ClinicalAiContextValue {
  return useContext(ClinicalAiContext)
}

function readStoredRefs(physicianId: string): StoredClinicalAiJobRef[] {
  if (typeof window === 'undefined' || !physicianId) return []
  try {
    const raw = window.sessionStorage.getItem(STORAGE_KEY)
    if (!raw) return []
    const parsed = JSON.parse(raw)
    if (!Array.isArray(parsed)) return []
    return parsed.filter(
      (item): item is StoredClinicalAiJobRef =>
        Boolean(item?.job_id) && item?.physician_id === physicianId
    )
  } catch {
    return []
  }
}

function writeStoredRefs(refs: StoredClinicalAiJobRef[]): void {
  if (typeof window === 'undefined') return
  try {
    if (refs.length === 0) {
      window.sessionStorage.removeItem(STORAGE_KEY)
    } else {
      window.sessionStorage.setItem(STORAGE_KEY, JSON.stringify(refs))
    }
  } catch {
    // noop
  }
}

export function ClinicalAiProvider({
  enabled,
  children,
}: {
  enabled: boolean
  children: React.ReactNode
}) {
  const { user } = useAuth()
  const physicianId = user?.id || ''
  const prevPhysicianIdRef = useRef<string>(physicianId)

  const [jobsMap, setJobsMap] = useState<Record<string, ClinicalAiTrackedJob>>({})
  const jobsMapRef = useRef<Record<string, ClinicalAiTrackedJob>>({})
  jobsMapRef.current = jobsMap

  const syncStorageFromMap = useCallback(
    (nextMap: Record<string, ClinicalAiTrackedJob>, activePhysicianId: string) => {
      if (!activePhysicianId) {
        writeStoredRefs([])
        return
      }
      const refs: StoredClinicalAiJobRef[] = Object.values(nextMap).map(j => ({
        job_id: j.job_id,
        physician_id: activePhysicianId,
        paciente_id: j.paciente_id,
        paciente_nombre: j.paciente_nombre,
        consulta_id: j.consulta_id ?? null,
        created_at: j.created_at,
      }))
      writeStoredRefs(refs)
    },
    []
  )

  useEffect(() => {
    if (prevPhysicianIdRef.current && prevPhysicianIdRef.current !== physicianId) {
      setJobsMap({})
      writeStoredRefs([])
    }
    prevPhysicianIdRef.current = physicianId
  }, [physicianId])

  useEffect(() => {
    if (!enabled || !physicianId) return
    const refs = readStoredRefs(physicianId)
    if (refs.length === 0) return

    let cancelled = false
    const hydrate = async () => {
      const headers = await getAuthHeaders()
      const nextEntries: Record<string, ClinicalAiTrackedJob> = {}
      for (const ref of refs) {
        try {
          const res = await fetch(`${BACKEND_URL}/api/clinical-ai/jobs/${ref.job_id}`, {
            headers,
          })
          if (res.status === 401 || res.status === 404) {
            continue
          }
          if (!res.ok) continue
          const data: ClinicalAiJobStatusResponse = await res.json()
          if (data.status === 'cancelled') continue
          nextEntries[data.job_id] = {
            ...data,
            paciente_nombre: ref.paciente_nombre,
          }
        } catch {
          // noop
        }
      }
      if (!cancelled) {
        setJobsMap(nextEntries)
        syncStorageFromMap(nextEntries, physicianId)
      }
    }
    void hydrate()
    return () => {
      cancelled = true
    }
  }, [enabled, physicianId, syncStorageFromMap])

  useEffect(() => {
    if (!enabled || !physicianId) return
    const activeJobs = Object.values(jobsMap).filter(
      j => j.status === 'queued' || j.status === 'processing'
    )
    if (activeJobs.length === 0) return

    const timer = window.setInterval(async () => {
      const current = Object.values(jobsMapRef.current).filter(
        j => j.status === 'queued' || j.status === 'processing'
      )
      if (current.length === 0) return
      try {
        const headers = await getAuthHeaders()
        let changed = false
        const updatedMap = { ...jobsMapRef.current }

        for (const job of current) {
          try {
            const res = await fetch(`${BACKEND_URL}/api/clinical-ai/jobs/${job.job_id}`, {
              headers,
            })
            if (res.status === 401 || res.status === 404) {
              delete updatedMap[job.job_id]
              changed = true
              continue
            }
            if (!res.ok) continue
            const data: ClinicalAiJobStatusResponse = await res.json()
            updatedMap[job.job_id] = {
              ...data,
              paciente_nombre: job.paciente_nombre,
            }
            changed = true
          } catch {
            // noop
          }
        }

        if (changed) {
          setJobsMap(updatedMap)
          syncStorageFromMap(updatedMap, physicianId)
        }
      } catch {
        // noop
      }
    }, POLL_INTERVAL_MS)

    return () => {
      window.clearInterval(timer)
    }
  }, [enabled, physicianId, jobsMap, syncStorageFromMap])

  const startJob = useCallback(
    async (
      payload: ClinicalAnalysisRequest,
      pacienteNombre = 'Paciente'
    ): Promise<ClinicalAiTrackedJob | null> => {
      const headers = await getAuthHeaders()
      const res = await fetch(`${BACKEND_URL}/api/clinical-ai/jobs`, {
        method: 'POST',
        headers,
        body: JSON.stringify(payload),
      })

      if (!res.ok) {
        let detail = `Error HTTP ${res.status}`
        try {
          const errJson = await res.json()
          if (errJson?.detail) {
            detail =
              typeof errJson.detail === 'string'
                ? errJson.detail
                : JSON.stringify(errJson.detail)
          }
        } catch {
          // noop
        }
        throw new Error(detail)
      }

      const created: ClinicalAiJobCreateResponse = await res.json()
      const nowIso = new Date().toISOString()
      const tracked: ClinicalAiTrackedJob = {
        job_id: created.job_id,
        status: created.status,
        paciente_id: created.paciente_id,
        consulta_id: created.consulta_id ?? payload.consulta_id ?? null,
        paciente_nombre: pacienteNombre,
        progress: {
          stage: 'queued',
          completed_studies: 0,
          total_studies: payload.studies.length,
          message: 'En cola para analizar estudios...',
        },
        created_at: nowIso,
        updated_at: nowIso,
      }

      setJobsMap(prev => {
        const next: Record<string, ClinicalAiTrackedJob> = {}
        for (const [id, existing] of Object.entries(prev)) {
          if (
            existing.paciente_id === tracked.paciente_id &&
            (existing.consulta_id ?? null) === (tracked.consulta_id ?? null) &&
            existing.status !== 'queued' &&
            existing.status !== 'processing'
          ) {
            continue
          }
          next[id] = existing
        }
        next[tracked.job_id] = tracked
        syncStorageFromMap(next, physicianId)
        return next
      })

      return tracked
    },
    [physicianId, syncStorageFromMap]
  )

  const cancelJob = useCallback(
    async (jobId: string) => {
      try {
        const headers = await getAuthHeaders()
        await fetch(`${BACKEND_URL}/api/clinical-ai/jobs/${jobId}`, {
          method: 'DELETE',
          headers,
        })
      } catch {
        // noop
      } finally {
        setJobsMap(prev => {
          const next = { ...prev }
          delete next[jobId]
          syncStorageFromMap(next, physicianId)
          return next
        })
      }
    },
    [physicianId, syncStorageFromMap]
  )

  const dismissJob = useCallback(
    (jobId: string) => {
      setJobsMap(prev => {
        const next = { ...prev }
        delete next[jobId]
        syncStorageFromMap(next, physicianId)
        return next
      })
    },
    [physicianId, syncStorageFromMap]
  )

  const getJobForTarget = useCallback(
    (pacienteId: string, consultaId?: string | null): ClinicalAiTrackedJob | null => {
      const patientJobs = Object.values(jobsMap).filter(j => j.paciente_id === pacienteId)
      if (patientJobs.length === 0) return null

      if (consultaId) {
        const exactMatch = patientJobs.filter(j => j.consulta_id === consultaId)
        if (exactMatch.length > 0) {
          exactMatch.sort((a, b) => (b.updated_at || '').localeCompare(a.updated_at || ''))
          return exactMatch[0]
        }
      }

      patientJobs.sort((a, b) => (b.updated_at || '').localeCompare(a.updated_at || ''))
      return patientJobs[0]
    },
    [jobsMap]
  )

  const jobs = Object.values(jobsMap).sort((a, b) =>
    (b.updated_at || '').localeCompare(a.updated_at || '')
  )

  return (
    <ClinicalAiContext.Provider
      value={{
        enabled,
        jobs,
        startJob,
        cancelJob,
        dismissJob,
        getJobForTarget,
      }}
    >
      {children}
    </ClinicalAiContext.Provider>
  )
}
