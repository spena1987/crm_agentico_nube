'use client'

import React, { useMemo, useState } from 'react'
import { ConsultaOftalmo, HceConfigMap, PedidoEstudios, PacienteData } from '../types'
import { PRESETS, ESTUDIOS } from '../catalogos'
import { Printer, Trash2, ClipboardList } from 'lucide-react'

interface TabPedidosEstudiosProps {
  paciente: PacienteData
  pedidos: PedidoEstudios[]
  consultas?: ConsultaOftalmo[]
  hceConfig?: HceConfigMap
  onAddPedido: (pedido: Omit<PedidoEstudios, 'id' | 'paciente_id'>) => Promise<void>
  onAddPedidos?: (pedidos: Omit<PedidoEstudios, 'id' | 'paciente_id'>[]) => Promise<void>
  onDeletePedido: (id: string) => Promise<void>
  onImprimirPedido: (pedido: PedidoEstudios) => void
}

function getUltimaRxManifiesta(consultas: ConsultaOftalmo[]): { texto: string; fecha: string } | null {
  const sorted = [...consultas].sort((a, b) => (b.fecha || '').localeCompare(a.fecha || ''))
  for (const c of sorted) {
    const od = c.refraccion?.od
    const oi = c.refraccion?.oi
    const hasOd = Boolean(od && (od.esf || od.cil))
    const hasOi = Boolean(oi && (oi.esf || oi.cil))
    if (hasOd || hasOi) {
      const fmt = (o?: any) =>
        o && (o.esf || o.cil)
          ? [o.esf || '0.00', o.cil ? `${o.cil}${o.eje ? `×${o.eje}°` : ''}` : '', o.add ? `Add ${o.add}` : ''].filter(Boolean).join(' ')
          : '—'
      return {
        texto: `OD: ${fmt(od)} | OI: ${fmt(oi)}`,
        fecha: c.fecha ? c.fecha.slice(0, 10) : ''
      }
    }
  }
  return null
}

