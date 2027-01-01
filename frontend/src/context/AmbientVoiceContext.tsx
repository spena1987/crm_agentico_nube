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
import { apiFetch } from '@/lib/api'
import {
  getSegmentsBySession,
  getSessionsByPhysician,
  isQuotaExceededError,
  purgeByPhysicianId,
  purgeSession,
  saveSegmentRecord,
  saveSessionMeta,
  sweepExpiredSessions,
} from '@/lib/ambientVoiceDb'
import type {
  AmbientVoiceDraft,
  AmbientSessionMeta,
  LocalRecordingState,
  SegmentMeta,
  VoiceJobAcceptedResponse,
  VoiceJobResponse,
} from '@/types/ambientVoice'

export const MAX_RECORDING_MS = 60 * 60 * 1000 // 60 minutos acumulados
export const MAX_RECORDING_BYTES = 12 * 1024 * 1024 // 12 MB binarios
export const SIZE_WARNING_THRESHOLD_BYTES = Math.floor(MAX_RECORDING_BYTES * 0.85) // 85%
const SEGMENT_ROTATION_MS = 10 * 60 * 1000 // ~10 minutos por segmento autocontenido
const POLL_INTERVAL_MS = 3500
const AUDIO_BITRATE_BPS = 24000
const MULTI_TAB_CHANNEL = 'crm_ambient_voice_lock_v1'
const MULTI_TAB_LOCK_NAME = 'crm_ambient_voice_active_recording'

export interface StartRecordingTarget {
  pacienteId: string
  pacienteNombre: string
  pacienteDni?: string | null
  consultaId: string
}

export interface CompletedVoiceDraftPayload {
  sessionId: string
  jobId: string
  pacienteId: string
  consultaId: string
  draft: AmbientVoiceDraft
}

interface AmbientVoiceContextValue {
  enabled: boolean
  session: AmbientSessionMeta | null
  state: LocalRecordingState
  elapsedMs: number
  totalBytes: number
  nearSizeLimit: boolean
  error: string | null
  completedDraft: CompletedVoiceDraftPayload | null
  multiTabBlocked: boolean
  startRecording: (target: StartRecordingTarget) => Promise<boolean>
  pauseRecording: () => Promise<void>
  resumeRecording: () => Promise<void>
  finishRecording: () => Promise<void>
  cancelRecording: () => Promise<void>
  retryUpload: () => Promise<void>
  dismissCompletedDraft: () => void
}

const AmbientVoiceContext = createContext<AmbientVoiceContextValue>({
  enabled: false,
  session: null,
  state: 'idle',
  elapsedMs: 0,
  totalBytes: 0,
  nearSizeLimit: false,
  error: null,
  completedDraft: null,
  multiTabBlocked: false,
  startRecording: async () => false,
  pauseRecording: async () => {},
  resumeRecording: async () => {},
  finishRecording: async () => {},
  cancelRecording: async () => {},
  retryUpload: async () => {},
  dismissCompletedDraft: () => {},
})

export function useAmbientVoice(): AmbientVoiceContextValue {
  return useContext(AmbientVoiceContext)
}

function generateSessionId(): string {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return crypto.randomUUID()
  }
  return `av_${Date.now()}_${Math.random().toString(36).slice(2, 10)}`
}

function pickSupportedAudioMime(): string {
  if (typeof MediaRecorder === 'undefined' || typeof MediaRecorder.isTypeSupported !== 'function') {
    return ''
  }
  const candidates = [
    'audio/webm;codecs=opus',
    'audio/webm',
    'audio/mp4',
    'audio/ogg;codecs=opus',
  ]
  for (const c of candidates) {
    if (MediaRecorder.isTypeSupported(c)) return c
  }
  return ''
}

function extForMime(mime: string): string {
  const base = mime.split(';')[0].trim().toLowerCase()
  if (base === 'audio/mp4') return 'm4a'
  if (base === 'audio/ogg') return 'ogg'
  return 'webm'
}

