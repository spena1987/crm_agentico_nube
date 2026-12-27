'use client'

import React, { useCallback, useEffect, useState } from 'react'
import {
  Scissors,
  Calendar,
  FileCheck2,
  FileText,
  ExternalLink,
  RefreshCw,
  Loader2,
  Calculator,
  AlertCircle,
  CheckCircle2,
  Clock,
} from 'lucide-react'
import { BACKEND_URL, getAuthHeaders } from '@/lib/api'
import { buildCalculoLioUrl, formatDioptriaDisplay } from '@/lib/lioUtils'
import {
  AsesoriaQuirofanoHce,
  CirugiaCompletadaHce,
  PacienteData,
  QuirofanoPacienteHceResponse,
  TurnoQuirofanoHce,
} from '../types'

interface TabQuirofanoHCEProps {
  paciente: PacienteData
  onDataLoaded?: (cirugiasCompletadas: CirugiaCompletadaHce[]) => void
}

function formatFechaAr(fecha?: string | null): string {
  if (!fecha) return 'Sin fecha'
  const clean = String(fecha).slice(0, 10)
  const parts = clean.split('-')
  if (parts.length !== 3) return clean
  return `${parts[2]}/${parts[1]}/${parts[0]}`
}

function getEstadoTurnoStyle(estado?: string | null): string {
  const e = String(estado || '').toLowerCase()
  if (e === 'operado' || e === 'realizado' || e === 'completado') {
    return 'bg-emerald-50 text-emerald-700 border-emerald-200'
  }
  if (e === 'cancelado' || e === 'suspendido' || e === 'reprogramado') {
    return 'bg-rose-50 text-rose-700 border-rose-200'
  }
  if (e === 'confirmado' || e === 'en_quirofano' || e === 'en_curso') {
    return 'bg-sky-50 text-sky-700 border-sky-200'
  }
  return 'bg-amber-50 text-amber-800 border-amber-200'
}

