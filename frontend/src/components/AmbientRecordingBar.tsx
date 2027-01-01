'use client'

import React from 'react'
import {
  Mic,
  Pause,
  Play,
  Square,
  X,
  Loader2,
  AlertTriangle,
  RotateCcw,
} from 'lucide-react'
import { useAmbientVoice } from '@/context/AmbientVoiceContext'
import { useGlobalHceModal } from '@/context/GlobalHceModalContext'

function formatElapsed(ms: number): string {
  const totalSec = Math.max(0, Math.floor(ms / 1000))
  const m = Math.floor(totalSec / 60)
  const s = totalSec % 60
  return `${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`
}

function formatMb(bytes: number): string {
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
}

export default function AmbientRecordingBar() {
  const {
    enabled,
    session,
    state,
    elapsedMs,
    totalBytes,
    nearSizeLimit,
    error,
    pauseRecording,
    resumeRecording,
    finishRecording,
    cancelRecording,
    retryUpload,
  } = useAmbientVoice()
  const { openPatientHce } = useGlobalHceModal()

  if (!enabled || !session || state === 'idle' || state === 'completed') {
    return null
  }

  const isRecording = state === 'recording'
  const isPaused = state === 'paused'
  const isBusy = state === 'uploading' || state === 'processing'
  const isFailed = state === 'failed'

  return (
    <div
      className="fixed bottom-4 left-1/2 -translate-x-1/2 z-[60] max-w-[95vw] sm:max-w-2xl w-auto bg-[#16323f] text-white border border-[#2c5364] rounded-xl shadow-2xl px-3.5 py-2 flex flex-wrap items-center gap-3 text-xs"
      role="status"
      aria-live="polite"
    >
      {/* Indicador pasivo permanente de micrófono activo + abrir HCE al hacer clic */}
      <button
        type="button"
        onClick={() => void openPatientHce(session.pacienteId)}
        title="Abrir Historia Clínica del paciente grabado"
        className="flex items-center gap-2 text-left hover:opacity-90 transition-opacity min-w-0"
      >
        <span
          className={`flex items-center justify-center w-6 h-6 rounded-full shrink-0 ${
            isRecording
              ? 'bg-red-500/20 text-red-400 animate-pulse'
              : isBusy
              ? 'bg-teal-500/20 text-teal-300'
              : 'bg-amber-500/20 text-amber-300'
          }`}
        >
          {isBusy ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Mic className="w-3.5 h-3.5" />}
        </span>
        <div className="min-w-0">
          <div className="font-bold truncate max-w-[180px] sm:max-w-[240px]">
            {session.pacienteNombre}
            {session.pacienteDni ? ` · DNI ${session.pacienteDni}` : ''}
          </div>
          <div className="text-[10px] text-slate-300 flex items-center gap-2">
            <span>
              {isRecording
                ? 'Micrófono activo'
                : isPaused
                ? 'Pausado'
                : state === 'uploading'
                ? 'Enviando audio...'
                : state === 'processing'
                ? 'Generando borrador...'
                : 'Error en envío'}
            </span>
            <span className="font-mono">{formatElapsed(elapsedMs)}</span>
            <span className="font-mono text-slate-400">{formatMb(totalBytes)}</span>
          </div>
        </div>
      </button>

      {nearSizeLimit && (
        <span className="px-2 py-0.5 rounded bg-amber-500/20 border border-amber-400/50 text-amber-200 text-[10px] font-bold flex items-center gap-1">
          <AlertTriangle className="w-3 h-3" />
          &gt;85% (límite 12 MB)
        </span>
      )}

      {error && (
        <span className="text-[10px] text-amber-200 max-w-[220px] truncate" title={error}>
          {error}
        </span>
      )}

      <div className="flex items-center gap-1.5 ml-auto">
        {isRecording && (
          <button
            type="button"
            onClick={() => void pauseRecording()}
            className="px-2 py-1 rounded bg-white/10 hover:bg-white/20 text-white font-semibold flex items-center gap-1"
          >
            <Pause className="w-3 h-3" />
            Pausar
          </button>
        )}

        {isPaused && (
          <button
            type="button"
            onClick={() => void resumeRecording()}
            className="px-2 py-1 rounded bg-teal-600 hover:bg-teal-500 text-white font-semibold flex items-center gap-1"
          >
            <Play className="w-3 h-3" />
            Reanudar
          </button>
        )}

        {(isRecording || isPaused) && (
          <button
            type="button"
            onClick={() => void finishRecording()}
            className="px-2 py-1 rounded bg-emerald-600 hover:bg-emerald-500 text-white font-semibold flex items-center gap-1"
          >
            <Square className="w-3 h-3" />
            Finalizar
          </button>
        )}

        {isFailed && (
          <button
            type="button"
            onClick={() => void retryUpload()}
            className="px-2 py-1 rounded bg-amber-600 hover:bg-amber-500 text-white font-semibold flex items-center gap-1"
          >
            <RotateCcw className="w-3 h-3" />
            Reintentar
          </button>
        )}

        <button
          type="button"
          onClick={() => void cancelRecording()}
          title="Cancelar y eliminar audio efímero"
          className="px-2 py-1 rounded bg-red-600/80 hover:bg-red-500 text-white font-semibold flex items-center gap-1"
        >
          <X className="w-3 h-3" />
          Cancelar
        </button>
      </div>
    </div>
  )
}
