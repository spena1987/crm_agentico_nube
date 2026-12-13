'use client'

import React, { useEffect, useMemo, useState } from 'react'
import { X, Printer, RotateCcw, FileText, Eye } from 'lucide-react'
import { ConsultaOftalmo, PacienteData } from '../types'
import { formatDateArg } from '@/lib/dateUtils'

export type PrintEditableMode = 'ultima_consulta' | 'autorizar_oct' | 'resumen_hc'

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
  conducta: true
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
  ['conducta', 'Conducta']
]

interface ModalImpresionEditableProps {
  isOpen: boolean
  onClose: () => void
  paciente: PacienteData
  consultas: ConsultaOftalmo[]
  consultaActiva?: ConsultaOftalmo
  initialMode?: PrintEditableMode
  onImprimir: (payload: {
    mode: PrintEditableMode
    textoEditado?: string
    tituloDocumento?: string
    seccionesResumen?: Record<string, boolean>
  }) => void
}

function buildUltimaConsultaTexto(c?: ConsultaOftalmo): string {
  if (!c) return 'Sin evolución registrada para imprimir.'
  const lines: string[] = []
  const motivos = (c.motivos_consulta?.length ? c.motivos_consulta : c.motivo_consulta ? [c.motivo_consulta] : []).join(', ')
  if (c.fecha) lines.push(`Fecha: ${formatDateArg(c.fecha)}`)
  if (motivos) lines.push(`Motivo de consulta: ${motivos}`)
  if (c.observaciones_consulta?.trim()) lines.push(`Observaciones: ${c.observaciones_consulta.trim()}`)

  const avOd = c.agudeza_visual?.od
  const avOi = c.agudeza_visual?.oi
  const avParts = [
    avOd?.sc || avOi?.sc ? `SC OD ${avOd?.sc || '—'} / OI ${avOi?.sc || '—'}` : '',
    avOd?.cc || avOi?.cc ? `CC OD ${avOd?.cc || '—'} / OI ${avOi?.cc || '—'}` : '',
    avOd?.csc || avOi?.csc ? `CSC OD ${avOd?.csc || '—'} / OI ${avOi?.csc || '—'}` : ''
  ].filter(Boolean)
  if (avParts.length > 0) lines.push(`AV: ${avParts.join(' · ')}`)

  const fmtRx = (eye?: any) => {
    if (!eye || (!eye.esf && !eye.cil)) return ''
    return [eye.esf || '', eye.cil ? `${eye.cil} × ${eye.eje || ''}°` : '', eye.add ? `Add ${eye.add}` : ''].filter(Boolean).join(' ')
  }
  const rxOd = fmtRx(c.refraccion?.od)
  const rxOi = fmtRx(c.refraccion?.oi)
  if (rxOd || rxOi) lines.push(`Rx: ${rxOd ? `OD ${rxOd}` : ''}${rxOd && rxOi ? ' | ' : ''}${rxOi ? `OI ${rxOi}` : ''}`)

  const kOd = c.queratometria?.od
  const kOi = c.queratometria?.oi
  if (kOd?.k1 || kOd?.k2 || kOi?.k1 || kOi?.k2) {
    lines.push(`K: OD ${kOd?.k1 || '—'}/${kOd?.k2 || '—'} | OI ${kOi?.k1 || '—'}/${kOi?.k2 || '—'}`)
  }

  const pOd = c.presion_intraocular?.od
  const pOi = c.presion_intraocular?.oi
  if (pOd?.aire || pOd?.apl || pOi?.aire || pOi?.apl) {
    const valOd = pOd?.apl || pOd?.aire || '—'
    const valOi = pOi?.apl || pOi?.aire || '—'
    lines.push(`PIO: OD ${valOd} mmHg | OI ${valOi} mmHg`)
  }

  const bmc = c.biomicroscopia?.modo === 'sep'
    ? [c.biomicroscopia.od ? `OD: ${c.biomicroscopia.od}` : '', c.biomicroscopia.oi ? `OI: ${c.biomicroscopia.oi}` : ''].filter(Boolean).join(' | ')
    : (c.biomicroscopia?.od || '')
  if (bmc.trim()) lines.push(`BMC: ${bmc.trim()}`)

  const fo = c.fondo_ojo?.modo === 'sep'
    ? [c.fondo_ojo.od ? `OD: ${c.fondo_ojo.od}` : '', c.fondo_ojo.oi ? `OI: ${c.fondo_ojo.oi}` : ''].filter(Boolean).join(' | ')
    : (c.fondo_ojo?.od || '')
  if (fo.trim()) lines.push(`FO: ${fo.trim()}`)

  if (c.conducta?.dx_presuntivo?.trim()) lines.push(`Diagnóstico: ${c.conducta.dx_presuntivo.trim()}`)
  const plan = c.conducta?.plan_cx2
    ? `OD: ${c.conducta.plan_cx || '—'} | OI: ${c.conducta.plan_cx2}`
    : (c.conducta?.plan_cx || '')
  if (plan.trim()) lines.push(`Conducta: ${plan.trim()}`)
  if (c.indicaciones_texto?.trim()) lines.push(`Indicaciones: ${c.indicaciones_texto.trim()}`)
  if (c.proximo_control?.trim()) lines.push(`Próximo control: ${c.proximo_control.trim()}`)

  return lines.join('\n')
}

