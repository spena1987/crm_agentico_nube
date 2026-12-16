'use client'

import React from 'react'
import { Calendar, FileText, Phone, User, X } from 'lucide-react'
import { TurnoMisPacientes } from '@/lib/misPacientesApi'

interface ModalDetalleTurnoProps {
  turno: TurnoMisPacientes | null
  onClose: () => void
  onAbrirHistoriaClinica: (turno: TurnoMisPacientes) => void
}

export default function ModalDetalleTurno({
  turno,
  onClose,
  onAbrirHistoriaClinica,
}: ModalDetalleTurnoProps) {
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
  const afiliado = String(turno.nroAfiliado || '').trim()
  const prestacion = String(
    turno.nomenclador || turno.prestacion || turno.practica || turno.servicio || ''
  ).trim()
  const telefono = String(turno.celular || turno.telefonoFijo || '').trim()
  const correo = String(turno.correo || '').trim()
  const obs = String(turno.observaciones || '').trim()
  const diag = String(turno.diagnostico || '').trim()
  const fichaId = turno.fichaId ?? turno.ficId

  return (
    <div className="fixed inset-0 z-[60] flex items-center justify-center bg-slate-900/50 p-4 backdrop-blur-xs">
      <div className="w-full max-w-lg rounded-2xl border border-slate-200 bg-white shadow-xl">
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
                {turno.edad ? `${turno.edad} años` : '—'} {turno.genero ? `(${turno.genero})` : ''}
              </span>
            </div>
            <div>
              <span className="block text-[11px] font-semibold text-slate-500">Estado Geclisa</span>
              <span className="font-medium text-slate-900">{turno.status || '—'}</span>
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

        <div className="flex items-center justify-end gap-2 border-t border-slate-100 px-5 py-3">
          <button
            type="button"
            onClick={onClose}
            className="rounded-xl border border-slate-200 px-3 py-1.5 text-xs font-semibold text-slate-600 hover:bg-slate-50"
          >
            Cerrar
          </button>
          {fichaId && (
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