export default function TabQuirofanoHCE({ paciente, onDataLoaded }: TabQuirofanoHCEProps) {
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [turnos, setTurnos] = useState<TurnoQuirofanoHce[]>([])
  const [asesoriasSinTurno, setAsesoriasSinTurno] = useState<AsesoriaQuirofanoHce[]>([])

  const cargarDatos = useCallback(async () => {
    if (!paciente?.id) return
    setLoading(true)
    setError(null)
    try {
      const headers = await getAuthHeaders()
      const res = await fetch(`${BACKEND_URL}/api/oftalmo/pacientes/${paciente.id}/quirofano`, {
        headers,
      })
      const data: QuirofanoPacienteHceResponse & { detail?: string } = await res.json().catch(() => ({
        success: false,
        paciente_id: paciente.id,
        turnos: [],
        asesorias_sin_turno: [],
        cirugias_completadas: [],
      }))
      if (!res.ok) {
        throw new Error(data.detail || `Error HTTP ${res.status}`)
      }
      setTurnos(data.turnos || [])
      setAsesoriasSinTurno(data.asesorias_sin_turno || [])
      if (onDataLoaded) {
        onDataLoaded(data.cirugias_completadas || [])
      }
    } catch (err: any) {
      setError(err?.message || 'No se pudieron cargar los turnos de quirófano.')
    } finally {
      setLoading(false)
    }
  }, [paciente?.id, onDataLoaded])

  useEffect(() => {
    cargarDatos()
  }, [cargarDatos])

  const dniTrimmed = String(paciente?.dni || '').trim()
  const lioUrl = buildCalculoLioUrl({ busqueda: dniTrimmed || paciente?.nombre || '' })

  if (loading) {
    return (
      <div className="bg-white border border-[#dde6ec] rounded-xl p-10 flex flex-col items-center justify-center gap-2 text-xs text-[#728a99]">
        <Loader2 className="w-6 h-6 animate-spin text-[#0e7c86]" />
        <p className="font-semibold text-[#16323f]">Cargando turnos y cirugías de quirófano...</p>
      </div>
    )
  }

  return (
    <div className="space-y-3">
      <div className="bg-white border border-[#dde6ec] rounded-xl p-3.5 flex flex-wrap items-center justify-between gap-2 shadow-xs">
        <div className="flex items-center gap-2">
          <div className="w-8 h-8 rounded-lg bg-[#e4f3f4] text-[#0e7c86] flex items-center justify-center">
            <Scissors className="w-4 h-4" />
          </div>
          <div>
            <h2 className="text-sm font-black text-[#16323f]">Quirófano y Cirugías del Paciente</h2>
            <p className="text-[11px] text-[#728a99]">
              Turnos asignados, estado quirúrgico, consentimiento, protocolo y acceso a Cálculo de LIO.
            </p>
          </div>
        </div>
        <div className="flex items-center gap-2">
          {lioUrl && (
            <a
              href={lioUrl}
              target="_blank"
              rel="noopener noreferrer"
              className="px-3 py-1.5 rounded-lg bg-[#0e7c86] hover:bg-[#0b646c] text-white text-xs font-bold flex items-center gap-1.5 transition-colors"
            >
              <Calculator className="w-3.5 h-3.5" />
              Cálculo de LIO
              <ExternalLink className="w-3 h-3 opacity-80" />
            </a>
          )}
          <button
            type="button"
            onClick={cargarDatos}
            className="px-2.5 py-1.5 rounded-lg border border-[#dde6ec] bg-[#f7fafb] hover:bg-[#e4f3f4] text-[#16323f] text-xs font-bold flex items-center gap-1.5 transition-colors"
          >
            <RefreshCw className="w-3.5 h-3.5" />
            Actualizar
          </button>
        </div>
      </div>

      {error && (
        <div className="bg-rose-50 border border-rose-200 text-rose-800 rounded-xl px-4 py-2.5 text-xs font-semibold flex items-center gap-2">
          <AlertCircle className="w-4 h-4 flex-shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {/* Turnos quirúrgicos */}
      <div className="space-y-2">
        <div className="text-[11px] font-black uppercase tracking-wider text-[#597182] px-1">
          Turnos de Quirófano ({turnos.length})
        </div>
        {turnos.length === 0 ? (
          <div className="bg-white border border-dashed border-[#c7d5de] rounded-xl p-6 text-center text-xs text-[#728a99]">
            Este paciente no tiene turnos de quirófano registrados.
          </div>
        ) : (
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-2.5">
            {turnos.map((t) => {
              const practica = t.practica_nombre || t.asesorias_quirurgicas?.practica_nombre || 'Práctica sin especificar'
              const estado = t.estado || 'pendiente'
              const consEstado = t.consentimiento_estado || 'pendiente'
              const consOk = Boolean(t.consentimiento_pdf_url) || consEstado.toLowerCase() === 'firmado'
              return (
                <div
                  key={t.id}
                  className="bg-white border border-[#dde6ec] rounded-xl p-3.5 shadow-xs flex flex-col gap-2.5"
                >
                  <div className="flex items-start justify-between gap-2">
                    <div className="space-y-0.5 min-w-0">
                      <div className="flex items-center gap-2 flex-wrap">
                        <span className="text-xs font-black text-[#16323f] flex items-center gap-1">
                          <Calendar className="w-3.5 h-3.5 text-[#0e7c86]" />
                          {formatFechaAr(t.fecha_cirugia)}
                        </span>
                        {t.hora_inicio && (
                          <span className="text-[11px] font-semibold text-[#597182] flex items-center gap-1">
                            <Clock className="w-3 h-3" />
                            {String(t.hora_inicio).slice(0, 5)}
                          </span>
                        )}
                        {t.ojo && (
                          <span className="text-[10px] font-black px-1.5 py-0.5 rounded bg-[#e4f3f4] text-[#0e7c86] border border-[#c3e2e4]">
                            {t.ojo}
                          </span>
                        )}
                      </div>
                      <div className="text-xs font-bold text-[#16323f] truncate">{practica}</div>
                      {t.cirujano_nombre && (
                        <div className="text-[11px] text-[#597182]">Cirujano: {t.cirujano_nombre}</div>
                      )}
                    </div>
                    <span className={`text-[10px] font-extrabold uppercase px-2 py-0.5 rounded-full border whitespace-nowrap ${getEstadoTurnoStyle(estado)}`}>
                      {estado.replace(/_/g, ' ')}
                    </span>
                  </div>

                  <div className="flex flex-wrap items-center gap-1.5 pt-2 border-t border-[#eef3f6]">
                    {t.estado_lio && (
                      <span
                        className={`text-[10px] font-bold px-2 py-1 rounded-md border flex items-center gap-1 ${
                          t.estado_lio === 'sellado'
                            ? 'bg-emerald-50 text-emerald-700 border-emerald-200'
                            : t.estado_lio === 'borrador'
                            ? 'bg-amber-50 text-amber-800 border-amber-200'
                            : 'bg-rose-50 text-rose-700 border-rose-200'
                        }`}
                      >
                        <Calculator className="w-3 h-3" />
                        LIO {t.estado_lio === 'sellado' ? 'Sellado' : t.estado_lio === 'borrador' ? 'Borrador' : 'Pendiente'}
                        {t.lente_tipo ? `: ${t.lente_tipo}` : ''}
                        {t.lente_dioptria ? ` ${formatDioptriaDisplay(t.lente_dioptria)}` : ''}
                      </span>
                    )}

                    <span
                      className={`text-[10px] font-bold px-2 py-1 rounded-md border flex items-center gap-1 ${
                        consOk
                          ? 'bg-emerald-50 text-emerald-700 border-emerald-200'
                          : 'bg-slate-50 text-slate-600 border-slate-200'
                      }`}
                    >
                      {consOk ? <CheckCircle2 className="w-3 h-3" /> : <FileCheck2 className="w-3 h-3" />}
                      Consentimiento: {consEstado.replace(/_/g, ' ')}
                    </span>

                    {t.consentimiento_pdf_url && (
                      <a
                        href={t.consentimiento_pdf_url}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="text-[11px] font-bold px-2 py-1 rounded-md border border-[#c3e2e4] bg-[#e4f3f4] hover:bg-[#d3ecef] text-[#0e7c86] flex items-center gap-1 transition-colors"
                      >
                        <FileCheck2 className="w-3 h-3" />
                        Ver Consentimiento
                        <ExternalLink className="w-2.5 h-2.5" />
                      </a>
                    )}

                    {t.parte_quirurgico_pdf_url && (
                      <a
                        href={t.parte_quirurgico_pdf_url}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="text-[11px] font-bold px-2 py-1 rounded-md border border-indigo-200 bg-indigo-50 hover:bg-indigo-100 text-indigo-700 flex items-center gap-1 transition-colors"
                      >
                        <FileText className="w-3 h-3" />
                        Protocolo Quirúrgico
                        <ExternalLink className="w-2.5 h-2.5" />
                      </a>
                    )}

                    <a
                      href={buildCalculoLioUrl({
                        busqueda: dniTrimmed || paciente?.nombre || '',
                        turno_id: t.id,
                        asesoria_id: t.asesoria_id,
                        ojo: t.ojo,
                      })}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="text-[11px] font-bold px-2 py-1 rounded-md border border-[#dde6ec] bg-white hover:bg-[#f7fafb] text-[#16323f] flex items-center gap-1 transition-colors ml-auto"
                    >
                      <Calculator className="w-3 h-3 text-[#0e7c86]" />
                      Cálculo de LIO
                    </a>
                  </div>

                  {t.override_quirofano?.activo && (
                    <div className="text-[10.5px] bg-amber-50 border border-amber-200 rounded-lg px-2.5 py-1.5 text-amber-900 space-y-0.5">
                      <div className="font-bold">Cambio Auditado desde Quirófano{t.override_quirofano.modificado_por ? ` · ${t.override_quirofano.modificado_por}` : ''}</div>
                      <div>
                        <span className="font-semibold">Cálculo original del médico (preservado):</span>{' '}
                        {t.override_quirofano.calculo_medico_original?.modelo || '—'}{' '}
                        {t.override_quirofano.calculo_medico_original?.dioptria ? formatDioptriaDisplay(t.override_quirofano.calculo_medico_original.dioptria) : ''}
                      </div>
                      <div>
                        <span className="font-semibold">Modificado en quirófano:</span>{' '}
                        {t.override_quirofano.lente_aplicado_quirofano?.modelo || '—'}{' '}
                        {t.override_quirofano.lente_aplicado_quirofano?.dioptria ? formatDioptriaDisplay(t.override_quirofano.lente_aplicado_quirofano.dioptria) : ''}
                        {t.override_quirofano.motivo ? ` — "${t.override_quirofano.motivo}"` : ''}
                      </div>
                    </div>
                  )}
                </div>
              )
            })}
          </div>
        )}
      </div>

      {/* Asesorías sin turno asignado */}
      {asesoriasSinTurno.length > 0 && (
        <div className="space-y-2 pt-1">
          <div className="text-[11px] font-black uppercase tracking-wider text-[#597182] px-1">
            Asesorías Quirúrgicas sin Turno Asignado ({asesoriasSinTurno.length})
          </div>
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-2.5">
            {asesoriasSinTurno.map((a) => {
              const ojosResumen = a.lio_por_ojo ? Object.entries(a.lio_por_ojo) : []
              const ojoParam = ojosResumen.length === 1 ? ojosResumen[0][0] : (a.ojo === 'OD' || a.ojo === 'OI' ? a.ojo : undefined)
              return (
                <div
                  key={a.id}
                  className="bg-white border border-dashed border-[#c7d5de] rounded-xl p-3 flex flex-col gap-2"
                >
                  <div className="flex items-center justify-between gap-2">
                    <div className="min-w-0">
                      <div className="text-xs font-bold text-[#16323f] truncate">
                        {a.practica_nombre || 'Asesoría quirúrgica'}
                      </div>
                      <div className="text-[11px] text-[#728a99] flex items-center gap-2 flex-wrap">
                        {a.ojo && <span>Ojo: {a.ojo}</span>}
                        {a.cirujano_nombre && <span>Cirujano: {a.cirujano_nombre}</span>}
                        {a.fecha_definitiva_cirugia && <span>Fecha est.: {formatFechaAr(a.fecha_definitiva_cirugia)}</span>}
                      </div>
                    </div>
                    {a.estado && (
                      <span className="text-[10px] font-bold uppercase px-2 py-0.5 rounded-full border bg-amber-50 text-amber-800 border-amber-200 whitespace-nowrap">
                        {a.estado.replace(/_/g, ' ')}
                      </span>
                    )}
                  </div>
                  <div className="flex flex-wrap items-center gap-1.5 pt-1.5 border-t border-[#eef3f6]">
                    {ojosResumen.length > 0 ? (
                      ojosResumen.map(([oj, info]) => (
                        <a
                          key={oj}
                          href={buildCalculoLioUrl({
                            busqueda: dniTrimmed || paciente?.nombre || '',
                            asesoria_id: a.id,
                            ojo: oj,
                          })}
                          target="_blank"
                          rel="noopener noreferrer"
                          className={`text-[10px] font-bold px-2 py-1 rounded-md border flex items-center gap-1 transition-colors ${
                            info.estado_lio === 'sellado'
                              ? 'bg-emerald-50 text-emerald-700 border-emerald-200 hover:bg-emerald-100'
                              : info.estado_lio === 'borrador'
                              ? 'bg-amber-50 text-amber-800 border-amber-200 hover:bg-amber-100'
                              : 'bg-white text-[#16323f] border-[#dde6ec] hover:bg-[#f7fafb]'
                          }`}
                        >
                          <Calculator className="w-3 h-3 text-[#0e7c86]" />
                          {oj}: {info.estado_lio === 'sellado' ? 'Sellado' : info.estado_lio === 'borrador' ? 'Borrador' : 'Calcular LIO'}
                          {info.lente_dioptria ? ` (${formatDioptriaDisplay(info.lente_dioptria)})` : ''}
                        </a>
                      ))
                    ) : (
                      <a
                        href={buildCalculoLioUrl({
                          busqueda: dniTrimmed || paciente?.nombre || '',
                          asesoria_id: a.id,
                          ojo: ojoParam,
                        })}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="text-[11px] font-bold px-2 py-1 rounded-md border border-[#dde6ec] bg-white hover:bg-[#f7fafb] text-[#16323f] flex items-center gap-1 transition-colors ml-auto"
                      >
                        <Calculator className="w-3 h-3 text-[#0e7c86]" />
                        Cálculo de LIO
                      </a>
                    )}
                  </div>
                </div>
              )
            })}
          </div>
        </div>
      )}
    </div>
  )
}
