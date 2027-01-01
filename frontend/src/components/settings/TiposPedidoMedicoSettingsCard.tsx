'use client'

import React, { useCallback, useEffect, useState } from 'react'
import { AlertCircle, CheckCircle2, ClipboardCheck, Loader2, Plus, Save } from 'lucide-react'
import { pendientesMedicosApi, TipoPedidoMedico } from '@/lib/pendientesMedicosApi'

export default function TiposPedidoMedicoSettingsCard() {
  const [tipos, setTipos] = useState<TipoPedidoMedico[]>([])
  const [loading, setLoading] = useState(true)
  const [savingId, setSavingId] = useState<string | null>(null)
  const [feedback, setFeedback] = useState<{ type: 'success' | 'error'; msg: string } | null>(null)

  const [newCodigo, setNewCodigo] = useState('')
  const [newNombre, setNewNombre] = useState('')
  const [newPermiteWa, setNewPermiteWa] = useState(true)
  const [newMsgWa, setNewMsgWa] = useState('')
  const [newOrden, setNewOrden] = useState(100)
  const [creating, setCreating] = useState(false)

  const cargar = useCallback(async () => {
    setLoading(true)
    try {
      const res = await pendientesMedicosApi.listarTipos(true)
      setTipos(res.items || [])
    } catch (err: any) {
      setFeedback({ type: 'error', msg: err?.message || 'Error al cargar tipos de pedido.' })
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    void cargar()
  }, [cargar])

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault()
    setFeedback(null)
    const cleanCodigo = newCodigo.trim().toLowerCase()
    const cleanNombre = newNombre.trim()
    if (!cleanCodigo || !cleanNombre) {
      setFeedback({ type: 'error', msg: 'Código y nombre son obligatorios.' })
      return
    }
    if (!/^[a-z0-9_]{2,64}$/.test(cleanCodigo)) {
      setFeedback({
        type: 'error',
        msg: 'El código debe tener entre 2 y 64 caracteres usando solo letras minúsculas, números y guión bajo (_).',
      })
      return
    }
    if (cleanNombre.length < 2 || cleanNombre.length > 120) {
      setFeedback({ type: 'error', msg: 'El nombre debe tener entre 2 y 120 caracteres.' })
      return
    }
    setCreating(true)
    try {
      await pendientesMedicosApi.crearTipo({
        codigo: cleanCodigo,
        nombre: cleanNombre,
        permite_whatsapp: newPermiteWa,
        whatsapp_mensaje_default: newMsgWa.trim() || null,
        orden: Number(newOrden) || 100,
        activo: true,
      })
      setNewCodigo('')
      setNewNombre('')
      setNewMsgWa('')
      setNewOrden(100)
      setFeedback({ type: 'success', msg: 'Tipo de pedido creado.' })
      await cargar()
    } catch (err: any) {
      setFeedback({ type: 'error', msg: err?.message || 'Error creando tipo.' })
    } finally {
      setCreating(false)
    }
  }

  const handleUpdate = async (t: TipoPedidoMedico) => {
    setSavingId(t.id)
    setFeedback(null)
    try {
      await pendientesMedicosApi.actualizarTipo(t.id, {
        nombre: t.nombre,
        permite_whatsapp: t.permite_whatsapp,
        whatsapp_mensaje_default: t.whatsapp_mensaje_default,
        orden: t.orden,
        activo: t.activo,
      })
      setFeedback({ type: 'success', msg: `Actualizado "${t.nombre}".` })
      await cargar()
    } catch (err: any) {
      setFeedback({ type: 'error', msg: err?.message || 'Error actualizando tipo.' })
    } finally {
      setSavingId(null)
    }
  }

  const patchLocal = (id: string, patch: Partial<TipoPedidoMedico>) => {
    setTipos((prev) => prev.map((it) => (it.id === id ? { ...it, ...patch } : it)))
  }

  return (
    <div className="bg-[var(--card)] border border-[var(--border)] rounded-2xl p-6 space-y-6">
      <div className="flex items-center gap-3">
        <div className="w-10 h-10 rounded-xl bg-blue-600/10 text-blue-600 flex items-center justify-center">
          <ClipboardCheck size={20} />
        </div>
        <div>
          <h3 className="text-sm font-bold text-[var(--foreground)]">
            Tipos de Pedido Médico
          </h3>
          <p className="text-xs text-[var(--secondary)]">
            Catálogo configurable de pedidos administrativos, orden y mensaje WhatsApp opcional
          </p>
        </div>
      </div>

      {feedback && (
        <div
          className={`p-3 rounded-xl text-xs flex items-center gap-2 border ${
            feedback.type === 'success'
              ? 'bg-emerald-50 border-emerald-200 text-emerald-700 dark:bg-emerald-950/30 dark:border-emerald-800 dark:text-emerald-300'
              : 'bg-rose-50 border-rose-200 text-rose-700 dark:bg-rose-950/30 dark:border-rose-800 dark:text-rose-300'
          }`}
        >
          {feedback.type === 'success' ? <CheckCircle2 size={15} /> : <AlertCircle size={15} />}
          <span>{feedback.msg}</span>
        </div>
      )}

      {/* Alta */}
      <form
        onSubmit={handleCreate}
        className="p-4 rounded-xl border border-dashed border-[var(--border)] bg-slate-50/50 dark:bg-slate-900/30 space-y-3"
      >
        <div className="text-xs font-bold text-[var(--foreground)]">Agregar nuevo tipo</div>
        <div className="grid grid-cols-1 md:grid-cols-4 gap-2.5">
          <input
            type="text"
            value={newCodigo}
            onChange={(e) => setNewCodigo(e.target.value)}
            placeholder="codigo_snake_case"
            className="px-3 py-2 rounded-lg border border-[var(--border)] bg-[var(--background)] text-xs"
          />
          <input
            type="text"
            value={newNombre}
            onChange={(e) => setNewNombre(e.target.value)}
            placeholder="Nombre visible"
            className="px-3 py-2 rounded-lg border border-[var(--border)] bg-[var(--background)] text-xs md:col-span-2"
          />
          <input
            type="number"
            value={newOrden}
            onChange={(e) => setNewOrden(Number(e.target.value))}
            placeholder="Orden"
            className="px-3 py-2 rounded-lg border border-[var(--border)] bg-[var(--background)] text-xs"
          />
        </div>
        <div className="flex flex-wrap items-center gap-3">
          <label className="inline-flex items-center gap-1.5 text-xs font-semibold cursor-pointer">
            <input
              type="checkbox"
              checked={newPermiteWa}
              onChange={(e) => setNewPermiteWa(e.target.checked)}
              className="rounded"
            />
            Permite WhatsApp opcional
          </label>
          <input
            type="text"
            value={newMsgWa}
            onChange={(e) => setNewMsgWa(e.target.value)}
            placeholder="Mensaje WhatsApp por defecto (sin diagnósticos)"
            className="flex-1 min-w-[220px] px-3 py-1.5 rounded-lg border border-[var(--border)] bg-[var(--background)] text-xs"
          />
          <button
            type="submit"
            disabled={creating}
            className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg bg-blue-600 hover:bg-blue-700 text-white text-xs font-bold disabled:opacity-50"
          >
            {creating ? <Loader2 size={13} className="animate-spin" /> : <Plus size={13} />}
            Crear
          </button>
        </div>
      </form>

      {/* Lista editable */}
      {loading ? (
        <div className="py-6 text-center text-xs text-[var(--secondary)]">Cargando catálogo...</div>
      ) : (
        <div className="space-y-2.5">
          {tipos.map((t) => (
            <div
              key={t.id}
              className="p-3.5 rounded-xl border border-[var(--border)] bg-[var(--background)] space-y-2"
            >
              <div className="grid grid-cols-1 md:grid-cols-12 gap-2 items-center">
                <span className="text-[11px] font-mono text-[var(--secondary)] md:col-span-3 truncate">
                  {t.codigo}
                </span>
                <input
                  type="text"
                  value={t.nombre}
                  onChange={(e) => patchLocal(t.id, { nombre: e.target.value })}
                  className="px-2.5 py-1.5 rounded-lg border border-[var(--border)] bg-[var(--card)] text-xs md:col-span-5"
                />
                <input
                  type="number"
                  value={t.orden}
                  onChange={(e) => patchLocal(t.id, { orden: Number(e.target.value) })}
                  className="px-2.5 py-1.5 rounded-lg border border-[var(--border)] bg-[var(--card)] text-xs md:col-span-2"
                />
                <label className="inline-flex items-center gap-1.5 text-[11px] font-semibold md:col-span-2 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={t.activo}
                    onChange={(e) => patchLocal(t.id, { activo: e.target.checked })}
                    className="rounded"
                  />
                  Activo
                </label>
              </div>
              <div className="flex flex-wrap items-center gap-2.5">
                <label className="inline-flex items-center gap-1.5 text-[11px] font-semibold cursor-pointer">
                  <input
                    type="checkbox"
                    checked={t.permite_whatsapp}
                    onChange={(e) => patchLocal(t.id, { permite_whatsapp: e.target.checked })}
                    className="rounded"
                  />
                  WhatsApp opcional
                </label>
                <input
                  type="text"
                  value={t.whatsapp_mensaje_default || ''}
                  onChange={(e) => patchLocal(t.id, { whatsapp_mensaje_default: e.target.value })}
                  placeholder="Mensaje WhatsApp por defecto"
                  className="flex-1 min-w-[200px] px-2.5 py-1.5 rounded-lg border border-[var(--border)] bg-[var(--card)] text-xs"
                />
                <button
                  type="button"
                  disabled={savingId === t.id}
                  onClick={() => void handleUpdate(t)}
                  className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-bold disabled:opacity-50"
                >
                  {savingId === t.id ? <Loader2 size={12} className="animate-spin" /> : <Save size={12} />}
                  Guardar
                </button>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  )
}
