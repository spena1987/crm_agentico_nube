'use client'

import React, { useState, useEffect, useCallback } from 'react'
import {
  SlidersHorizontal,
  Layers,
  Eye,
  GitBranch,
  Package,
  RefreshCw,
  AlertTriangle,
  CheckCircle2,
  Lock
} from 'lucide-react'
import { apiFetch } from '@/lib/api'
import { usePermissions } from '@/hooks/usePermissions'
import {
  HceAjusteClave,
  HceAjustesGlobales,
  HceAjustesUpdatedAtMap,
  HceCatalogoItem,
  HceClaveCatalogo,
  HceConfigMap,
} from '@/components/historia-clinica/types'
import {
  buildFallbackHceConfig,
  DEFAULT_HCE_AJUSTES_GLOBALES
} from '@/components/historia-clinica/catalogos'
import Nivel1PlantillaBasePanel from './hce/Nivel1PlantillaBasePanel'
import Nivel2MotivosHerenciaPanel from './hce/Nivel2MotivosHerenciaPanel'
import Nivel3CuadrosPreviewPanel from './hce/Nivel3CuadrosPreviewPanel'
import Nivel4CascadaClinicaPanel from './hce/Nivel4CascadaClinicaPanel'
import HceEstudiosPacksAdminPanel from './HceEstudiosPacksAdminPanel'

type NivelId = 1 | 2 | 3 | 4 | 5
type HceDirtyKey = 'edit_window' | HceClaveCatalogo | HceAjusteClave

const EMPTY_AJUSTES_UPDATED_AT: HceAjustesUpdatedAtMap = {
  hce_cuadros_base: null,
  hce_motivo_categorias: null,
  hce_cascada_clinica: null
}

const NIVEL_DIRTY_KEYS: Record<NivelId, HceDirtyKey[]> = {
  1: ['edit_window', 'hce_cuadros_base'],
  2: ['hce_motivo_categorias', 'motivos'],
  3: [
    'motivos', 'diagnosticos_presuntivos', 'conductas', 'antOc', 'antGr',
    'medic', 'complic', 'explico', 'valores', 'cirugias', 'uso_lentes',
    'catarata', 'alineacion', 'estereopsis'
  ],
  4: ['hce_cascada_clinica'],
  5: []
}

