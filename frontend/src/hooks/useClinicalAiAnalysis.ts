'use client'

import { useCallback, useEffect, useRef, useState } from 'react'
import { BACKEND_URL, getAuthHeaders } from '@/lib/api'
import type {
  ClinicalAiStatus,
  ClinicalAnalysisRequest,
  ClinicalAnalysisResponse,
} from '@/types/clinicalAi'

export interface UseClinicalAiAnalysisReturn {
  status: ClinicalAiStatus
  data: ClinicalAnalysisResponse | null
  error: string | null
  analyze: (payload: ClinicalAnalysisRequest) => Promise<ClinicalAnalysisResponse | null>
  cancel: () => void
  reset: () => void
}

export function useClinicalAiAnalysis(): UseClinicalAiAnalysisReturn {
  const [status, setStatus] = useState<ClinicalAiStatus>('idle')
  const [data, setData] = useState<ClinicalAnalysisResponse | null>(null)
  const [error, setError] = useState<string | null>(null)
  const abortRef = useRef<AbortController | null>(null)

  const cancel = useCallback(() => {
    if (abortRef.current) {
      abortRef.current.abort()
      abortRef.current = null
    }
  }, [])

  const reset = useCallback(() => {
    cancel()
    setStatus('idle')
    setData(null)
    setError(null)
  }, [cancel])

  useEffect(() => {
    return () => {
      cancel()
    }
  }, [cancel])

  const analyze = useCallback(
    async (payload: ClinicalAnalysisRequest): Promise<ClinicalAnalysisResponse | null> => {
      cancel()
      const controller = new AbortController()
      abortRef.current = controller

      setStatus('loading')
      setError(null)
      setData(null)

      try {
        const headers = await getAuthHeaders()
        const response = await fetch(`${BACKEND_URL}/api/clinical-ai/analyze`, {
          method: 'POST',
          headers,
          body: JSON.stringify(payload),
          signal: controller.signal,
        })

        if (!response.ok) {
          let detail = `Error HTTP ${response.status}`
          try {
            const errJson = await response.json()
            if (errJson?.detail) {
              detail = typeof errJson.detail === 'string' ? errJson.detail : JSON.stringify(errJson.detail)
            }
          } catch {
            // noop
          }
          setStatus('error')
          setError(detail)
          return null
        }

        const result: ClinicalAnalysisResponse = await response.json()
        setData(result)
        setStatus('success')
        return result
      } catch (err: any) {
        if (err?.name === 'AbortError') {
          setStatus('idle')
          return null
        }
        setStatus('error')
        setError(err?.message || 'Error de conexión al analizar estudios.')
        return null
      } finally {
        if (abortRef.current === controller) {
          abortRef.current = null
        }
      }
    },
    [cancel]
  )

  return { status, data, error, analyze, cancel, reset }
}
