'use client'

import React from 'react'
import Link from 'next/link'
import { CalendarClock, CheckCircle2, Sparkles } from 'lucide-react'
import { formatDateArg } from '@/lib/dateUtils'

export interface TurnoActivo {
  id?: string
  ojo?: string | null
  fecha?: string | null
  fecha_cirugia?: string | null
  hora?: string | null
  hora_inicio?: string | null
  estado?: string | null
  quirofano_id?: string | null
  quirofano_nombre?: string | null
  quirofano_codigo?: string | null
}

interface PipelineTurnosYBadgesProps {
  casoId: string
  pacienteId: string
  estado: string
  turnosActivos?: TurnoActivo[]
  programacionBilateralEstado?: 'completo' | 'parcial' | 'sin_turnos'
  ojosOperados?: string[]
  presupuestoAprobado?: boolean
  compact?: boolean
}

export default function PipelineTurnosYBadges({
  casoId,
  pacienteId,
  estado,
  turnosActivos = [],
  programacionBilateralEstado,
  ojosOperados = [],
  presupuestoAprobado = false,
  compact = false,
}: PipelineTurnosYBadgesProps) {
  const esPreProgramado = ['en_analisis', 'presupuesto_enviado', 'confirmado'].includes(estado)
  const esParcialProgramado = estado === 'programado' && programacionBilateralEstado === 'parcial'
  const esConfirmadoConOjoOperado = estado === 'confirmado' && Array.isArray(ojosOperados) && ojosOperados.length === 1
  const hrefAgenda = `/programacion-quirurgica?asesoria_id=${casoId}&paciente_id=${pacienteId}`

  const mostrarListaTurnos = Array.isArray(turnosActivos) && turnosActivos.length > 0
  const mostrarAlgo =
    mostrarListaTurnos ||
    esParcialProgramado ||
    esConfirmadoConOjoOperado ||
    (presupuestoAprobado && esPreProgramado)

  if (!mostrarAlgo) return null

  return (
    <div className={compact ? 'space-y-1' : 'space-y-1.5'}>
      {/* Chip destacado de Presupuesto Aprobado en etapas previas a Programado */}
      {presupuestoAprobado && esPreProgramado && (
        <div className="inline-flex items-center gap-1 px-2 py-0.5 rounded-md bg-emerald-500/15 border border-emerald-500/40 text-emerald-300 text-[10px] font-bold">
          <CheckCircle2 size={11} className="text-emerald-400 shrink-0" />
          <span>Presupuesto Aprobado</span>
        </div>
      )}

      {/* Badge distintivo para Bilateral Parcialmente Programado (1/2 ojos) */}
      {esParcialProgramado && (
        <Link
          href={hrefAgenda}
          className="inline-flex items-center gap-1 px-2 py-0.5 rounded-md bg-amber-500/15 hover:bg-amber-500/25 border border-amber-500/40 text-amber-300 text-[10px] font-bold transition-colors"
          title="1 ojo con turno asignado y 2.º ojo pendiente. Clic para agendar el 2.º ojo en Quirófano."
        >
          <Sparkles size={11} className="text-amber-400 shrink-0" />
          <span>Parcialmente Programado (1/2 ojos) • Agendar 2.º ojo</span>
        </Link>
      )}

      {/* Badge para bilateral que volvió a Confirmados tras operar el 1.º ojo */}
      {esConfirmadoConOjoOperado && (
        <Link
          href={hrefAgenda}
          className="inline-flex items-center gap-1 px-2 py-0.5 rounded-md bg-purple-500/15 hover:bg-purple-500/25 border border-purple-500/40 text-purple-300 text-[10px] font-bold transition-colors"
          title="1.º ojo operado. Falta agendar el 2.º ojo en Quirófano."
        >
          <CalendarClock size={11} className="text-purple-400 shrink-0" />
          <span>1/2 ojos operado ({ojosOperados[0]}) — falta 2.º ojo</span>
        </Link>
      )}

      {/* Lista de todos los turnos activos en Quirófano (soporta 1.º y 2.º ojo en bilaterales escalonados) */}
      {mostrarListaTurnos && (
        <div className="space-y-1">
          {turnosActivos.map((t, idx) => {
            const fechaT = t.fecha_cirugia || t.fecha
            const horaRaw = t.hora_inicio || t.hora
            const horaT = horaRaw ? String(horaRaw).slice(0, 5) : ''
            const salaT = t.quirofano_nombre || t.quirofano_codigo || 'Quirófano'
            const ojoT = t.ojo ? `${t.ojo}` : ''
            return (
              <div
                key={t.id || `${casoId}_t_${idx}`}
                className="flex items-center gap-1.5 text-[10px] font-mono text-cyan-200 bg-cyan-950/40 border border-cyan-500/30 rounded px-2 py-0.5 truncate"
                title={`${ojoT ? `Ojo ${ojoT} • ` : ''}${fechaT ? formatDateArg(fechaT) : ''} ${horaT ? `${horaT} hs` : ''} • ${salaT}`}
              >
                <CalendarClock size={11} className="text-cyan-400 shrink-0" />
                {ojoT && (
                  <span className="font-bold text-cyan-300 shrink-0">{ojoT}:</span>
                )}
                <span className="truncate">
                  {fechaT ? formatDateArg(fechaT) : 'Sin fecha'}
                  {horaT ? ` · ${horaT} hs` : ''}
                  {` · ${salaT}`}
                </span>
              </div>
            )
          })}
        </div>
      )}
    </div>
  )
}
