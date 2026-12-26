'use client'

import React, { useMemo, useState } from 'react'
import { Save, Layers, Plus, Minus } from 'lucide-react'
import {
  CuadroKey,
  HceAjustesGlobales,
  HceCatalogoItem,
  HceHerenciaModo,
  HceMotivoCategoriaDelta,
  HceMotivoCategoriasConfig,
} from '@/components/historia-clinica/types'
import { CUADROS_CLINICOS_META } from '@/components/historia-clinica/catalogos'
import { resolveCuadrosForMotivo } from '@/components/historia-clinica/hceResolver'

interface Nivel2MotivosHerenciaPanelProps {
  canEdit: boolean
  motivos: HceCatalogoItem[]
  ajustesHce: HceAjustesGlobales
  dirtyCategorias: boolean
  dirtyMotivos: boolean
  savingCategorias: boolean
  savingMotivos: boolean
  onChangeCategorias: (next: HceMotivoCategoriasConfig) => void
  onChangeMotivos: (next: HceCatalogoItem[]) => void
  onSaveCategorias: () => void
  onSaveMotivos: () => void
}

const PROCEDENCIA_STYLE: Record<string, string> = {
  base: 'bg-slate-100 border-slate-200 text-slate-700',
  categoria: 'bg-sky-50 border-sky-200 text-sky-800',
  motivo: 'bg-emerald-50 border-emerald-200 text-emerald-800',
  custom: 'bg-amber-50 border-amber-200 text-amber-800'
}

const PROCEDENCIA_LABEL: Record<string, string> = {
  base: 'Base',
  categoria: '+Categoría',
  motivo: '+Motivo',
  custom: 'Custom'
}

