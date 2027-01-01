'use client'

import React, { useState } from 'react'
import { Plus, Search, Save, ArrowUp, ArrowDown, Eye, EyeOff } from 'lucide-react'
import {
  HceCatalogoItem,
  HceClaveCatalogo,
  HceConfigMap
} from '@/components/historia-clinica/types'
import {
  CUADRO_CATALOG_BINDINGS,
  CuadroBindingKey
} from '@/components/historia-clinica/catalogos'
import CuadroPreviewCard from '../CuadroPreviewCard'

interface Nivel3CuadrosPreviewPanelProps {
  canEdit: boolean
  configMap: HceConfigMap
  dirtyCatalogos: Set<string>
  savingCatalogo: boolean
  onUpdateCatalogItems: (clave: HceClaveCatalogo, nextItems: HceCatalogoItem[]) => void
  onSaveCatalogo: (clave: HceClaveCatalogo) => void
}

export default function Nivel3CuadrosPreviewPanel({
  canEdit,
  configMap,
  dirtyCatalogos,
  savingCatalogo,
  onUpdateCatalogItems,
  onSaveCatalogo
}: Nivel3CuadrosPreviewPanelProps) {
  const [selectedBindingKey, setSelectedBindingKey] = useState<CuadroBindingKey>('biomicroscopia')
  const [selectedCatalog, setSelectedCatalog] = useState<HceClaveCatalogo | null>('catarata')
  const [searchTerm, setSearchTerm] = useState('')
  const [nuevoLabel, setNuevoLabel] = useState('')
  const [nuevoGrupo, setNuevoGrupo] = useState('')

  const binding = CUADRO_CATALOG_BINDINGS.find(b => b.key === selectedBindingKey) || CUADRO_CATALOG_BINDINGS[0]
  const activeCatalog: HceClaveCatalogo | null =
    selectedCatalog && binding.catalogos.includes(selectedCatalog)
      ? selectedCatalog
      : (binding.catalogos[0] || null)

  const handleSelectBinding = (key: CuadroBindingKey) => {
    setSelectedBindingKey(key)
    const nextB = CUADRO_CATALOG_BINDINGS.find(b => b.key === key)
    setSelectedCatalog(nextB?.catalogos[0] || null)
    setSearchTerm('')
  }

  const currentItems = activeCatalog
    ? [...(configMap[activeCatalog]?.items || [])].sort((a, b) => (a.orden || 0) - (b.orden || 0))
    : []

  const filteredItems = currentItems.filter(it => {
    if (!searchTerm.trim()) return true
    const q = searchTerm.toLowerCase()
    return it.label.toLowerCase().includes(q) || (it.grupo || '').toLowerCase().includes(q)
  })

  const handleAddItem = () => {
    if (!canEdit || !activeCatalog) return
    const label = nuevoLabel.trim()
    if (!label) return
    const nextOrden = (currentItems[currentItems.length - 1]?.orden || 0) + 1
    const newItem: HceCatalogoItem = {
      id: `${activeCatalog}_${Date.now().toString(36)}`,
      label,
      grupo: nuevoGrupo.trim() || undefined,
      alerta: false,
      activo: true,
      orden: nextOrden
    }
    onUpdateCatalogItems(activeCatalog, [...currentItems, newItem])
    setNuevoLabel('')
    setNuevoGrupo('')
  }

  const handleMoveItem = (id: string, dir: -1 | 1) => {
    if (!canEdit || !activeCatalog) return
    const idx = currentItems.findIndex(it => it.id === id)
    if (idx < 0) return
    const targetIdx = idx + dir
    if (targetIdx < 0 || targetIdx >= currentItems.length) return
    const copy = [...currentItems]
    const [moved] = copy.splice(idx, 1)
    copy.splice(targetIdx, 0, moved)
    onUpdateCatalogItems(activeCatalog, copy.map((it, i) => ({ ...it, orden: i + 1 })))
  }

  const cabeceraBindings = CUADRO_CATALOG_BINDINGS.filter(b => b.esCabecera)
  const cuadrosBindings = CUADRO_CATALOG_BINDINGS.filter(b => !b.esCabecera)

  return (
    <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
      {/* Sidebar */}
      <div className="lg:col-span-3 bg-white border border-slate-200 rounded-xl p-2 space-y-2 max-h-[650px] overflow-y-auto">
        <div>
          <div className="px-2 py-1 text-[10px] font-extrabold uppercase tracking-wider text-slate-400">
            Cabecera del Paciente
          </div>
          {cabeceraBindings.map(b => {
            const hasDirty = b.catalogos.some(c => dirtyCatalogos.has(c))
            return (
              <button
                key={b.key}
                type="button"
                onClick={() => handleSelectBinding(b.key)}
                className={`w-full text-left px-2.5 py-2 rounded-lg text-xs font-semibold flex items-center justify-between gap-2 ${
                  binding.key === b.key ? 'bg-[#e7f4f5] text-[#0e7c86] border border-[#bfe0e3]' : 'hover:bg-slate-50 text-slate-700'
                }`}
              >
                <span className="truncate">{b.label}</span>
                <div className="flex items-center gap-1 flex-shrink-0">
                  {hasDirty && <span className="w-1.5 h-1.5 rounded-full bg-amber-500" />}
                  <span className="text-[10px] px-1.5 py-0.5 rounded bg-slate-100 text-slate-600">{b.catalogos.length}</span>
                </div>
              </button>
            )
          })}
        </div>

        <div className="border-t border-slate-100 pt-2">
          <div className="px-2 py-1 text-[10px] font-extrabold uppercase tracking-wider text-slate-400">
            16 Cuadros de Evolución
          </div>
          {cuadrosBindings.map(b => {
            const hasDirty = b.catalogos.some(c => dirtyCatalogos.has(c))
            return (
              <button
                key={b.key}
                type="button"
                onClick={() => handleSelectBinding(b.key)}
                className={`w-full text-left px-2.5 py-1.5 rounded-lg text-xs font-semibold flex items-center justify-between gap-2 ${
                  binding.key === b.key ? 'bg-[#e7f4f5] text-[#0e7c86] border border-[#bfe0e3]' : 'hover:bg-slate-50 text-slate-700'
                }`}
              >
                <span className="truncate">{b.label}</span>
                <div className="flex items-center gap-1 flex-shrink-0">
                  {hasDirty && <span className="w-1.5 h-1.5 rounded-full bg-amber-500" />}
                  <span className="text-[10px] px-1.5 py-0.5 rounded bg-slate-100 text-slate-500">
                    {b.catalogos.length}
                  </span>
                </div>
              </button>
            )
          })}
        </div>
      </div>

      {/* Preview + Editor */}
      <div className="lg:col-span-9 grid grid-cols-1 xl:grid-cols-2 gap-4">
        <CuadroPreviewCard
          binding={binding}
          configMap={configMap}
          selectedCatalog={activeCatalog}
          onSelectCatalog={clave => {
            setSelectedCatalog(clave)
            setSearchTerm('')
          }}
        />

        <div className="bg-white border border-slate-200 rounded-xl p-4 space-y-3">
          {activeCatalog ? (
            <>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h4 className="text-xs font-extrabold text-slate-800 flex items-center gap-2">
                    Editor de lista: <span className="text-[#0e7c86]">{activeCatalog}</span>
                    {dirtyCatalogos.has(activeCatalog) && (
                      <span className="text-[10px] font-bold px-2 py-0.5 rounded-full bg-amber-100 text-amber-800">
                        Sin guardar
                      </span>
                    )}
                  </h4>
                </div>
                {canEdit && (
                  <button
                    type="button"
                    disabled={savingCatalogo}
                    onClick={() => onSaveCatalogo(activeCatalog)}
                    className="px-3 py-1.5 text-xs font-bold bg-[#0e7c86] hover:bg-[#0a636b] text-white rounded-lg flex items-center gap-1 disabled:opacity-50"
                  >
                    <Save className="w-3.5 h-3.5" />
                    {savingCatalogo ? 'Guardando...' : 'Guardar lista'}
                  </button>
                )}
              </div>

              <div className="relative">
                <Search className="w-3.5 h-3.5 text-slate-400 absolute left-2.5 top-2.5" />
                <input
                  type="text"
                  value={searchTerm}
                  onChange={e => setSearchTerm(e.target.value)}
                  placeholder="Filtrar ítems..."
                  className="w-full pl-8 pr-2.5 py-1.5 text-xs border border-slate-200 rounded-lg outline-none focus:border-[#0e7c86]"
                />
              </div>

              {canEdit && (
                <div className="flex flex-wrap gap-1.5 bg-slate-50 p-2 rounded-lg border border-slate-200">
                  <input
                    type="text"
                    value={nuevoLabel}
                    onChange={e => setNuevoLabel(e.target.value)}
                    placeholder="Nueva opción..."
                    className="flex-1 min-w-[140px] px-2 py-1 text-xs bg-white border border-slate-200 rounded outline-none focus:border-[#0e7c86]"
                  />
                  <input
                    type="text"
                    value={nuevoGrupo}
                    onChange={e => setNuevoGrupo(e.target.value)}
                    placeholder="Grupo / Subclase"
                    className="w-32 px-2 py-1 text-xs bg-white border border-slate-200 rounded outline-none focus:border-[#0e7c86]"
                  />
                  <button
                    type="button"
                    onClick={handleAddItem}
                    className="px-2.5 py-1 text-xs font-bold bg-[#0e7c86] text-white rounded flex items-center gap-1"
                  >
                    <Plus className="w-3.5 h-3.5" />
                    Agregar
                  </button>
                </div>
              )}

              <div className="divide-y divide-slate-100 max-h-[380px] overflow-y-auto border border-slate-200 rounded-lg">
                {filteredItems.map(it => (
                  <div
                    key={it.id}
                    className={`px-2.5 py-1.5 text-xs flex items-center gap-1.5 ${
                      it.activo === false ? 'bg-slate-50 opacity-60' : 'bg-white'
                    }`}
                  >
                    <input
                      type="text"
                      value={it.label}
                      disabled={!canEdit}
                      onChange={e =>
                        onUpdateCatalogItems(
                          activeCatalog,
                          currentItems.map(x => (x.id === it.id ? { ...x, label: e.target.value } : x))
                        )
                      }
                      className="flex-1 min-w-0 px-1.5 py-0.5 border border-transparent hover:border-slate-200 focus:border-[#0e7c86] rounded outline-none bg-transparent"
                    />
                    {it.grupo && (
                      <span className="text-[9px] px-1.5 py-0.5 rounded bg-slate-100 text-slate-500 max-w-[90px] truncate" title={it.grupo}>
                        {it.grupo}
                      </span>
                    )}
                    <button
                      type="button"
                      disabled={!canEdit}
                      onClick={() =>
                        onUpdateCatalogItems(
                          activeCatalog,
                          currentItems.map(x => (x.id === it.id ? { ...x, alerta: !x.alerta } : x))
                        )
                      }
                      className={`px-1.5 py-0.5 rounded text-[9px] font-bold border ${
                        it.alerta ? 'bg-amber-50 border-amber-300 text-amber-800' : 'bg-white border-slate-200 text-slate-400'
                      }`}
                    >
                      !
                    </button>
                    <button
                      type="button"
                      disabled={!canEdit}
                      onClick={() =>
                        onUpdateCatalogItems(
                          activeCatalog,
                          currentItems.map(x => (x.id === it.id ? { ...x, activo: x.activo === false } : x))
                        )
                      }
                      className={`p-1 rounded border ${
                        it.activo === false ? 'bg-slate-200 border-slate-300 text-slate-600' : 'bg-emerald-50 border-emerald-200 text-emerald-700'
                      }`}
                      title={it.activo === false ? 'Reactivar' : 'Ocultar (baja lógica)'}
                    >
                      {it.activo === false ? <EyeOff className="w-3 h-3" /> : <Eye className="w-3 h-3" />}
                    </button>
                    {canEdit && (
                      <div className="flex items-center">
                        <button type="button" onClick={() => handleMoveItem(it.id, -1)} className="p-0.5 text-slate-400 hover:text-slate-700">
                          <ArrowUp className="w-3 h-3" />
                        </button>
                        <button type="button" onClick={() => handleMoveItem(it.id, 1)} className="p-0.5 text-slate-400 hover:text-slate-700">
                          <ArrowDown className="w-3 h-3" />
                        </button>
                      </div>
                    )}
                  </div>
                ))}
                {filteredItems.length === 0 && (
                  <div className="p-4 text-center text-xs text-slate-400">Sin elementos coincidentes</div>
                )}
              </div>
            </>
          ) : (
            <div className="h-full flex items-center justify-center p-6 text-center text-xs text-slate-400">
              Seleccioná un cuadro con listas desplegables editables para modificar sus opciones.
            </div>
          )}
        </div>
      </div>
    </div>
  )
}