export default function TabPedidosEstudios({
  pedidos,
  consultas = [],
  hceConfig,
  onAddPedido,
  onAddPedidos,
  onDeletePedido,
  onImprimirPedido
}: TabPedidosEstudiosProps) {
  const [fecha, setFecha] = useState(new Date().toISOString().slice(0, 10))
  const [diagnostico, setDiagnostico] = useState('')
  const [ojo, setOjo] = useState<'OD' | 'OI' | 'AO'>('AO')
  const [observaciones, setObservaciones] = useState('Solicito evaluación prequirúrgica completa.')
  const [estudiosSeleccionados, setEstudiosSeleccionados] = useState<string[]>([])
  const [activePreset, setActivePreset] = useState<string>('')
  const ultimaRx = useMemo(() => getUltimaRxManifiesta(consultas), [consultas])
  const [rxCvcOverride, setRxCvcOverride] = useState<string>('')
  const [rxCvcTouched, setRxCvcTouched] = useState(false)
  const [guardando, setGuardando] = useState(false)

  const packsDisponibles = useMemo(() => {
    const merged: Record<string, { titulo: string; dx: string; ordenes: string[] }> = { ...PRESETS }
    const cfgItems = (hceConfig?.packs_estudios?.items || []).filter(it => it.activo !== false)
    for (const it of cfgItems) {
      const key = it.label.toLowerCase().includes('estrabismo') ? 'estrabismo' : it.id
      const meta = it.metadata || {}
      merged[key] = {
        titulo: it.label,
        dx: meta.dx || merged[key]?.dx || it.label,
        ordenes: Array.isArray(meta.ordenes) && meta.ordenes.length > 0
          ? meta.ordenes
          : (merged[key]?.ordenes || ['Estudio sensoriomotor'])
      }
    }
    return merged
  }, [hceConfig])

  const packButtons: [string, string][] = useMemo(() => {
    const baseOrder = ['catarata', 'faco', 'laser', 'querato', 'icl', 'dr', 'glaucoma', 'estrabismo']
    const out: [string, string][] = []
    for (const k of baseOrder) {
      if (packsDisponibles[k]) out.push([k, packsDisponibles[k].titulo])
    }
    for (const [k, v] of Object.entries(packsDisponibles)) {
      if (!baseOrder.includes(k)) out.push([k, v.titulo])
    }
    return out
  }, [packsDisponibles])

  // Aplicar Preset
  const aplicarPreset = (presetKey: string) => {
    const preset = packsDisponibles[presetKey]
    if (preset) {
      setActivePreset(preset.titulo)
      setEstudiosSeleccionados(preset.ordenes || [])
      setDiagnostico(preset.dx || '')
      if (presetKey === 'glaucoma' && ultimaRx && !rxCvcTouched) {
        setRxCvcOverride(`${ultimaRx.texto}${ultimaRx.fecha ? ` (${ultimaRx.fecha})` : ''}`)
      }
    }
  }

  const toggleEstudio = (estudio: string) => {
    if (estudiosSeleccionados.includes(estudio)) {
      setEstudiosSeleccionados(estudiosSeleccionados.filter(e => e !== estudio))
    } else {
      const next = [...estudiosSeleccionados, estudio]
      setEstudiosSeleccionados(next)
      if (estudio === 'Campo visual computarizado' && ultimaRx && !rxCvcTouched && !rxCvcOverride) {
        setRxCvcOverride(`${ultimaRx.texto}${ultimaRx.fecha ? ` (${ultimaRx.fecha})` : ''}`)
      }
    }
  }

  const tieneCvc = estudiosSeleccionados.includes('Campo visual computarizado')
  const rxCvcValor = rxCvcTouched
    ? rxCvcOverride
    : (rxCvcOverride || (ultimaRx ? `${ultimaRx.texto}${ultimaRx.fecha ? ` (${ultimaRx.fecha})` : ''}` : ''))

  const handleGuardar = async () => {
    if (estudiosSeleccionados.length === 0) {
      alert('Seleccione al menos un estudio para la orden médica.')
      return
    }
    setGuardando(true)
    try {
      const batch: Omit<PedidoEstudios, 'id' | 'paciente_id'>[] = estudiosSeleccionados.map(est => {
        const obsFinal = est === 'Campo visual computarizado' && rxCvcValor.trim()
          ? `${observaciones ? `${observaciones} · ` : ''}Rx manifiesta: ${rxCvcValor.trim()}`
          : observaciones
        return {
          fecha,
          grupo_preset: activePreset || undefined,
          titulo: est,
          diagnostico,
          ojo,
          estudios: [est],
          items: [est],
          observaciones: obsFinal
        }
      })
      if (onAddPedidos) {
        await onAddPedidos(batch)
      } else {
        for (const item of batch) {
          await onAddPedido(item)
        }
      }
    } finally {
      setGuardando(false)
    }
  }

  return (
    <div className="space-y-4 text-[#16323f]">
      {/* Editor de Orden de Estudios */}
      <div className="bg-white border border-[#dde6ec] rounded-lg p-3 shadow-sm text-xs space-y-3">
        <div className="flex items-center justify-between pb-1.5 border-b border-[#eef3f6]">
          <h2 className="text-xs font-black uppercase text-[#0e7c86] tracking-wider flex items-center gap-1.5">
            <ClipboardList className="w-3.5 h-3.5" />
            Nueva Orden Médica de Estudios (1 orden por estudio)
          </h2>
          <span className="text-[10px] text-[#728a99]">
            Para presentar en obras sociales o centro de diagnóstico
          </span>
        </div>

        {/* 8 Packs Quirúrgicos */}
        <div>
          <label className="text-[9.5px] uppercase font-black text-[#728a99] block mb-1">
            Packs Quirúrgicos y Clínicos ({packButtons.length})
          </label>
          <div className="flex flex-wrap gap-1.5">
            {packButtons.map(([key, label]) => (
              <button
                key={key}
                type="button"
                onClick={() => aplicarPreset(key)}
                className={`px-2.5 py-1 rounded font-bold text-xs border transition-colors ${
                  activePreset === label
                    ? 'bg-[#0e7c86] text-white border-[#0e7c86]'
                    : 'bg-[#e4f3f4] hover:bg-[#c3e2e4] text-[#0e7c86] border-[#c3e2e4]'
                }`}
              >
                + {label}
              </button>
            ))}
          </div>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-12 gap-2">
          <div className="md:col-span-3">
            <label className="text-[9px] uppercase font-bold text-[#728a99] block mb-0.5">Fecha</label>
            <input
              type="date"
              value={fecha}
              onChange={e => setFecha(e.target.value)}
              className="w-full border border-[#dde6ec] rounded px-2 py-1 text-xs"
            />
          </div>
          <div className="md:col-span-2">
            <label className="text-[9px] uppercase font-bold text-[#728a99] block mb-0.5">Ojo</label>
            <select
              value={ojo}
              onChange={e => setOjo(e.target.value as any)}
              className="w-full border border-[#dde6ec] rounded px-2 py-1 bg-white text-xs font-bold text-center"
            >
              <option>AO</option>
              <option>OD</option>
              <option>OI</option>
            </select>
          </div>
          <div className="md:col-span-7">
            <label className="text-[9px] uppercase font-bold text-[#728a99] block mb-0.5">Diagnóstico / Justificación Clínica</label>
            <input
              type="text"
              placeholder="Catarata senil / Evaluación queratocono / Evaluación refractiva..."
              value={diagnostico}
              onChange={e => setDiagnostico(e.target.value)}
              className="w-full border border-[#dde6ec] rounded px-2 py-1 text-xs"
            />
          </div>
        </div>

        {/* Selección individual de estudios */}
        <div>
          <label className="text-[9.5px] uppercase font-black text-[#728a99] block mb-1.5">
            Estudios Solicitados ({estudiosSeleccionados.length})
          </label>
          <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 gap-1.5 bg-[#f7fafb] p-2.5 rounded-lg border border-[#dde6ec] max-h-56 overflow-y-auto">
            {ESTUDIOS.map(est => {
              const checked = estudiosSeleccionados.includes(est.t)
              return (
                <label
                  key={est.t}
                  onClick={() => toggleEstudio(est.t)}
                  className={`flex items-center gap-2 p-1.5 rounded cursor-pointer text-xs border transition-colors ${
                    checked
                      ? 'bg-white border-[#0e7c86] font-bold text-[#0e7c86]'
                      : 'border-transparent hover:bg-white text-[#16323f]'
                  }`}
                >
                  <input
                    type="checkbox"
                    checked={checked}
                    onChange={() => {}}
                    className="rounded text-[#0e7c86] accent-[#0e7c86]"
                  />
                  <span>{est.t}</span>
                </label>
              )
            })}
          </div>
        </div>

        {tieneCvc && (
          <div className="bg-amber-50/60 border border-amber-200 rounded-lg p-2.5 space-y-1">
            <label className="text-[9.5px] uppercase font-black text-amber-800 block">
              Refracción manifiesta para Campo Visual Computarizado (CVC)
            </label>
            <input
              type="text"
              value={rxCvcValor}
              onChange={e => {
                setRxCvcTouched(true)
                setRxCvcOverride(e.target.value)
              }}
              placeholder="Ej: OD: -1.50 -0.50×90° | OI: -1.25 (editable)"
              className="w-full border border-amber-300 bg-white rounded px-2 py-1 text-xs font-medium"
            />
            {ultimaRx && (
              <p className="text-[10px] text-amber-700">
                Tomada automáticamente de la última refracción subjetiva ({ultimaRx.fecha || 'reciente'}). Podés editarla manualmente.
              </p>
            )}
          </div>
        )}

        <div>
          <label className="text-[9px] uppercase font-bold text-[#728a99] block mb-0.5">Observaciones adicionales para el centro</label>
          <input
            type="text"
            value={observaciones}
            onChange={e => setObservaciones(e.target.value)}
            className="w-full border border-[#dde6ec] rounded px-2 py-1 text-xs"
          />
        </div>

        <div className="flex justify-end gap-2 pt-2 border-t border-[#eef3f6]">
          <button
            type="button"
            disabled={guardando}
            onClick={handleGuardar}
            className="px-4 py-1.5 bg-[#0e7c86] hover:bg-[#0a636b] text-white rounded text-xs font-bold transition-colors disabled:opacity-50"
          >
            {guardando ? 'Generando órdenes...' : `Generar ${estudiosSeleccionados.length || ''} ${estudiosSeleccionados.length === 1 ? 'Orden' : 'Órdenes'} Individuales`}
          </button>
        </div>
      </div>

      {/* Historial de Órdenes */}
      <div className="bg-white border border-[#dde6ec] rounded-lg p-3 shadow-sm text-xs">
        <h2 className="text-xs font-black uppercase text-[#0e7c86] tracking-wider pb-1 mb-3 border-b border-[#eef3f6]">
          Órdenes de Estudios Emitidas ({pedidos.length})
        </h2>

        {pedidos.length === 0 ? (
          <div className="py-6 text-center text-xs text-[#728a99] italic">
            No hay pedidos de estudios registrados para este paciente.
          </div>
        ) : (
          <div className="space-y-2">
            {pedidos.map(p => (
              <div
                key={p.id}
                className="p-3 rounded-lg border border-[#dde6ec] bg-[#f7fafb] flex items-center justify-between"
              >
                <div>
                  <div className="font-bold text-xs flex items-center gap-2">
                    <span>{p.fecha ? p.fecha.slice(0, 10) : 'Sin fecha'}</span>
                    <span className="text-[10px] font-black uppercase px-1.5 py-0.5 rounded bg-[#e4f3f4] text-[#0e7c86] border border-[#c3e2e4]">
                      {p.ojo || 'AO'}
                    </span>
                    {p.diagnostico && <span className="text-[#0e7c86] font-semibold">({p.diagnostico})</span>}
                  </div>
                  <div className="text-[11px] text-[#16323f] font-semibold mt-1">
                    {(p.estudios || p.items)?.join(' · ') || p.titulo}
                  </div>
                  {p.observaciones && (
                    <div className="text-[10.5px] text-[#597182] mt-0.5">{p.observaciones}</div>
                  )}
                </div>

                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    onClick={() => onImprimirPedido(p)}
                    className="px-2.5 py-1 bg-white border border-[#dde6ec] hover:bg-[#e4f3f4] text-[#0e7c86] rounded text-xs font-bold flex items-center gap-1"
                  >
                    <Printer className="w-3.5 h-3.5" />
                    Imprimir (1 hoja)
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      if (confirm('¿Eliminar esta orden médica?')) {
                        onDeletePedido(p.id)
                      }
                    }}
                    className="p-1 text-[#9db0bc] hover:text-red-600 rounded"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  )
}

