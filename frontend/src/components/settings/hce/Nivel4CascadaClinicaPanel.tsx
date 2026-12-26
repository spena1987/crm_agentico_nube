'use client'

import React, { useMemo, useState } from 'react'
import { Save, GitBranch, ArrowRight } from 'lucide-react'
import { HceCascadaClinicaConfig, HceConfigMap } from '@/components/historia-clinica/types'

interface Nivel4CascadaClinicaPanelProps {
  canEdit: boolean
  configMap: HceConfigMap
  cascada: HceCascadaClinicaConfig
  dirtyCascada: boolean
  savingCascada: boolean
  onChangeCascada: (next: HceCascadaClinicaConfig) => void
  onSaveCascada: () => void
}

function collectGroups(items: { grupo?: string; activo?: boolean }[] | undefined, extraKeys: string[]): string[] {
  const set = new Set<string>()
  for (const it of items || []) {
    if (it.activo !== false && it.grupo && it.grupo.trim()) set.add(it.grupo.trim())
  }
  for (const k of extraKeys) {
    if (k && k.trim()) set.add(k.trim())
  }
  return Array.from(set)
}

export default function Nivel4CascadaClinicaPanel({
  canEdit,
  configMap,
  cascada,
  dirtyCascada,
  savingCascada,
  onChangeCascada,
  onSaveCascada
}: Nivel4CascadaClinicaPanelProps) {
  const [paso, setPaso] = useState<'motivo_dx' | 'dx_conducta'>('motivo_dx')

  const motivoGroups = useMemo(
    () => collectGroups(configMap.motivos?.items, Object.keys(cascada.motivo_a_dx || {})),
    [configMap.motivos?.items, cascada.motivo_a_dx]
  )
  const dxGroups = useMemo(
    () => collectGroups(configMap.diagnosticos_presuntivos?.items, [
      ...Object.keys(cascada.dx_a_conducta || {}),
      ...Object.values(cascada.motivo_a_dx || {}).flat()
    ]),
    [configMap.diagnosticos_presuntivos?.items, cascada.dx_a_conducta, cascada.motivo_a_dx]
  )
  const conductaGroups = useMemo(
    () => collectGroups(configMap.conductas?.items, Object.values(cascada.dx_a_conducta || {}).flat()),
    [configMap.conductas?.items, cascada.dx_a_conducta]
  )

  const [selectedMotivoGrp, setSelectedMotivoGrp] = useState<string>(() => motivoGroups[0] || '')
  const [selectedDxGrp, setSelectedDxGrp] = useState<string>(() => dxGroups[0] || '')

  const activeMotivoGrp = motivoGroups.includes(selectedMotivoGrp) ? selectedMotivoGrp : (motivoGroups[0] || '')
  const activeDxGrp = dxGroups.includes(selectedDxGrp) ? selectedDxGrp : (dxGroups[0] || '')

  const toggleTarget = (
    mapKey: 'motivo_a_dx' | 'dx_a_conducta',
    sourceKey: string,
    target: string
  ) => {
    if (!canEdit || !sourceKey) return
    const currMap = cascada[mapKey] || {}
    const currList = currMap[sourceKey] || []
    const nextList = currList.includes(target)
      ? currList.filter(x => x !== target)
      : [...currList, target]
    onChangeCascada({
      ...cascada,
      [mapKey]: {
        ...currMap,
        [sourceKey]: nextList
      }
    })
  }

  return (
    <div className="bg-white border border-slate-200 rounded-xl p-4 space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h3 className="text-sm font-extrabold text-slate-800 flex items-center gap-2">
            <GitBranch className="w-4 h-4 text-[#0e7c86]" />
            Cascada de Sugerencias Clínicas
            {dirtyCascada && (
              <span className="text-[10px] font-bold px-2 py-0.5 rounded-full bg-amber-100 text-amber-800">
                Sin guardar
              </span>
            )}
          </h3>
          <p className="text-xs text-slate-500">
            Prioriza subclases en el bloque &ldquo;★ Sugeridos&rdquo; de los desplegables sin ocultar el resto del catálogo.
          </p>
        </div>

        <div className="flex items-center gap-2">
          <div className="flex rounded-lg border border-slate-200 p-0.5 bg-slate-50">
            <button
              type="button"
              onClick={() => setPaso('motivo_dx')}
              className={`px-2.5 py-1 text-xs font-bold rounded-md flex items-center gap-1 ${
                paso === 'motivo_dx' ? 'bg-[#0e7c86] text-white' : 'text-slate-600'
              }`}
            >
              1. Motivo <ArrowRight className="w-3 h-3" /> Dx
            </button>
            <button
              type="button"
              onClick={() => setPaso('dx_conducta')}
              className={`px-2.5 py-1 text-xs font-bold rounded-md flex items-center gap-1 ${
                paso === 'dx_conducta' ? 'bg-[#0e7c86] text-white' : 'text-slate-600'
              }`}
            >
              2. Dx <ArrowRight className="w-3 h-3" /> Conducta
            </button>
          </div>

          {canEdit && (
            <button
              type="button"
              disabled={savingCascada}
              onClick={onSaveCascada}
              className="px-3.5 py-1.5 text-xs font-bold bg-[#0e7c86] hover:bg-[#0a636b] text-white rounded-lg flex items-center gap-1.5 disabled:opacity-50"
            >
              <Save className="w-3.5 h-3.5" />
              {savingCascada ? 'Guardando...' : 'Guardar Cascada'}
            </button>
          )}
        </div>
      </div>

      {paso === 'motivo_dx' ? (
        <div className="grid grid-cols-1 md:grid-cols-12 gap-4">
          <div className="md:col-span-4 border border-slate-200 rounded-lg p-2 space-y-1 max-h-[420px] overflow-y-auto">
            <div className="px-2 py-1 text-[10px] font-extrabold uppercase text-slate-400">
              Categoría de Motivo
            </div>
            {motivoGroups.map(g => {
              const count = (cascada.motivo_a_dx[g] || []).length
              return (
                <button
                  key={g}
                  type="button"
                  onClick={() => setSelectedMotivoGrp(g)}
                  className={`w-full text-left px-2.5 py-2 rounded-lg text-xs font-semibold flex items-center justify-between ${
                    activeMotivoGrp === g ? 'bg-[#e7f4f5] text-[#0e7c86] border border-[#bfe0e3]' : 'hover:bg-slate-50 text-slate-700'
                  }`}
                >
                  <span className="truncate">{g}</span>
                  <span className="text-[10px] font-bold px-1.5 py-0.5 rounded bg-slate-100 text-slate-600">{count}</span>
                </button>
              )
            })}
            {motivoGroups.length === 0 && (
              <div className="p-3 text-xs text-slate-400">No hay categorías definidas en Motivos.</div>
            )}
          </div>
          <div className="md:col-span-8 border border-slate-200 rounded-lg p-3 space-y-2">
            <div className="text-xs font-bold text-slate-700">
              Subclases de Diagnóstico sugeridas para <span className="text-[#0e7c86]">{activeMotivoGrp || '—'}</span>
            </div>
            <div className="flex flex-wrap gap-1.5">
              {dxGroups.map(dg => {
                const on = (cascada.motivo_a_dx[activeMotivoGrp] || []).includes(dg)
                return (
                  <button
                    key={dg}
                    type="button"
                    disabled={!canEdit || !activeMotivoGrp}
                    onClick={() => toggleTarget('motivo_a_dx', activeMotivoGrp, dg)}
                    className={`px-2.5 py-1 rounded-md text-xs font-semibold border transition-colors ${
                      on
                        ? 'bg-[#0e7c86] border-[#0e7c86] text-white'
                        : 'bg-white border-slate-200 text-slate-600 hover:border-[#0e7c86]'
                    }`}
                  >
                    {dg}
                  </button>
                )
              })}
              {dxGroups.length === 0 && (
                <div className="text-xs text-slate-400">No hay subclases cargadas en Diagnósticos.</div>
              )}
            </div>
          </div>
        </div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-12 gap-4">
          <div className="md:col-span-4 border border-slate-200 rounded-lg p-2 space-y-1 max-h-[420px] overflow-y-auto">
            <div className="px-2 py-1 text-[10px] font-extrabold uppercase text-slate-400">
              Subclase de Diagnóstico
            </div>
            {dxGroups.map(g => {
              const count = (cascada.dx_a_conducta[g] || []).length
              return (
                <button
                  key={g}
                  type="button"
                  onClick={() => setSelectedDxGrp(g)}
                  className={`w-full text-left px-2.5 py-2 rounded-lg text-xs font-semibold flex items-center justify-between ${
                    activeDxGrp === g ? 'bg-[#e7f4f5] text-[#0e7c86] border border-[#bfe0e3]' : 'hover:bg-slate-50 text-slate-700'
                  }`}
                >
                  <span className="truncate">{g}</span>
                  <span className="text-[10px] font-bold px-1.5 py-0.5 rounded bg-slate-100 text-slate-600">{count}</span>
                </button>
              )
            })}
          </div>
          <div className="md:col-span-8 border border-slate-200 rounded-lg p-3 space-y-2">
            <div className="text-xs font-bold text-slate-700">
              Subclases de Conducta sugeridas para <span className="text-[#0e7c86]">{activeDxGrp || '—'}</span>
            </div>
            <div className="flex flex-wrap gap-1.5">
              {conductaGroups.map(cg => {
                const on = (cascada.dx_a_conducta[activeDxGrp] || []).includes(cg)
                return (
                  <button
                    key={cg}
                    type="button"
                    disabled={!canEdit || !activeDxGrp}
                    onClick={() => toggleTarget('dx_a_conducta', activeDxGrp, cg)}
                    className={`px-2.5 py-1 rounded-md text-xs font-semibold border transition-colors ${
                      on
                        ? 'bg-[#0e7c86] border-[#0e7c86] text-white'
                        : 'bg-white border-slate-200 text-slate-600 hover:border-[#0e7c86]'
                    }`}
                  >
                    {cg}
                  </button>
                )
              })}
              {conductaGroups.length === 0 && (
                <div className="text-xs text-slate-400">No hay subclases cargadas en Conductas.</div>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
