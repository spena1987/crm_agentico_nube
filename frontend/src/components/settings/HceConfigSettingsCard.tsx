'use client'

import React, { useState, useEffect, useCallback } from 'react'
import {
  ListChecks,
  LayoutGrid,
  Plus,
  Save,
  RefreshCw,
  AlertTriangle,
  ArrowUp,
  ArrowDown,
  Search,
  CheckCircle2,
  EyeOff,
  Eye
} from 'lucide-react'
import { apiFetch } from '@/lib/api'
import { usePermissions } from '@/hooks/usePermissions'
import {
  HceClaveCatalogo,
  HceCatalogoItem,
  HceConfigMap,
  CuadroKey
} from '@/components/historia-clinica/types'
import {
  CUADROS_CLINICOS_META,
  buildFallbackHceConfig
} from '@/components/historia-clinica/catalogos'
import HceEstudiosPacksAdminPanel from './HceEstudiosPacksAdminPanel'

const CATALOGOS_LABELS: { clave: HceClaveCatalogo; label: string; tieneAlerta?: boolean }[] = [
  { clave: 'motivos', label: 'Motivos de consulta' },
  { clave: 'diagnosticos_presuntivos', label: 'Diagnósticos presuntivos', tieneAlerta: true },
  { clave: 'conductas', label: 'Conductas propuestas' },
  { clave: 'antOc', label: 'Antecedentes oculares', tieneAlerta: true },
  { clave: 'antGr', label: 'Antecedentes generales', tieneAlerta: true },
  { clave: 'medic', label: 'Medicación habitual', tieneAlerta: true },
  { clave: 'complic', label: 'Complicaciones postoperatorias', tieneAlerta: true },
  { clave: 'explico', label: 'Explico al paciente' },
  { clave: 'valores', label: 'Pasar valores a asesoría' },
  { clave: 'cirugias', label: 'Cirugías' },
  { clave: 'uso_lentes', label: 'Uso de lentes' },
  { clave: 'catarata', label: 'Clasificación de catarata' },
  { clave: 'alineacion', label: 'Alineación ocular' },
  { clave: 'estereopsis', label: 'Estereopsis / PPC' }
]

