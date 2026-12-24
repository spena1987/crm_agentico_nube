'use client'

import React from 'react'
import {
  CheckCircle2,
  Clock,
  Eye,
  FileText,
  UserX,
} from 'lucide-react'
import { TurnoMisPacientes } from '@/lib/misPacientesApi'
import { resolveTurnoVisualState } from './turnoVisualState'

interface TurnoMedicoRowProps {
  turno: TurnoMisPacientes
  nowMs?: number
  selectedLibreKey?: string | null
  onSelectLibre?: (slotKey: string) => void
  busy: boolean
  onMarcarEnCurso: (turno: TurnoMisPacientes) => void
  onMarcarAtendido: (turno: TurnoMisPacientes) => void
  onMarcarNoAtendido: (turno: TurnoMisPacientes) => void
  onAbrirHistoriaClinica: (turno: TurnoMisPacientes) => void
  onDoubleClickAbrir: (turno: TurnoMisPacientes) => void
  onVerDetalle: (turno: TurnoMisPacientes) => void
}

function parseGeclisaTimestamp(fechaStr: unknown, horaStr?: unknown): { hhmm: string; ms: number | null } | null {
  const hRaw = typeof horaStr === 'string' ? horaStr.trim() : ''
  if (typeof fechaStr === 'string' && fechaStr.trim()) {
    const match = fechaStr.match(/T(\d{2}:\d{2})/)
    const datePart = fechaStr.split('T')[0]
    const timePart = hRaw || (match ? match[1] : '')
    const isoCandidate = timePart ? `${datePart}T${timePart}:00` : fechaStr
    const parsed = new Date(isoCandidate)
    const hhmm = timePart || (!Number.isNaN(parsed.getTime()) ? parsed.toTimeString().slice(0, 5) : '')
    return {
      hhmm,
      ms: Number.isNaN(parsed.getTime()) ? null : parsed.getTime(),
    }
  }
  if (hRaw) {
    return { hhmm: hRaw.slice(0, 5), ms: null }
  }
  return null
}

function formatStatusPillLabel(
  turno: TurnoMisPacientes,
  statusLabel: string,
  statusClass: string,
  nowMs?: number
): string {
  const espera = parseGeclisaTimestamp(turno.fechaAdmision || turno.fechaEspera, turno.horaEspera)

  if (statusClass === 'appointment-atendido') {
    const atendido = parseGeclisaTimestamp(
      turno.fechaAtendido || turno.fechaAdmision,
      turno.horaAtendido
    )
    if (espera?.hhmm && atendido?.hhmm) {
      if (espera.ms !== null && atendido.ms !== null) {
        const diffMin = Math.max(0, Math.floor((atendido.ms - espera.ms) / 60000))
        return `${statusLabel} • Ing: ${espera.hhmm} → Ate: ${atendido.hhmm} (${diffMin} min)`
      }
      return `${statusLabel} • Ing: ${espera.hhmm} → Ate: ${atendido.hhmm}`
    }
    if (espera?.hhmm) {
      return `${statusLabel} • Ing: ${espera.hhmm}`
    }
    return statusLabel
  }

  if ((statusClass === 'appointment-espera' || statusClass === 'appointment-sin-turno') && espera) {
    if (espera.ms !== null) {
      const diffMin = Math.floor(((nowMs ?? Date.now()) - espera.ms) / 60000)
      if (diffMin >= 0 && diffMin < 1440) {
        return `${statusLabel} • ${espera.hhmm} (${diffMin} min)`
      }
    }
    return espera.hhmm ? `${statusLabel} • ${espera.hhmm}` : statusLabel
  }

  return statusLabel
}

