'use client'

import React, { useEffect, useState } from 'react'
import { AlertTriangle, KeyRound } from 'lucide-react'
import {
  EstadoPreflightDelegado,
  prescripcionesApi,
  PrestadorDelegacionEstadoItem,
} from '@/lib/prescripcionesApi'
import ModalSesionGeclisa from './ModalSesionGeclisa'

const ESTADO_PREFLIGHT_LABEL: Record<EstadoPreflightDelegado, { text: string; cls: string }> = {
  listo_receta_c: {
    text: 'Listo (Receta - Camino C)',
    cls: 'bg-emerald-100 text-emerald-800 border-emerald-200',
  },
  listo_indicacion_b: {
    text: 'Listo (Sesión B activa)',
    cls: 'bg-emerald-100 text-emerald-800 border-emerald-200',
  },
  sesion_medica_vencida: {
    text: 'Sesión médica vencida',
    cls: 'bg-amber-100 text-amber-900 border-amber-200',
  },
  falta_firma: {
    text: 'Falta firma',
    cls: 'bg-red-100 text-red-800 border-red-200',
  },
  falta_refeps: {
    text: 'REFEPS incompleto',
    cls: 'bg-red-100 text-red-800 border-red-200',
  },
  delegacion_deshabilitada: {
    text: 'Delegación deshabilitada',
    cls: 'bg-slate-100 text-slate-700 border-slate-200',
  },
}

interface SelectorPrestadorDelegadoProps {
  modo: 'C' | 'B'
  selectedPrestadorId: string
  onSelectPrestador: (prestador: PrestadorDelegacionEstadoItem | null) => void
  label?: string
  refreshKey?: number
}

export default function SelectorPrestadorDelegado({
  modo,
  selectedPrestadorId,
  onSelectPrestador,
  label,
  refreshKey = 0,
}: SelectorPrestadorDelegadoProps) {
  const [prestadores, setPrestadores] = useState<PrestadorDelegacionEstadoItem[]>([])
  const [error, setError] = useState<string | null>(null)
  const [modalOpen, setModalOpen] = useState(false)

  const cargar = async () => {
    setError(null)
    try {
      const res = await prescripcionesApi.getEstadoPrestadoresDelegacion()
      const list = Array.isArray(res.items) ? res.items : []
      setPrestadores(list)
      const currentMatch = selectedPrestadorId
        ? list.find((p) => p.prestador_id === selectedPrestadorId) || null
        : null
      if (currentMatch) {
        onSelectPrestador(currentMatch)
      } else {
        const primero = list.find((p) => p.permite_emision_delegada) || list[0] || null
        onSelectPrestador(primero)
      }
    } catch (err: any) {
      setPrestadores([])
      setError(
        err?.message || 'No se pudo cargar la lista de prestadores delegados desde el backend.'
      )
      onSelectPrestador(null)
    }
  }

  useEffect(() => {
    cargar()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [refreshKey])

  const selected = prestadores.find((p) => p.prestador_id === selectedPrestadorId) || null
  const estadoClave: EstadoPreflightDelegado | null = selected
    ? modo === 'C'
      ? selected.estado_receta_c
      : selected.estado_indicacion_b
    : null
  const badge = estadoClave ? ESTADO_PREFLIGHT_LABEL[estadoClave] : null

  return (
    <div className="space-y-2">
      {error && (
        <div className="flex items-start gap-2 rounded-xl border border-red-200 bg-red-50 p-3 text-xs text-red-800">
          <AlertTriangle className="h-4 w-4 shrink-0 mt-0.5" />
          <span>Error cargando prestadores delegados: {error}</span>
        </div>
      )}

      {prestadores.length > 0 && (
        <div className="rounded-xl border border-indigo-200 bg-indigo-50/50 p-3 space-y-2">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <label className="text-xs font-bold text-indigo-900">
              {label ||
                (modo === 'C'
                  ? 'Emisión delegada — Prestador responsable (Camino C)'
                  : 'Emisión delegada — Prestador responsable (requiere sesión B del médico)')}
            </label>
            {selected && (
              <div className="flex flex-wrap items-center gap-1.5">
                {badge && (
                  <span className={`rounded-full border px-2 py-0.5 text-[10px] font-semibold ${badge.cls}`}>
                    {badge.text}
                  </span>
                )}
                {selected.permite_emision_delegada && (
                  <button
                    type="button"
                    onClick={() => setModalOpen(true)}
                    className={`inline-flex items-center gap-1 rounded-lg border px-2 py-0.5 text-[10px] font-semibold ${
                      selected.sesion_b_activa
                        ? 'border-emerald-200 bg-emerald-50 text-emerald-800 hover:bg-emerald-100'
                        : 'border-indigo-300 bg-white text-indigo-700 hover:bg-indigo-50'
                    }`}
                  >
                    <KeyRound className="h-3 w-3" />
                    {selected.sesion_b_activa ? 'Sesión B activa' : 'Cargar sesión B'}
                  </button>
                )}
              </div>
            )}
          </div>

          <select
            value={selectedPrestadorId}
            onChange={(e) => {
              const found = prestadores.find((p) => p.prestador_id === e.target.value) || null
              onSelectPrestador(found)
            }}
            className="w-full rounded-xl border border-indigo-200 bg-white px-3 py-2 text-xs font-medium text-slate-800 focus:border-indigo-500 focus:outline-none"
          >
            {prestadores.map((p) => (
              <option key={p.prestador_id} value={p.prestador_id}>
                {p.nombre_apellido} {p.matricula ? `(MP ${p.matricula})` : ''}
                {!p.permite_emision_delegada ? ' — Delegación deshabilitada' : ''}
              </option>
            ))}
          </select>

          {modo === 'B' && selected && selected.permite_emision_delegada && !selected.sesion_b_activa && (
            <p className="text-[11px] text-amber-800">
              Este tipo de documento no usa tu sesión de <strong>Camino C</strong> (p. ej. <code>spena</code>). Hacé clic en <strong>Cargar sesión B</strong> con el usuario Geclisa del médico ({selected.geclisa_username || 'sin usuario configurado'}).
            </p>
          )}
        </div>
      )}

      {modalOpen && selected && (
        <ModalSesionGeclisa
          isOpen={modalOpen}
          onClose={() => setModalOpen(false)}
          modo="delegado"
          prestadorId={selected.prestador_id}
          prestadorNombre={selected.nombre_apellido}
          geclisaUsernameSugerido={selected.geclisa_username}
          sesionEstado={{
            activa: selected.sesion_b_activa,
            geclisa_username: selected.geclisa_username || null,
            expires_at: selected.sesion_b_expires_at || null,
          }}
          onSesionActualizada={() => {
            cargar()
          }}
        />
      )}
    </div>
  )
}