export default function HceConfigSettingsCard() {
  const { can, isAdmin } = usePermissions()
  const canEdit = isAdmin || can('ajustes', 'editar_config_hce')

  const [subTab, setSubTab] = useState<'listas' | 'cuadros' | 'estudios_packs'>('listas')
  const [configMap, setConfigMap] = useState<HceConfigMap>({})
  const [claveActiva, setClaveActiva] = useState<HceClaveCatalogo>('motivos')
  const [motivoSeleccionadoId, setMotivoSeleccionadoId] = useState<string>('')
  const [searchTerm, setSearchTerm] = useState('')
  const [nuevoLabel, setNuevoLabel] = useState('')
  const [nuevoGrupo, setNuevoGrupo] = useState('')
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [editWindowHours, setEditWindowHours] = useState<number>(24)
  const [savingWindow, setSavingWindow] = useState(false)
  const [mensaje, setMensaje] = useState<{ tipo: 'ok' | 'err'; texto: string } | null>(null)

  const loadConfig = useCallback(async () => {
    setLoading(true)
    setMensaje(null)
    try {
      const [res, winRes] = await Promise.all([
        apiFetch('/api/oftalmo/config'),
        apiFetch('/api/oftalmo/config/edit-window').catch(() => null)
      ])
      if (winRes?.ok) {
        const wData = await winRes.json()
        if (typeof wData?.hours === 'number') {
          setEditWindowHours(wData.hours)
        }
      }
      if (!res.ok) throw new Error(`HTTP ${res.status}`)
      const data = await res.json()
      const loaded: HceConfigMap = data?.catalogos || {}
      const fallback = buildFallbackHceConfig()
      const merged: HceConfigMap = { ...fallback, ...loaded }
      setConfigMap(merged)
      const motivos = merged.motivos?.items || []
      if (motivos.length > 0 && !motivos.some(m => m.id === motivoSeleccionadoId)) {
        setMotivoSeleccionadoId(motivos[0].id)
      }
    } catch (e: any) {
      setConfigMap(buildFallbackHceConfig())
      setMensaje({ tipo: 'err', texto: 'No se pudo cargar la configuración remota; mostrando catálogo base.' })
    } finally {
      setLoading(false)
    }
  }, [motivoSeleccionadoId])

  useEffect(() => {
    loadConfig()
  }, []) // eslint-disable-line react-hooks/exhaustive-deps

  const currentCatalog = configMap[claveActiva] || { items: [], updated_at: null }
  const currentItems = [...(currentCatalog.items || [])].sort((a, b) => (a.orden || 0) - (b.orden || 0))

  const updateLocalItems = (clave: HceClaveCatalogo, nextItems: HceCatalogoItem[]) => {
    setConfigMap(prev => ({
      ...prev,
      [clave]: {
        items: nextItems,
        updated_at: prev[clave]?.updated_at || null
      }
    }))
  }

  const handleSaveCatalog = async (clave: HceClaveCatalogo) => {
    if (!canEdit) return
    setSaving(true)
    setMensaje(null)
    try {
      const entry = configMap[clave]
      const res = await apiFetch(`/api/oftalmo/config/${clave}`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          items: entry?.items || [],
          expected_updated_at: entry?.updated_at || null
        })
      })
      if (res.status === 409) {
        await loadConfig()
        setMensaje({ tipo: 'err', texto: 'Otro usuario modificó este catálogo. Se recargaron los valores actuales.' })
        return
      }
      if (!res.ok) {
        const errData = await res.json().catch(() => ({}))
        throw new Error(errData?.detail || `HTTP ${res.status}`)
      }
      const saved = await res.json()
      setConfigMap(prev => ({
        ...prev,
        [clave]: {
          items: saved.items || [],
          updated_at: saved.updated_at || null
        }
      }))
      setMensaje({ tipo: 'ok', texto: 'Configuración guardada para toda la clínica.' })
    } catch (e: any) {
      setMensaje({ tipo: 'err', texto: e?.message || 'Error guardando configuración.' })
    } finally {
      setSaving(false)
    }
  }

  const handleAddItem = () => {
    const label = nuevoLabel.trim()
    if (!label || !canEdit) return
    const nextOrden = (currentItems[currentItems.length - 1]?.orden || 0) + 1
    const newItem: HceCatalogoItem = {
      id: `${claveActiva}_${Date.now().toString(36)}`,
      label,
      grupo: nuevoGrupo.trim() || undefined,
      alerta: false,
      activo: true,
      orden: nextOrden,
      ...(claveActiva === 'motivos' ? { cuadros_default: ['agudeza_visual', 'refraccion', 'biomicroscopia', 'conducta'] as CuadroKey[] } : {})
    }
    updateLocalItems(claveActiva, [...currentItems, newItem])
    setNuevoLabel('')
    setNuevoGrupo('')
  }

  const handleMoveItem = (id: string, dir: -1 | 1) => {
    if (!canEdit) return
    const idx = currentItems.findIndex(it => it.id === id)
    if (idx < 0) return
    const targetIdx = idx + dir
    if (targetIdx < 0 || targetIdx >= currentItems.length) return
    const copy = [...currentItems]
    const [moved] = copy.splice(idx, 1)
    copy.splice(targetIdx, 0, moved)
    const reordered = copy.map((it, i) => ({ ...it, orden: i + 1 }))
    updateLocalItems(claveActiva, reordered)
  }

  const toggleItemField = (id: string, field: 'activo' | 'alerta') => {
    if (!canEdit) return
    updateLocalItems(
      claveActiva,
      currentItems.map(it => (it.id === id ? { ...it, [field]: !it[field] } : it))
    )
  }

  const updateItemLabel = (id: string, label: string) => {
    if (!canEdit) return
    updateLocalItems(
      claveActiva,
      currentItems.map(it => (it.id === id ? { ...it, label } : it))
    )
  }

  const updateItemMetadata = (id: string, key: string, value: any) => {
    if (!canEdit) return
    updateLocalItems(
      claveActiva,
      currentItems.map(it =>
        it.id === id ? { ...it, metadata: { ...(it.metadata || {}), [key]: value } } : it
      )
    )
  }

  const motivosItems = [...(configMap.motivos?.items || [])].sort((a, b) => (a.orden || 0) - (b.orden || 0))
  const motivoActivoObj = motivosItems.find(m => m.id === motivoSeleccionadoId) || motivosItems[0]

  const toggleCuadroEnMotivo = (cuadroKey: CuadroKey) => {
    if (!canEdit || !motivoActivoObj) return
    const currList = [...(motivoActivoObj.cuadros_default || [])]
    const nextList = currList.includes(cuadroKey)
      ? currList.filter(k => k !== cuadroKey)
      : [...currList, cuadroKey]
    const updatedMotivos = motivosItems.map(m =>
      m.id === motivoActivoObj.id ? { ...m, cuadros_default: nextList } : m
    )
    updateLocalItems('motivos', updatedMotivos)
  }

  const moveCuadroEnMotivo = (cuadroKey: CuadroKey, dir: -1 | 1) => {
    if (!canEdit || !motivoActivoObj) return
    const currList = [...(motivoActivoObj.cuadros_default || [])]
    const idx = currList.indexOf(cuadroKey)
    if (idx < 0) return
    const targetIdx = idx + dir
    if (targetIdx < 0 || targetIdx >= currList.length) return
    const [moved] = currList.splice(idx, 1)
    currList.splice(targetIdx, 0, moved)
    const updatedMotivos = motivosItems.map(m =>
      m.id === motivoActivoObj.id ? { ...m, cuadros_default: currList } : m
    )
    updateLocalItems('motivos', updatedMotivos)
  }

  const filteredItems = currentItems.filter(it => {
    if (!searchTerm.trim()) return true
    const q = searchTerm.toLowerCase()
    return it.label.toLowerCase().includes(q) || (it.grupo || '').toLowerCase().includes(q)
  })

  if (loading) {
    return (
      <div className="p-8 text-center text-sm text-slate-500 flex items-center justify-center gap-2">
        <RefreshCw className="w-4 h-4 animate-spin text-[#0e7c86]" />
        Cargando configuración de Historia Clínica...
      </div>
    )
  }

  return (
    <div className="space-y-4">
      {/* Sub-navegación y alertas */}
      <div className="flex flex-wrap items-center justify-between gap-3 bg-white border border-slate-200 rounded-xl p-3">
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => setSubTab('listas')}
            className={`px-3 py-1.5 rounded-lg text-xs font-bold flex items-center gap-1.5 transition-colors ${
              subTab === 'listas'
                ? 'bg-[#0e7c86] text-white'
                : 'bg-slate-100 text-slate-600 hover:bg-slate-200'
            }`}
          >
            <ListChecks className="w-4 h-4" />
            Listas Desplegables (12)
          </button>
          <button
            type="button"
            onClick={() => setSubTab('cuadros')}
            className={`px-3 py-1.5 rounded-lg text-xs font-bold flex items-center gap-1.5 transition-colors ${
              subTab === 'cuadros'
                ? 'bg-[#0e7c86] text-white'
                : 'bg-slate-100 text-slate-600 hover:bg-slate-200'
            }`}
          >
            <LayoutGrid className="w-4 h-4" />
            Cuadros por Motivo de Consulta
          </button>
          {isAdmin && (
            <button
              type="button"
              onClick={() => setSubTab('estudios_packs')}
              className={`px-3 py-1.5 rounded-lg text-xs font-bold flex items-center gap-1.5 transition-colors ${
                subTab === 'estudios_packs'
                  ? 'bg-[#0e7c86] text-white'
                  : 'bg-slate-100 text-slate-600 hover:bg-slate-200'
              }`}
            >
              <ListChecks className="w-4 h-4" />
              Estudios y Packs por Prestador
            </button>
          )}
        </div>

        {subTab !== 'estudios_packs' && (
          <div className="flex items-center gap-2">
            {!canEdit && (
              <span className="text-[11px] font-semibold text-amber-700 bg-amber-50 border border-amber-200 px-2.5 py-1 rounded-lg">
                Solo lectura (requiere permiso editar_config_hce)
              </span>
            )}
            <button
              type="button"
              onClick={loadConfig}
              className="px-2.5 py-1.5 text-xs font-semibold text-slate-600 hover:bg-slate-100 rounded-lg border border-slate-200 flex items-center gap-1"
            >
              <RefreshCw className="w-3.5 h-3.5" />
              Recargar
            </button>
            {canEdit && (
              <button
                type="button"
                disabled={saving}
                onClick={() => handleSaveCatalog(subTab === 'cuadros' ? 'motivos' : claveActiva)}
                className="px-3.5 py-1.5 text-xs font-bold bg-[#0e7c86] hover:bg-[#0a636b] text-white rounded-lg flex items-center gap-1.5 disabled:opacity-50"
              >
                <Save className="w-3.5 h-3.5" />
                {saving ? 'Guardando...' : 'Guardar Cambios'}
              </button>
            )}
          </div>
        )}
      </div>

      {mensaje && (
        <div
          className={`px-3 py-2 rounded-lg text-xs font-semibold flex items-center gap-2 border ${
            mensaje.tipo === 'ok'
              ? 'bg-emerald-50 border-emerald-200 text-emerald-800'
              : 'bg-red-50 border-red-200 text-red-800'
          }`}
        >
          {mensaje.tipo === 'ok' ? <CheckCircle2 className="w-4 h-4" /> : <AlertTriangle className="w-4 h-4" />}
          <span>{mensaje.texto}</span>
        </div>
      )}

      <div className="bg-sky-50 border border-sky-200 rounded-lg px-3 py-2 text-[11px] text-sky-900">
        Las modificaciones aplican únicamente a consultas nuevas o borradores al seleccionarse. Las consultas previas guardadas o firmadas conservan sus cuadros y textos originales de forma inmutable.
      </div>

      <div className="bg-white border border-slate-200 rounded-xl px-4 py-3 flex flex-wrap items-center justify-between gap-3">
        <div>
          <div className="text-xs font-bold text-slate-800">
            Ventana de edición tras cierre de evolución
          </div>
          <div className="text-[11px] text-slate-500">
            Plazo en horas (0 a 72) durante el cual el médico puede corregir o completar una consulta firmada antes del bloqueo definitivo.
          </div>
        </div>
        <div className="flex items-center gap-2">
          <input
            type="number"
            min={0}
            max={72}
            disabled={!canEdit}
            value={editWindowHours}
            onChange={e => setEditWindowHours(Math.max(0, Math.min(72, Number(e.target.value) || 0)))}
            className="w-20 border border-slate-300 rounded-lg px-2.5 py-1.5 text-xs font-bold text-center outline-none focus:border-[#0e7c86]"
          />
          <span className="text-xs font-semibold text-slate-600">horas</span>
          {canEdit && (
            <button
              type="button"
              disabled={savingWindow}
              onClick={async () => {
                setSavingWindow(true)
                setMensaje(null)
                try {
                  const res = await apiFetch('/api/oftalmo/config/edit-window', {
                    method: 'PUT',
                    body: JSON.stringify({ hours: editWindowHours })
                  })
                  const data = await res.json().catch(() => ({}))
                  if (!res.ok) {
                    setMensaje({ tipo: 'err', texto: data?.detail || 'No se pudo guardar la ventana de edición.' })
                  } else {
                    setMensaje({ tipo: 'ok', texto: `Ventana de edición actualizada a ${editWindowHours} horas.` })
                  }
                } catch (err: any) {
                  setMensaje({ tipo: 'err', texto: err?.message || 'Error de red.' })
                } finally {
                  setSavingWindow(false)
                }
              }}
              className="px-3 py-1.5 text-xs font-bold bg-[#0e7c86] hover:bg-[#0a636b] text-white rounded-lg disabled:opacity-50"
            >
              {savingWindow ? 'Guardando...' : 'Guardar plazo'}
            </button>
          )}
        </div>
      </div>

      {subTab === 'estudios_packs' && isAdmin ? (
        <HceEstudiosPacksAdminPanel />
      ) : subTab === 'listas' ? (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
          {/* Selector de catálogo */}
          <div className="lg:col-span-4 bg-white border border-slate-200 rounded-xl p-2 space-y-1 max-h-[540px] overflow-y-auto">
            {CATALOGOS_LABELS.map(c => {
              const count = (configMap[c.clave]?.items || []).filter(i => i.activo !== false).length
              return (
                <button
                  key={c.clave}
                  type="button"
                  onClick={() => { setClaveActiva(c.clave); setSearchTerm('') }}
                  className={`w-full text-left px-3 py-2 rounded-lg text-xs font-semibold flex items-center justify-between transition-colors ${
                    claveActiva === c.clave
                      ? 'bg-[#e7f4f5] text-[#0e7c86] border border-[#bfe0e3]'
                      : 'hover:bg-slate-50 text-slate-700'
                  }`}
                >
                  <span>{c.label}</span>
                  <span className="text-[10px] font-bold px-1.5 py-0.5 rounded bg-slate-100 text-slate-600">
                    {count}
                  </span>
                </button>
              )
            })}
          </div>

          {/* Editor de ítems del catálogo activo */}
          <div className="lg:col-span-8 bg-white border border-slate-200 rounded-xl p-4 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 className="text-sm font-extrabold text-slate-800">
                {CATALOGOS_LABELS.find(c => c.clave === claveActiva)?.label}
              </h3>
              <div className="relative w-56">
                <Search className="w-3.5 h-3.5 text-slate-400 absolute left-2.5 top-2.5" />
                <input
                  type="text"
                  value={searchTerm}
                  onChange={e => setSearchTerm(e.target.value)}
                  placeholder="Filtrar ítems..."
                  className="w-full pl-8 pr-2.5 py-1.5 text-xs border border-slate-200 rounded-lg outline-none focus:border-[#0e7c86]"
                />
              </div>
            </div>

            {canEdit && (
              <div className="flex flex-wrap gap-2 bg-slate-50 p-2.5 rounded-lg border border-slate-200">
                <input
                  type="text"
                  value={nuevoLabel}
                  onChange={e => setNuevoLabel(e.target.value)}
                  placeholder="Nueva opción..."
                  className="flex-1 min-w-[180px] px-2.5 py-1.5 text-xs bg-white border border-slate-200 rounded-lg outline-none focus:border-[#0e7c86]"
                />
                <input
                  type="text"
                  value={nuevoGrupo}
                  onChange={e => setNuevoGrupo(e.target.value)}
                  placeholder="Grupo (opcional)"
                  className="w-40 px-2.5 py-1.5 text-xs bg-white border border-slate-200 rounded-lg outline-none focus:border-[#0e7c86]"
                />
                <button
                  type="button"
                  onClick={handleAddItem}
                  className="px-3 py-1.5 text-xs font-bold bg-[#0e7c86] hover:bg-[#0a636b] text-white rounded-lg flex items-center gap-1"
                >
                  <Plus className="w-3.5 h-3.5" />
                  Agregar
                </button>
              </div>
            )}

            <div className="divide-y divide-slate-100 max-h-[420px] overflow-y-auto border border-slate-200 rounded-lg">
              {filteredItems.map((it) => (
                <div
                  key={it.id}
                  className={`px-3 py-2 text-xs space-y-1.5 ${
                    it.activo === false ? 'bg-slate-50 opacity-60' : 'bg-white'
                  }`}
                >
                  <div className="flex items-center gap-2">
                  <input
                    type="text"
                    value={it.label}
                    disabled={!canEdit}
                    onChange={e => updateItemLabel(it.id, e.target.value)}
                    className="flex-1 px-2 py-1 border border-transparent hover:border-slate-200 focus:border-[#0e7c86] rounded font-medium text-slate-800 outline-none bg-transparent"
                  />
                  {it.grupo && (
                    <span className="text-[10px] px-2 py-0.5 rounded bg-slate-100 text-slate-500 font-semibold">
                      {it.grupo}
                    </span>
                  )}
                  <button
                    type="button"
                    disabled={!canEdit}
                    onClick={() => toggleItemField(it.id, 'alerta')}
                    title="Marcar como alerta clínica"
                    className={`px-2 py-1 rounded text-[10px] font-bold border ${
                      it.alerta
                        ? 'bg-amber-50 border-amber-300 text-amber-800'
                        : 'bg-white border-slate-200 text-slate-400'
                    }`}
                  >
                    Alerta
                  </button>
                  <button
                    type="button"
                    disabled={!canEdit}
                    onClick={() => toggleItemField(it.id, 'activo')}
                    title={it.activo === false ? 'Reactivar ítem' : 'Desactivar ítem (baja lógica)'}
                    className={`px-2 py-1 rounded text-[10px] font-bold border flex items-center gap-1 ${
                      it.activo === false
                        ? 'bg-slate-200 border-slate-300 text-slate-600'
                        : 'bg-emerald-50 border-emerald-200 text-emerald-700'
                    }`}
                  >
                    {it.activo === false ? <EyeOff className="w-3 h-3" /> : <Eye className="w-3 h-3" />}
                    {it.activo === false ? 'Oculto' : 'Activo'}
                  </button>
                  {canEdit && (
                    <div className="flex items-center gap-0.5">
                      <button
                        type="button"
                        onClick={() => handleMoveItem(it.id, -1)}
                        className="p-1 text-slate-400 hover:text-slate-700 rounded"
                        title="Subir"
                      >
                        <ArrowUp className="w-3.5 h-3.5" />
                      </button>
                      <button
                        type="button"
                        onClick={() => handleMoveItem(it.id, 1)}
                        className="p-1 text-slate-400 hover:text-slate-700 rounded"
                        title="Bajar"
                      >
                        <ArrowDown className="w-3.5 h-3.5" />
                      </button>
                    </div>
                  )}
                  </div>
                  {claveActiva === 'packs_estudios' && (
                    <div className="grid grid-cols-1 md:grid-cols-2 gap-2 pl-2 pt-1 border-t border-slate-100">
                      <div>
                        <label className="text-[10px] font-bold text-slate-500 uppercase block mb-0.5">
                          Diagnóstico por defecto
                        </label>
                        <input
                          type="text"
                          disabled={!canEdit}
                          value={it.metadata?.dx || ''}
                          onChange={e => updateItemMetadata(it.id, 'dx', e.target.value)}
                          placeholder="Ej: Estrabismo"
                          className="w-full px-2 py-1 text-xs border border-slate-200 rounded bg-slate-50 focus:bg-white focus:border-[#0e7c86] outline-none"
                        />
                      </div>
                      <div>
                        <label className="text-[10px] font-bold text-slate-500 uppercase block mb-0.5">
                          Estudios del pack (separados por coma)
                        </label>
                        <input
                          type="text"
                          disabled={!canEdit}
                          value={Array.isArray(it.metadata?.ordenes) ? it.metadata.ordenes.join(', ') : ''}
                          onChange={e =>
                            updateItemMetadata(
                              it.id,
                              'ordenes',
                              e.target.value
                                .split(',')
                                .map(s => s.trim())
                                .filter(Boolean)
                            )
                          }
                          placeholder="Ej: Estudio sensoriomotor, OCT"
                          className="w-full px-2 py-1 text-xs border border-slate-200 rounded bg-slate-50 focus:bg-white focus:border-[#0e7c86] outline-none"
                        />
                      </div>
                    </div>
                  )}
                </div>
              ))}
              {filteredItems.length === 0 && (
                <div className="p-6 text-center text-xs text-slate-400">Sin elementos coincidentes</div>
              )}
            </div>
          </div>
        </div>
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
          {/* Lista de motivos activos */}
          <div className="lg:col-span-5 bg-white border border-slate-200 rounded-xl p-2 space-y-1 max-h-[540px] overflow-y-auto">
            {motivosItems.filter(m => m.activo !== false).map(m => {
              const cant = (m.cuadros_default || []).length
              return (
                <button
                  key={m.id}
                  type="button"
                  onClick={() => setMotivoSeleccionadoId(m.id)}
                  className={`w-full text-left px-3 py-2 rounded-lg text-xs font-semibold flex items-center justify-between transition-colors ${
                    motivoActivoObj?.id === m.id
                      ? 'bg-[#e7f4f5] text-[#0e7c86] border border-[#bfe0e3]'
                      : 'hover:bg-slate-50 text-slate-700'
                  }`}
                >
                  <span className="truncate pr-2">{m.label}</span>
                  <span className="text-[10px] font-bold px-1.5 py-0.5 rounded bg-slate-100 text-slate-600 flex-shrink-0">
                    {cant} cuadros
                  </span>
                </button>
              )
            })}
          </div>

          {/* Matriz ordenada de cuadros predeterminados para el motivo */}
          <div className="lg:col-span-7 bg-white border border-slate-200 rounded-xl p-4 space-y-4">
            {motivoActivoObj ? (
              <>
                <div>
                  <h3 className="text-sm font-extrabold text-slate-800">{motivoActivoObj.label}</h3>
                  <p className="text-xs text-slate-500">
                    Habilitá y ordená los cuadros clínicos que se muestran al elegir este motivo (Consulta Médica siempre va primero).
                  </p>
                </div>

                {/* Cuadros activos en orden */}
                <div className="space-y-1.5">
                  <div className="text-[11px] font-extrabold uppercase text-[#0e7c86] tracking-wider">
                    Cuadros activos (en orden de aparición)
                  </div>
                  {(motivoActivoObj.cuadros_default || []).length > 0 ? (
                    <div className="divide-y divide-slate-100 border border-[#bfe0e3] rounded-lg bg-[#f7fbfb]">
                      {(motivoActivoObj.cuadros_default || []).map((key, idx, arr) => {
                        const meta = CUADROS_CLINICOS_META.find(c => c.key === key)
                        if (!meta) return null
                        return (
                          <div key={key} className="flex items-center justify-between gap-2 px-3 py-2 text-xs">
                            <div className="flex items-center gap-2 min-w-0">
                              <span className="w-5 h-5 rounded-full bg-[#0e7c86] text-white text-[10px] font-black flex items-center justify-center flex-shrink-0">
                                {idx + 1}
                              </span>
                              <span className="font-bold text-[#0a636b] truncate">{meta.label}</span>
                            </div>
                            {canEdit && (
                              <div className="flex items-center gap-1 flex-shrink-0">
                                <button
                                  type="button"
                                  disabled={idx === 0}
                                  onClick={() => moveCuadroEnMotivo(key, -1)}
                                  className="p-1 text-slate-500 hover:text-[#0e7c86] disabled:opacity-30 rounded"
                                  title="Subir orden"
                                >
                                  <ArrowUp className="w-3.5 h-3.5" />
                                </button>
                                <button
                                  type="button"
                                  disabled={idx === arr.length - 1}
                                  onClick={() => moveCuadroEnMotivo(key, 1)}
                                  className="p-1 text-slate-500 hover:text-[#0e7c86] disabled:opacity-30 rounded"
                                  title="Bajar orden"
                                >
                                  <ArrowDown className="w-3.5 h-3.5" />
                                </button>
                                <button
                                  type="button"
                                  onClick={() => toggleCuadroEnMotivo(key)}
                                  className="ml-1 px-2 py-0.5 text-[10px] font-bold text-red-700 bg-red-50 hover:bg-red-100 border border-red-200 rounded"
                                >
                                  Quitar
                                </button>
                              </div>
                            )}
                          </div>
                        )
                      })}
                    </div>
                  ) : (
                    <div className="p-3 text-xs text-slate-400 border border-dashed border-slate-200 rounded-lg text-center">
                      Ningún cuadro habilitado todavía para este motivo.
                    </div>
                  )}
                </div>

                {/* Cuadros disponibles para agregar */}
                <div className="space-y-1.5">
                  <div className="text-[11px] font-extrabold uppercase text-slate-500 tracking-wider">
                    Cuadros disponibles para habilitar
                  </div>
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-1.5">
                    {CUADROS_CLINICOS_META.filter(
                      c => !c.siempreVisible && !(motivoActivoObj.cuadros_default || []).includes(c.key)
                    ).map(c => (
                      <button
                        key={c.key}
                        type="button"
                        disabled={!canEdit}
                        onClick={() => toggleCuadroEnMotivo(c.key)}
                        className="flex items-center gap-2 p-2 rounded-lg border border-slate-200 bg-white hover:border-[#0e7c86] hover:bg-[#f0f7f8] text-left text-xs font-semibold text-slate-700 disabled:opacity-50 transition-colors"
                      >
                        <Plus className="w-3.5 h-3.5 text-[#0e7c86] flex-shrink-0" />
                        <span className="truncate">{c.label}</span>
                      </button>
                    ))}
                  </div>
                </div>
              </>
            ) : (
              <div className="p-6 text-center text-xs text-slate-400">No hay motivos activos configurados.</div>
            )}
          </div>
        </div>
      )}
    </div>
  )
}