export default function HceConfigSettingsCard() {
  const { can, isAdmin } = usePermissions()
  const canEdit = isAdmin || can('ajustes', 'editar_config_hce')

  const [nivelActivo, setNivelActivo] = useState<NivelId>(1)
  const [pendingNivel, setPendingNivel] = useState<NivelId | null>(null)
  const [configMap, setConfigMap] = useState<HceConfigMap>({})
  const [ajustesHce, setAjustesHce] = useState<HceAjustesGlobales>(DEFAULT_HCE_AJUSTES_GLOBALES)
  const [ajustesUpdatedAt, setAjustesUpdatedAt] = useState<HceAjustesUpdatedAtMap>(EMPTY_AJUSTES_UPDATED_AT)
  const [editWindowHours, setEditWindowHours] = useState<number>(24)
  const [dirtyKeys, setDirtyKeys] = useState<Set<HceDirtyKey>>(new Set())
  const [loading, setLoading] = useState(true)
  const [savingKey, setSavingKey] = useState<HceDirtyKey | null>(null)
  const [mensaje, setMensaje] = useState<{ tipo: 'ok' | 'err'; texto: string } | null>(null)

  const markDirty = (key: HceDirtyKey) => {
    setDirtyKeys(prev => {
      const next = new Set(prev)
      next.add(key)
      return next
    })
  }

  const clearDirty = (key: HceDirtyKey) => {
    setDirtyKeys(prev => {
      const next = new Set(prev)
      next.delete(key)
      return next
    })
  }

  const loadConfig = useCallback(async () => {
    setLoading(true)
    setMensaje(null)
    try {
      const res = await apiFetch('/api/oftalmo/config')
      if (!res.ok) throw new Error(`HTTP ${res.status}`)
      const data = await res.json()
      const loaded: HceConfigMap = data?.catalogos || {}
      setConfigMap({ ...buildFallbackHceConfig(), ...loaded })
      if (data?.ajustes_hce) {
        setAjustesHce({
          hce_cuadros_base: data.ajustes_hce.hce_cuadros_base || DEFAULT_HCE_AJUSTES_GLOBALES.hce_cuadros_base,
          hce_motivo_categorias: data.ajustes_hce.hce_motivo_categorias || DEFAULT_HCE_AJUSTES_GLOBALES.hce_motivo_categorias,
          hce_cascada_clinica: data.ajustes_hce.hce_cascada_clinica || DEFAULT_HCE_AJUSTES_GLOBALES.hce_cascada_clinica
        })
      }
      if (data?.ajustes_updated_at) {
        setAjustesUpdatedAt({ ...EMPTY_AJUSTES_UPDATED_AT, ...data.ajustes_updated_at })
      }
      if (typeof data?.edit_window_hours === 'number') {
        setEditWindowHours(data.edit_window_hours)
      }
      setDirtyKeys(new Set())
    } catch {
      setConfigMap(buildFallbackHceConfig())
      setAjustesHce(DEFAULT_HCE_AJUSTES_GLOBALES)
      setMensaje({ tipo: 'err', texto: 'No se pudo cargar la configuración remota; mostrando valores base.' })
    } finally {
      setLoading(false)
    }
  }, [])

  // Recarga selectiva de una única clave ante HTTP 409 (sin perder otras dirtyKeys)
  const reloadSingleKeyOnConflict = async (key: HceDirtyKey) => {
    try {
      const res = await apiFetch('/api/oftalmo/config')
      if (!res.ok) return
      const data = await res.json()
      if (key === 'hce_cuadros_base' || key === 'hce_motivo_categorias' || key === 'hce_cascada_clinica') {
        if (data?.ajustes_hce?.[key]) {
          setAjustesHce(prev => ({ ...prev, [key]: data.ajustes_hce[key] }))
        }
        if (data?.ajustes_updated_at && key in data.ajustes_updated_at) {
          setAjustesUpdatedAt(prev => ({ ...prev, [key]: data.ajustes_updated_at[key] }))
        }
      } else if (key !== 'edit_window') {
        const remoteCat = data?.catalogos?.[key]
        if (remoteCat) {
          setConfigMap(prev => ({ ...prev, [key]: remoteCat }))
        }
      }
      clearDirty(key)
    } catch {
      // mantener estado local si falla la recarga
    }
  }

  useEffect(() => {
    loadConfig()
  }, [loadConfig])

  // Protección beforeunload si hay cambios pendientes
  useEffect(() => {
    const onBeforeUnload = (e: BeforeUnloadEvent) => {
      if (dirtyKeys.size > 0) {
        e.preventDefault()
        e.returnValue = ''
      }
    }
    window.addEventListener('beforeunload', onBeforeUnload)
    return () => window.removeEventListener('beforeunload', onBeforeUnload)
  }, [dirtyKeys.size])

  const saveEditWindow = async (): Promise<boolean> => {
    if (!canEdit) return false
    setSavingKey('edit_window')
    setMensaje(null)
    try {
      const res = await apiFetch('/api/oftalmo/config/edit-window', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ hours: editWindowHours })
      })
      const data = await res.json().catch(() => ({}))
      if (!res.ok) {
        setMensaje({ tipo: 'err', texto: data?.detail || 'No se pudo guardar la ventana de edición.' })
        return false
      }
      clearDirty('edit_window')
      setMensaje({ tipo: 'ok', texto: `Ventana de edición actualizada a ${editWindowHours} horas.` })
      return true
    } catch (e: any) {
      setMensaje({ tipo: 'err', texto: e?.message || 'Error de red.' })
      return false
    } finally {
      setSavingKey(null)
    }
  }

  const saveAjusteGlobal = async (clave: HceAjusteClave): Promise<boolean> => {
    if (!canEdit) return false
    setSavingKey(clave)
    setMensaje(null)
    try {
      const res = await apiFetch(`/api/oftalmo/config/ajustes/${clave}`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          valor: ajustesHce[clave],
          expected_updated_at: ajustesUpdatedAt[clave] ?? null
        })
      })
      if (res.status === 409) {
        await reloadSingleKeyOnConflict(clave)
        setMensaje({
          tipo: 'err',
          texto: `Otro usuario modificó "${clave}". Se recargó solo esa sección preservando los demás cambios pendientes.`
        })
        return false
      }
      if (!res.ok) {
        const errData = await res.json().catch(() => ({}))
        throw new Error(errData?.detail || `HTTP ${res.status}`)
      }
      const saved = await res.json()
      setAjustesHce(prev => ({ ...prev, [clave]: saved.valor }))
      setAjustesUpdatedAt(prev => ({ ...prev, [clave]: saved.updated_at }))
      clearDirty(clave)
      setMensaje({ tipo: 'ok', texto: 'Configuración guardada para toda la clínica.' })
      return true
    } catch (e: any) {
      setMensaje({ tipo: 'err', texto: e?.message || 'Error guardando ajuste global.' })
      return false
    } finally {
      setSavingKey(null)
    }
  }

  const saveCatalogo = async (clave: HceClaveCatalogo): Promise<boolean> => {
    if (!canEdit) return false
    setSavingKey(clave)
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
        await reloadSingleKeyOnConflict(clave)
        setMensaje({
          tipo: 'err',
          texto: `Otro usuario modificó el catálogo "${clave}". Se recargó solo esa lista preservando los demás cambios pendientes.`
        })
        return false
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
      clearDirty(clave)
      setMensaje({ tipo: 'ok', texto: 'Catálogo guardado para toda la clínica.' })
      return true
    } catch (e: any) {
      setMensaje({ tipo: 'err', texto: e?.message || 'Error guardando catálogo.' })
      return false
    } finally {
      setSavingKey(null)
    }
  }

  const getDirtyForNivel = (n: NivelId) =>
    NIVEL_DIRTY_KEYS[n].filter(k => dirtyKeys.has(k))

  const handleRequestNivel = (target: NivelId) => {
    if (target === nivelActivo) return
    const currentDirty = getDirtyForNivel(nivelActivo)
    if (currentDirty.length > 0 && canEdit) {
      setPendingNivel(target)
      return
    }
    setNivelActivo(target)
  }

  const handleSaveAndSwitch = async () => {
    if (pendingNivel === null) return
    const keys = getDirtyForNivel(nivelActivo)
    for (const k of keys) {
      let ok = false
      if (k === 'edit_window') ok = await saveEditWindow()
      else if (k === 'hce_cuadros_base' || k === 'hce_motivo_categorias' || k === 'hce_cascada_clinica') {
        ok = await saveAjusteGlobal(k)
      } else {
        ok = await saveCatalogo(k)
      }
      if (!ok) {
        setPendingNivel(null)
        return
      }
    }
    setNivelActivo(pendingNivel)
    setPendingNivel(null)
  }

  const handleDiscardAndSwitch = async () => {
    if (pendingNivel === null) return
    const target = pendingNivel
    setPendingNivel(null)
    await loadConfig()
    setNivelActivo(target)
  }

  const updateCatalogItems = (clave: HceClaveCatalogo, nextItems: HceCatalogoItem[]) => {
    setConfigMap(prev => ({
      ...prev,
      [clave]: {
        items: nextItems,
        updated_at: prev[clave]?.updated_at || null
      }
    }))
    markDirty(clave)
  }

  if (loading) {
    return (
      <div className="p-8 text-center text-sm text-slate-500 flex items-center justify-center gap-2">
        <RefreshCw className="w-4 h-4 animate-spin text-[#0e7c86]" />
        Cargando configuración de Historia Clínica...
      </div>
    )
  }

  const niveles: { id: NivelId; label: string; icon: React.ReactNode; adminOnly?: boolean }[] = [
    { id: 1, label: '1. Plantilla Base', icon: <SlidersHorizontal className="w-3.5 h-3.5" /> },
    { id: 2, label: '2. Motivos y Herencia', icon: <Layers className="w-3.5 h-3.5" /> },
    { id: 3, label: '3. Cuadros y Vista Previa', icon: <Eye className="w-3.5 h-3.5" /> },
    { id: 4, label: '4. Cascada Clínica', icon: <GitBranch className="w-3.5 h-3.5" /> },
    { id: 5, label: '5. Estudios y Packs', icon: <Package className="w-3.5 h-3.5" />, adminOnly: true }
  ]

  const dirtyCatalogos = new Set<string>(
    Array.from(dirtyKeys).filter(
      k => k !== 'edit_window' && k !== 'hce_cuadros_base' && k !== 'hce_motivo_categorias' && k !== 'hce_cascada_clinica'
    )
  )

  return (
    <div className="space-y-4">
      {/* Navegación jerárquica de 5 niveles */}
      <div className="flex flex-wrap items-center justify-between gap-2 bg-white border border-slate-200 rounded-xl p-2.5">
        <div className="flex flex-wrap items-center gap-1.5">
          {niveles.map(n => {
            const hasDirty = getDirtyForNivel(n.id).length > 0
            return (
              <button
                key={n.id}
                type="button"
                onClick={() => handleRequestNivel(n.id)}
                className={`px-3 py-1.5 rounded-lg text-xs font-bold flex items-center gap-1.5 transition-colors ${
                  nivelActivo === n.id
                    ? 'bg-[#0e7c86] text-white'
                    : 'bg-slate-100 text-slate-600 hover:bg-slate-200'
                }`}
              >
                {n.icon}
                <span>{n.label}</span>
                {n.adminOnly && !isAdmin && <Lock className="w-3 h-3 opacity-70" />}
                {hasDirty && (
                  <span
                    className="w-2 h-2 rounded-full bg-amber-400 ring-1 ring-white"
                    title="Cambios sin guardar en este nivel"
                  />
                )}
              </button>
            )
          })}
        </div>

        <div className="flex items-center gap-2">
          {!canEdit && (
            <span className="text-[11px] font-semibold text-amber-700 bg-amber-50 border border-amber-200 px-2.5 py-1 rounded-lg">
              Solo lectura (requiere editar_config_hce)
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
        </div>
      </div>

      {/* Confirmación de cambio de nivel con cambios pendientes */}
      {pendingNivel !== null && (
        <div className="bg-amber-50 border border-amber-300 rounded-xl px-4 py-3 flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2 text-xs font-semibold text-amber-900">
            <AlertTriangle className="w-4 h-4 text-amber-600 flex-shrink-0" />
            <span>Tenés cambios sin guardar en el Nivel {nivelActivo}. ¿Cómo querés continuar?</span>
          </div>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={handleSaveAndSwitch}
              className="px-3 py-1 text-xs font-bold bg-[#0e7c86] text-white rounded-lg"
            >
              Guardar y cambiar
            </button>
            <button
              type="button"
              onClick={handleDiscardAndSwitch}
              className="px-3 py-1 text-xs font-bold bg-white border border-slate-300 text-slate-700 rounded-lg"
            >
              Descartar
            </button>
            <button
              type="button"
              onClick={() => setPendingNivel(null)}
              className="px-3 py-1 text-xs font-semibold text-slate-600 hover:underline"
            >
              Cancelar
            </button>
          </div>
        </div>
      )}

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
        Las modificaciones aplican únicamente a consultas nuevas o borradores al seleccionarse. Las consultas firmadas o enmendadas conservan sus cuadros y textos originales de forma inmutable.
      </div>

      {nivelActivo === 1 && (
        <Nivel1PlantillaBasePanel
          canEdit={canEdit}
          editWindowHours={editWindowHours}
          savingWindow={savingKey === 'edit_window'}
          dirtyWindow={dirtyKeys.has('edit_window')}
          onChangeWindow={h => { setEditWindowHours(h); markDirty('edit_window') }}
          onSaveWindow={saveEditWindow}
          cuadrosBase={ajustesHce.hce_cuadros_base}
          savingBase={savingKey === 'hce_cuadros_base'}
          dirtyBase={dirtyKeys.has('hce_cuadros_base')}
          onChangeBase={next => {
            setAjustesHce(prev => ({ ...prev, hce_cuadros_base: next }))
            markDirty('hce_cuadros_base')
          }}
          onSaveBase={() => saveAjusteGlobal('hce_cuadros_base')}
        />
      )}

      {nivelActivo === 2 && (
        <Nivel2MotivosHerenciaPanel
          canEdit={canEdit}
          motivos={configMap.motivos?.items || []}
          ajustesHce={ajustesHce}
          dirtyCategorias={dirtyKeys.has('hce_motivo_categorias')}
          dirtyMotivos={dirtyKeys.has('motivos')}
          savingCategorias={savingKey === 'hce_motivo_categorias'}
          savingMotivos={savingKey === 'motivos'}
          onChangeCategorias={next => {
            setAjustesHce(prev => ({ ...prev, hce_motivo_categorias: next }))
            markDirty('hce_motivo_categorias')
          }}
          onChangeMotivos={nextItems => updateCatalogItems('motivos', nextItems)}
          onSaveCategorias={() => saveAjusteGlobal('hce_motivo_categorias')}
          onSaveMotivos={() => saveCatalogo('motivos')}
        />
      )}

      {nivelActivo === 3 && (
        <Nivel3CuadrosPreviewPanel
          canEdit={canEdit}
          configMap={configMap}
          dirtyCatalogos={dirtyCatalogos}
          savingCatalogo={savingKey !== null && dirtyCatalogos.has(savingKey)}
          onUpdateCatalogItems={updateCatalogItems}
          onSaveCatalogo={saveCatalogo}
        />
      )}

      {nivelActivo === 4 && (
        <Nivel4CascadaClinicaPanel
          canEdit={canEdit}
          configMap={configMap}
          cascada={ajustesHce.hce_cascada_clinica}
          dirtyCascada={dirtyKeys.has('hce_cascada_clinica')}
          savingCascada={savingKey === 'hce_cascada_clinica'}
          onChangeCascada={next => {
            setAjustesHce(prev => ({ ...prev, hce_cascada_clinica: next }))
            markDirty('hce_cascada_clinica')
          }}
          onSaveCascada={() => saveAjusteGlobal('hce_cascada_clinica')}
        />
      )}

      {nivelActivo === 5 && (
        isAdmin ? (
          <HceEstudiosPacksAdminPanel />
        ) : (
          <div className="bg-amber-50 border border-amber-200 rounded-xl p-6 text-center space-y-1">
            <Lock className="w-5 h-5 text-amber-600 mx-auto" />
            <div className="text-xs font-bold text-amber-900">Acceso restringido a administradores</div>
            <div className="text-[11px] text-amber-800">
              La administración de Estudios y Packs por Prestador requiere rol administrador (`isAdmin`).
            </div>
          </div>
        )
      )}
    </div>
  )
}