function buildAutorizarOctTexto(c?: ConsultaOftalmo): string {
  const lines: string[] = []
  if (c) {
    const motivos = (c.motivos_consulta?.length ? c.motivos_consulta : c.motivo_consulta ? [c.motivo_consulta] : []).join(', ')
    if (motivos) lines.push(`Motivo de consulta: ${motivos}`)

    const avAo = c.agudeza_visual?.ao
    const avOd = c.agudeza_visual?.od
    const avOi = c.agudeza_visual?.oi
    const scStr = avAo?.sc
      ? `AO ${avAo.sc}`
      : (avOd?.sc || avOi?.sc)
      ? `OD ${avOd?.sc || '—'} / OI ${avOi?.sc || '—'}`
      : ''
    const ccStr = avAo?.cc
      ? `AO ${avAo.cc}`
      : (avOd?.cc || avOi?.cc)
      ? `OD ${avOd?.cc || '—'} / OI ${avOi?.cc || '—'}`
      : ''
    if (scStr || ccStr) {
      lines.push(`AV: ${[scStr ? `SC ${scStr}` : '', ccStr ? `CC ${ccStr}` : ''].filter(Boolean).join(' · ')}`)
    }

    const pOd = c.presion_intraocular?.od
    const pOi = c.presion_intraocular?.oi
    const pioOd = pOd?.aire || pOd?.apl || ''
    const pioOi = pOi?.aire || pOi?.apl || ''
    if (pioOd || pioOi) {
      lines.push(`PIO: OD ${pioOd || '—'} mmHg / OI ${pioOi || '—'} mmHg`)
    }

    const fo = c.fondo_ojo?.modo === 'sep'
      ? [c.fondo_ojo.od ? `OD: ${c.fondo_ojo.od}` : '', c.fondo_ojo.oi ? `OI: ${c.fondo_ojo.oi}` : ''].filter(Boolean).join(' | ')
      : (c.fondo_ojo?.od || '')
    if (fo.trim()) lines.push(`FO: ${fo.trim()}`)
  }

  lines.push('')
  lines.push('Solicito OCT para descartar glaucoma/maculopatía/evaluar cirugía refractiva')
  return lines.join('\n').trim()
}

