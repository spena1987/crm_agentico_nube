'use client'

import React from 'react'
import {
  CheckCircle2,
  Eye,
  FileText,
} from 'lucide-react'
import { EstadoDilatacion, TurnoDilatacionRecord, TurnoMisPacientes } from '@/lib/misPacientesApi'
import { formatDilatacionBadge, resolveTurnoVisualState } from './turnoVisualState'
import EstadoDilatacionPopover from './EstadoDilatacionPopover'

interface TurnoMedicoRowProps {
  turno: TurnoMisPacientes
  nowMs?: number
  selectedLibreKey?: string | null
  onSelectLibre?: (slotKey: string) => void
  busy: boolean
  readOnly?: boolean
  dilatacion?: TurnoDilatacionRecord | null
  canMutateDilatacion?: boolean
  onChangeDilatacion?: (turno: TurnoMisPacientes, estado: EstadoDilatacion | null) => Promise<void>
  onMarcarEnCurso: (turno: TurnoMisPacientes) => void
  onMarcarAtendido: (turno: TurnoMisPacientes) => void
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
  readOnly = false,
  dilatacion = null,
  canMutateDilatacion = false,
  onChangeDilatacion,
  onMarcarEnCurso,
  onMarcarAtendido,
  onAbrirHistoriaClinica,
  onDoubleClickAbrir,
  onVerDetalle,
}: TurnoMedicoRowProps) {
  const visual = resolveTurnoVisualState(turno, selectedLibreKey)
  const pillLabel = formatStatusPillLabel(turno, visual.statusLabel, visual.statusClass, nowMs)
  const dilatacionBadge = formatDilatacionBadge(dilatacion, nowMs ?? Date.now())
  const isEnCurso = Boolean(turno.enCurso || turno.enConsultorio)
  const isAtendido = turno.atendido === true
  const hasMeId = Boolean(turno.meId && Number(turno.meId) > 0)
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

  if (visual.isNonPatientSlot) {
    const rawDetail = String(
      turno.pacienteNombre ||
        turno.nombreCompleto ||
        turno.apellidoNombre ||
        turno.paciente ||
        turno.observaciones ||
        ''
    )
      .replace(/\s+/g, ' ')
      .trim()
    const showDetail =
      rawDetail.length > 0 && rawDetail.toLowerCase() !== visual.statusLabel.toLowerCase()

    return (
      <div
        onClick={() => {
          if (visual.statusClass === 'appointment-libre' && onSelectLibre && slotKey) {
            onSelectLibre(slotKey)
          }
        }}
        className={`${visual.className} mb-1 flex h-11 w-full items-center gap-3 rounded-lg px-3.5`}
      >
        <span className="inline-flex w-[60px] shrink-0 items-center justify-center rounded-lg bg-white/90 px-2 py-1 text-xs font-bold text-slate-900 shadow-xs">
          {hora}
        </span>
        <div className="flex min-w-0 flex-1 items-center gap-2">
          {visual.statusLabel && (
            <span className="shrink-0 rounded-md bg-white/80 px-2 py-0.5 text-[11px] font-semibold text-slate-800">
              {visual.statusLabel}
            </span>
          )}
          {showDetail && (
            <span className="truncate text-xs font-medium text-slate-800" title={rawDetail}>
              {rawDetail}
            </span>
          )}
        </div>
      </div>
    )
  }

  return (
    <div
      onClick={() => {
        if (visual.statusClass === 'appointment-libre' && onSelectLibre && slotKey) {
          onSelectLibre(slotKey)
        }
      }}
      onDoubleClick={() => {
        if (readOnly) return
        if (!visual.hasInconsistencia && fichaId && !busy) {
          onDoubleClickAbrir(turno)
        }
      }}
      title={
        !readOnly && fichaId
          ? 'Doble clic para abrir Historia Clínica y marcar atendido'
          : undefined
      }
      className={`${visual.className} mb-1 flex w-full flex-col gap-2 rounded-lg px-3.5 py-2.5 lg:grid lg:h-[68px] lg:grid-cols-[68px_minmax(0,1fr)_auto] lg:items-center lg:gap-3`}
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
          {dilatacionBadge && (
            <span
              title={dilatacionBadge.tooltip}
              className={`shrink-0 rounded-md px-2 py-0.5 text-[11px] font-semibold ${dilatacionBadge.badgeClass}`}
            >
              {dilatacionBadge.label}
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

          {(canMutateDilatacion && onChangeDilatacion) || (!readOnly && hasMeId) ? (
            <EstadoDilatacionPopover
              dilatacion={dilatacion}
              nowMs={nowMs ?? Date.now()}
              isEnCurso={isEnCurso}
              canEnCurso={!readOnly && hasMeId}
              canMutateDilatacion={canMutateDilatacion && Boolean(onChangeDilatacion)}
              disabled={busy || visual.hasInconsistencia}
              onSelectEnCurso={() => onMarcarEnCurso(turno)}
              onSelectDilatacion={(estado) =>
                onChangeDilatacion ? onChangeDilatacion(turno, estado) : Promise.resolve()
              }
            />
          ) : null}

          {!readOnly && (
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
          )}

          {!readOnly && fichaId ? (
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