export default function Nivel2MotivosHerenciaPanel({
  canEdit,
  motivos,
  ajustesHce,
  dirtyCategorias,
  dirtyMotivos,
  savingCategorias,
  savingMotivos,
  onChangeCategorias,
  onChangeMotivos,
  onSaveCategorias,
  onSaveMotivos
}: Nivel2MotivosHerenciaPanelProps) {
  const activeMotivos = useMemo(
    () => [...motivos].filter(m => m.activo !== false).sort((a, b) => (a.orden || 0) - (b.orden || 0)),
    [motivos]
  )

  const categorias = useMemo(() => {
    const set = new Set<string>()
    for (const m of activeMotivos) {
      set.add((m.grupo || '').trim() || 'Sin categoría')
    }
    for (const k of Object.keys(ajustesHce.hce_motivo_categorias.categorias || {})) {
      if (k.trim()) set.add(k.trim())
    }
    return Array.from(set)
  }, [activeMotivos, ajustesHce.hce_motivo_categorias.categorias])

  const [selectedCat, setSelectedCat] = useState<string>(() => categorias[0] || 'Sin categoría')
  const [selectedMotivoId, setSelectedMotivoId] = useState<string>(() => activeMotivos[0]?.id || '')

  const effectiveCat = categorias.includes(selectedCat) ? selectedCat : (categorias[0] || 'Sin categoría')
  const motivosInCat = activeMotivos.filter(m => ((m.grupo || '').trim() || 'Sin categoría') === effectiveCat)
  const selectedMotivo = motivosInCat.find(m => m.id === selectedMotivoId) || motivosInCat[0]

  const catDelta: HceMotivoCategoriaDelta =
    ajustesHce.hce_motivo_categorias.categorias[effectiveCat] || {
      cuadros_extra: [],
      cuadros_excluir: [],
      es_postop: false
    }

  const updateCatDelta = (patch: Partial<HceMotivoCategoriaDelta>) => {
    if (!canEdit || effectiveCat === 'Sin categoría') return
    const nextDelta: HceMotivoCategoriaDelta = {
      cuadros_extra: patch.cuadros_extra ?? catDelta.cuadros_extra,
      cuadros_excluir: patch.cuadros_excluir ?? catDelta.cuadros_excluir,
      es_postop: patch.es_postop ?? catDelta.es_postop
    }
    onChangeCategorias({
      categorias: {
        ...ajustesHce.hce_motivo_categorias.categorias,
        [effectiveCat]: nextDelta
      }
    })
  }

  const toggleInList = (list: CuadroKey[], key: CuadroKey) =>
    list.includes(key) ? list.filter(k => k !== key) : [...list, key]

  const updateMotivo = (id: string, patch: Partial<HceCatalogoItem>) => {
    if (!canEdit) return
    onChangeMotivos(motivos.map(m => (m.id === id ? { ...m, ...patch } : m)))
  }

  const optionalCuadros = CUADROS_CLINICOS_META.filter(c => c.key !== 'motivo_observaciones')

  const resolvedMotivo = selectedMotivo
    ? resolveCuadrosForMotivo(selectedMotivo, ajustesHce)
    : null

  return (
    <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
      {/* Sidebar: Categorías */}
      <div className="lg:col-span-3 bg-white border border-slate-200 rounded-xl p-2 space-y-1 max-h-[600px] overflow-y-auto">
        <div className="px-2 py-1 text-[10px] font-extrabold uppercase tracking-wider text-slate-400">
          Categorías ({categorias.length})
        </div>
        {categorias.map(cat => {
          const count = activeMotivos.filter(m => ((m.grupo || '').trim() || 'Sin categoría') === cat).length
          const d = ajustesHce.hce_motivo_categorias.categorias[cat]
          const hasDelta = Boolean(d && (d.cuadros_extra.length > 0 || d.cuadros_excluir.length > 0 || d.es_postop))
          return (
            <button
              key={cat}
              type="button"
              onClick={() => {
                setSelectedCat(cat)
                const first = activeMotivos.find(m => ((m.grupo || '').trim() || 'Sin categoría') === cat)
                if (first) setSelectedMotivoId(first.id)
              }}
              className={`w-full text-left px-2.5 py-2 rounded-lg text-xs font-semibold flex items-center justify-between gap-2 transition-colors ${
                effectiveCat === cat
                  ? 'bg-[#e7f4f5] text-[#0e7c86] border border-[#bfe0e3]'
                  : 'hover:bg-slate-50 text-slate-700'
              }`}
            >
              <span className="truncate">{cat}</span>
              <div className="flex items-center gap-1 flex-shrink-0">
                {hasDelta && <span className="w-1.5 h-1.5 rounded-full bg-sky-500" title="Con delta de categoría" />}
                <span className="text-[10px] font-bold px-1.5 py-0.5 rounded bg-slate-100 text-slate-600">{count}</span>
              </div>
            </button>
          )
        })}
      </div>

      {/* Main: Delta de categoría + Motivos de la categoría */}
      <div className="lg:col-span-9 space-y-4">
        {/* Regla de categoría */}
        <div className="bg-white border border-slate-200 rounded-xl p-4 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h3 className="text-sm font-extrabold text-slate-800 flex items-center gap-2">
                <Layers className="w-4 h-4 text-[#0e7c86]" />
                {effectiveCat}
                {dirtyCategorias && (
                  <span className="text-[10px] font-bold px-2 py-0.5 rounded-full bg-amber-100 text-amber-800">
                    Categoría sin guardar
                  </span>
                )}
              </h3>
              <p className="text-[11px] text-slate-500">
                Delta aplicado sobre los Cuadros Básicos para todos los motivos de esta categoría que estén en modo Heredar o Extender.
              </p>
            </div>
            {canEdit && effectiveCat !== 'Sin categoría' && (
              <button
                type="button"
                disabled={savingCategorias}
                onClick={onSaveCategorias}
                className="px-3 py-1.5 text-xs font-bold bg-[#0e7c86] hover:bg-[#0a636b] text-white rounded-lg flex items-center gap-1 disabled:opacity-50"
              >
                <Save className="w-3.5 h-3.5" />
                {savingCategorias ? 'Guardando...' : 'Guardar Categorías'}
              </button>
            )}
          </div>

          {effectiveCat !== 'Sin categoría' && (
            <>
              <label className="inline-flex items-center gap-2 text-xs font-semibold text-slate-700 cursor-pointer">
                <input
                  type="checkbox"
                  disabled={!canEdit}
                  checked={catDelta.es_postop}
                  onChange={e => updateCatDelta({ es_postop: e.target.checked })}
                  className="rounded border-slate-300 text-[#0e7c86]"
                />
                Es categoría postoperatoria (`es_postop`)
              </label>

              <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                <div className="border border-sky-200 bg-sky-50/50 rounded-lg p-2.5 space-y-1.5">
                  <div className="text-[10px] font-extrabold uppercase text-sky-800 flex items-center gap-1">
                    <Plus className="w-3 h-3" /> Sumar cuadros (`cuadros_extra`)
                  </div>
                  <div className="flex flex-wrap gap-1">
                    {optionalCuadros.map(c => {
                      const on = catDelta.cuadros_extra.includes(c.key)
                      return (
                        <button
                          key={c.key}
                          type="button"
                          disabled={!canEdit}
                          onClick={() => updateCatDelta({ cuadros_extra: toggleInList(catDelta.cuadros_extra, c.key) })}
                          className={`text-[10px] px-2 py-0.5 rounded border font-semibold ${
                            on
                              ? 'bg-sky-600 border-sky-600 text-white'
                              : 'bg-white border-slate-200 text-slate-600 hover:border-sky-400'
                          }`}
                        >
                          {c.label}
                        </button>
                      )
                    })}
                  </div>
                </div>

                <div className="border border-rose-200 bg-rose-50/40 rounded-lg p-2.5 space-y-1.5">
                  <div className="text-[10px] font-extrabold uppercase text-rose-800 flex items-center gap-1">
                    <Minus className="w-3 h-3" /> Quitar cuadros (`cuadros_excluir`)
                  </div>
                  <div className="flex flex-wrap gap-1">
                    {optionalCuadros.map(c => {
                      const on = catDelta.cuadros_excluir.includes(c.key)
                      return (
                        <button
                          key={c.key}
                          type="button"
                          disabled={!canEdit}
                          onClick={() => updateCatDelta({ cuadros_excluir: toggleInList(catDelta.cuadros_excluir, c.key) })}
                          className={`text-[10px] px-2 py-0.5 rounded border font-semibold ${
                            on
                              ? 'bg-rose-600 border-rose-600 text-white'
                              : 'bg-white border-slate-200 text-slate-600 hover:border-rose-400'
                          }`}
                        >
                          {c.label}
                        </button>
                      )
                    })}
                  </div>
                </div>
              </div>
            </>
          )}
        </div>

        {/* Motivos dentro de la categoría */}
        <div className="bg-white border border-slate-200 rounded-xl p-4 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="text-xs font-extrabold text-slate-800 flex items-center gap-2">
              Motivos en &ldquo;{effectiveCat}&rdquo;
              {dirtyMotivos && (
                <span className="text-[10px] font-bold px-2 py-0.5 rounded-full bg-amber-100 text-amber-800">
                  Motivos sin guardar
                </span>
              )}
            </div>
            {canEdit && (
              <button
                type="button"
                disabled={savingMotivos}
                onClick={onSaveMotivos}
                className="px-3 py-1.5 text-xs font-bold bg-[#0e7c86] hover:bg-[#0a636b] text-white rounded-lg flex items-center gap-1 disabled:opacity-50"
              >
                <Save className="w-3.5 h-3.5" />
                {savingMotivos ? 'Guardando...' : 'Guardar Motivos'}
              </button>
            )}
          </div>

          <div className="grid grid-cols-1 md:grid-cols-12 gap-3">
            <div className="md:col-span-5 border border-slate-200 rounded-lg divide-y divide-slate-100 max-h-[300px] overflow-y-auto">
              {motivosInCat.map(m => {
                const res = resolveCuadrosForMotivo(m, ajustesHce)
                return (
                  <button
                    key={m.id}
                    type="button"
                    onClick={() => setSelectedMotivoId(m.id)}
                    className={`w-full text-left px-2.5 py-2 text-xs flex items-center justify-between gap-2 ${
                      selectedMotivo?.id === m.id ? 'bg-[#e7f4f5] text-[#0a636b] font-bold' : 'hover:bg-slate-50 text-slate-700'
                    }`}
                  >
                    <span className="truncate">{m.label}</span>
                    <span className="text-[10px] px-1.5 py-0.5 rounded bg-slate-100 text-slate-600 flex-shrink-0">
                      {res.cuadros.length}
                    </span>
                  </button>
                )
              })}
              {motivosInCat.length === 0 && (
                <div className="p-4 text-xs text-slate-400 text-center">Sin motivos activos</div>
              )}
            </div>

            <div className="md:col-span-7 space-y-3">
              {selectedMotivo && resolvedMotivo ? (
                <>
                  <div>
                    <div className="text-xs font-extrabold text-slate-800">{selectedMotivo.label}</div>
                    <div className="flex flex-wrap gap-1.5 mt-2">
                      {(['inherit', 'extend', 'custom'] as HceHerenciaModo[]).map(modo => {
                        const activeModo: HceHerenciaModo =
                          selectedMotivo.herencia_modo ||
                          ((selectedMotivo.cuadros_default?.length || 0) > 0 ? 'custom' : 'inherit')
                        return (
                          <button
                            key={modo}
                            type="button"
                            disabled={!canEdit}
                            onClick={() => updateMotivo(selectedMotivo.id, { herencia_modo: modo })}
                            className={`px-2.5 py-1 rounded-md text-[11px] font-bold border ${
                              activeModo === modo
                                ? 'bg-[#0e7c86] border-[#0e7c86] text-white'
                                : 'bg-white border-slate-200 text-slate-600 hover:border-[#0e7c86]'
                            }`}
                          >
                            {modo === 'inherit' ? 'Heredar' : modo === 'extend' ? 'Extender' : 'Personalizado'}
                          </button>
                        )
                      })}
                    </div>
                  </div>

                  {selectedMotivo.herencia_modo === 'extend' && (
                    <div className="space-y-2 border border-emerald-200 bg-emerald-50/40 rounded-lg p-2.5">
                      <div className="text-[10px] font-extrabold uppercase text-emerald-800">
                        Sumar / Quitar sobre la categoría
                      </div>
                      <div className="flex flex-wrap gap-1">
                        {optionalCuadros.map(c => {
                          const extras = selectedMotivo.cuadros_extra || []
                          const on = extras.includes(c.key)
                          return (
                            <button
                              key={c.key}
                              type="button"
                              disabled={!canEdit}
                              onClick={() => updateMotivo(selectedMotivo.id, { cuadros_extra: toggleInList(extras, c.key) })}
                              className={`text-[10px] px-2 py-0.5 rounded border font-semibold ${
                                on ? 'bg-emerald-600 border-emerald-600 text-white' : 'bg-white border-slate-200 text-slate-600'
                              }`}
                            >
                              +{c.label}
                            </button>
                          )
                        })}
                      </div>
                    </div>
                  )}

                  {(selectedMotivo.herencia_modo === 'custom' ||
                    (!selectedMotivo.herencia_modo && (selectedMotivo.cuadros_default?.length || 0) > 0)) && (
                    <div className="space-y-1.5 border border-amber-200 bg-amber-50/40 rounded-lg p-2.5">
                      <div className="text-[10px] font-extrabold uppercase text-amber-800">
                        Cuadros personalizados (ordenados por Orden Maestro)
                      </div>
                      <div className="flex flex-wrap gap-1">
                        {optionalCuadros.map(c => {
                          const curr = selectedMotivo.cuadros_default || []
                          const on = curr.includes(c.key)
                          return (
                            <button
                              key={c.key}
                              type="button"
                              disabled={!canEdit}
                              onClick={() => updateMotivo(selectedMotivo.id, { cuadros_default: toggleInList(curr, c.key) })}
                              className={`text-[10px] px-2 py-0.5 rounded border font-semibold ${
                                on ? 'bg-amber-600 border-amber-600 text-white' : 'bg-white border-slate-200 text-slate-600'
                              }`}
                            >
                              {c.label}
                            </button>
                          )
                        })}
                      </div>
                    </div>
                  )}

                  {/* Tira de resultado efectivo */}
                  <div className="space-y-1.5 pt-1">
                    <div className="text-[10px] font-extrabold uppercase tracking-wider text-slate-500">
                      Resultado efectivo ({resolvedMotivo.cuadros.length} cuadros en Orden Maestro)
                    </div>
                    <div className="flex flex-wrap gap-1.5">
                      {resolvedMotivo.cuadros.map((k, idx) => {
                        const meta = CUADROS_CLINICOS_META.find(c => c.key === k)
                        const origin = resolvedMotivo.procedencia[k] || 'base'
                        return (
                          <span
                            key={k}
                            className={`text-[10px] px-2 py-0.5 rounded border font-semibold flex items-center gap-1 ${PROCEDENCIA_STYLE[origin]}`}
                          >
                            <span className="opacity-60">{idx + 1}.</span>
                            {meta?.label || k}
                            <span className="text-[9px] uppercase opacity-75">[{PROCEDENCIA_LABEL[origin]}]</span>
                          </span>
                        )
                      })}
                    </div>
                  </div>
                </>
              ) : (
                <div className="text-xs text-slate-400 p-4 text-center">Seleccioná un motivo</div>
              )}
            </div>
          </div>
        </div>
      </div>
    </div>
  )
}