export default function ModalImpresionEditable({
  isOpen,
  onClose,
  paciente,
  consultas,
  consultaActiva,
  initialMode = 'ultima_consulta',
  onImprimir
}: ModalImpresionEditableProps) {
  const [mode, setMode] = useState<PrintEditableMode>(initialMode)
  const targetConsulta = useMemo(() => {
    if (consultaActiva) return consultaActiva
    const sorted = [...consultas].sort((a, b) => (b.fecha || '').localeCompare(a.fecha || ''))
    return sorted[0]
  }, [consultaActiva, consultas])

  const defaultUltima = useMemo(() => buildUltimaConsultaTexto(targetConsulta), [targetConsulta])
  const defaultOct = useMemo(() => buildAutorizarOctTexto(targetConsulta), [targetConsulta])

  const [textoUltima, setTextoUltima] = useState(defaultUltima)
  const [textoOct, setTextoOct] = useState(defaultOct)
  const [seccionesResumen, setSeccionesResumen] = useState<Record<string, boolean>>({
    ...RESUMEN_HC_SECCIONES_DEFAULT
  })

  useEffect(() => {
    if (isOpen) {
      setMode(initialMode)
      setTextoUltima(defaultUltima)
      setTextoOct(defaultOct)
    }
  }, [isOpen, initialMode, defaultUltima, defaultOct])

  if (!isOpen) return null

  const currentTexto = mode === 'ultima_consulta' ? textoUltima : textoOct
  const setCurrentTexto = mode === 'ultima_consulta' ? setTextoUltima : setTextoOct
  const handleReset = () => {
    if (mode === 'ultima_consulta') setTextoUltima(defaultUltima)
    else if (mode === 'autorizar_oct') setTextoOct(defaultOct)
  }

  return (
    <div className="fixed inset-0 z-[95] bg-black/60 backdrop-blur-[1px] flex items-center justify-center p-4">
      <div className="bg-white rounded-xl border border-[#dde6ec] shadow-2xl max-w-3xl w-full flex flex-col max-h-[90vh] overflow-hidden text-[#16323f]">
        <div className="px-4 py-3 border-b border-[#dde6ec] bg-[#f7fafb] flex items-center justify-between">
          <div>
            <h3 className="text-sm font-black text-[#16323f] flex items-center gap-2">
              <Printer className="w-4 h-4 text-[#0e7c86]" />
              Vista Previa Editable para Impresión (A5 Apaisada)
            </h3>
            <p className="text-[11px] text-[#597182]">
              Paciente: <strong>{paciente.nombre}</strong> · Los cambios aquí solo afectan esta impresión y no modifican la HCE legal.
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="p-1 rounded-lg text-[#597182] hover:bg-red-50 hover:text-red-700 transition-colors"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <div className="px-4 py-2 border-b border-[#eef3f6] bg-white flex flex-wrap items-center gap-2">
          {(
            [
              ['ultima_consulta', 'Última consulta'],
              ['autorizar_oct', 'Resumen para autorizar OCT'],
              ['resumen_hc', 'Resumen HC (todas las consultas)']
            ] as [PrintEditableMode, string][]
          ).map(([m, label]) => (
            <button
              key={m}
              type="button"
              onClick={() => setMode(m)}
              className={`px-3 py-1.5 rounded-lg text-xs font-bold border transition-colors flex items-center gap-1.5 ${
                mode === m
                  ? 'bg-[#0e7c86] text-white border-[#0e7c86]'
                  : 'bg-[#f7fafb] text-[#16323f] border-[#dde6ec] hover:border-[#0e7c86]'
              }`}
            >
              {m === 'resumen_hc' ? <Eye className="w-3.5 h-3.5" /> : <FileText className="w-3.5 h-3.5" />}
              {label}
            </button>
          ))}
        </div>

        <div className="p-4 overflow-y-auto flex-1 space-y-3 text-xs">
          {mode === 'resumen_hc' ? (
            <div className="space-y-3">
              <div className="flex items-center justify-between">
                <span className="font-bold text-[#16323f]">
                  Secciones a incluir en las tarjetas de Resumen HC ({consultas.length} consultas):
                </span>
                <button
                  type="button"
                  onClick={() => setSeccionesResumen({ ...RESUMEN_HC_SECCIONES_DEFAULT })}
                  className="text-[11px] font-bold text-[#0e7c86] hover:underline flex items-center gap-1"
                >
                  <RotateCcw className="w-3 h-3" />
                  Restablecer todo
                </button>
              </div>
              <div className="grid grid-cols-2 sm:grid-cols-3 gap-2">
                {RESUMEN_HC_SECCIONES_LABELS.map(([key, label]) => (
                  <label
                    key={key}
                    className="flex items-center gap-2 p-2 rounded border border-[#dde6ec] bg-[#f7fafb] cursor-pointer hover:border-[#0e7c86]"
                  >
                    <input
                      type="checkbox"
                      checked={seccionesResumen[key] !== false}
                      onChange={e => setSeccionesResumen(prev => ({ ...prev, [key]: e.target.checked }))}
                      className="accent-[#0e7c86]"
                    />
                    <span className="font-semibold text-[#16323f]">{label}</span>
                  </label>
                ))}
              </div>
              <p className="text-[11px] text-[#597182]">
                Las secciones vacías en cada consulta se omiten automáticamente para compactar la hoja A5 apaisada.
              </p>
            </div>
          ) : (
            <div className="space-y-2">
              <div className="flex items-center justify-between">
                <span className="text-[11px] font-bold uppercase tracking-wider text-[#597182]">
                  Texto libre editable antes de imprimir
                </span>
                <button
                  type="button"
                  onClick={handleReset}
                  className="px-2.5 py-1 rounded border border-[#dde6ec] bg-[#f7fafb] hover:bg-[#e4f3f4] text-[#0e7c86] font-bold text-[11px] flex items-center gap-1"
                >
                  <RotateCcw className="w-3 h-3" />
                  Restablecer
                </button>
              </div>
              <textarea
                rows={11}
                value={currentTexto}
                onChange={e => setCurrentTexto(e.target.value)}
                className="w-full border border-[#dde6ec] focus:border-[#0e7c86] rounded-lg p-3 font-sans text-xs leading-relaxed outline-none bg-white"
              />
            </div>
          )}
        </div>

        <div className="px-4 py-3 border-t border-[#dde6ec] bg-[#f7fafb] flex items-center justify-end gap-2">
          <button
            type="button"
            onClick={onClose}
            className="px-3 py-1.5 rounded-lg border border-[#dde6ec] bg-white hover:bg-slate-50 text-xs font-bold text-[#597182]"
          >
            Cancelar
          </button>
          <button
            type="button"
            onClick={() => {
              onImprimir({
                mode,
                textoEditado: mode === 'resumen_hc' ? undefined : currentTexto,
                tituloDocumento:
                  mode === 'autorizar_oct'
                    ? 'RESUMEN CLÍNICO PARA AUTORIZACIÓN DE OCT'
                    : mode === 'ultima_consulta'
                    ? 'EVOLUCIÓN CLÍNICA OFTALMOLÓGICA'
                    : 'RESUMEN DE HISTORIA CLÍNICA',
                seccionesResumen: mode === 'resumen_hc' ? seccionesResumen : undefined
              })
            }}
            className="px-4 py-1.5 rounded-lg bg-[#0e7c86] hover:bg-[#095f67] text-white text-xs font-bold flex items-center gap-1.5 shadow-sm"
          >
            <Printer className="w-3.5 h-3.5" />
            Imprimir (A5 apaisada)
          </button>
        </div>
      </div>
    </div>
  )
}
