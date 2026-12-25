'use client'

import React, { useMemo, useState } from 'react'
import { Droplets, Loader2, Search } from 'lucide-react'
import { EstadoDilatacion, TurnoDilatacionRecord } from '@/lib/misPacientesApi'
import { formatDilatacionBadge } from './turnoVisualState'
import EstadoDilatacionPopover from './EstadoDilatacionPopover'

const ESTADO_PRIORITY: Record<EstadoDilatacion, number> = {
  DILATADO: 0,
  DILATAR_CON_CICLO: 1,
  DILATANDO: 2,
}

interface BandejaDilatacionProps {
  records: TurnoDilatacionRecord[]
  loading: boolean
  nowMs: number
  canMutateRecord: (record: TurnoDilatacionRecord) => boolean
  onChangeEstado: (record: TurnoDilatacionRecord, estado: EstadoDilatacion | null) => Promise<void>
}

export default function BandejaDilatacion({
  records,
  loading,
  nowMs,
  canMutateRecord,
  onChangeEstado,
}: BandejaDilatacionProps) {
  const [search, setSearch] = useState('')
  const [filtroUbicId, setFiltroUbicId] = useState<string>('')
  const [filtroPreId, setFiltroPreId] = useState<string>('')
  const [filtroEstado, setFiltroEstado] = useState<string>('')

  const sedes = useMemo(() => {
    const map = new Map<string, string>()
    for (const r of records) {
      if (r.ubic_id) {
        map.set(String(r.ubic_id), r.ubicacion_nombre || `Sede #${r.ubic_id}`)
      }
    }
    return Array.from(map.entries()).map(([id, label]) => ({ id, label }))
  }, [records])

  const medicos = useMemo(() => {
    const map = new Map<string, string>()
    for (const r of records) {
      map.set(
        String(r.geclisa_pre_id),
        r.prestador_nombre || `Prestador #${r.geclisa_pre_id}`
      )
    }
    return Array.from(map.entries()).map(([id, label]) => ({ id, label }))
  }, [records])

  const filtrados = useMemo(() => {
    const q = search.trim().toLowerCase()
    return records
      .filter((r) => {
        if (!r.estado) return false
        if (filtroUbicId && String(r.ubic_id || '') !== filtroUbicId) return false
        if (filtroPreId && String(r.geclisa_pre_id) !== filtroPreId) return false
        if (filtroEstado && r.estado !== filtroEstado) return false
        if (!q) return true
        return (
          r.paciente_nombre.toLowerCase().includes(q) ||
          (r.prestador_nombre || '').toLowerCase().includes(q) ||
          (r.consultorio_nombre || '').toLowerCase().includes(q)
        )
      })
      .sort((a, b) => {
        const pa = a.estado ? ESTADO_PRIORITY[a.estado] : 99
        const pb = b.estado ? ESTADO_PRIORITY[b.estado] : 99
        if (pa !== pb) return pa - pb
        const ta = a.iniciado_at ? Date.parse(a.iniciado_at) : 0
        const tb = b.iniciado_at ? Date.parse(b.iniciado_at) : 0
        return ta - tb
      })
  }, [records, search, filtroUbicId, filtroPreId, filtroEstado])

  return (
    <div className="space-y-3">
      <div className="flex flex-col gap-2 rounded-2xl border border-slate-200 bg-white p-3 sm:flex-row sm:flex-wrap sm:items-center">
        <div className="relative min-w-[200px] flex-1">
          <Search className="pointer-events-none absolute left-3 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-slate-400" />
          <input
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Buscar paciente, médico o consultorio..."
            className="w-full rounded-xl border border-slate-200 bg-slate-50 py-1.5 pl-8 pr-3 text-xs text-slate-800 focus:border-teal-500 focus:bg-white focus:outline-none"
          />
        </div>

        <select
          value={filtroUbicId}
          onChange={(e) => setFiltroUbicId(e.target.value)}
          aria-label="Filtrar por sede"
          className="rounded-xl border border-slate-200 bg-white px-3 py-1.5 text-xs text-slate-700 focus:border-teal-500 focus:outline-none"
        >
          <option value="">Todas las sedes</option>
          {sedes.map((s) => (
            <option key={s.id} value={s.id}>
              {s.label}
            </option>
          ))}
        </select>

        <select
          value={filtroPreId}
          onChange={(e) => setFiltroPreId(e.target.value)}
          aria-label="Filtrar por médico"
          className="rounded-xl border border-slate-200 bg-white px-3 py-1.5 text-xs text-slate-700 focus:border-teal-500 focus:outline-none"
        >
          <option value="">Todos los médicos</option>
          {medicos.map((m) => (
            <option key={m.id} value={m.id}>
              {m.label}
            </option>
          ))}
        </select>

        <select
          value={filtroEstado}
          onChange={(e) => setFiltroEstado(e.target.value)}
          aria-label="Filtrar por estado de dilatación"
          className="rounded-xl border border-slate-200 bg-white px-3 py-1.5 text-xs text-slate-700 focus:border-teal-500 focus:outline-none"
        >
          <option value="">Todos los estados</option>
          <option value="DILATADO">DILATADO</option>
          <option value="DILATAR_CON_CICLO">DILATAR CON CICLO</option>
          <option value="DILATANDO">DILATANDO</option>
        </select>
      </div>

      {loading ? (
        <div
          key="dilatacion-loading"
          className="flex items-center justify-center rounded-2xl border border-slate-200 bg-white py-12 text-sm text-slate-500"
        >
          <Loader2 className="mr-2 h-4 w-4 animate-spin text-teal-600" />
          Cargando pacientes en dilatación...
        </div>
      ) : filtrados.length === 0 ? (
        <div
          key="dilatacion-empty"
          className="flex flex-col items-center justify-center gap-2 rounded-2xl border border-slate-200 bg-white py-12 text-center text-sm text-slate-500"
        >
          <Droplets className="h-6 w-6 text-slate-300" />
          <span>No hay pacientes en dilatación para la fecha seleccionada.</span>
        </div>
      ) : (
        <div key="dilatacion-list" className="flex w-full flex-col gap-1.5">
          {filtrados.map((rec) => {
            const badge = formatDilatacionBadge(rec, nowMs)
            return (
              <div
                key={rec.slot_key}
                className="flex flex-col gap-2 rounded-xl border border-slate-200 bg-white px-4 py-3 shadow-xs sm:flex-row sm:items-center sm:justify-between"
              >
                <div className="min-w-0 space-y-0.5">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="inline-flex rounded-md bg-slate-100 px-2 py-0.5 text-xs font-bold text-slate-800">
                      {rec.hora_turno || '--:--'}
                    </span>
                    <span className="truncate text-sm font-bold text-slate-900">
                      {rec.paciente_nombre}
                    </span>
                    {badge && (
                      <span
                        title={badge.tooltip}
                        className={`rounded-md px-2 py-0.5 text-[11px] font-semibold ${badge.badgeClass}`}
                      >
                        {badge.label}
                      </span>
                    )}
                  </div>
                  <div className="flex flex-wrap items-center gap-2 text-xs text-slate-600">
                    <span>{rec.prestador_nombre || `Prestador #${rec.geclisa_pre_id}`}</span>
                    {rec.ubicacion_nombre && <span>• {rec.ubicacion_nombre}</span>}
                    {rec.consultorio_nombre && <span>• {rec.consultorio_nombre}</span>}
                  </div>
                </div>

                {canMutateRecord(rec) && (
                  <div className="flex shrink-0 items-center gap-2">
                    <EstadoDilatacionPopover
                      dilatacion={rec}
                      nowMs={nowMs}
                      canEnCurso={false}
                      canMutateDilatacion={true}
                      onSelectDilatacion={(estado) => onChangeEstado(rec, estado)}
                    />
                  </div>
                )}
              </div>
            )
          })}
        </div>
      )}
    </div>
  )
}
