'use client'

import React from 'react'

interface EncuestaPracticaTogglesProps {
  codigo: string
  habilitarD1: boolean
  habilitarD30: boolean
  disabled?: boolean
  onToggle: (codigo: string, nextD1: boolean, nextD30: boolean) => void
}

export function EncuestaPracticaToggles({
  codigo,
  habilitarD1,
  habilitarD30,
  disabled = false,
  onToggle,
}: EncuestaPracticaTogglesProps) {
  if (!codigo) return null
  return (
    <div className="inline-flex items-center gap-1.5 ml-1">
      <button
        type="button"
        disabled={disabled}
        onClick={() => onToggle(codigo, !habilitarD1, habilitarD30)}
        title="Habilitar Encuesta Quirófano D+1 para este código de práctica"
        className={`px-1.5 py-0.5 rounded text-[10px] font-bold border transition ${
          habilitarD1
            ? 'bg-emerald-100 text-emerald-800 border-emerald-300 dark:bg-emerald-950/60 dark:text-emerald-300 dark:border-emerald-800'
            : 'bg-slate-100 text-slate-500 border-slate-200 dark:bg-slate-800 dark:text-slate-400 dark:border-slate-700'
        } disabled:opacity-50`}
      >
        Enc D+1
      </button>
      <button
        type="button"
        disabled={disabled}
        onClick={() => onToggle(codigo, habilitarD1, !habilitarD30)}
        title="Habilitar Encuesta Resultados Quirúrgicos D+30 para este código de práctica"
        className={`px-1.5 py-0.5 rounded text-[10px] font-bold border transition ${
          habilitarD30
            ? 'bg-cyan-100 text-cyan-800 border-cyan-300 dark:bg-cyan-950/60 dark:text-cyan-300 dark:border-cyan-800'
            : 'bg-slate-100 text-slate-500 border-slate-200 dark:bg-slate-800 dark:text-slate-400 dark:border-slate-700'
        } disabled:opacity-50`}
      >
        Enc D+30
      </button>
    </div>
  )
}
