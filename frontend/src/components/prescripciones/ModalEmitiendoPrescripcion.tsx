'use client'

import React, { useCallback, useEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { AlertTriangle, CheckCircle2, FileText, Loader2, X, XCircle } from 'lucide-react'
import { prescripcionesApi, PrescripcionElectronica } from '@/lib/prescripcionesApi'

export type EmisionModalVariant = 'success' | 'warning' | 'error'

export type EmisionModalState =
  | { phase: 'idle' }
  | { phase: 'loading'; progress?: { current: number; total: number } }
  | {
      phase: 'result'
      variant: EmisionModalVariant
      title: string
      message: string
      pdfId?: string
    }

export interface EmisionResultInput {
  variant: EmisionModalVariant
  title: string
  message: string
  pdfId?: string
}

export function useEmisionModal() {
  const [state, setState] = useState<EmisionModalState>({ phase: 'idle' })

  const startLoading = useCallback((progress?: { current: number; total: number }) => {
    setState({ phase: 'loading', progress })
  }, [])

  const showResult = useCallback((res: EmisionResultInput) => {
    setState({
      phase: 'result',
      variant: res.variant,
      title: res.title,
      message: res.message,
      pdfId: res.pdfId,
    })
  }, [])

  const showFromPrescripcionResult = useCallback(
    (
      res: { prescripcion: PrescripcionElectronica; whatsapp?: any },
      opts?: { pdfId?: string }
    ) => {
      const p = res.prescripcion
      const pdfId = opts?.pdfId

      if (p.estado === 'error_emision') {
        setState({
          phase: 'result',
          variant: 'warning',
          title: 'Validación externa demorada',
          message:
            'Geclisa guardó el pedido, pero el validador electrónico demoró en responder. Se reintentará automáticamente en segundo plano.',
        })
        return
      }

      if (p.estado === 'emitida_fallback_local') {
        const extra =
          p.estado_emision_externa === 'requiere_revision'
            ? ' No se envió automáticamente por WhatsApp.'
            : ''
        setState({
          phase: 'result',
          variant: 'warning',
          title: 'Guardado en modo respaldo (requiere revisión)',
          message:
            (p.fallback_motivo ||
              'El validador electrónico no respondió. Se generó un respaldo local sin firma electrónica.') +
            extra,
          pdfId,
        })
        return
      }

      if (res.whatsapp && res.whatsapp.success === false) {
        setState({
          phase: 'result',
          variant: 'warning',
          title: 'Pedido emitido, pero falló el envío por WhatsApp',
          message: `El pedido electrónico es válido y quedó guardado. No lo vuelvas a emitir; reenvialo desde el historial. Detalle: ${
            res.whatsapp.error || 'Error de envío'
          }`,
          pdfId,
        })
        return
      }

      const waOk = Boolean(res.whatsapp && res.whatsapp.success)
      setState({
        phase: 'result',
        variant: 'success',
        title: waOk ? 'Pedido emitido y enviado' : 'Pedido emitido correctamente',
        message: waOk
          ? 'El pedido electrónico se generó correctamente y se envió por WhatsApp al paciente.'
          : 'El pedido electrónico se generó y validó correctamente.',
        pdfId,
      })
    },
    []
  )

  const showFromError = useCallback((err: any) => {
    const msg = String(err?.message || '')
    const isTimeout =
      err?.status === 504 ||
      /timeout|tiempo de espera|aborted|abort/i.test(msg)

    if (isTimeout) {
      setState({
        phase: 'result',
        variant: 'error',
        title: 'Tiempo de espera agotado',
        message:
          'No se recibió respuesta a tiempo. Verificá si el pedido ya figura en el historial antes de volver a emitir.',
      })
      return
    }

    setState({
      phase: 'result',
      variant: 'error',
      title: 'No se pudo completar la emisión',
      message: msg || 'Ocurrió un error al emitir el pedido médico.',
    })
  }, [])

  const close = useCallback(() => {
    setState({ phase: 'idle' })
  }, [])

  return {
    state,
    startLoading,
    showResult,
    showFromPrescripcionResult,
    showFromError,
    close,
  }
}

interface ModalEmitiendoPrescripcionProps {
  state: EmisionModalState
  onClose: () => void
}

const DELAY_NOTICE_SECONDS = 15
const CLEAN_SUCCESS_AUTOCLOSE_MS = 1800

export default function ModalEmitiendoPrescripcion({
  state,
  onClose,
}: ModalEmitiendoPrescripcionProps) {
  const [elapsedSec, setElapsedSec] = useState(0)
  const closedOnceRef = useRef(false)

  const safeClose = useCallback(() => {
    if (closedOnceRef.current) return
    closedOnceRef.current = true
    onClose()
  }, [onClose])

  useEffect(() => {
    if (state.phase !== 'idle') {
      closedOnceRef.current = false
    }
  }, [state.phase])

  const progressCurrent = state.phase === 'loading' ? state.progress?.current : undefined

  // Timer aislado dentro del modal: no re-renderiza el formulario padre cada segundo
  useEffect(() => {
    if (state.phase !== 'loading') {
      setElapsedSec(0)
      return
    }
    setElapsedSec(0)
    const id = window.setInterval(() => {
      setElapsedSec((prev) => prev + 1)
    }, 1000)
    return () => window.clearInterval(id)
  }, [state.phase, progressCurrent])

  // Política asimétrica: auto-cierre solo en éxito limpio sin acción de PDF
  useEffect(() => {
    if (state.phase !== 'result') return
    if (state.variant !== 'success' || state.pdfId) return
    const t = window.setTimeout(() => {
      safeClose()
    }, CLEAN_SUCCESS_AUTOCLOSE_MS)
    return () => window.clearTimeout(t)
  }, [state, safeClose])

  // Interceptar Escape: bloqueado durante loading, permitido en result
  useEffect(() => {
    if (state.phase === 'idle') return
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.preventDefault()
        e.stopPropagation()
        if (state.phase === 'result') {
          safeClose()
        }
      }
    }
    window.addEventListener('keydown', onKeyDown, true)
    return () => window.removeEventListener('keydown', onKeyDown, true)
  }, [state.phase, safeClose])

  if (state.phase === 'idle' || typeof document === 'undefined') return null

  const isLoading = state.phase === 'loading'
  const showDelayNotice = isLoading && elapsedSec >= DELAY_NOTICE_SECONDS

  return createPortal(
    <div
      className="fixed inset-0 z-[65] flex items-center justify-center bg-slate-900/55 p-4 backdrop-blur-[2px]"
      onClick={(e) => {
        e.stopPropagation()
        if (state.phase === 'result') {
          safeClose()
        }
      }}
      role="alertdialog"
      aria-modal="true"
      aria-busy={isLoading ? 'true' : 'false'}
      aria-labelledby="modal-emision-title"
      aria-describedby="modal-emision-desc"
    >
      <div
        className="w-full max-w-md rounded-2xl border border-slate-200 bg-white p-6 shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        {isLoading ? (
          <div className="flex flex-col items-center text-center space-y-3">
            <div className="flex h-12 w-12 items-center justify-center rounded-2xl bg-teal-50 text-teal-600">
              <Loader2 className="h-6 w-6 animate-spin" />
            </div>
            <div className="space-y-1">
              <h3 id="modal-emision-title" className="text-base font-bold text-slate-900">
                Emitiendo pedido médico...
              </h3>
              <p
                id="modal-emision-desc"
                className="text-xs text-slate-600"
                aria-live="polite"
              >
                {state.progress
                  ? `Firmando ${state.progress.current} de ${state.progress.total}...`
                  : 'Validando y registrando el pedido electrónico...'}
              </p>
            </div>
            <p className="text-[11px] font-mono text-slate-400" aria-hidden="true">
              {elapsedSec}s
            </p>
            {showDelayNotice && (
              <div
                className="flex items-start gap-2 rounded-xl border border-amber-200 bg-amber-50 p-3 text-left text-xs text-amber-900"
                aria-live="polite"
              >
                <AlertTriangle className="h-4 w-4 shrink-0 mt-0.5 text-amber-600" />
                <span>
                  El validador electrónico está demorando más de lo habitual. No cierres ni recargues esta ventana.
                </span>
              </div>
            )}
          </div>
        ) : (
          <div className="space-y-4">
            <div className="flex items-start justify-between gap-3">
              <div className="flex items-start gap-3">
                <div
                  className={`flex h-10 w-10 shrink-0 items-center justify-center rounded-xl ${
                    state.variant === 'success'
                      ? 'bg-emerald-50 text-emerald-600'
                      : state.variant === 'warning'
                      ? 'bg-amber-50 text-amber-600'
                      : 'bg-red-50 text-red-600'
                  }`}
                >
                  {state.variant === 'success' ? (
                    <CheckCircle2 className="h-5 w-5" />
                  ) : state.variant === 'warning' ? (
                    <AlertTriangle className="h-5 w-5" />
                  ) : (
                    <XCircle className="h-5 w-5" />
                  )}
                </div>
                <div className="space-y-1">
                  <h3 id="modal-emision-title" className="text-sm font-bold text-slate-900">
                    {state.title}
                  </h3>
                  <p
                    id="modal-emision-desc"
                    className="text-xs leading-relaxed text-slate-600"
                    aria-live="polite"
                  >
                    {state.message}
                  </p>
                </div>
              </div>
              <button
                type="button"
                onClick={safeClose}
                aria-label="Cerrar"
                className="rounded-lg p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-700"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            <div className="flex items-center justify-end gap-2 pt-2 border-t border-slate-100">
              {state.pdfId && (
                <button
                  type="button"
                  onClick={() => {
                    prescripcionesApi.abrirPdf(state.pdfId!).catch(() => {})
                  }}
                  className="inline-flex items-center gap-1.5 rounded-xl border border-teal-200 bg-teal-50 px-3.5 py-2 text-xs font-semibold text-teal-800 hover:bg-teal-100"
                >
                  <FileText className="h-3.5 w-3.5" />
                  Abrir PDF
                </button>
              )}
              <button
                type="button"
                onClick={safeClose}
                className={`rounded-xl px-4 py-2 text-xs font-bold text-white ${
                  state.variant === 'success'
                    ? 'bg-emerald-600 hover:bg-emerald-700'
                    : state.variant === 'warning'
                    ? 'bg-amber-600 hover:bg-amber-700'
                    : 'bg-slate-700 hover:bg-slate-800'
                }`}
              >
                {state.variant === 'success' ? 'Cerrar' : 'Entendido'}
              </button>
            </div>
          </div>
        )}
      </div>
    </div>,
    document.body
  )
}