export function AmbientVoiceProvider({
  children,
  enabled,
}: {
  children: React.ReactNode
  enabled: boolean
}) {
  const { user } = useAuth()
  const physicianId = user?.id || ''

  const [session, setSession] = useState<AmbientSessionMeta | null>(null)
  const [state, setState] = useState<LocalRecordingState>('idle')
  const [elapsedMs, setElapsedMs] = useState(0)
  const [totalBytes, setTotalBytes] = useState(0)
  const [error, setError] = useState<string | null>(null)
  const [completedDraft, setCompletedDraft] = useState<CompletedVoiceDraftPayload | null>(null)
  const [multiTabBlocked, setMultiTabBlocked] = useState(false)

  const sessionRef = useRef<AmbientSessionMeta | null>(null)
  const stateRef = useRef<LocalRecordingState>('idle')
  const mediaStreamRef = useRef<MediaStream | null>(null)
  const mediaRecorderRef = useRef<MediaRecorder | null>(null)
  const segChunksRef = useRef<Blob[]>([])
  const segStartTsRef = useRef<number>(0)
  const segSeqRef = useRef<number>(0)
  const pauseStartTsRef = useRef<number>(0)
  const nextPausedBeforeMsRef = useRef<number>(0)
  const accumulatedBeforeSegMsRef = useRef<number>(0)
  const persistedBytesRef = useRef<number>(0)
  const liveSegBytesRef = useRef<number>(0)
  const rotationTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null)
  const tickTimerRef = useRef<ReturnType<typeof setInterval> | null>(null)
  const pollTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null)
  const wakeLockRef = useRef<{ release: () => Promise<void> } | null>(null)
  const broadcastRef = useRef<BroadcastChannel | null>(null)
  const lockReleaseRef = useRef<(() => void) | null>(null)
  const prevPhysicianIdRef = useRef<string>(physicianId)
  const autoStoppingRef = useRef<boolean>(false)

  const updateState = useCallback((next: LocalRecordingState) => {
    stateRef.current = next
    setState(next)
  }, [])

  const updateSession = useCallback((next: AmbientSessionMeta | null) => {
    sessionRef.current = next
    setSession(next)
    if (next) {
      setTotalBytes(next.totalBytes)
      void saveSessionMeta(next).catch(() => {})
    }
  }, [])

  const clearTimers = useCallback(() => {
    if (rotationTimerRef.current) {
      clearTimeout(rotationTimerRef.current)
      rotationTimerRef.current = null
    }
    if (tickTimerRef.current) {
      clearInterval(tickTimerRef.current)
      tickTimerRef.current = null
    }
  }, [])

  const stopPollTimer = useCallback(() => {
    if (pollTimerRef.current) {
      clearTimeout(pollTimerRef.current)
      pollTimerRef.current = null
    }
  }, [])

  const releaseWakeLock = useCallback(async () => {
    try {
      await wakeLockRef.current?.release()
    } catch {
      // noop
    } finally {
      wakeLockRef.current = null
    }
  }, [])

  const acquireWakeLock = useCallback(async () => {
    try {
      const nav = navigator as Navigator & {
        wakeLock?: { request: (type: 'screen') => Promise<{ release: () => Promise<void> }> }
      }
      if (nav.wakeLock && document.visibilityState === 'visible') {
        wakeLockRef.current = await nav.wakeLock.request('screen')
      }
    } catch {
      // Wake Lock opcional
    }
  }, [])

  const releaseMultiTabLock = useCallback(() => {
    if (lockReleaseRef.current) {
      lockReleaseRef.current()
      lockReleaseRef.current = null
    }
    try {
      broadcastRef.current?.postMessage({ type: 'released' })
    } catch {
      // noop
    }
    setMultiTabBlocked(false)
  }, [])

  const acquireMultiTabLock = useCallback(async (): Promise<boolean> => {
    if (typeof navigator !== 'undefined' && navigator.locks?.request) {
      return new Promise<boolean>((resolve) => {
        navigator.locks
          .request(MULTI_TAB_LOCK_NAME, { ifAvailable: true }, (lock) => {
            if (!lock) {
              resolve(false)
              return
            }
            return new Promise<void>((releaseLock) => {
              lockReleaseRef.current = releaseLock
              resolve(true)
            })
          })
          .catch(() => resolve(true))
      })
    }
    // Fallback con BroadcastChannel
    if (multiTabBlocked) return false
    try {
      broadcastRef.current?.postMessage({ type: 'claimed' })
    } catch {
      // noop
    }
    return true
  }, [multiTabBlocked])

  const stopTracks = useCallback(() => {
    if (mediaStreamRef.current) {
      mediaStreamRef.current.getTracks().forEach((t) => t.stop())
      mediaStreamRef.current = null
    }
  }, [])

  const pollJobStatus = useCallback(
    async (sess: AmbientSessionMeta, jobId: string) => {
      if (!enabled) return
      try {
        const res = await apiFetch(`/api/clinical-ai/voice/jobs/${encodeURIComponent(jobId)}`, {
          method: 'GET',
          timeoutMs: 20000,
        })
        if (!res.ok) {
          if (res.status === 404 || res.status === 403) {
            setError('No se pudo recuperar el estado del procesamiento.')
            updateState('failed')
            return
          }
          // Reintento ante error transitorio
          pollTimerRef.current = setTimeout(() => void pollJobStatus(sess, jobId), POLL_INTERVAL_MS)
          return
        }
        const data = (await res.json()) as VoiceJobResponse
        if (data.status === 'completed' && data.draft) {
          stopPollTimer()
          await purgeSession(sess.sessionId).catch(() => {})
          setCompletedDraft({
            sessionId: sess.sessionId,
            jobId: data.job_id,
            pacienteId: data.paciente_id,
            consultaId: data.consulta_id,
            draft: data.draft,
          })
          updateSession(null)
          updateState('completed')
          setElapsedMs(0)
          setTotalBytes(0)
          setError(null)
          return
        }
        if (data.status === 'failed' || data.status === 'cancelled') {
          stopPollTimer()
          setError(data.error || 'El procesamiento no pudo completarse. Podés reintentar.')
          const updated: AmbientSessionMeta = {
            ...sess,
            jobId,
            state: 'failed',
            error: data.error || null,
            updatedAt: Date.now(),
          }
          updateSession(updated)
          updateState('failed')
          return
        }
        // queued / processing
        pollTimerRef.current = setTimeout(() => void pollJobStatus(sess, jobId), POLL_INTERVAL_MS)
      } catch {
        pollTimerRef.current = setTimeout(() => void pollJobStatus(sess, jobId), POLL_INTERVAL_MS)
      }
    },
    [enabled, stopPollTimer, updateSession, updateState]
  )

  const uploadSessionSegments = useCallback(
    async (sess: AmbientSessionMeta) => {
      if (!physicianId) return
      updateState('uploading')
      setError(null)
      updateSession({ ...sess, state: 'uploading', updatedAt: Date.now(), error: null })

      try {
        const segRecords = await getSegmentsBySession(sess.sessionId, physicianId)
        if (segRecords.length === 0) {
          setError('No hay segmentos de audio guardados para enviar.')
          updateState('failed')
          return
        }

        const formData = new FormData()
        formData.append('paciente_id', sess.pacienteId)
        formData.append('consulta_id', sess.consultaId)
        const metas: SegmentMeta[] = segRecords.map((r) => ({
          seq: r.seq,
          duration_ms: r.durationMs,
          paused_before_ms: r.pausedBeforeMs,
        }))
        formData.append('segments_meta', JSON.stringify(metas))
        for (const r of segRecords) {
          const ext = extForMime(r.mimeType || r.blob.type || 'audio/webm')
          formData.append('segments', r.blob, `segment_${r.seq}.${ext}`)
        }

        const res = await apiFetch(
          `/api/clinical-ai/voice/sessions/${encodeURIComponent(sess.sessionId)}/process`,
          {
            method: 'POST',
            body: formData,
            timeoutMs: 90000,
          }
        )

        if (!res.ok) {
          const errJson = await res.json().catch(() => ({}))
          const msg =
            errJson?.detail ||
            errJson?.error ||
            `Error al enviar audio (HTTP ${res.status}). El audio se conservó localmente para reintentar.`
          setError(msg)
          updateSession({ ...sess, state: 'failed', error: msg, updatedAt: Date.now() })
          updateState('failed')
          return
        }

        const accepted = (await res.json()) as VoiceJobAcceptedResponse
        const updatedSess: AmbientSessionMeta = {
          ...sess,
          jobId: accepted.job_id,
          state: 'processing',
          error: null,
          updatedAt: Date.now(),
        }
        updateSession(updatedSess)
        updateState('processing')
        void pollJobStatus(updatedSess, accepted.job_id)
      } catch (err: unknown) {
        const msg =
          err instanceof Error
            ? `Error de conexión al enviar audio: ${err.message}. Podés reintentar.`
            : 'Error de conexión al enviar audio. Podés reintentar.'
        setError(msg)
        updateSession({ ...sess, state: 'failed', error: msg, updatedAt: Date.now() })
        updateState('failed')
      }
    },
    [physicianId, pollJobStatus, updateSession, updateState]
  )

  const finalizeCurrentSegment = useCallback((): Promise<number> => {
    const rec = mediaRecorderRef.current
    if (!rec || rec.state === 'inactive') {
      return Promise.resolve(0)
    }
    return new Promise<number>((resolve) => {
      const segDuration = Math.max(0, Date.now() - segStartTsRef.current)
      const seq = segSeqRef.current
      const pausedBeforeMs = nextPausedBeforeMsRef.current
      nextPausedBeforeMsRef.current = 0
      const mimeType = rec.mimeType || 'audio/webm'

      rec.onstop = async () => {
        mediaRecorderRef.current = null
        const chunks = segChunksRef.current
        segChunksRef.current = []
        liveSegBytesRef.current = 0

        if (chunks.length === 0) {
          resolve(0)
          return
        }
        const blob = new Blob(chunks, { type: mimeType })
        const sess = sessionRef.current
        if (!sess) {
          resolve(0)
          return
        }
        try {
          await saveSegmentRecord({
            id: `${sess.sessionId}:${seq}`,
            sessionId: sess.sessionId,
            physicianId: sess.physicianId,
            pacienteId: sess.pacienteId,
            consultaId: sess.consultaId,
            seq,
            durationMs: segDuration,
            pausedBeforeMs,
            mimeType: mimeType.split(';')[0].trim().toLowerCase(),
            blob,
            createdAt: Date.now(),
          })
          persistedBytesRef.current += blob.size
          segSeqRef.current = seq + 1
          accumulatedBeforeSegMsRef.current += segDuration
          const updated: AmbientSessionMeta = {
            ...sess,
            accumulatedMs: accumulatedBeforeSegMsRef.current,
            totalBytes: persistedBytesRef.current,
            segmentsCount: segSeqRef.current,
            updatedAt: Date.now(),
          }
          updateSession(updated)
          resolve(blob.size)
        } catch (err) {
          if (isQuotaExceededError(err)) {
            setError(
              'Almacenamiento local lleno (QuotaExceededError). Grabación detenida conservando segmentos válidos.'
            )
          } else {
            setError('Error guardando segmento de audio en IndexedDB.')
          }
          resolve(0)
        }
      }

      try {
        rec.stop()
      } catch {
        resolve(0)
      }
    })
  }, [updateSession])

  const openNewMediaRecorderSegment = useCallback(async () => {
    const stream = mediaStreamRef.current
    if (!stream) return
    const preferredMime = pickSupportedAudioMime()
    const options: MediaRecorderOptions = { audioBitsPerSecond: AUDIO_BITRATE_BPS }
    if (preferredMime) options.mimeType = preferredMime

    let rec: MediaRecorder
    try {
      rec = new MediaRecorder(stream, options)
    } catch {
      rec = new MediaRecorder(stream)
    }

    segChunksRef.current = []
    liveSegBytesRef.current = 0
    segStartTsRef.current = Date.now()
    mediaRecorderRef.current = rec

    rec.ondataavailable = (ev: BlobEvent) => {
      if (ev.data && ev.data.size > 0) {
        segChunksRef.current.push(ev.data)
        liveSegBytesRef.current += ev.data.size
        const combinedBytes = persistedBytesRef.current + liveSegBytesRef.current
        setTotalBytes(combinedBytes)

        if (combinedBytes >= MAX_RECORDING_BYTES && !autoStoppingRef.current) {
          autoStoppingRef.current = true
          setError('Se alcanzó el límite de 12 MB. Grabación detenida conservando segmentos válidos.')
          clearTimers()
          void (async () => {
            await finalizeCurrentSegment()
            stopTracks()
            await releaseWakeLock()
            releaseMultiTabLock()
            updateState('paused')
            autoStoppingRef.current = false
          })()
        }
      }
    }

    rec.start(1000)

    if (rotationTimerRef.current) clearTimeout(rotationTimerRef.current)
    rotationTimerRef.current = setTimeout(() => {
      if (stateRef.current !== 'recording') return
      void (async () => {
        await finalizeCurrentSegment()
        if (stateRef.current === 'recording') {
          await openNewMediaRecorderSegment()
        }
      })()
    }, SEGMENT_ROTATION_MS)
  }, [clearTimers, finalizeCurrentSegment, releaseMultiTabLock, releaseWakeLock, stopTracks, updateState])

  const startTickTimer = useCallback(() => {
    if (tickTimerRef.current) clearInterval(tickTimerRef.current)
    tickTimerRef.current = setInterval(() => {
      if (stateRef.current !== 'recording') return
      const nowElapsed = accumulatedBeforeSegMsRef.current + (Date.now() - segStartTsRef.current)
      setElapsedMs(nowElapsed)
      if (nowElapsed >= MAX_RECORDING_MS && !autoStoppingRef.current) {
        autoStoppingRef.current = true
        setError('Se alcanzó la duración máxima de 60 minutos. Finalizá para generar el borrador.')
        clearTimers()
        void (async () => {
          await finalizeCurrentSegment()
          stopTracks()
          await releaseWakeLock()
          releaseMultiTabLock()
          updateState('paused')
          autoStoppingRef.current = false
        })()
      }
    }, 500)
  }, [clearTimers, finalizeCurrentSegment, releaseMultiTabLock, releaseWakeLock, stopTracks, updateState])

  const startRecording = useCallback(
    async (target: StartRecordingTarget): Promise<boolean> => {
      if (!enabled || !physicianId || !target.consultaId) return false
      if (stateRef.current === 'recording' || stateRef.current === 'paused') return false

      const lockOk = await acquireMultiTabLock()
      if (!lockOk) {
        setMultiTabBlocked(true)
        setError('Ya hay una grabación ambiental activa en otra pestaña del CRM.')
        return false
      }

      setError(null)
      setCompletedDraft(null)
      autoStoppingRef.current = false

      let stream: MediaStream
      try {
        stream = await navigator.mediaDevices.getUserMedia({ audio: true })
      } catch {
        releaseMultiTabLock()
        setError('No se pudo acceder al micrófono. Verificá los permisos del navegador.')
        return false
      }

      mediaStreamRef.current = stream
      segSeqRef.current = 0
      persistedBytesRef.current = 0
      liveSegBytesRef.current = 0
      accumulatedBeforeSegMsRef.current = 0
      nextPausedBeforeMsRef.current = 0

      const now = Date.now()
      const newSess: AmbientSessionMeta = {
        sessionId: generateSessionId(),
        jobId: null,
        pacienteId: target.pacienteId,
        pacienteNombre: target.pacienteNombre,
        pacienteDni: target.pacienteDni || null,
        consultaId: target.consultaId,
        physicianId,
        state: 'recording',
        accumulatedMs: 0,
        totalBytes: 0,
        segmentsCount: 0,
        createdAt: now,
        updatedAt: now,
        error: null,
      }
      updateSession(newSess)
      updateState('recording')
      setElapsedMs(0)
      setTotalBytes(0)

      await acquireWakeLock()
      await openNewMediaRecorderSegment()
      startTickTimer()
      return true
    },
    [
      acquireMultiTabLock,
      acquireWakeLock,
      enabled,
      openNewMediaRecorderSegment,
      physicianId,
      releaseMultiTabLock,
      startTickTimer,
      updateSession,
      updateState,
    ]
  )

  const pauseRecording = useCallback(async () => {
    if (stateRef.current !== 'recording') return
    clearTimers()
    pauseStartTsRef.current = Date.now()
    await finalizeCurrentSegment()
    stopTracks()
    await releaseWakeLock()
    const sess = sessionRef.current
    if (sess) {
      updateSession({ ...sess, state: 'paused', updatedAt: Date.now() })
    }
    updateState('paused')
  }, [clearTimers, finalizeCurrentSegment, releaseWakeLock, stopTracks, updateSession, updateState])

  const resumeRecording = useCallback(async () => {
    if (stateRef.current !== 'paused' || !sessionRef.current) return
    if (persistedBytesRef.current >= MAX_RECORDING_BYTES) {
      setError('Se alcanzó el límite de 12 MB. Presioná Finalizar para procesar el audio.')
      return
    }
    setError(null)
    let stream: MediaStream
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true })
    } catch {
      setError('No se pudo reactivar el micrófono.')
      return
    }
    mediaStreamRef.current = stream
    if (pauseStartTsRef.current > 0) {
      nextPausedBeforeMsRef.current = Math.max(0, Date.now() - pauseStartTsRef.current)
      pauseStartTsRef.current = 0
    }
    updateSession({ ...sessionRef.current, state: 'recording', updatedAt: Date.now() })
    updateState('recording')
    await acquireWakeLock()
    await openNewMediaRecorderSegment()
    startTickTimer()
  }, [acquireWakeLock, openNewMediaRecorderSegment, startTickTimer, updateSession, updateState])

  const finishRecording = useCallback(async () => {
    const sess = sessionRef.current
    if (!sess) return
    clearTimers()
    if (stateRef.current === 'recording') {
      await finalizeCurrentSegment()
    }
    stopTracks()
    await releaseWakeLock()
    releaseMultiTabLock()
    const updatedSess: AmbientSessionMeta = {
      ...sess,
      accumulatedMs: accumulatedBeforeSegMsRef.current,
      totalBytes: persistedBytesRef.current,
      segmentsCount: segSeqRef.current,
      updatedAt: Date.now(),
    }
    await uploadSessionSegments(updatedSess)
  }, [
    clearTimers,
    finalizeCurrentSegment,
    releaseMultiTabLock,
    releaseWakeLock,
    stopTracks,
    uploadSessionSegments,
  ])

  const cancelRecording = useCallback(async () => {
    const sess = sessionRef.current
    clearTimers()
    stopPollTimer()
    if (mediaRecorderRef.current && mediaRecorderRef.current.state !== 'inactive') {
      try {
        mediaRecorderRef.current.onstop = null
        mediaRecorderRef.current.stop()
      } catch {
        // noop
      }
      mediaRecorderRef.current = null
    }
    stopTracks()
    await releaseWakeLock()
    releaseMultiTabLock()
    segChunksRef.current = []
    liveSegBytesRef.current = 0
    persistedBytesRef.current = 0

    if (sess) {
      await purgeSession(sess.sessionId).catch(() => {})
      if (sess.jobId || sess.state === 'processing' || sess.state === 'uploading') {
        void apiFetch(`/api/clinical-ai/voice/sessions/${encodeURIComponent(sess.sessionId)}`, {
          method: 'DELETE',
          timeoutMs: 10000,
        }).catch(() => {})
      }
    }

    updateSession(null)
    updateState('idle')
    setElapsedMs(0)
    setTotalBytes(0)
    setError(null)
  }, [clearTimers, releaseMultiTabLock, releaseWakeLock, stopPollTimer, stopTracks, updateSession, updateState])

  const retryUpload = useCallback(async () => {
    const sess = sessionRef.current
    if (!sess) return
    await uploadSessionSegments(sess)
  }, [uploadSessionSegments])

  const dismissCompletedDraft = useCallback(() => {
    setCompletedDraft(null)
    if (stateRef.current === 'completed') {
      updateState('idle')
    }
  }, [updateState])

  // BroadcastChannel fallback para detección multi-pestaña
  useEffect(() => {
    if (!enabled || typeof BroadcastChannel === 'undefined') return
    const bc = new BroadcastChannel(MULTI_TAB_CHANNEL)
    broadcastRef.current = bc
    bc.onmessage = (ev) => {
      if (ev.data?.type === 'claimed' && stateRef.current !== 'recording') {
        setMultiTabBlocked(true)
      } else if (ev.data?.type === 'released') {
        setMultiTabBlocked(false)
      }
    }
    return () => {
      bc.close()
      broadcastRef.current = null
    }
  }, [enabled])

  // Re-adquirir Wake Lock al volver a la pestaña
  useEffect(() => {
    if (!enabled) return
    const onVisChange = () => {
      if (document.visibilityState === 'visible' && stateRef.current === 'recording') {
        void acquireWakeLock()
      }
    }
    document.addEventListener('visibilitychange', onVisChange)
    return () => document.removeEventListener('visibilitychange', onVisChange)
  }, [acquireWakeLock, enabled])

  // Advertencia beforeunload si hay grabación activa
  useEffect(() => {
    if (!enabled) return
    const onBeforeUnload = (e: BeforeUnloadEvent) => {
      if (stateRef.current === 'recording' || stateRef.current === 'uploading') {
        e.preventDefault()
        e.returnValue = ''
      }
    }
    window.addEventListener('beforeunload', onBeforeUnload)
    return () => window.removeEventListener('beforeunload', onBeforeUnload)
  }, [enabled])

  // Cambio de usuario / logout -> purgar IndexedDB del usuario anterior
  useEffect(() => {
    if (prevPhysicianIdRef.current && prevPhysicianIdRef.current !== physicianId) {
      void purgeByPhysicianId(prevPhysicianIdRef.current).catch(() => {})
      void cancelRecording()
    }
    prevPhysicianIdRef.current = physicianId
  }, [cancelRecording, physicianId])

  // Barrido TTL 2 h y recuperación de polling tras recarga
  useEffect(() => {
    if (!enabled || !physicianId) return
    let cancelled = false
    void (async () => {
      await sweepExpiredSessions()
      const sessions = await getSessionsByPhysician(physicianId).catch(() => [])
      if (cancelled || sessions.length === 0) return
      const latest = sessions.sort((a, b) => (b.updatedAt || 0) - (a.updatedAt || 0))[0]
      if (!latest) return
      updateSession(latest)
      persistedBytesRef.current = latest.totalBytes || 0
      accumulatedBeforeSegMsRef.current = latest.accumulatedMs || 0
      segSeqRef.current = latest.segmentsCount || 0
      setElapsedMs(latest.accumulatedMs || 0)

      if (latest.jobId && latest.state === 'processing') {
        updateState('processing')
        void pollJobStatus(latest, latest.jobId)
      } else if (latest.state === 'failed') {
        setError(latest.error || 'El envío anterior falló. Podés reintentar.')
        updateState('failed')
      } else if (latest.state === 'recording' || latest.state === 'paused') {
        // Tras una recarga la captura del mic no sobrevive; permitir finalizar/reintentar con segmentos guardados
        updateState('paused')
      }
    })()
    return () => {
      cancelled = true
      stopPollTimer()
    }
  }, [enabled, physicianId, pollJobStatus, stopPollTimer, updateSession, updateState])

  return (
    <AmbientVoiceContext.Provider
      value={{
        enabled,
        session,
        state,
        elapsedMs,
        totalBytes,
        nearSizeLimit: totalBytes >= SIZE_WARNING_THRESHOLD_BYTES,
        error,
        completedDraft,
        multiTabBlocked,
        startRecording,
        pauseRecording,
        resumeRecording,
        finishRecording,
        cancelRecording,
        retryUpload,
        dismissCompletedDraft,
      }}
    >
      {children}
    </AmbientVoiceContext.Provider>
  )
}
