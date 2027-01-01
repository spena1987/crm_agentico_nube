'use client'

import React, { useEffect, useState } from 'react'
import { Calendar, Clock, FileText, Loader2, Phone, User, UserX, X } from 'lucide-react'
import { useAuth } from '@/context/AuthContext'
import {
  misPacientesApi,
  TurnoDetalleResponse,
  TurnoMisPacientes,
} from '@/lib/misPacientesApi'

const DETALLE_CACHE_TTL_MS = 5 * 60 * 1000
const detalleCache = new Map<number, { userId: string; expiresAt: number; data: TurnoDetalleResponse }>()
let lastDetalleCacheUserId: string | null = null

function formatFechaOtorgado(raw: string | null | undefined): string {
  if (!raw || !raw.trim()) return '—'
  const datePart = raw.split('T')[0]
  const [y, m, d] = datePart.split('-')
  if (!y || !m || !d) return raw
  const timeMatch = raw.match(/T(\d{2}:\d{2})/)
  const timePart = timeMatch && timeMatch[1] !== '00:00' ? ` ${timeMatch[1]}` : ''
  return `${d}/${m}/${y}${timePart}`
}

function formatDiasAnticipacion(dias: number | null | undefined): string {
  if (dias === null || dias === undefined || Number.isNaN(dias)) return '—'
  if (dias === 0) return 'Mismo día (0 días)'
  if (dias === 1) return '1 día'
  if (dias > 1) return `${dias} días`
  return `${dias} días`
}

interface ModalDetalleTurnoProps {
  turno: TurnoMisPacientes | null
  onClose: () => void
  onAbrirHistoriaClinica: (turno: TurnoMisPacientes) => void
  onMarcarNoAtendido?: (turno: TurnoMisPacientes) => void
  canRevertNoAtendido?: boolean
  readOnly?: boolean
  busy?: boolean
}

