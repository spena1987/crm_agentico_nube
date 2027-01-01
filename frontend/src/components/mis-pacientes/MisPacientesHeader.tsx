'use client'

import React from 'react'
import {
  Calendar,
  ChevronLeft,
  ChevronRight,
  KeyRound,
  RefreshCw,
  ShieldCheck,
  Stethoscope,
} from 'lucide-react'
import { SesionGeclisaEstado } from '@/lib/prescripcionesApi'

interface NivelPrivacidadOption {
  id: number
  label: string
}

interface MisPacientesHeaderProps {
  fecha: string
  onFechaChange: (nuevaFecha: string) => void
  onHoy: () => void
  onStepDia: (delta: number) => void
  onRefresh: () => void
  loading: boolean
  sesionEstado: SesionGeclisaEstado | null
  onAbrirModalSesion: () => void
  nivelesPrivacidad: NivelPrivacidadOption[]
  nivelPrivacidadId: number | ''
  onCambiarPrivacidad: (nivelId: number) => void
  savingPrivacidad: boolean
  showGeclisaControls?: boolean
  subtitle?: string
}

export default function MisPacientesHeader({
  fecha,
  onFechaChange,
  onHoy,
  onStepDia,
  onRefresh,
  loading,
  sesionEstado,
  onAbrirModalSesion,
  nivelesPrivacidad,
  nivelPrivacidadId,
  onCambiarPrivacidad,
  savingPrivacidad,
  showGeclisaControls = true,
  subtitle = 'Agenda ambulatoria Geclisa y acceso directo a Historia Clínica',
}: MisPacientesHeaderProps) {
  return (
    <div className="w-full rounded-2xl border border-slate-200 bg-white p-4 shadow-xs">
      <div className="flex min-h-[40px] flex-col gap-3 lg:flex-row lg:items-center lg:justify-between">
        <div className="flex items-center gap-3">
          <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-teal-50 text-teal-700">
            <Stethoscope className="h-5 w-5" />
          </div>
          <div>
            <h1 className="text-lg font-bold text-slate-900">Mis Pacientes</h1>
            <p className="text-xs text-slate-500">{subtitle}</p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={onHoy}
            className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50"
          >
            <Calendar className="h-3.5 w-3.5 text-teal-700" />
            Hoy
          </button>

          <div className="flex items-center rounded-xl border border-slate-200 bg-slate-50 p-0.5">
            <button
              type="button"
              onClick={() => onStepDia(-1)}
              className="rounded-lg p-1.5 text-slate-600 hover:bg-white hover:text-slate-900"
              title="Día anterior"
            >
              <ChevronLeft className="h-4 w-4" />
            </button>
            <input
              type="date"
              value={fecha}
              onChange={(e) => {
                if (e.target.value) onFechaChange(e.target.value)
              }}
              className="bg-transparent px-2 py-1 text-xs font-semibold text-slate-800 focus:outline-none"
            />
            <button
              type="button"
              onClick={() => onStepDia(1)}
              className="rounded-lg p-1.5 text-slate-600 hover:bg-white hover:text-slate-900"
              title="Día siguiente"
            >
              <ChevronRight className="h-4 w-4" />
            </button>
          </div>

          {showGeclisaControls && nivelesPrivacidad.length > 0 && (
            <select
              value={nivelPrivacidadId}
              disabled={savingPrivacidad}
              onChange={(e) => {
                const val = Number(e.target.value)
                if (val) onCambiarPrivacidad(val)
              }}
              aria-label="Nivel de privacidad"
              className="rounded-xl border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 focus:border-teal-500 focus:outline-none disabled:opacity-50"
            >
              <option value="">Privacidad...</option>
              {nivelesPrivacidad.map((n) => (
                <option key={n.id} value={n.id}>
                  {n.label}
                </option>
              ))}
            </select>
          )}

          <button
            type="button"
            onClick={onRefresh}
            disabled={loading}
            className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-50"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} />
            Actualizar
          </button>

          {showGeclisaControls && (
            <button
              type="button"
              onClick={onAbrirModalSesion}
              className={`inline-flex items-center gap-1.5 rounded-xl border px-3 py-1.5 text-xs font-semibold transition ${
                sesionEstado?.activa
                  ? 'border-emerald-200 bg-emerald-50 text-emerald-800 hover:bg-emerald-100'
                  : 'border-amber-200 bg-amber-50 text-amber-800 hover:bg-amber-100'
              }`}
            >
              {sesionEstado?.activa ? (
                <>
                  <ShieldCheck className="h-3.5 w-3.5" />
                  Geclisa: {sesionEstado.geclisa_username}
                </>
              ) : (
                <>
                  <KeyRound className="h-3.5 w-3.5" />
                  Iniciar sesión Geclisa
                </>
              )}
            </button>
          )}
        </div>
      </div>
    </div>
  )
}
