'use client'

import React, { useEffect, useRef, useState } from 'react'
import { CheckCircle2, Clock, Droplets, Loader2, X } from 'lucide-react'
import { EstadoDilatacion, TurnoDilatacionRecord } from '@/lib/misPacientesApi'
import { formatDilatacionBadge } from './turnoVisualState'

interface EstadoDilatacionPopoverProps {
  dilatacion: TurnoDilatacionRecord | null | undefined
  nowMs: number
  isEnCurso?: boolean
  canEnCurso?: boolean
  canMutateDilatacion: boolean
  disabled?: boolean
  onSelectEnCurso?: () => void
  onSelectDilatacion: (estado: EstadoDilatacion | null) => Promise<void>
}

export default function EstadoDilatacionPopover({
  dilatacion,
  nowMs,
  isEnCurso = false,
  canEnCurso = false,
  canMutateDilatacion,
  disabled = false,
  onSelectEnCurso,
  onSelectDilatacion,
}: EstadoDilatacionPopoverProps) {
  const [open, setOpen] = useState(false)
  const [submitting, setSubmitting] = useState(false)
  const containerRef = useRef<HTMLDivElement | null>(null)

  useEffect(() => {
    if (!open) return
    const onOutside = (ev: MouseEvent) => {
      if (containerRef.current && !containerRef.current.contains(ev.target as Node)) {
        setOpen(false)
      }
    }
    const onEsc = (ev: KeyboardEvent) => {
      if (ev.key === 'Escape') setOpen(false)
    }
    document.addEventListener('mousedown', onOutside)
    document.addEventListener('keydown', onEsc)
    return () => {
      document.removeEventListener('mousedown', onOutside)
      document.removeEventListener('keydown', onEsc)
    }
  }, [open])

  const badge = formatDilatacionBadge(dilatacion, nowMs)
  const activeEstado = dilatacion?.estado ?? null

  const buttonLabel = badge
    ? activeEstado === 'DILATADO'
      ? 'Dilatado'
      : activeEstado === 'DILATAR_CON_CICLO'
        ? 'Ciclo'
        : 'Dilatando'
    : isEnCurso
      ? 'En curso'
      : 'Estado'

  const buttonStyleClass = badge
    ? badge.buttonClass
    : isEnCurso
      ? 'border-teal-700 bg-teal-600 text-white hover:bg-teal-700'
      : 'border-slate-200 bg-white/95 text-slate-700 hover:bg-white'

  const handleChooseDilatacion = async (estado: EstadoDilatacion | null) => {
    setSubmitting(true)
    try {
      await onSelectDilatacion(estado)
      setOpen(false)
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div ref={containerRef} className="relative inline-flex">
      <button
        type="button"
        disabled={disabled || submitting}
        onClick={(ev) => {
          ev.stopPropagation()
          setOpen((prev) => !prev)
        }}
        title={badge?.tooltip || 'Cambiar estado del turno o dilatación'}
        className={`inline-flex shrink-0 items-center gap-1 whitespace-nowrap rounded-lg border px-2.5 py-1.5 text-xs font-medium disabled:opacity-50 ${buttonStyleClass}`}
      >
        {submitting ? (
          <Loader2 className="h-3.5 w-3.5 animate-spin" />
        ) : badge ? (
          <Droplets className="h-3.5 w-3.5" />
        ) : (
          <Clock className={`h-3.5 w-3.5 ${isEnCurso ? 'text-white' : 'text-teal-600'}`} />
        )}
        {buttonLabel}
      </button>

      {open && (
        <div
          onClick={(ev) => ev.stopPropagation()}
          className="absolute right-0 top-full z-40 mt-1.5 w-56 rounded-xl border border-slate-200 bg-white p-1.5 shadow-lg"
        >
          {canEnCurso && onSelectEnCurso && (
            <>
              <button
                type="button"
                disabled={submitting}
                onClick={() => {
                  setOpen(false)
                  onSelectEnCurso()
                }}
                className="flex w-full items-center gap-2 rounded-lg px-2.5 py-2 text-left text-xs font-medium text-slate-800 hover:bg-teal-50 hover:text-teal-900 disabled:opacity-50"
              >
                <Clock className="h-3.5 w-3.5 text-teal-600" />
                En curso (Geclisa)
              </button>
              <div className="my-1 border-t border-slate-100" />
            </>
          )}

          {canMutateDilatacion && (
            <div className="space-y-0.5">
              <button
                type="button"
                disabled={submitting}
                onClick={() => handleChooseDilatacion('DILATANDO')}
                className={`flex w-full items-center justify-between rounded-lg px-2.5 py-2 text-left text-xs font-semibold hover:bg-blue-50 disabled:opacity-50 ${
                  activeEstado === 'DILATANDO' ? 'bg-blue-50 text-blue-800' : 'text-slate-700'
                }`}
              >
                <span className="flex items-center gap-2">
                  <Droplets className="h-3.5 w-3.5 text-blue-600" />
                  DILATANDO
                </span>
                {activeEstado === 'DILATANDO' && <CheckCircle2 className="h-3.5 w-3.5 text-blue-600" />}
              </button>

              <button
                type="button"
                disabled={submitting}
                onClick={() => handleChooseDilatacion('DILATAR_CON_CICLO')}
                className={`flex w-full items-center justify-between rounded-lg px-2.5 py-2 text-left text-xs font-semibold hover:bg-purple-50 disabled:opacity-50 ${
                  activeEstado === 'DILATAR_CON_CICLO' ? 'bg-purple-50 text-purple-800' : 'text-slate-700'
                }`}
              >
                <span className="flex items-center gap-2">
                  <Droplets className="h-3.5 w-3.5 text-purple-600" />
                  DILATAR CON CICLO
                </span>
                {activeEstado === 'DILATAR_CON_CICLO' && (
                  <CheckCircle2 className="h-3.5 w-3.5 text-purple-600" />
                )}
              </button>

              <button
                type="button"
                disabled={submitting}
                onClick={() => handleChooseDilatacion('DILATADO')}
                className={`flex w-full items-center justify-between rounded-lg px-2.5 py-2 text-left text-xs font-semibold hover:bg-emerald-50 disabled:opacity-50 ${
                  activeEstado === 'DILATADO' ? 'bg-emerald-50 text-emerald-800' : 'text-slate-700'
                }`}
              >
                <span className="flex items-center gap-2">
                  <CheckCircle2 className="h-3.5 w-3.5 text-emerald-600" />
                  DILATADO
                </span>
                {activeEstado === 'DILATADO' && <CheckCircle2 className="h-3.5 w-3.5 text-emerald-600" />}
              </button>

              {activeEstado && (
                <>
                  <div className="my-1 border-t border-slate-100" />
                  <button
                    type="button"
                    disabled={submitting}
                    onClick={() => handleChooseDilatacion(null)}
                    className="flex w-full items-center gap-2 rounded-lg px-2.5 py-2 text-left text-xs font-medium text-slate-600 hover:bg-slate-100 disabled:opacity-50"
                  >
                    <X className="h-3.5 w-3.5 text-slate-500" />
                    Quitar estado
                  </button>
                </>
              )}
            </div>
          )}
        </div>
      )}
    </div>
  )
}
