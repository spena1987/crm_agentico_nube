'use client'

import React, { useEffect, useState } from 'react'
import { AlertCircle, CheckCircle2, ClipboardPlus, Loader2, Search, X } from 'lucide-react'
import { supabase } from '@/lib/supabase'
import { pendientesMedicosApi, TipoPedidoMedico } from '@/lib/pendientesMedicosApi'

interface ModalCrearPedidoMedicoProps {
  isOpen: boolean
  onClose: () => void
  onCreated: () => void
}

interface PacienteOption {
  id: string
  nombre: string
  dni?: string | null
  telefono?: string | null
}

interface PrestadorOption {
  id: string
  nombre_apellido: string
}

function sanitizeSearchTerm(raw: string): string {
  return raw.replace(/[,()%*\\"]+/g, ' ').replace(/\s+/g, ' ').trim()
}

export default function ModalCrearPedidoMedico({
  isOpen,
  onClose,
  onCreated,
}: ModalCrearPedidoMedicoProps) {
  const [tipos, setTipos] = useState<TipoPedidoMedico[]>([])
  const [prestadores, setPrestadores] = useState<PrestadorOption[]>([])
  const [loadingCatalogs, setLoadingCatalogs] = useState(false)

  const [pacienteQuery, setPacienteQuery] = useState('')
  const [pacienteResults, setPacienteResults] = useState<PacienteOption[]>([])
  const [searchingPacientes, setSearchingPacientes] = useState(false)
  const [selectedPaciente, setSelectedPaciente] = useState<PacienteOption | null>(null)

  const [tipoId, setTipoId] = useState('')
  const [medicoId, setMedicoId] = useState('')
  const [detalle, setDetalle] = useState('')

  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [successMsg, setSuccessMsg] = useState<string | null>(null)

  useEffect(() => {
    if (!isOpen) return
    setError(null)
    setSuccessMsg(null)
    let cancelled = false

    const loadCatalogs = async () => {
      setLoadingCatalogs(true)
      try {
        const [tiposRes, prestList] = await Promise.all([
          pendientesMedicosApi.listarTipos(false),
          pendientesMedicosApi.listarMedicosActivos(),
        ])
        if (cancelled) return
        const activeTipos = tiposRes.items || []
        setTipos(activeTipos)
        setPrestadores(prestList as PrestadorOption[])
        setTipoId((prev) =>
          activeTipos.some((t) => t.id === prev) ? prev : activeTipos[0]?.id || ''
        )
      } catch (err: any) {
        if (!cancelled) setError(err?.message || 'Error cargando catálogos.')
      } finally {
        if (!cancelled) setLoadingCatalogs(false)
      }
    }

    void loadCatalogs()
    return () => {
      cancelled = true
    }
  }, [isOpen])

  useEffect(() => {
    if (!isOpen) return
    const q = sanitizeSearchTerm(pacienteQuery)
    if (q.length < 2 || selectedPaciente) {
      setPacienteResults([])
      return
    }

    let cancelled = false
    const timer = setTimeout(async () => {
      setSearchingPacientes(true)
      try {
        const { data } = await supabase
          .from('pacientes')
          .select('id, nombre, dni, telefono')
          .or(`nombre.ilike.%${q}%,dni.ilike.%${q}%`)
          .limit(15)
        if (!cancelled) {
          setPacienteResults((data || []) as PacienteOption[])
        }
      } catch {
        if (!cancelled) setPacienteResults([])
      } finally {
        if (!cancelled) setSearchingPacientes(false)
      }
    }, 280)

    return () => {
      cancelled = true
      clearTimeout(timer)
    }
  }, [isOpen, pacienteQuery, selectedPaciente])

  const resetAndClose = () => {
    setPacienteQuery('')
    setPacienteResults([])
    setSelectedPaciente(null)
    setMedicoId('')
    setDetalle('')
    setError(null)
    setSuccessMsg(null)
    onClose()
  }

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    setError(null)
    setSuccessMsg(null)

    if (!selectedPaciente) {
      setError('Seleccioná un paciente válido del buscador.')
      return
    }
    if (!tipoId) {
      setError('Seleccioná el tipo de pedido.')
      return
    }
    if (!medicoId) {
      setError('Seleccioná el médico destinatario.')
      return
    }
    if (!detalle.trim()) {
      setError('Ingresá el detalle del pedido.')
      return
    }

    setSubmitting(true)
    try {
      await pendientesMedicosApi.crearPedido({
        paciente_id: selectedPaciente.id,
        tipo_pedido_id: tipoId,
        medico_asignado_id: medicoId,
        detalle: detalle.trim(),
      })
      setSuccessMsg('Pedido enviado al médico.')
      onCreated()
      setTimeout(() => {
        resetAndClose()
      }, 400)
    } catch (err: any) {
      setError(err?.message || 'No se pudo crear el pedido.')
    } finally {
      setSubmitting(false)
    }
  }

  if (!isOpen) return null

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 backdrop-blur-xs p-4">
      <div className="w-full max-w-lg bg-[var(--card)] border border-[var(--border)] rounded-2xl shadow-2xl overflow-hidden">
        <div className="px-5 py-4 border-b border-[var(--border)] flex items-center justify-between">
          <div className="flex items-center gap-2.5">
            <div className="w-9 h-9 rounded-xl bg-blue-600/10 text-blue-600 flex items-center justify-center">
              <ClipboardPlus size={18} />
            </div>
            <div>
              <h2 className="text-sm font-bold text-[var(--foreground)]">Nuevo Pedido Médico</h2>
              <p className="text-[11px] text-[var(--secondary)]">
                Se agrega directamente a la lista de pendientes del profesional
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={resetAndClose}
            className="p-1.5 rounded-lg text-slate-400 hover:text-[var(--foreground)] hover:bg-slate-100 dark:hover:bg-slate-800"
          >
            <X size={17} />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="p-5 space-y-4">
          {error && (
            <div className="p-3 rounded-xl bg-rose-50 dark:bg-rose-950/40 border border-rose-200 dark:border-rose-800 text-xs text-rose-700 dark:text-rose-300 flex items-start gap-2">
              <AlertCircle size={15} className="shrink-0 mt-0.5" />
              <span>{error}</span>
            </div>
          )}

          {successMsg && (
            <div className="p-3 rounded-xl bg-emerald-50 dark:bg-emerald-950/40 border border-emerald-200 dark:border-emerald-800 text-xs text-emerald-700 dark:text-emerald-300 flex items-center gap-2">
              <CheckCircle2 size={15} className="shrink-0" />
              <span>{successMsg}</span>
            </div>
          )}

          {/* Paciente */}
          <div className="space-y-1.5 relative">
            <label className="text-xs font-bold text-[var(--foreground)]">Paciente *</label>
            {selectedPaciente ? (
              <div className="flex items-center justify-between gap-2 px-3 py-2 rounded-xl border border-blue-200 dark:border-blue-800 bg-blue-50/70 dark:bg-blue-950/30 text-xs">
                <div className="min-w-0">
                  <div className="font-bold text-[var(--foreground)] truncate">
                    {selectedPaciente.nombre}
                  </div>
                  <div className="text-[11px] text-[var(--secondary)]">
                    DNI: {selectedPaciente.dni || 'Sin DNI'}
                    {selectedPaciente.telefono ? ` · Tel: ${selectedPaciente.telefono}` : ' · Sin teléfono'}
                  </div>
                </div>
                <button
                  type="button"
                  onClick={() => {
                    setSelectedPaciente(null)
                    setPacienteQuery('')
                  }}
                  className="text-xs font-semibold text-blue-600 hover:underline shrink-0"
                >
                  Cambiar
                </button>
              </div>
            ) : (
              <>
                <div className="relative">
                  <Search size={14} className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-400" />
                  <input
                    type="text"
                    value={pacienteQuery}
                    onChange={(e) => setPacienteQuery(e.target.value)}
                    placeholder="Buscar por nombre o DNI..."
                    className="w-full pl-9 pr-9 py-2 rounded-xl border border-[var(--border)] bg-[var(--background)] text-xs focus:outline-none focus:ring-2 focus:ring-blue-500/40"
                    autoFocus
                  />
                  {searchingPacientes && (
                    <Loader2 size={14} className="absolute right-3 top-1/2 -translate-y-1/2 animate-spin text-slate-400" />
                  )}
                </div>
                {pacienteResults.length > 0 && (
                  <div className="absolute z-20 w-full mt-1 max-h-48 overflow-y-auto rounded-xl border border-[var(--border)] bg-[var(--card)] shadow-xl divide-y divide-[var(--border)]">
                    {pacienteResults.map((p) => (
                      <button
                        key={p.id}
                        type="button"
                        onClick={() => {
                          setSelectedPaciente(p)
                          setPacienteResults([])
                        }}
                        className="w-full px-3 py-2 text-left hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors"
                      >
                        <div className="text-xs font-semibold text-[var(--foreground)]">{p.nombre}</div>
                        <div className="text-[11px] text-[var(--secondary)]">
                          DNI: {p.dni || 'Sin DNI'} {p.telefono ? `· ${p.telefono}` : ''}
                        </div>
                      </button>
                    ))}
                  </div>
                )}
              </>
            )}
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            {/* Tipo */}
            <div className="space-y-1.5">
              <label className="text-xs font-bold text-[var(--foreground)]">Tipo de pedido *</label>
              <select
                value={tipoId}
                onChange={(e) => setTipoId(e.target.value)}
                disabled={loadingCatalogs}
                className="w-full px-3 py-2 rounded-xl border border-[var(--border)] bg-[var(--background)] text-xs focus:outline-none focus:ring-2 focus:ring-blue-500/40"
              >
                {tipos.map((t) => (
                  <option key={t.id} value={t.id}>
                    {t.nombre}
                  </option>
                ))}
              </select>
            </div>

            {/* Médico */}
            <div className="space-y-1.5">
              <label className="text-xs font-bold text-[var(--foreground)]">Médico destinatario *</label>
              <select
                value={medicoId}
                onChange={(e) => setMedicoId(e.target.value)}
                disabled={loadingCatalogs}
                className="w-full px-3 py-2 rounded-xl border border-[var(--border)] bg-[var(--background)] text-xs focus:outline-none focus:ring-2 focus:ring-blue-500/40"
              >
                <option value="">Seleccionar médico...</option>
                {prestadores.map((m) => (
                  <option key={m.id} value={m.id}>
                    {m.nombre_apellido}
                  </option>
                ))}
              </select>
            </div>
          </div>

          {/* Detalle */}
          <div className="space-y-1.5">
            <label className="text-xs font-bold text-[var(--foreground)]">Detalle *</label>
            <textarea
              value={detalle}
              onChange={(e) => setDetalle(e.target.value)}
              rows={3}
              maxLength={1000}
              placeholder="Ej: Receta de lentes de lejos para obra social OSDE, paciente solicita envío por WhatsApp..."
              className="w-full px-3 py-2 rounded-xl border border-[var(--border)] bg-[var(--background)] text-xs focus:outline-none focus:ring-2 focus:ring-blue-500/40 resize-none"
            />
            <div className="text-[10px] text-[var(--secondary)] text-right">{detalle.length}/1000</div>
          </div>

          <div className="flex justify-end gap-2 pt-2 border-t border-[var(--border)]">
            <button
              type="button"
              onClick={resetAndClose}
              disabled={submitting}
              className="px-3.5 py-2 rounded-xl border border-[var(--border)] text-xs font-semibold text-[var(--secondary)] hover:bg-slate-100 dark:hover:bg-slate-800"
            >
              Cancelar
            </button>
            <button
              type="submit"
              disabled={submitting || loadingCatalogs}
              className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-blue-600 hover:bg-blue-700 text-white text-xs font-bold disabled:opacity-50"
            >
              {submitting && <Loader2 size={14} className="animate-spin" />}
              <span>Crear pedido</span>
            </button>
          </div>
        </form>
      </div>
    </div>
  )
}