export default function TurnoMedicoRow({
  turno,
  nowMs,
  selectedLibreKey,
  onSelectLibre,
  busy,
  onMarcarEnCurso,
  onMarcarAtendido,
  onMarcarNoAtendido,
  onAbrirHistoriaClinica,
  onDoubleClickAbrir,
  onVerDetalle,
}: TurnoMedicoRowProps) {
  const visual = resolveTurnoVisualState(turno, selectedLibreKey)
  const pillLabel = formatStatusPillLabel(turno, visual.statusLabel, visual.statusClass, nowMs)
  const isEnCurso = Boolean(turno.enCurso || turno.enConsultorio)
  const isAtendido = turno.atendido === true
  const hasMeId = Boolean(turno.meId && Number(turno.meId) > 0)
  const isNoAtendido = hasMeId && !isAtendido && !isEnCurso
  const hora = (turno.hsIni || turno.hora || turno.horaTurno || '--:--').toString().trim()
  const nombreRaw =
    turno.pacienteNombre ||
    turno.nombreCompleto ||
    turno.apellidoNombre ||
    turno.paciente ||
    (visual.statusLabel || 'Turno Libre')
  const nombre = nombreRaw.toString().replace(/\s+/g, ' ').replace(/\s*,\s*/g, ', ').trim()
  const financiador = (turno.financiador || turno.obraSocial || turno.cobertura || '').toString().trim()
  const financiadorSigla = (turno.financiadorSigla || '').toString().trim()
  const plan = (turno.plan || '').toString().trim()
  const cobertura = financiador ? (plan ? `${financiador} - ${plan}` : financiador) : plan || 'Particular'
  const coberturaLabel = financiadorSigla
    ? plan
      ? `${financiadorSigla} - ${plan}`
      : financiadorSigla
    : cobertura
  const prestacion = (
    turno.nomenclador || turno.prestacion || turno.practica || turno.servicio || ''
  ).toString().trim()
  const meId = turno.meId
  const fichaId = turno.fichaId ?? turno.ficId
  const slotKey = String(turno.guid || turno.id || turno.turnoId || '')
  const requiresReceptionMsg = 'El paciente debe estar recepcionado (en espera con meId) para esta acción'

  return (
    <div
      onClick={() => {
        if (visual.statusClass === 'appointment-libre' && onSelectLibre && slotKey) {
          onSelectLibre(slotKey)
        }
      }}
      onDoubleClick={() => {
        if (!visual.isNonPatientSlot && !visual.hasInconsistencia && fichaId && !busy) {
          onDoubleClickAbrir(turno)
        }
      }}
      title={
        !visual.isNonPatientSlot && fichaId
          ? 'Doble clic para abrir Historia Clínica y marcar atendido'
          : undefined
      }
      className={`${visual.className} mb-1 flex flex-col gap-2 rounded-lg px-3.5 py-2.5 lg:grid lg:h-[68px] lg:grid-cols-[68px_minmax(0,1fr)_auto] lg:items-center lg:gap-3`}
    >
      <div className="flex items-center">
        <span className="inline-flex w-[60px] shrink-0 items-center justify-center rounded-lg bg-white/90 px-2 py-1 text-xs font-bold text-slate-900 shadow-xs">
          {hora}
        </span>
      </div>

      <div className="min-w-0 flex flex-col justify-center">
        <div className="flex min-w-0 items-center gap-2">
          <span className="truncate text-sm font-bold text-slate-900" title={nombre}>
            {nombre}
          </span>
          {pillLabel && (
            <span className="shrink-0 rounded-md bg-white/80 px-2 py-0.5 text-[11px] font-semibold text-slate-800">
              {pillLabel}
            </span>
          )}
          {visual.hasInconsistencia && (
            <span className="shrink-0 rounded-md bg-orange-100 px-2 py-0.5 text-[11px] font-semibold text-orange-900">
              Inconsistencia consultorio
            </span>
          )}
        </div>
        {!visual.isNonPatientSlot && (
          <div className="mt-0.5 flex min-w-0 items-center gap-2 text-xs text-slate-800">
            {prestacion ? (
              <span className="shrink-0 whitespace-nowrap font-semibold text-slate-900">
                {prestacion}
              </span>
            ) : null}
            <span
              title={cobertura}
              className="min-w-0 truncate rounded bg-amber-100/90 px-1.5 py-0.5 font-medium text-amber-950"
            >
              {coberturaLabel}
            </span>
          </div>
        )}
      </div>

      {!visual.isNonPatientSlot ? (
        <div className="flex flex-wrap items-center gap-1.5 lg:shrink-0 lg:flex-nowrap">
          <button
            type="button"
            onClick={(ev) => {
              ev.stopPropagation()
              onVerDetalle(turno)
            }}
            title="Ver detalle del turno"
            className="inline-flex shrink-0 items-center gap-1 whitespace-nowrap rounded-lg border border-slate-200 bg-white/95 px-2.5 py-1.5 text-xs font-medium text-slate-700 hover:bg-white"
          >
            <Eye className="h-3.5 w-3.5 text-slate-600" />
            Detalle
          </button>

          <button
            type="button"
            disabled={busy || visual.hasInconsistencia || !hasMeId}
            onClick={(ev) => {
              ev.stopPropagation()
              onMarcarEnCurso(turno)
            }}
            title={hasMeId ? 'Marcar paciente en curso' : requiresReceptionMsg}
            className={`inline-flex shrink-0 items-center gap-1 whitespace-nowrap rounded-lg border px-2.5 py-1.5 text-xs font-medium disabled:opacity-50 ${
              isEnCurso
                ? 'border-teal-700 bg-teal-600 text-white hover:bg-teal-700'
                : 'border-slate-200 bg-white/95 text-slate-700 hover:bg-white'
            }`}
          >
            <Clock className={`h-3.5 w-3.5 ${isEnCurso ? 'text-white' : 'text-teal-600'}`} />
            En curso
          </button>

          <button
            type="button"
            disabled={busy || visual.hasInconsistencia || !hasMeId}
            onClick={(ev) => {
              ev.stopPropagation()
              onMarcarAtendido(turno)
            }}
            title={hasMeId ? 'Marcar atendido' : requiresReceptionMsg}
            className={`inline-flex shrink-0 items-center gap-1 whitespace-nowrap rounded-lg border px-2.5 py-1.5 text-xs font-medium disabled:opacity-50 ${
              isAtendido
                ? 'border-emerald-700 bg-emerald-600 text-white hover:bg-emerald-700'
                : 'border-slate-200 bg-white/95 text-slate-700 hover:bg-emerald-50 hover:text-emerald-800'
            }`}
          >
            <CheckCircle2 className={`h-3.5 w-3.5 ${isAtendido ? 'text-white' : 'text-emerald-600'}`} />
            Atendido
          </button>

          <button
            type="button"
            disabled={busy || visual.hasInconsistencia || !hasMeId}
            onClick={(ev) => {
              ev.stopPropagation()
              onMarcarNoAtendido(turno)
            }}
            title={hasMeId ? 'Volver a no atendido (En espera)' : requiresReceptionMsg}
            className={`inline-flex shrink-0 items-center gap-1 whitespace-nowrap rounded-lg border px-2.5 py-1.5 text-xs font-medium disabled:opacity-50 ${
              isNoAtendido
                ? 'border-red-700 bg-red-600 text-white hover:bg-red-700'
                : 'border-slate-200 bg-white/95 text-slate-700 hover:bg-red-50 hover:text-red-800'
            }`}
          >
            <UserX className={`h-3.5 w-3.5 ${isNoAtendido ? 'text-white' : 'text-red-500'}`} />
            No atendido
          </button>

          {fichaId ? (
            <button
              type="button"
              disabled={busy}
              onClick={(ev) => {
                ev.stopPropagation()
                onAbrirHistoriaClinica(turno)
              }}
              className="inline-flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded-lg bg-teal-700 px-3 py-1.5 text-xs font-semibold text-white hover:bg-teal-800 disabled:opacity-50"
            >
              <FileText className="h-3.5 w-3.5" />
              Historia Clínica
            </button>
          ) : null}
        </div>
      ) : (
        <div />
      )}
    </div>
  )
}
