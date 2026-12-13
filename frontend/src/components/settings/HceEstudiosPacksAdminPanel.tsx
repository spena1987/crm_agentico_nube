'use client'

import React, { useCallback, useEffect, useState } from 'react'
import { Plus, Save, RefreshCw, ArrowUp, ArrowDown, Trash2, Eye, EyeOff, CheckCircle2, AlertTriangle } from 'lucide-react'
import { apiFetch } from '@/lib/api'
import { EstudioMaestroItem, EstudioPackItem } from '@/components/historia-clinica/types'

interface PrestadorPerfil {
  id: string
  nombre_completo: string
  medico_titular_id?: string | null
  hereda_packs_titular?: boolean
}

export default function HceEstudiosPacksAdminPanel() {
  const [loading, setLoading] = useState(true)
  const [savingMaestro, setSavingMaestro] = useState(false)
  const [savingPacks, setSavingPacks] = useState(false)
  const [mensaje, setMensaje] = useState<{ tipo: 'ok' | 'err'; texto: string } | null>(null)

  const [maestro, setMaestro] = useState<EstudioMaestroItem[]>([])
  const [maestroUpdatedAt, setMaestroUpdatedAt] = useState<string | null>(null)
  const [allPacks, setAllPacks] = useState<EstudioPackItem[]>([])
  const [packsUpdatedAt, setPacksUpdatedAt] = useState<string | null>(null)
  const [prestadores, setPrestadores] = useState<PrestadorPerfil[]>([])

  const [nuevoEstNombre, setNuevoEstNombre] = useState('')
  const [nuevoEstTexto, setNuevoEstTexto] = useState('')

  const [selectedPrestadorId, setSelectedPrestadorId] = useState<string>('')
  const [heredaTitular, setHeredaTitular] = useState<boolean>(true)
  const [packsScope, setPacksScope] = useState<EstudioPackItem[]>([])

  const loadAdminConfig = useCallback(async () => {
    setLoading(true)
    setMensaje(null)
    try {
      const res = await apiFetch('/api/oftalmo/estudios-config/admin')
      const data = await res.json()
      if (!res.ok) {
        setMensaje({ tipo: 'err', texto: data?.detail || 'No se pudo cargar la configuración de estudios.' })
        return
      }
      setMaestro(data.estudios_maestro || [])
      setMaestroUpdatedAt(data.maestro_updated_at || null)
      setAllPacks(data.packs || [])
      setPacksUpdatedAt(data.packs_updated_at || null)
      setPrestadores(data.prestadores || [])
    } catch (err: any) {
      setMensaje({ tipo: 'err', texto: err?.message || 'Error cargando configuración.' })
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    loadAdminConfig()
  }, [loadAdminConfig])

  useEffect(() => {
    const filtered = allPacks
      .filter(p => (selectedPrestadorId ? p.prestador_usuario_id === selectedPrestadorId : !p.prestador_usuario_id))
      .sort((a, b) => (a.orden || 0) - (b.orden || 0))
    setPacksScope(filtered)

    if (selectedPrestadorId) {
      const pres = prestadores.find(p => p.id === selectedPrestadorId)
      setHeredaTitular(pres?.hereda_packs_titular !== false)
    } else {
      setHeredaTitular(false)
    }
  }, [selectedPrestadorId, allPacks, prestadores])

  const selectedPrestador = prestadores.find(p => p.id === selectedPrestadorId)
  const titularPrestador = selectedPrestador?.medico_titular_id
    ? prestadores.find(p => p.id === selectedPrestador.medico_titular_id)
    : null

  const handleAddMaestro = () => {
    const nombre = nuevoEstNombre.trim()
    if (!nombre) return
    const nextOrden = maestro.reduce((m, it) => Math.max(m, it.orden || 0), 0) + 1
    setMaestro(prev => [
      ...prev,
      {
        id: `new_${Date.now()}`,
        nombre,
        texto_default: nuevoEstTexto.trim(),
        orden: nextOrden,
        activo: true
      }
    ])
    setNuevoEstNombre('')
    setNuevoEstTexto('')
  }

  const moveMaestro = (idx: number, dir: -1 | 1) => {
    const target = idx + dir
    if (target < 0 || target >= maestro.length) return
    const next = [...maestro]
    const [m] = next.splice(idx, 1)
    next.splice(target, 0, m)
    setMaestro(next.map((it, i) => ({ ...it, orden: i + 1 })))
  }

  const handleSaveMaestro = async () => {
    setSavingMaestro(true)
    setMensaje(null)
    try {
      const res = await apiFetch('/api/oftalmo/estudios-config/maestro', {
        method: 'PUT',
        body: JSON.stringify({
          items: maestro.map((it, i) => ({
            id: it.id.startsWith('new_') ? undefined : it.id,
            nombre: it.nombre,
            texto_default: it.texto_default || '',
            orden: i + 1,
            activo: it.activo !== false
          })),
          expected_updated_at: maestroUpdatedAt
        })
      })
      const data = await res.json().catch(() => ({}))
      if (!res.ok) {
        setMensaje({ tipo: 'err', texto: data?.detail || 'No se pudo guardar el catálogo maestro.' })
        return
      }
      setMensaje({ tipo: 'ok', texto: 'Catálogo maestro de estudios guardado correctamente.' })
      await loadAdminConfig()
    } catch (err: any) {
      setMensaje({ tipo: 'err', texto: err?.message || 'Error guardando catálogo maestro.' })
    } finally {
      setSavingMaestro(false)
    }
  }

  const handleAddPack = () => {
    const nextOrden = packsScope.reduce((m, it) => Math.max(m, it.orden || 0), 0) + 1
    setPacksScope(prev => [
      ...prev,
      {
        id: `new_pack_${Date.now()}`,
        prestador_usuario_id: selectedPrestadorId || null,
        nombre: 'Nuevo Pack',
        diagnostico_default: '',
        observaciones_default: '',
        estudios_ids: [],
        orden: nextOrden,
        activo: true
      }
    ])
  }

  const toggleEstudioInPack = (packId: string, estudioId: string) => {
    setPacksScope(prev =>
      prev.map(pk => {
        if (pk.id !== packId) return pk
        const exists = (pk.estudios_ids || []).includes(estudioId)
        return {
          ...pk,
          estudios_ids: exists
            ? (pk.estudios_ids || []).filter(id => id !== estudioId)
            : [...(pk.estudios_ids || []), estudioId]
        }
      })
    )
  }

  const movePack = (idx: number, dir: -1 | 1) => {
    const target = idx + dir
    if (target < 0 || target >= packsScope.length) return
    const next = [...packsScope]
    const [m] = next.splice(idx, 1)
    next.splice(target, 0, m)
    setPacksScope(next.map((it, i) => ({ ...it, orden: i + 1 })))
  }

  const handleSavePacks = async () => {
    setSavingPacks(true)
    setMensaje(null)
    try {
      const res = await apiFetch('/api/oftalmo/estudios-config/packs', {
        method: 'PUT',
        body: JSON.stringify({
          prestador_usuario_id: selectedPrestadorId || null,
          hereda_packs_titular: selectedPrestadorId ? heredaTitular : null,
          expected_updated_at: packsUpdatedAt,
          packs: packsScope.map((pk, i) => ({
            id: pk.id.startsWith('new_pack_') ? undefined : pk.id,
            nombre: pk.nombre,
            diagnostico_default: pk.diagnostico_default || '',
            observaciones_default: pk.observaciones_default || '',
            estudios_ids: pk.estudios_ids || [],
            orden: i + 1,
            activo: pk.activo !== false
          }))
        })
      })
      const data = await res.json().catch(() => ({}))
      if (!res.ok) {
        setMensaje({ tipo: 'err', texto: data?.detail || 'No se pudieron guardar los packs.' })
        return
      }
      setMensaje({ tipo: 'ok', texto: 'Packs de estudios actualizados correctamente.' })
      await loadAdminConfig()
    } catch (err: any) {
      setMensaje({ tipo: 'err', texto: err?.message || 'Error guardando packs.' })
    } finally {
      setSavingPacks(false)
    }
  }

  if (loading) {
    return (
      <div className="p-6 text-center text-xs text-slate-500">
        Cargando catálogo maestro y packs por prestador...
      </div>
    )
  }

  const estudiosActivos = maestro.filter(e => e.activo !== false)

  return (
    <div className="space-y-5 text-xs">
      {mensaje && (
        <div
          className={`px-3 py-2 rounded-lg font-semibold flex items-center gap-2 border ${
            mensaje.tipo === 'ok'
              ? 'bg-emerald-50 border-emerald-200 text-emerald-800'
              : 'bg-red-50 border-red-200 text-red-800'
          }`}
        >
          {mensaje.tipo === 'ok' ? <CheckCircle2 className="w-4 h-4" /> : <AlertTriangle className="w-4 h-4" />}
          <span>{mensaje.texto}</span>
        </div>
      )}

      {/* 1. Catálogo Maestro de Estudios */}
      <div className="bg-white border border-slate-200 rounded-xl p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 pb-2">
          <div>
            <h3 className="text-sm font-black text-slate-800">Catálogo Maestro de Estudios Solicitados</h3>
            <p className="text-[11px] text-slate-500">
              Cada estudio puede tener un texto precargado que se incluirá automáticamente al solicitarlo.
            </p>
          </div>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={loadAdminConfig}
              className="px-2.5 py-1.5 font-semibold text-slate-600 hover:bg-slate-100 rounded-lg border border-slate-200 flex items-center gap-1"
            >
              <RefreshCw className="w-3.5 h-3.5" />
              Recargar
            </button>
            <button
              type="button"
              disabled={savingMaestro}
              onClick={handleSaveMaestro}
              className="px-3.5 py-1.5 font-bold bg-[#0e7c86] hover:bg-[#0a636b] text-white rounded-lg flex items-center gap-1.5 disabled:opacity-50"
            >
              <Save className="w-3.5 h-3.5" />
              {savingMaestro ? 'Guardando...' : 'Guardar Catálogo Maestro'}
            </button>
          </div>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-12 gap-2 bg-slate-50 p-2.5 rounded-lg border border-slate-200">
          <input
            type="text"
            value={nuevoEstNombre}
            onChange={e => setNuevoEstNombre(e.target.value)}
            placeholder="Nombre del nuevo estudio..."
            className="md:col-span-5 px-2.5 py-1.5 bg-white border border-slate-200 rounded-lg outline-none focus:border-[#0e7c86]"
          />
          <input
            type="text"
            value={nuevoEstTexto}
            onChange={e => setNuevoEstTexto(e.target.value)}
            placeholder="Texto / justificación precargada (opcional)..."
            className="md:col-span-5 px-2.5 py-1.5 bg-white border border-slate-200 rounded-lg outline-none focus:border-[#0e7c86]"
          />
          <button
            type="button"
            onClick={handleAddMaestro}
            className="md:col-span-2 px-3 py-1.5 font-bold bg-[#0e7c86] hover:bg-[#0a636b] text-white rounded-lg flex items-center justify-center gap-1"
          >
            <Plus className="w-3.5 h-3.5" />
            Agregar
          </button>
        </div>

        <div className="divide-y divide-slate-100 max-h-72 overflow-y-auto border border-slate-200 rounded-lg">
          {maestro.map((est, idx) => (
            <div
              key={est.id}
              className={`p-2 grid grid-cols-1 md:grid-cols-12 gap-2 items-center ${
                est.activo === false ? 'bg-slate-50 opacity-60' : 'bg-white'
              }`}
            >
              <input
                type="text"
                value={est.nombre}
                onChange={e =>
                  setMaestro(prev => prev.map(it => (it.id === est.id ? { ...it, nombre: e.target.value } : it)))
                }
                className="md:col-span-4 px-2 py-1 border border-slate-200 rounded font-semibold text-slate-800"
              />
              <input
                type="text"
                value={est.texto_default || ''}
                onChange={e =>
                  setMaestro(prev => prev.map(it => (it.id === est.id ? { ...it, texto_default: e.target.value } : it)))
                }
                placeholder="Texto precargado del estudio..."
                className="md:col-span-5 px-2 py-1 border border-slate-200 rounded text-slate-600"
              />
              <div className="md:col-span-3 flex items-center justify-end gap-1">
                <button
                  type="button"
                  onClick={() =>
                    setMaestro(prev => prev.map(it => (it.id === est.id ? { ...it, activo: it.activo === false } : it)))
                  }
                  className={`px-2 py-1 rounded text-[10px] font-bold border flex items-center gap-1 ${
                    est.activo === false
                      ? 'bg-slate-200 border-slate-300 text-slate-600'
                      : 'bg-emerald-50 border-emerald-200 text-emerald-700'
                  }`}
                >
                  {est.activo === false ? <EyeOff className="w-3 h-3" /> : <Eye className="w-3 h-3" />}
                  {est.activo === false ? 'Inactivo' : 'Activo'}
                </button>
                <button type="button" onClick={() => moveMaestro(idx, -1)} className="p-1 text-slate-400 hover:text-slate-700">
                  <ArrowUp className="w-3.5 h-3.5" />
                </button>
                <button type="button" onClick={() => moveMaestro(idx, 1)} className="p-1 text-slate-400 hover:text-slate-700">
                  <ArrowDown className="w-3.5 h-3.5" />
                </button>
              </div>
            </div>
          ))}
        </div>
      </div>

      {/* 2. Packs de Estudios por Prestador Médico */}
      <div className="bg-white border border-slate-200 rounded-xl p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 pb-2">
          <div>
            <h3 className="text-sm font-black text-slate-800">Packs de Estudios por Prestador Médico</h3>
            <p className="text-[11px] text-slate-500">
              Cada médico ve únicamente los packs asignados a su perfil (o heredados de su titular / generales).
            </p>
          </div>
          <div className="flex items-center gap-2">
            <button
              type="button"
              disabled={Boolean(selectedPrestador?.medico_titular_id && heredaTitular)}
              onClick={handleAddPack}
              className="px-3 py-1.5 font-bold bg-[#f0f7f8] hover:bg-[#e4f3f4] text-[#0e7c86] border border-[#bfe0e3] rounded-lg flex items-center gap-1 disabled:opacity-40"
            >
              <Plus className="w-3.5 h-3.5" />
              Nuevo Pack
            </button>
            <button
              type="button"
              disabled={savingPacks}
              onClick={handleSavePacks}
              className="px-3.5 py-1.5 font-bold bg-[#0e7c86] hover:bg-[#0a636b] text-white rounded-lg flex items-center gap-1.5 disabled:opacity-50"
            >
              <Save className="w-3.5 h-3.5" />
              {savingPacks ? 'Guardando...' : 'Guardar Packs'}
            </button>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-3 bg-slate-50 p-3 rounded-lg border border-slate-200">
          <div className="min-w-[260px]">
            <label className="text-[10px] font-bold uppercase text-slate-500 block mb-1">Prestador / Alcance</label>
            <select
              value={selectedPrestadorId}
              onChange={e => setSelectedPrestadorId(e.target.value)}
              className="w-full px-2.5 py-1.5 bg-white border border-slate-300 rounded-lg font-bold text-slate-800"
            >
              <option value="">Packs Generales de Clínica (Fallback)</option>
              {prestadores.map(p => (
                <option key={p.id} value={p.id}>
                  {p.nombre_completo}
                </option>
              ))}
            </select>
          </div>

          {selectedPrestador?.medico_titular_id && (
            <label className="flex items-center gap-2 bg-white px-3 py-2 rounded-lg border border-slate-200 cursor-pointer mt-4 sm:mt-0">
              <input
                type="checkbox"
                checked={heredaTitular}
                onChange={e => setHeredaTitular(e.target.checked)}
                className="accent-[#0e7c86]"
              />
              <span className="font-semibold text-slate-700">
                Heredar packs del médico titular ({titularPrestador?.nombre_completo || 'Titular asignado'})
              </span>
            </label>
          )}
        </div>

        {selectedPrestador?.medico_titular_id && heredaTitular ? (
          <div className="p-4 bg-sky-50 border border-sky-200 rounded-lg text-sky-900 text-xs">
            Este colaborador hereda automáticamente los packs de <strong>{titularPrestador?.nombre_completo || 'su médico titular'}</strong>. Destildá &quot;Heredar packs del médico titular&quot; y guardá si querés asignarle una configuración propia.
          </div>
        ) : (
          <div className="space-y-3">
            {packsScope.length === 0 && (
              <div className="p-6 text-center text-slate-400 border border-dashed border-slate-200 rounded-lg">
                No hay packs configurados en este alcance. Podés crear uno con &quot;Nuevo Pack&quot;.
              </div>
            )}
            {packsScope.map((pk, idx) => (
              <div key={pk.id} className={`border rounded-xl p-3 space-y-2.5 ${pk.activo === false ? 'bg-slate-50 opacity-65 border-slate-200' : 'bg-white border-slate-200'}`}>
                <div className="grid grid-cols-1 md:grid-cols-12 gap-2 items-center">
                  <div className="md:col-span-3">
                    <label className="text-[10px] font-bold uppercase text-slate-500 block mb-0.5">Nombre del pack</label>
                    <input
                      type="text"
                      value={pk.nombre}
                      onChange={e =>
                        setPacksScope(prev => prev.map(x => (x.id === pk.id ? { ...x, nombre: e.target.value } : x)))
                      }
                      className="w-full px-2 py-1 border border-slate-200 rounded font-bold text-slate-800"
                    />
                  </div>
                  <div className="md:col-span-3">
                    <label className="text-[10px] font-bold uppercase text-slate-500 block mb-0.5">Diagnóstico por defecto</label>
                    <input
                      type="text"
                      value={pk.diagnostico_default || ''}
                      onChange={e =>
                        setPacksScope(prev => prev.map(x => (x.id === pk.id ? { ...x, diagnostico_default: e.target.value } : x)))
                      }
                      className="w-full px-2 py-1 border border-slate-200 rounded"
                    />
                  </div>
                  <div className="md:col-span-4">
                    <label className="text-[10px] font-bold uppercase text-slate-500 block mb-0.5">Observaciones por defecto</label>
                    <input
                      type="text"
                      value={pk.observaciones_default || ''}
                      onChange={e =>
                        setPacksScope(prev => prev.map(x => (x.id === pk.id ? { ...x, observaciones_default: e.target.value } : x)))
                      }
                      className="w-full px-2 py-1 border border-slate-200 rounded"
                    />
                  </div>
                  <div className="md:col-span-2 flex items-end justify-end gap-1 pt-3">
                    <button
                      type="button"
                      onClick={() =>
                        setPacksScope(prev => prev.map(x => (x.id === pk.id ? { ...x, activo: x.activo === false } : x)))
                      }
                      className={`px-2 py-1 rounded text-[10px] font-bold border ${
                        pk.activo === false ? 'bg-slate-200 text-slate-600 border-slate-300' : 'bg-emerald-50 text-emerald-700 border-emerald-200'
                      }`}
                    >
                      {pk.activo === false ? 'Inactivo' : 'Activo'}
                    </button>
                    <button type="button" onClick={() => movePack(idx, -1)} className="p-1 text-slate-400 hover:text-slate-700">
                      <ArrowUp className="w-3.5 h-3.5" />
                    </button>
                    <button type="button" onClick={() => movePack(idx, 1)} className="p-1 text-slate-400 hover:text-slate-700">
                      <ArrowDown className="w-3.5 h-3.5" />
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        if (confirm(`¿Eliminar el pack "${pk.nombre}"?`)) {
                          setPacksScope(prev => prev.filter(x => x.id !== pk.id))
                        }
                      }}
                      className="p-1 text-slate-400 hover:text-red-600"
                      title="Eliminar pack"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </button>
                  </div>
                </div>

                <div>
                  <label className="text-[10px] font-bold uppercase text-slate-500 block mb-1">
                    Estudios incluidos ({(pk.estudios_ids || []).length})
                  </label>
                  <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 gap-1.5 bg-slate-50 p-2 rounded-lg border border-slate-200 max-h-40 overflow-y-auto">
                    {estudiosActivos.map(est => {
                      const checked = (pk.estudios_ids || []).includes(est.id)
                      return (
                        <label
                          key={est.id}
                          className={`flex items-center gap-1.5 px-2 py-1 rounded cursor-pointer border text-[11px] ${
                            checked ? 'bg-white border-[#0e7c86] text-[#0e7c86] font-bold' : 'border-transparent text-slate-700 hover:bg-white'
                          }`}
                        >
                          <input
                            type="checkbox"
                            checked={checked}
                            onChange={() => toggleEstudioInPack(pk.id, est.id)}
                            className="accent-[#0e7c86]"
                          />
                          <span className="truncate">{est.nombre}</span>
                        </label>
                      )
                    })}
                  </div>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  )
}