export default function ModalDetalleTurno({
  turno,
  onClose,
  onAbrirHistoriaClinica,
  onMarcarNoAtendido,
  canRevertNoAtendido = false,
  readOnly = false,
  busy = false,
}: ModalDetalleTurnoProps) {
  const { user } = useAuth()
  const currentUserId = user?.id || 'anon'
  const turnoIdRaw = turno ? Number(turno.turnoId ?? turno.turId ?? turno.id ?? 0) : 0
  const [detalle, setDetalle] = useState<TurnoDetalleResponse | null>(null)
  const [loadingDetalle, setLoadingDetalle] = useState(false)

  useEffect(() => {
    if (lastDetalleCacheUserId !== currentUserId) {
      detalleCache.clear()
      lastDetalleCacheUserId = currentUserId
    }
  }, [currentUserId])

  useEffect(() => {
    if (!turno) return
    const onKeyDown = (ev: KeyboardEvent) => {
      if (ev.key === 'Escape') onClose()
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [turno, onClose])

  useEffect(() => {
    if (!turno || turnoIdRaw <= 0) {
      setDetalle(null)
      setLoadingDetalle(false)
      return
    }
    const cached = detalleCache.get(turnoIdRaw)
    if (cached && cached.userId === currentUserId && cached.expiresAt > Date.now()) {
      setDetalle(cached.data)
      setLoadingDetalle(false)
      return
    }

    let cancelled = false
    setDetalle(null)
    setLoadingDetalle(true)
    misPacientesApi
      .getTurnoDetalle(turnoIdRaw)
      .then((res) => {
        if (cancelled) return
        detalleCache.set(turnoIdRaw, {
          userId: currentUserId,
          expiresAt: Date.now() + DETALLE_CACHE_TTL_MS,
          data: res,
        })
        setDetalle(res)
      })
      .catch(() => {
        if (!cancelled) setDetalle(null)
      })
      .finally(() => {
        if (!cancelled) setLoadingDetalle(false)
      })

    return () => {
      cancelled = true
    }
  }, [turno, turnoIdRaw, currentUserId])

  if (!turno) return null

  const nombre = String(
    turno.pacienteNombre ||
      turno.nombreCompleto ||
      turno.apellidoNombre ||
      turno.paciente ||
      'Sin nombre'
  )
    .replace(/\s+/g, ' ')
    .replace(/\s*,\s*/g, ', ')
    .trim()
  const hora = String(turno.hsIni || turno.hora || turno.horaTurno || '--:--').trim()
  const financiador = String(turno.financiador || turno.obraSocial || turno.cobertura || '').trim()
  const plan = String(turno.plan || '').trim()
  const afiliado = String(turno.nroAfiliado || detalle?.nro_afiliado || '').trim()
  const edadVal = turno.edad || detalle?.edad
  const generoVal = String(turno.genero || detalle?.genero || '').trim()
  const prestacion = String(
    turno.nomenclador || turno.prestacion || turno.practica || turno.servicio || ''
  ).trim()
  const telefono = String(turno.celular || turno.telefonoFijo || detalle?.telefono || '').trim()
  const correo = String(turno.correo || detalle?.correo || '').trim()
  const obs = String(turno.observaciones || detalle?.observaciones || '').trim()
  const diag = String(turno.diagnostico || '').trim()
  const fichaId = turno.fichaId ?? turno.ficId

  return (
    <div
      onClick={onClose}
      className="fixed inset-0 z-[60] flex items-center justify-center bg-slate-900/50 p-4 backdrop-blur-xs"
    >
      <div
        onClick={(ev) => ev.stopPropagation()}
        className="w-full max-w-lg rounded-2xl border border-slate-200 bg-white shadow-xl"
      >
        <div className="flex items-center justify-between border-b border-slate-100 px-5 py-4">
          <div className="flex items-center gap-2.5">
            <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-teal-50 text-teal-700">
              <User className="h-5 w-5" />
            </div>
            <div>
              <h3 className="text-sm font-bold text-slate-900">{nombre}</h3>
              <p className="text-xs text-slate-500">
                Hora: {hora} • Ficha #{fichaId || '—'} • Atención #{turno.meId || 'Sin recepción'}
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-100 hover:text-slate-700"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="space-y-3 p-5 text-xs text-slate-700">
          <div className="grid grid-cols-2 gap-3 rounded-xl bg-slate-50 p-3">
            <div>
              <span className="block text-[11px] font-semibold text-slate-500">Cobertura / Plan</span>
              <span className="font-medium text-slate-900">
                {financiador || 'Particular'} {plan ? `- ${plan}` : ''}
              </span>
            </div>
            <div>
              <span className="block text-[11px] font-semibold text-slate-500">Nro. Afiliado</span>
              <span className="font-medium text-slate-900">{afiliado || '—'}</span>
            </div>
            <div>
              <span className="block text-[11px] font-semibold text-slate-500">Edad / Género</span>
              <span className="font-medium text-slate-900">
                {edadVal ? `${edadVal} años` : '—'} {generoVal ? `(${generoVal})` : ''}
              </span>
            </div>
            <div>
              <span className="block text-[11px] font-semibold text-slate-500">Estado Geclisa</span>
              <span className="font-medium text-slate-900">{turno.status || '—'}</span>
            </div>
            <div>
              <span className="block text-[11px] font-semibold text-slate-500">Turno otorgado el</span>
              <span className="inline-flex items-center gap-1 font-medium text-slate-900">
                {loadingDetalle ? (
                  <>
                    <Loader2 className="h-3 w-3 animate-spin text-teal-600" />
                    Cargando...
                  </>
                ) : (
                  formatFechaOtorgado(detalle?.fecha_otorgado)
                )}
              </span>
            </div>
            <div>
              <span className="block text-[11px] font-semibold text-slate-500">Anticipación</span>
              <span className="inline-flex items-center gap-1 font-semibold text-teal-800">
                <Clock className="h-3 w-3 text-teal-600" />
                {loadingDetalle ? '—' : formatDiasAnticipacion(detalle?.dias_anticipacion)}
              </span>
            </div>
          </div>

          {prestacion && (
            <div className="flex items-start gap-2">
              <Calendar className="mt-0.5 h-3.5 w-3.5 shrink-0 text-teal-600" />
              <div>
                <span className="font-semibold text-slate-900">Práctica:</span> {prestacion}
              </div>
            </div>
          )}

          {(telefono || correo) && (
            <div className="flex items-start gap-2">
              <Phone className="mt-0.5 h-3.5 w-3.5 shrink-0 text-teal-600" />
              <div>
                {telefono && <span className="mr-3">{telefono}</span>}
                {correo && <span className="text-slate-500">{correo}</span>}
              </div>
            </div>
          )}

          {obs && (
            <div className="rounded-xl border border-slate-200 bg-slate-50/70 p-3">
              <span className="block text-[11px] font-semibold text-slate-500">Observaciones</span>
              <p className="mt-0.5 text-slate-800">{obs}</p>
            </div>
          )}

          {diag && (
            <div className="rounded-xl border border-slate-200 bg-slate-50/70 p-3">
              <span className="block text-[11px] font-semibold text-slate-500">Diagnóstico</span>
              <p className="mt-0.5 text-slate-800">{diag}</p>
            </div>
          )}
        </div>

        <div className="flex flex-wrap items-center justify-end gap-2 border-t border-slate-100 px-5 py-3">
          {canRevertNoAtendido && onMarcarNoAtendido && (
            <button
              type="button"
              disabled={busy}
              onClick={() => {
                onClose()
                onMarcarNoAtendido(turno)
              }}
              className="mr-auto inline-flex items-center gap-1.5 rounded-xl border border-red-200 bg-red-50 px-3 py-1.5 text-xs font-semibold text-red-700 hover:bg-red-100 disabled:opacity-50"
            >
              <UserX className="h-3.5 w-3.5" />
              No atendido (Revertir a En espera)
            </button>
          )}
          <button
            type="button"
            onClick={onClose}
            className="rounded-xl border border-slate-200 px-3 py-1.5 text-xs font-semibold text-slate-600 hover:bg-slate-50"
          >
            Cerrar
          </button>
          {!readOnly && fichaId && (
            <button
              type="button"
              onClick={() => {
                onClose()
                onAbrirHistoriaClinica(turno)
              }}
              className="inline-flex items-center gap-1.5 rounded-xl bg-teal-700 px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-teal-800"
            >
              <FileText className="h-3.5 w-3.5" />
              Abrir Historia Clínica
            </button>
          )}
        </div>
      </div>
    </div>
  )
}
