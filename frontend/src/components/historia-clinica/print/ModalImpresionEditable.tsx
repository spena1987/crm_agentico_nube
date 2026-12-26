'use client'

import React, { useState } from 'react'
import { X, Printer, RotateCcw, Eye } from 'lucide-react'
import { ConsultaOftalmo, PacienteData } from '../types'

export const RESUMEN_HC_SECCIONES_DEFAULT: Record<string, boolean> = {
  av: true,
  rx: true,
  arm: true,
  k: true,
  pio: true,
  bmc: true,
  fo: true,
  obs: true,
  dx: true,
  conducta: true,
}

const RESUMEN_HC_SECCIONES_LABELS: [string, string][] = [
  ['av', 'Agudeza visual'],
  ['rx', 'Refracción subjetiva'],
  ['arm', 'ARM / Cicloplejía'],
  ['k', 'Queratometría'],
  ['pio', 'PIO y paquimetría'],
  ['bmc', 'Biomicroscopía'],
  ['fo', 'Fondo de ojo'],
  ['obs', 'Observaciones'],
  ['dx', 'Diagnóstico presuntivo'],
  ['conducta', 'Conducta'],
]

interface ModalImpresionEditableProps {
  isOpen: boolean
  onClose: () => void
  paciente: PacienteData
  consultas: ConsultaOftalmo[]
  onImprimirResumen: (seccionesResumen: string[]) => void
}

export default function ModalImpresionEditable({
  isOpen,
  onClose,
  paciente,
  consultas,
  onImprimirResumen,
}: ModalImpresionEditableProps) {
  const [seccionesResumen, setSeccionesResumen] = useState<Record<string, boolean>>({
    ...RESUMEN_HC_SECCIONES_DEFAULT,
  })

  if (!isOpen) return null

  const toggleSeccion = (key: string) => {
    setSeccionesResumen((prev) => ({ ...prev, [key]: !prev[key] }))
  }

  const handleConfirmar = () => {
    const seleccionadas = Object.entries(seccionesResumen)
      .filter(([, checked]) => checked)
      .map(([key]) => key)
    onImprimirResumen(seleccionadas)
  }

  return (
    <div className="fixed inset-0 z-[95] bg-black/60 backdrop-blur-[1px] flex items-center justify-center p-4">
      <div className="bg-white rounded-xl border border-[#dde6ec] shadow-2xl max-w-2xl w-full flex flex-col max-h-[90vh] overflow-hidden text-[#16323f]">
        <div className="px-4 py-3 border-b border-[#dde6ec] bg-[#f7fafb] flex items-center justify-between">
          <div>
            <h3 className="text-sm font-black text-[#16323f] flex items-center gap-2">
              <Eye className="w-4 h-4 text-[#0e7c86]" />
              Exportar Resumen Cronológico de HC (PDF)
            </h3>
            <p className="text-[11px] text-[#597182]">
              Paciente: <strong>{paciente.nombre}</strong> · Seleccioná las secciones a incluir ({consultas.length} evoluciones, Ley 26.529).
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="p-1 rounded-lg text-[#597182] hover:bg-red-50 hover:text-red-700 transition-colors"
            aria-label="Cerrar"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <div className="p-4 overflow-y-auto flex-1 space-y-3 text-xs">
          <div className="flex items-center justify-between">
            <span className="font-bold text-[#16323f]">
              Secciones incluidas en cada evolución:
            </span>
            <button
              type="button"
              onClick={() => setSeccionesResumen({ ...RESUMEN_HC_SECCIONES_DEFAULT })}
              className="text-[11px] font-semibold text-[#0e7c86] hover:underline flex items-center gap-1"
            >
              <RotateCcw className="w-3 h-3" />
              Restaurar todas
            </button>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
            {RESUMEN_HC_SECCIONES_LABELS.map(([key, label]) => (
              <label
                key={key}
                className="flex items-center gap-2 p-2.5 rounded-lg border border-[#dde6ec] bg-[#f7fafb] hover:border-[#0e7c86] cursor-pointer transition-colors"
              >
                <input
                  type="checkbox"
                  checked={Boolean(seccionesResumen[key])}
                  onChange={() => toggleSeccion(key)}
                  className="rounded border-[#cbd5e1] text-[#0e7c86] focus:ring-[#0e7c86]"
                />
                <span className="font-semibold text-[#16323f]">{label}</span>
              </label>
            ))}
          </div>

          <p className="text-[10.5px] text-[#728a99] pt-1">
            El documento se genera desde el servidor en orden cronológico, con foliado (Página X de Y) y atribución de médico/matrícula por cada evolución.
          </p>
        </div>

        <div className="px-4 py-3 border-t border-[#dde6ec] bg-[#f7fafb] flex items-center justify-end gap-2">
          <button
            type="button"
            onClick={onClose}
            className="px-3.5 py-1.5 rounded-lg border border-[#dde6ec] bg-white text-xs font-semibold text-[#597182] hover:bg-slate-50"
          >
            Cancelar
          </button>
          <button
            type="button"
            onClick={handleConfirmar}
            className="px-4 py-1.5 rounded-lg bg-[#0e7c86] hover:bg-[#0a636b] text-white text-xs font-bold flex items-center gap-1.5 transition-colors"
          >
            <Printer className="w-3.5 h-3.5" />
            Imprimir Resumen HC (PDF)
          </button>
        </div>
      </div>
    </div>
  )
}
