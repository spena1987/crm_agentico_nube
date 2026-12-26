'use client'

import React from 'react'
import { ArrowUp, ArrowDown, Save, Lock } from 'lucide-react'
import { CuadroKey, HceCuadrosBaseConfig } from '@/components/historia-clinica/types'
import { CUADROS_CLINICOS_META } from '@/components/historia-clinica/catalogos'

interface Nivel1PlantillaBasePanelProps {
  canEdit: boolean
  editWindowHours: number
  savingWindow: boolean
  dirtyWindow: boolean
  onChangeWindow: (hours: number) => void
  onSaveWindow: () => void
  cuadrosBase: HceCuadrosBaseConfig
  savingBase: boolean
  dirtyBase: boolean
  onChangeBase: (next: HceCuadrosBaseConfig) => void
  onSaveBase: () => void
}

export default function Nivel1PlantillaBasePanel({
  canEdit,
  editWindowHours,
  savingWindow,
  dirtyWindow,
  onChangeWindow,
  onSaveWindow,
  cuadrosBase,
  savingBase,
  dirtyBase,
  onChangeBase,
  onSaveBase
}: Nivel1PlantillaBasePanelProps) {
  const orden = cuadrosBase.orden_maestro || []
  const basicosSet = new Set<CuadroKey>(cuadrosBase.cuadros_basicos || [])

  const moveCuadro = (key: CuadroKey, dir: -1 | 1) => {
    if (!canEdit || key === 'motivo_observaciones') return
    const idx = orden.indexOf(key)
    if (idx <= 0) return
    const targetIdx = idx + dir
    if (targetIdx < 1 || targetIdx >= orden.length) return
    const copy = [...orden]
    const [moved] = copy.splice(idx, 1)
    copy.splice(targetIdx, 0, moved)
    onChangeBase({ ...cuadrosBase, orden_maestro: copy })
  }

  const toggleBasico = (key: CuadroKey) => {
    if (!canEdit || key === 'motivo_observaciones') return
    const next = new Set(basicosSet)
    if (next.has(key)) next.delete(key)
    else next.add(key)
    onChangeBase({
      ...cuadrosBase,
      cuadros_basicos: orden.filter(k => k !== 'motivo_observaciones' && next.has(k))
    })
  }

  return (
    <div className="space-y-4">
      {/* Ventana de edición */}
      <div className="bg-white border border-slate-200 rounded-xl p-4 flex flex-wrap items-center justify-between gap-3">
        <div>
          <div className="text-xs font-extrabold text-slate-800 flex items-center gap-2">
            Ventana de edición tras cierre de evolución
            {dirtyWindow && (
              <span className="text-[10px] font-bold px-2 py-0.5 rounded-full bg-amber-100 text-amber-800">
                Sin guardar
              </span>
            )}
          </div>
          <div className="text-[11px] text-slate-500">
            Plazo en horas (0 a 72) durante el cual el médico puede corregir una consulta firmada antes del bloqueo definitivo.
          </div>
        </div>
        <div className="flex items-center gap-2">
          <input
            type="number"
            min={0}
            max={72}
            disabled={!canEdit}
            value={editWindowHours}
            onChange={e => onChangeWindow(Math.max(0, Math.min(72, Number(e.target.value) || 0)))}
            className="w-20 border border-slate-300 rounded-lg px-2.5 py-1.5 text-xs font-bold text-center outline-none focus:border-[#0e7c86] disabled:bg-slate-100"
          />
          <span className="text-xs font-semibold text-slate-600">horas</span>
          {canEdit && (
            <button
              type="button"
              disabled={savingWindow}
              onClick={onSaveWindow}
              className="px-3 py-1.5 text-xs font-bold bg-[#0e7c86] hover:bg-[#0a636b] text-white rounded-lg flex items-center gap-1 disabled:opacity-50"
            >
              <Save className="w-3.5 h-3.5" />
              {savingWindow ? 'Guardando...' : 'Guardar plazo'}
            </button>
          )}
        </div>
      </div>

      {/* Orden Clínico Maestro + Cuadros Básicos */}
      <div className="bg-white border border-slate-200 rounded-xl p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <div className="text-sm font-extrabold text-slate-800 flex items-center gap-2">
              Orden Clínico Maestro y Cuadros Básicos
              {dirtyBase && (
                <span className="text-[10px] font-bold px-2 py-0.5 rounded-full bg-amber-100 text-amber-800">
                  Sin guardar
                </span>
              )}
            </div>
            <p className="text-xs text-slate-500">
              Define el orden universal en el que aparecen los 16 cuadros en toda consulta y cuáles integran la plantilla base heredada por defecto.
            </p>
          </div>
          {canEdit && (
            <button
              type="button"
              disabled={savingBase}
              onClick={onSaveBase}
              className="px-3.5 py-1.5 text-xs font-bold bg-[#0e7c86] hover:bg-[#0a636b] text-white rounded-lg flex items-center gap-1.5 disabled:opacity-50"
            >
              <Save className="w-3.5 h-3.5" />
              {savingBase ? 'Guardando...' : 'Guardar Plantilla Base'}
            </button>
          )}
        </div>

        <div className="divide-y divide-slate-100 border border-slate-200 rounded-lg overflow-hidden">
          {orden.map((key, idx) => {
            const meta = CUADROS_CLINICOS_META.find(c => c.key === key)
            if (!meta) return null
            const isFixedFirst = key === 'motivo_observaciones'
            const isBasico = isFixedFirst || basicosSet.has(key)

            return (
              <div
                key={key}
                className={`flex items-center justify-between gap-3 px-3 py-2 text-xs ${
                  isFixedFirst ? 'bg-slate-50' : isBasico ? 'bg-[#f7fbfb]' : 'bg-white'
                }`}
              >
                <div className="flex items-center gap-2.5 min-w-0">
                  <span className={`w-6 h-6 rounded-full text-[10px] font-black flex items-center justify-center flex-shrink-0 ${
                    isBasico ? 'bg-[#0e7c86] text-white' : 'bg-slate-200 text-slate-600'
                  }`}>
                    {idx + 1}
                  </span>
                  <span className="font-bold text-slate-800 truncate">{meta.label}</span>
                  {isFixedFirst && (
                    <span className="text-[10px] font-semibold px-2 py-0.5 rounded bg-slate-200 text-slate-600 flex items-center gap-1">
                      <Lock className="w-2.5 h-2.5" />
                      Fijo primero
                    </span>
                  )}
                </div>

                <div className="flex items-center gap-2 flex-shrink-0">
                  {!isFixedFirst && (
                    <button
                      type="button"
                      disabled={!canEdit}
                      onClick={() => toggleBasico(key)}
                      className={`px-2.5 py-1 rounded-md text-[10px] font-bold border transition-colors ${
                        isBasico
                          ? 'bg-[#e7f4f5] border-[#0e7c86] text-[#0a636b]'
                          : 'bg-white border-slate-200 text-slate-500 hover:border-slate-300'
                      } disabled:opacity-50`}
                    >
                      {isBasico ? 'Básico (Base)' : 'Opcional'}
                    </button>
                  )}

                  {canEdit && !isFixedFirst && (
                    <div className="flex items-center gap-0.5">
                      <button
                        type="button"
                        disabled={idx <= 1}
                        onClick={() => moveCuadro(key, -1)}
                        className="p-1 text-slate-500 hover:text-[#0e7c86] disabled:opacity-30 rounded"
                        title="Subir en orden maestro"
                      >
                        <ArrowUp className="w-3.5 h-3.5" />
                      </button>
                      <button
                        type="button"
                        disabled={idx === orden.length - 1}
                        onClick={() => moveCuadro(key, 1)}
                        className="p-1 text-slate-500 hover:text-[#0e7c86] disabled:opacity-30 rounded"
                        title="Bajar en orden maestro"
                      >
                        <ArrowDown className="w-3.5 h-3.5" />
                      </button>
                    </div>
                  )}
                </div>
              </div>
            )
          })}
        </div>
      </div>
    </div>
  )
}
