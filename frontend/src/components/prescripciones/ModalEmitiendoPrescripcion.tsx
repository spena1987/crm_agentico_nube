'use client'

import React, { useCallback, useEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { AlertTriangle, CheckCircle2, FileText, Loader2, X, XCircle } from 'lucide-react'
import { prescripcionesApi, PrescripcionElectronica } from '@/lib/prescripcionesApi'

export type EmisionModalVariant = 'success' | 'warning' | 'error'
export type EmisionModalOperation = 'emision' | 'anulacion'

export type EmisionModalState =
  | { phase: 'idle' }
  | { phase: 'confirm_anulacion'; docLabel: string; docSummary?: string }
  | {
      phase: 'loading'
      operation?: EmisionModalOperation
      progress?: { current: number; total: number }
    }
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

export interface AnulacionTarget {
  id: string
  version: number
  docLabel: string
  docSummary?: string
  notificarWhatsapp?: boolean
  esDelegadaCaminoB?: boolean
}

export interface AnulacionCallbacks {
  onUpdated?: () => Promise<void> | void
  onUnauthorized?: () => void
}

export function useEmisionModal() {
  const [state, setState] = useState<EmisionModalState>({ phase: 'idle' })
  const anulacionTargetRef = useRef<{
    target: AnulacionTarget
    callbacks: AnulacionCallbacks
  } | null>(null)
  const anulacionInFlightRef = useRef(false)

  const startLoading = useCallback(
    (progress?: { current: number; total: number }, operation: EmisionModalOperation = 'emision') => {
      setState({ phase: 'loading', operation, progress })
    },
    []
  )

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

  const showFromAnulacionResult = useCallback(
    (res: { prescripcion: PrescripcionElectronica; whatsapp_anulacion?: any }) => {
      const p = res.prescripcion
      const qbi2Failed = p.estado_anulacion_externa === 'fallida'
      const waFailed = Boolean(res.whatsapp_anulacion && res.whatsapp_anulacion.success === false)

      if (qbi2Failed || waFailed) {
        const warnings: string[] = []
        if (qbi2Failed) {
          warnings.push(
            `Anulada en Geclisa, pero no se pudo confirmar la baja en el validador externo (QBI2). El documento podría seguir activo en farmacias hasta regularizarse.${
              p.anulacion_externa_error ? ` Detalle: ${p.anulacion_externa_error}` : ''
            }`
          )
        }
        if (waFailed) {
          warnings.push(
            `Falló el aviso de anulación por WhatsApp. Contactá telefónicamente al paciente para informar que el documento ya no es válido.${
              res.whatsapp_anulacion?.error ? ` Detalle: ${res.whatsapp_anulacion.error}` : ''
            }`
          )
        }
        setState({
          phase: 'result',
          variant: 'warning',
          title: qbi2Failed
            ? 'Anulado en CRM, pendiente en emisor externo'
            : 'Anulación completada sin aviso por WhatsApp',
          message: warnings.join(' '),
        })
        return
      }

      const waOk = Boolean(res.whatsapp_anulacion && res.whatsapp_anulacion.success)
      setState({
        phase: 'result',
        variant: 'success',
        title: 'Anulación completada',
        message: waOk
          ? 'El pedido fue anulado correctamente y se envió el aviso al paciente por WhatsApp.'
          : 'El pedido fue anulado correctamente.',
      })
    },
    []
  )

  const showFromError = useCallback(
    (err: any, operation: EmisionModalOperation = 'emision') => {
      const msg = String(err?.message || '')
      const isTimeout =
        err?.status === 504 || /timeout|tiempo de espera|aborted|abort/i.test(msg)

      if (operation === 'anulacion') {
        if (isTimeout) {
          setState({
            phase: 'result',
            variant: 'warning',
            title: 'La solicitud demoró demasiado',
            message:
              'No recibimos confirmación a tiempo. La anulación podría haberse procesado igualmente. Verificá el estado en el listado antes de volver a intentarlo.',
          })
          return
        }
        if (err?.status === 409) {
          setState({
            phase: 'result',
            variant: 'error',
            title: 'No se pudo anular el documento',
            message:
              msg ||
              'Este documento ya estaba anulado o su estado actual no permite anularlo. Se actualizó el listado.',
          })
          return
        }
        setState({
          phase: 'result',
          variant: 'error',
          title: 'Error al anular el documento',
          message: msg || 'No se pudo completar la anulación.',
        })
        return
      }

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
    },
    []
  )

  const close = useCallback(() => {
    anulacionTargetRef.current = null
    setState({ phase: 'idle' })
  }, [])

  const iniciarAnulacion = useCallback(
    (target: AnulacionTarget, callbacks: AnulacionCallbacks = {}) => {
      if (anulacionInFlightRef.current) return
      anulacionTargetRef.current = { target, callbacks }
      setState({
        phase: 'confirm_anulacion',
        docLabel: target.docLabel,
        docSummary: target.docSummary,
      })
    },
    []
  )

  const confirmarAnulacion = useCallback(
    async (rawMotivo: string) => {
      const ctx = anulacionTargetRef.current
      if (!ctx || anulacionInFlightRef.current) return
      const motivo = rawMotivo.trim()
      if (motivo.length < 3) return

      anulacionInFlightRef.current = true
      setState({ phase: 'loading', operation: 'anulacion' })

      try {
        const res = await prescripcionesApi.anular(ctx.target.id, {
          expected_version: ctx.target.version,
          motivo,
          notificar_whatsapp: ctx.target.notificarWhatsapp ?? true,
        })
        await ctx.callbacks.onUpdated?.()
        showFromAnulacionResult(res)
      } catch (err: any) {
        if (err?.status === 401) {
          if (ctx.target.esDelegadaCaminoB) {
            await ctx.callbacks.onUpdated?.()
            setState({
              phase: 'result',
              variant: 'warning',
              title: 'Sesión del médico vencida',
              message:
                'Venció la sesión Geclisa (Camino B) del médico asignado. La anulación quedó en estado pendiente (envío de WhatsApp bloqueado). Cargá la sesión B del médico y volvé a anular.',
            })
          } else if (ctx.callbacks.onUnauthorized) {
            close()
            ctx.callbacks.onUnauthorized()
          } else {
            setState({
              phase: 'result',
              variant: 'error',
              title: 'Sesión Geclisa vencida',
              message:
                'Tu sesión Geclisa expiró o no está activa. Iniciá sesión nuevamente para anular el pedido.',
            })
          }
        } else {
          if (err?.status === 409 || err?.status === 504) {
            await ctx.callbacks.onUpdated?.()
          }
          showFromError(err, 'anulacion')
        }
      } finally {
        anulacionInFlightRef.current = false
      }
    },
    [close, showFromAnulacionResult, showFromError]
  )

  return {
    state,
    startLoading,
    showResult,
    showFromPrescripcionResult,
    showFromAnulacionResult,
    showFromError,
    iniciarAnulacion,
    confirmarAnulacion,
    close,
  }
}

interface ModalEmitiendoPrescripcionProps {
  state: EmisionModalState
  onClose: () => void
  onConfirmAnulacion?: (motivo: string) => void
}

const DELAY_NOTICE_SECONDS = 15
const CLEAN_SUCCESS_AUTOCLOSE_MS = 1800

export default function ModalEmitiendoPrescripcion({
  state,
  onClose,
  onConfirmAnulacion,
}: ModalEmitiendoPrescripcionProps) {
  const [elapsedSec, setElapsedSec] = useState(0)
  const [motivo, setMotivo] = useState('')
  const [touched, setTouched] = useState(false)
  const closedOnceRef = useRef(false)
  const textareaRef = useRef<HTMLTextAreaElement | null>(null)

  const safeClose = useCallback(() => {
    if (closedOnceRef.current) return
    closedOnceRef.current = true
    onClose()
  }, [onClose])

  useEffect(() => {
    if (state.phase !== 'idle') {
      closedOnceRef.current = false
    }
    if (state.phase === 'confirm_anulacion') {
      setMotivo('')
      setTouched(false)
      const t = window.setTimeout(() => {
        textareaRef.current?.focus()
      }, 30)
      return () => window.clearTimeout(t)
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

  // Interceptar Escape: bloqueado durante loading, permitido en confirm_anulacion y result
  useEffect(() => {
    if (state.phase === 'idle') return
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.preventDefault()
        e.stopPropagation()
        if (state.phase === 'result' || state.phase === 'confirm_anulacion') {
          safeClose()
        }
      }
    }
    window.addEventListener('keydown', onKeyDown, true)
    return () => window.removeEventListener('keydown', onKeyDown, true)
  }, [state.phase, safeClose])

  if (state.phase === 'idle' || typeof document === 'undefined') return null

  const isLoading = state.phase === 'loading'
  const isAnulacionLoading = isLoading && state.operation === 'anulacion'
  const showDelayNotice = isLoading && elapsedSec >= DELAY_NOTICE_SECONDS
  const motivoValido = motivo.trim().length >= 3
  const showMinError = touched && !motivoValido

  return createPortal(
    <div
      className="fixed inset-0 z-[65] flex items-center justify-center bg-slate-900/55 p-4 backdrop-blur-[2px]"
      onClick={(e) => {
        e.stopPropagation()
        if (state.phase === 'result' || state.phase === 'confirm_anulacion') {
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
        {state.phase === 'confirm_anulacion' ? (
          <div className="space-y-4">
            <div className="flex items-start justify-between gap-3">
              <div className="flex items-start gap-3">
                <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-red-50 text-red-600">
                  <AlertTriangle className="h-5 w-5" />
                </div>
                <div className="space-y-1">
                  <h3 id="modal-emision-title" className="text-sm font-bold text-slate-900">
                    Anular {state.docLabel}
                  </h3>
                  <p id="modal-emision-desc" className="text-xs text-red-700 font-medium">
                    Esta acción es irreversible. El documento quedará anulado y no podrá reutilizarse.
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

            {state.docSummary && (
              <div className="rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-xs text-slate-700">
                {state.docSummary}
              </div>
            )}

            <div className="space-y-1.5">
              <label
                htmlFor="modal-anulacion-motivo"
                className="block text-xs font-semibold text-slate-700"
              >
                Motivo de la anulación *
              </label>
              <textarea
                ref={textareaRef}
                id="modal-anulacion-motivo"
                rows={3}
                value={motivo}
                onChange={(e) => setMotivo(e.target.value)}
                onBlur={() => setTouched(true)}
                onKeyDown={(e) => {
                  if ((e.ctrlKey || e.metaKey) && e.key === 'Enter' && motivoValido) {
                    e.preventDefault()
                    onConfirmAnulacion?.(motivo.trim())
                  }
                }}
                aria-required="true"
                aria-invalid={showMinError}
                aria-describedby="modal-anulacion-help"
                placeholder="Ej.: Error en la indicación, documento duplicado, cambio solicitado por el paciente..."
                className={`w-full rounded-xl border bg-white text-slate-900 placeholder:text-slate-400 px-3 py-2 text-xs leading-relaxed focus:outline-none ${
                  showMinError
                    ? 'border-red-300 bg-red-50/40 focus:border-red-500'
                    : 'border-slate-200 focus:border-red-400'
                }`}
              />
              <p
                id="modal-anulacion-help"
                className={`text-[11px] ${showMinError ? 'text-red-600 font-medium' : 'text-slate-500'}`}
              >
                {showMinError
                  ? 'Ingresá al menos 3 caracteres para describir el motivo.'
                  : 'Mínimo 3 caracteres. Ctrl+Enter para confirmar.'}
              </p>
            </div>

            <div className="flex items-center justify-end gap-2 pt-2 border-t border-slate-100">
              <button
                type="button"
                onClick={safeClose}
                className="rounded-xl border border-slate-200 px-3.5 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50"
              >
                Volver
              </button>
              <button
                type="button"
                disabled={!motivoValido}
                onClick={() => {
                  setTouched(true)
                  if (motivoValido) {
                    onConfirmAnulacion?.(motivo.trim())
                  }
                }}
                className="rounded-xl bg-red-600 px-4 py-2 text-xs font-bold text-white hover:bg-red-700 disabled:opacity-50"
              >
                Confirmar anulación
              </button>
            </div>
          </div>
        ) : isLoading ? (
          <div className="flex flex-col items-center text-center space-y-3">
            <div
              className={`flex h-12 w-12 items-center justify-center rounded-2xl ${
                isAnulacionLoading ? 'bg-red-50 text-red-600' : 'bg-teal-50 text-teal-600'
              }`}
            >
              <Loader2 className="h-6 w-6 animate-spin" />
            </div>
            <div className="space-y-1">
              <h3 id="modal-emision-title" className="text-base font-bold text-slate-900">
                {isAnulacionLoading ? 'Anulando pedido médico...' : 'Emitiendo pedido médico...'}
              </h3>
              <p
                id="modal-emision-desc"
                className="text-xs text-slate-600"
                aria-live="polite"
              >
                {state.progress
                  ? `Firmando ${state.progress.current} de ${state.progress.total}...`
                  : isAnulacionLoading
                  ? 'Procesando anulación en Geclisa / QBI2...'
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
