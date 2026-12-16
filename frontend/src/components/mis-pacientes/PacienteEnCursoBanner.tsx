'use client'

import React from 'react'
import { Clock, FileText, XCircle } from 'lucide-react'

interface PacienteEnCursoBannerProps {
  pacienteEnCurso: any
  onCerrarEnCurso: () => void
  onAbrirHistoriaClinica: (item: any) => void
  busy: boolean
}

export default function PacienteEnCursoBanner({
  pacienteEnCurso,
  onCerrarEnCurso,
  onAbrirHistoriaClinica,
  busy,
}: PacienteEnCursoBannerProps) {
  if (!pacienteEnCurso) return null

  const nombre =
    pacienteEnCurso.pacienteNombre ||
    pacienteEnCurso.nombreCompleto ||
    pacienteEnCurso.apellidoNombre ||
    pacienteEnCurso.paciente ||
    null

  if (!nombre && !pacienteEnCurso.turnoId && !pacienteEnCurso.meId && !pacienteEnCurso.fichaId) {
    return null
  }

  return (
    <div className="flex flex-col gap-3 rounded-2xl border border-teal-200 bg-teal-50/80 p-4 sm:flex-row sm:items-center sm:justify-between">
      <div className="flex items-center gap-3">
        <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-teal-600 text-white">
          <Clock className="h-4 w-4" />
        </div>
        <div>
          <div className="text-[11px] font-semibold uppercase tracking-wide text-teal-800">
            Paciente en consultorio (en curso)
          </div>
          <div className="text-sm font-bold text-slate-900">
            {nombre || `Atención #${pacienteEnCurso.meId || pacienteEnCurso.turnoId}`}
          </div>
        </div>
      </div>

      <div className="flex items-center gap-2">
        {(pacienteEnCurso.fichaId || pacienteEnCurso.ficId) && (
          <button
            type="button"
            disabled={busy}
            onClick={() => onAbrirHistoriaClinica(pacienteEnCurso)}
            className="inline-flex items-center gap-1.5 rounded-xl bg-teal-700 px-3 py-1.5 text-xs font-semibold text-white hover:bg-teal-800 disabled:opacity-50"
          >
            <FileText className="h-3.5 w-3.5" />
            Abrir Historia Clínica
          </button>
        )}
        <button
          type="button"
          disabled={busy}
          onClick={onCerrarEnCurso}
          className="inline-flex items-center gap-1.5 rounded-xl border border-slate-300 bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-50"
        >
          <XCircle className="h-3.5 w-3.5 text-slate-500" />
          Cerrar en curso
        </button>
      </div>
    </div>
  )
}
