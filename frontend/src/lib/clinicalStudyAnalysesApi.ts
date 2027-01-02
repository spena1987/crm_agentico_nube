import { BACKEND_URL, getAuthHeaders } from '@/lib/api'
import type {
  ClinicalStudyAnalysisDetail,
  ClinicalStudyAnalysisPatchRequest,
  ClinicalStudyAnalysisSummary,
  ClinicalStudyVerifyRequest,
  VerifiedMetricItem,
} from '@/types/clinicalAi'

async function parseError(res: Response): Promise<Error> {
  let detail = `Error HTTP ${res.status}`
  try {
    const json = await res.json()
    if (json?.detail) {
      detail = typeof json.detail === 'string' ? json.detail : JSON.stringify(json.detail)
    }
  } catch {
    // noop
  }
  const err = new Error(detail) as Error & { status?: number }
  err.status = res.status
  return err
}

export async function listPatientStudyAnalyses(
  pacienteId: string,
  signal?: AbortSignal
): Promise<ClinicalStudyAnalysisSummary[]> {
  if (!pacienteId) return []
  const headers = await getAuthHeaders()
  const res = await fetch(
    `${BACKEND_URL}/api/clinical-ai/patients/${encodeURIComponent(pacienteId)}/analyses`,
    { headers, signal }
  )
  if (!res.ok) throw await parseError(res)
  return res.json()
}

export async function getStudyAnalysisDetail(
  analysisId: string
): Promise<ClinicalStudyAnalysisDetail> {
  const headers = await getAuthHeaders()
  const res = await fetch(
    `${BACKEND_URL}/api/clinical-ai/analyses/${encodeURIComponent(analysisId)}`,
    { headers }
  )
  if (!res.ok) throw await parseError(res)
  return res.json()
}

export async function patchStudyAnalysis(
  analysisId: string,
  payload: ClinicalStudyAnalysisPatchRequest
): Promise<ClinicalStudyAnalysisDetail> {
  const headers = await getAuthHeaders()
  const res = await fetch(
    `${BACKEND_URL}/api/clinical-ai/analyses/${encodeURIComponent(analysisId)}`,
    {
      method: 'PATCH',
      headers,
      body: JSON.stringify(payload),
    }
  )
  if (!res.ok) throw await parseError(res)
  return res.json()
}

export async function deleteStudyAnalysisDraft(analysisId: string): Promise<void> {
  const headers = await getAuthHeaders()
  const res = await fetch(
    `${BACKEND_URL}/api/clinical-ai/analyses/${encodeURIComponent(analysisId)}`,
    {
      method: 'DELETE',
      headers,
    }
  )
  if (!res.ok) throw await parseError(res)
}

export async function verifyStudyAnalysis(
  analysisId: string,
  payload: ClinicalStudyVerifyRequest
): Promise<ClinicalStudyAnalysisDetail> {
  const headers = await getAuthHeaders()
  const res = await fetch(
    `${BACKEND_URL}/api/clinical-ai/analyses/${encodeURIComponent(analysisId)}/verify`,
    {
      method: 'POST',
      headers,
      body: JSON.stringify(payload),
    }
  )
  if (!res.ok) throw await parseError(res)
  return res.json()
}

export async function listVerifiedMetrics(
  pacienteId: string,
  params?: {
    study_type?: string
    metric_codes?: string[]
    latest_only?: boolean
    exclude_unmapped?: boolean
    limit?: number
  }
): Promise<VerifiedMetricItem[]> {
  const headers = await getAuthHeaders()
  const qs = new URLSearchParams()
  if (params?.study_type) qs.set('study_type', params.study_type)
  if (params?.metric_codes?.length) qs.set('metric_codes', params.metric_codes.join(','))
  if (params?.latest_only) qs.set('latest_only', 'true')
  if (params?.exclude_unmapped) qs.set('exclude_unmapped', 'true')
  if (params?.limit) qs.set('limit', String(params.limit))
  const suffix = qs.toString() ? `?${qs.toString()}` : ''
  const res = await fetch(
    `${BACKEND_URL}/api/clinical-ai/patients/${encodeURIComponent(pacienteId)}/verified-metrics${suffix}`,
    { headers }
  )
  if (!res.ok) throw await parseError(res)
  return res.json()
}
