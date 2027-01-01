'use client'

import React, { useCallback, useEffect, useRef, useState } from 'react'
import {
  AlertTriangle,
  Calculator,
  CheckCircle2,
  ClipboardCheck,
  Clock,
  ExternalLink,
  Eye,
  FileSignature,
  History,
  Loader2,
  PhoneCall,
  RefreshCw,
  RotateCcw,
  Search,
  Send,
  Stethoscope,
  UserCheck,
  X,
  XCircle,
} from 'lucide-react'
import {
  AuditoriaEventoItem,
  pendientesMedicosApi,
  PedidoMedicoItem,
  PendienteLioItem,
  VistaPedidos,
} from '@/lib/pendientesMedicosApi'
import { buildCalculoLioUrl } from '@/lib/lioUtils'
import { useGlobalHceModal } from '@/context/GlobalHceModalContext'
import { BandejaFirmaMedicaContent } from '@/components/prescripciones/BandejaFirmaMedicaDrawer'

interface BandejaPendientesMedicosDrawerProps {
  isOpen: boolean
  initialTab?: 'pedidos' | 'firmas' | 'lio'
  initialVista?: VistaPedidos
  canVerPedidos: boolean
  canVerFirmas: boolean
  canCrear: boolean
  canResolver: boolean
  canReasignar: boolean
  canVerTodos: boolean
  pendientesMedicosCount?: number
  onClose: () => void
  onDataChanged: () => void
}

const ESTADO_BADGE: Record<string, string> = {
  pendiente: 'bg-blue-50 text-blue-700 border-blue-200 dark:bg-blue-950/40 dark:text-blue-300 dark:border-blue-800',
  observado: 'bg-amber-50 text-amber-700 border-amber-200 dark:bg-amber-950/40 dark:text-amber-300 dark:border-amber-800',
  pendiente_devolucion: 'bg-violet-50 text-violet-700 border-violet-200 dark:bg-violet-950/40 dark:text-violet-300 dark:border-violet-800',
  hecho: 'bg-emerald-50 text-emerald-700 border-emerald-200 dark:bg-emerald-950/40 dark:text-emerald-300 dark:border-emerald-800',
  cancelado: 'bg-slate-100 text-slate-600 border-slate-200 dark:bg-slate-800 dark:text-slate-300 dark:border-slate-700',
}

const ESTADO_LABEL: Record<string, string> = {
  pendiente: 'pendiente',
  observado: 'observado',
  pendiente_devolucion: 'pend. devolución',
  hecho: 'hecho',
  cancelado: 'cancelado',
}

const WA_BADGE: Record<string, string> = {
  no_aplica: '',
  pendiente: 'bg-sky-50 text-sky-700 border-sky-200 dark:bg-sky-950/40 dark:text-sky-300',
  enviado: 'bg-emerald-50 text-emerald-700 border-emerald-200 dark:bg-emerald-950/40 dark:text-emerald-300',
  fallido: 'bg-rose-50 text-rose-700 border-rose-200 dark:bg-rose-950/40 dark:text-rose-300',
  simulado_test: 'bg-violet-50 text-violet-700 border-violet-200 dark:bg-violet-950/40 dark:text-violet-300',
}

export default function BandejaPendientesMedicosDrawer({
  isOpen,
  initialTab = 'pedidos',
  initialVista,
  canVerPedidos,
  canVerFirmas,
  canCrear,
  canResolver,
  canReasignar,
  canVerTodos,
  pendientesMedicosCount = 0,
  onClose,
  onDataChanged,
}: BandejaPendientesMedicosDrawerProps) {
  const { openPatientHce } = useGlobalHceModal()

  const [activeTab, setActiveTab] = useState<'pedidos' | 'firmas' | 'lio'>(initialTab)
  const [vista, setVista] = useState<VistaPedidos>('mis_pendientes')
  const [lioVista, setLioVista] = useState<'mis_pendientes' | 'todos'>('mis_pendientes')
  const [lioQ, setLioQ] = useState('')
  const [debouncedLioQ, setDebouncedLioQ] = useState('')
  const [lioItems, setLioItems] = useState<PendienteLioItem[]>([])
  const [lioTotal, setLioTotal] = useState(0)
  const [lioPuedeVerTodos, setLioPuedeVerTodos] = useState(false)
  const [lioLoading, setLioLoading] = useState(false)
  const [lioError, setLioError] = useState<string | null>(null)
  const [estadoFiltro, setEstadoFiltro] = useState('')
  const [pacienteQ, setPacienteQ] = useState('')
  const [debouncedPacienteQ, setDebouncedPacienteQ] = useState('')
  const [soloDemorados, setSoloDemorados] = useState(false)

  const [items, setItems] = useState<PedidoMedicoItem[]>([])
  const [total, setTotal] = useState(0)
  const [hasMore, setHasMore] = useState(false)
  const [loading, setLoading] = useState(false)
  const [loadingMore, setLoadingMore] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [actionId, setActionId] = useState<string | null>(null)
  const requestSeqRef = useRef(0)

  const [motivoDialog, setMotivoDialog] = useState<{
    id: string
    accion:
      | 'observado'
      | 'cancelado'
      | 'reenviar'
      | 'devolver_a_medico'
      | 'intento_contacto'
    detalleActual: string
  } | null>(null)
  const [resolverDialog, setResolverDialog] = useState<PedidoMedicoItem | null>(null)
  const [requiereDevolucion, setRequiereDevolucion] = useState(false)
  const [enviarWaModal, setEnviarWaModal] = useState(false)
  const [resolverError, setResolverError] = useState<string | null>(null)
  const [comunicarDialog, setComunicarDialog] = useState<PedidoMedicoItem | null>(null)
  const [notaComunicacionText, setNotaComunicacionText] = useState('')
  const [enviarWaComunicar, setEnviarWaComunicar] = useState(false)
  const [comunicarError, setComunicarError] = useState<string | null>(null)
  const [motivoText, setMotivoText] = useState('')
  const [motivoError, setMotivoError] = useState<string | null>(null)
  const [notaResolucionText, setNotaResolucionText] = useState('')
  const [detalleCorregido, setDetalleCorregido] = useState('')

  const [reasignarDialog, setReasignarDialog] = useState<{ id: string; medicoActualId: string } | null>(null)
  const [nuevoMedicoId, setNuevoMedicoId] = useState('')
  const [reasignarError, setReasignarError] = useState<string | null>(null)
  const [prestadores, setPrestadores] = useState<{ id: string; nombre_apellido: string }[]>([])
  const [loadingPrestadores, setLoadingPrestadores] = useState(false)
  const [prestadoresError, setPrestadoresError] = useState<string | null>(null)

  const [auditoriaOpenId, setAuditoriaOpenId] = useState<string | null>(null)
  const [auditoriaItems, setAuditoriaItems] = useState<AuditoriaEventoItem[]>([])
  const [auditoriaError, setAuditoriaError] = useState<string | null>(null)
  const [loadingAuditoria, setLoadingAuditoria] = useState(false)
  const auditoriaOpenIdRef = useRef<string | null>(null)

  useEffect(() => {
    if (!isOpen) return
    if (initialTab === 'lio') {
      setActiveTab('lio')
    } else if (initialTab === 'firmas' && canVerFirmas) {
      setActiveTab('firmas')
    } else if (canVerPedidos) {
      setActiveTab('pedidos')
    } else if (canVerFirmas) {
      setActiveTab('firmas')
    } else {
      setActiveTab('lio')
    }

    if (initialVista) {
      setVista(initialVista)
    } else if (canVerTodos && (!canResolver || pendientesMedicosCount === 0)) {
      setVista('seguimiento_todos')
    } else if (!canResolver && canCrear) {
      setVista('observados')
    } else {
      setVista('mis_pendientes')
    }
  }, [isOpen, initialTab, initialVista, canVerPedidos, canVerFirmas, canVerTodos, canResolver, canCrear, pendientesMedicosCount])

  useEffect(() => {
    if (vista !== 'seguimiento_todos' && estadoFiltro !== '') {
      setEstadoFiltro('')
    }
  }, [vista, estadoFiltro])

  useEffect(() => {
    const timer = setTimeout(() => {
      setDebouncedPacienteQ(pacienteQ.trim())
    }, 300)
    return () => clearTimeout(timer)
  }, [pacienteQ])

  useEffect(() => {
    const timer = setTimeout(() => {
      setDebouncedLioQ(lioQ.trim())
    }, 300)
    return () => clearTimeout(timer)
  }, [lioQ])

  const cargarPendientesLio = useCallback(async () => {
    setLioLoading(true)
    setLioError(null)
    try {
      const res = await pendientesMedicosApi.listarPendientesLio({
        vista: lioVista,
        paciente_q: debouncedLioQ || undefined,
        limit: 50,
        offset: 0,
      })
      setLioItems(res.items || [])
      setLioTotal(res.total || 0)
      setLioPuedeVerTodos(Boolean(res.puede_ver_todos))
      if (res.vista === 'todos' || res.vista === 'mis_pendientes') {
        if (res.vista !== lioVista) setLioVista(res.vista)
      }
    } catch (err: any) {
      setLioError(err?.message || 'Error al cargar pendientes de cálculo de LIO.')
    } finally {
      setLioLoading(false)
    }
  }, [lioVista, debouncedLioQ])

  useEffect(() => {
    if (isOpen && activeTab === 'lio') {
      void cargarPendientesLio()
    }
  }, [isOpen, activeTab, cargarPendientesLio])

  const cargarPedidos = useCallback(
    async (options?: { append?: boolean }) => {
      if (!canVerPedidos) return
      const append = Boolean(options?.append)
      const seq = ++requestSeqRef.current
      const offset = append ? items.length : 0

      if (append) {
        setLoadingMore(true)
      } else {
        setLoading(true)
      }
      setError(null)

      try {
        const res = await pendientesMedicosApi.listarPedidos({
          vista,
          estado: vista === 'seguimiento_todos' && estadoFiltro ? estadoFiltro : undefined,
          paciente_q: debouncedPacienteQ || undefined,
          solo_demorados: soloDemorados,
          limit: 50,
          offset,
        })
        if (seq !== requestSeqRef.current) return
        const incoming = res.items || []
        const newTotal = res.total || 0
        setTotal(newTotal)
        if (append) {
          setItems((prev) => {
            const seen = new Set(prev.map((it) => it.id))
            const merged = [...prev, ...incoming.filter((it) => !seen.has(it.id))]
            setHasMore(merged.length < newTotal && incoming.length > 0)
            return merged
          })
        } else {
          setItems(incoming)
          setHasMore(incoming.length < newTotal && incoming.length > 0)
        }
      } catch (err: any) {
        if (seq !== requestSeqRef.current) return
        setError(err?.message || 'Error al cargar pedidos médicos.')
      } finally {
        if (seq === requestSeqRef.current) {
          setLoading(false)
          setLoadingMore(false)
        }
      }
    },
    [canVerPedidos, vista, estadoFiltro, debouncedPacienteQ, soloDemorados, items.length]
  )

  useEffect(() => {
    if (isOpen && activeTab === 'pedidos' && canVerPedidos) {
      void cargarPedidos({ append: false })
    }
  }, [isOpen, activeTab, canVerPedidos, vista, estadoFiltro, debouncedPacienteQ, soloDemorados])

  const cargarPrestadores = useCallback(async () => {
    setLoadingPrestadores(true)
    setPrestadoresError(null)
    try {
      const list = await pendientesMedicosApi.listarMedicosActivos()
      setPrestadores(list)
    } catch (err: any) {
      setPrestadores([])
      setPrestadoresError(err?.message || 'No se pudo cargar la lista de médicos.')
    } finally {
      setLoadingPrestadores(false)
    }
  }, [])

  useEffect(() => {
    if (isOpen && canReasignar && prestadores.length === 0 && !loadingPrestadores) {
      void cargarPrestadores()
    }
  }, [isOpen, canReasignar, prestadores.length, loadingPrestadores, cargarPrestadores])

  useEffect(() => {
    if (reasignarDialog && prestadores.length === 0 && !loadingPrestadores) {
      void cargarPrestadores()
    }
  }, [reasignarDialog, prestadores.length, loadingPrestadores, cargarPrestadores])

  const handleConfirmResolver = async () => {
    if (!resolverDialog) return
    setActionId(resolverDialog.id)
    setResolverError(null)
    const enviarWa =
      !requiereDevolucion &&
      Boolean(
        resolverDialog.tipo_permite_whatsapp &&
          resolverDialog.paciente_telefono &&
          enviarWaModal
      )
    try {
      await pendientesMedicosApi.actualizarEstado(resolverDialog.id, {
        estado: requiereDevolucion ? 'pendiente_devolucion' : 'hecho',
        nota_resolucion: notaResolucionText.trim() || undefined,
        enviar_whatsapp: enviarWa,
      })
      setResolverDialog(null)
      setNotaResolucionText('')
      setRequiereDevolucion(false)
      setEnviarWaModal(false)
      setResolverError(null)
      await cargarPedidos()
      onDataChanged()
    } catch (err: any) {
      setResolverError(err?.message || 'No se pudo completar el pedido.')
    } finally {
      setActionId(null)
    }
  }

  const handleConfirmComunicar = async () => {
    if (!comunicarDialog) return
    setActionId(comunicarDialog.id)
    setComunicarError(null)
    const enviarWa = Boolean(
      comunicarDialog.tipo_permite_whatsapp &&
        comunicarDialog.paciente_telefono &&
        enviarWaComunicar
    )
    try {
      await pendientesMedicosApi.actualizarEstado(comunicarDialog.id, {
        estado: 'hecho',
        nota_comunicacion: notaComunicacionText.trim() || undefined,
        enviar_whatsapp: enviarWa,
      })
      setComunicarDialog(null)
      setNotaComunicacionText('')
      setEnviarWaComunicar(false)
      setComunicarError(null)
      await cargarPedidos()
      onDataChanged()
    } catch (err: any) {
      setComunicarError(err?.message || 'No se pudo marcar como comunicado.')
    } finally {
      setActionId(null)
    }
  }

  const handleConfirmMotivoDialog = async () => {
    if (!motivoDialog) return
    setMotivoError(null)

    const { id, accion } = motivoDialog
    if (
      (accion === 'observado' || accion === 'cancelado' || accion === 'devolver_a_medico') &&
      motivoText.trim().length < 3
    ) {
      setMotivoError('Ingresá un motivo de al menos 3 caracteres.')
      return
    }

    setActionId(id)
    try {
      if (accion === 'intento_contacto') {
        await pendientesMedicosApi.registrarIntentoContacto(id, motivoText.trim() || undefined)
      } else if (accion === 'reenviar') {
        await pendientesMedicosApi.actualizarEstado(id, {
          estado: 'pendiente',
          motivo: motivoText.trim() || undefined,
          detalle_corregido: detalleCorregido.trim() || undefined,
        })
      } else if (accion === 'devolver_a_medico') {
        await pendientesMedicosApi.actualizarEstado(id, {
          estado: 'pendiente',
          motivo: motivoText.trim(),
        })
      } else {
        await pendientesMedicosApi.actualizarEstado(id, {
          estado: accion,
          motivo: motivoText.trim(),
        })
      }
      setMotivoDialog(null)
      setMotivoText('')
      setMotivoError(null)
      setDetalleCorregido('')
      await cargarPedidos({ append: false })
      onDataChanged()
    } catch (err: any) {
      setMotivoError(err?.message || 'Error actualizando el pedido.')
    } finally {
      setActionId(null)
    }
  }

  const handleConfirmReasignar = async () => {
    if (!reasignarDialog || !nuevoMedicoId) return
    setActionId(reasignarDialog.id)
    setReasignarError(null)
    try {
      await pendientesMedicosApi.reasignarPedido(reasignarDialog.id, {
        medico_asignado_id: nuevoMedicoId,
        motivo: motivoText.trim() || undefined,
      })
      setReasignarDialog(null)
      setNuevoMedicoId('')
      setMotivoText('')
      setReasignarError(null)
      await cargarPedidos({ append: false })
      onDataChanged()
    } catch (err: any) {
      setReasignarError(err?.message || 'Error al reasignar el pedido.')
    } finally {
      setActionId(null)
    }
  }

  const handleReintentarWa = async (item: PedidoMedicoItem) => {
    setActionId(item.id)
    setError(null)
    try {
      await pendientesMedicosApi.reintentarWhatsapp(item.id)
      await cargarPedidos({ append: false })
      onDataChanged()
    } catch (err: any) {
      setError(err?.message || 'No se pudo reintentar el envío de WhatsApp.')
    } finally {
      setActionId(null)
    }
  }

  const toggleAuditoria = async (pedidoId: string) => {
    if (auditoriaOpenId === pedidoId) {
      auditoriaOpenIdRef.current = null
      setAuditoriaOpenId(null)
      setAuditoriaError(null)
      return
    }
    auditoriaOpenIdRef.current = pedidoId
    setAuditoriaOpenId(pedidoId)
    setAuditoriaItems([])
    setAuditoriaError(null)
    setLoadingAuditoria(true)
    try {
      const res = await pendientesMedicosApi.getAuditoria(pedidoId)
      if (auditoriaOpenIdRef.current !== pedidoId) return
      setAuditoriaItems(res.items || [])
    } catch (err: any) {
      if (auditoriaOpenIdRef.current !== pedidoId) return
      setAuditoriaItems([])
      setAuditoriaError(err?.message || 'No se pudo cargar el historial.')
    } finally {
      if (auditoriaOpenIdRef.current === pedidoId) {
        setLoadingAuditoria(false)
      }
    }
  }

  if (!isOpen) return null

  return (
    <>
      <div className="fixed inset-0 z-50 flex justify-end bg-black/50 backdrop-blur-xs">
        <div className="w-full max-w-2xl bg-[var(--card)] h-full border-l border-[var(--border)] shadow-2xl flex flex-col">
          {/* Header + Tabs */}
          <div className="px-5 pt-4 pb-0 border-b border-[var(--border)]">
            <div className="flex items-center justify-between gap-3 pb-3">
              <div className="flex items-center gap-3 min-w-0">
                <div className="w-9 h-9 rounded-xl bg-blue-600/10 text-blue-600 flex items-center justify-center shrink-0">
                  <ClipboardCheck size={18} />
                </div>
                <div className="min-w-0">
                  <h2 className="text-sm font-bold text-[var(--foreground)] truncate">
                    Pendientes Administrativos y Firmas
                  </h2>
                  <p className="text-[11px] text-[var(--secondary)] truncate">
                    Gestión de pedidos médicos, devoluciones y firma electrónica Geclisa
                  </p>
                </div>
              </div>
              <button
                type="button"
                onClick={onClose}
                className="p-2 rounded-lg text-slate-400 hover:text-[var(--foreground)] hover:bg-slate-100 dark:hover:bg-slate-800"
                aria-label="Cerrar bandeja"
              >
                <X size={17} />
              </button>
            </div>

            <div className="flex items-center gap-1">
              {canVerPedidos && (
                <button
                  type="button"
                  onClick={() => setActiveTab('pedidos')}
                  className={`inline-flex items-center gap-1.5 px-3 py-2 text-xs font-bold border-b-2 transition-colors ${
                    activeTab === 'pedidos'
                      ? 'border-blue-600 text-blue-600'
                      : 'border-transparent text-[var(--secondary)] hover:text-[var(--foreground)]'
                  }`}
                >
                  <ClipboardCheck size={14} />
                  <span>Pedidos ({total})</span>
                </button>
              )}
              {canVerFirmas && (
                <button
                  type="button"
                  onClick={() => setActiveTab('firmas')}
                  className={`inline-flex items-center gap-1.5 px-3 py-2 text-xs font-bold border-b-2 transition-colors ${
                    activeTab === 'firmas'
                      ? 'border-blue-600 text-blue-600'
                      : 'border-transparent text-[var(--secondary)] hover:text-[var(--foreground)]'
                  }`}
                >
                  <FileSignature size={14} />
                  <span>Firmas Electrónicas</span>
                </button>
              )}
              <button
                type="button"
                onClick={() => setActiveTab('lio')}
                className={`inline-flex items-center gap-1.5 px-3 py-2 text-xs font-bold border-b-2 transition-colors ${
                  activeTab === 'lio'
                    ? 'border-cyan-600 text-cyan-600 dark:text-cyan-400'
                    : 'border-transparent text-[var(--secondary)] hover:text-[var(--foreground)]'
                }`}
              >
                <Calculator size={14} />
                <span>Cálculo de LIO{lioTotal > 0 ? ` (${lioTotal})` : ''}</span>
              </button>
            </div>
          </div>

          {/* Contenido */}
          {activeTab === 'lio' ? (
            <div className="flex-1 flex flex-col min-h-0">
              <div className="px-5 py-3 border-b border-[var(--border)] bg-slate-50/70 dark:bg-slate-900/40 space-y-2">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-1.5">
                    <button
                      type="button"
                      onClick={() => setLioVista('mis_pendientes')}
                      className={`px-2.5 py-1 rounded-lg text-[11px] font-bold border ${
                        lioVista === 'mis_pendientes'
                          ? 'bg-cyan-600 text-white border-cyan-600'
                          : 'border-[var(--border)] text-[var(--secondary)] hover:text-[var(--foreground)]'
                      }`}
                    >
                      Mis Pendientes
                    </button>
                    {lioPuedeVerTodos && (
                      <button
                        type="button"
                        onClick={() => setLioVista('todos')}
                        className={`px-2.5 py-1 rounded-lg text-[11px] font-bold border ${
                          lioVista === 'todos'
                            ? 'bg-slate-800 text-white border-slate-800 dark:bg-slate-200 dark:text-slate-900'
                            : 'border-[var(--border)] text-[var(--secondary)] hover:text-[var(--foreground)]'
                        }`}
                      >
                        Todos
                      </button>
                    )}
                  </div>
                  <button
                    type="button"
                    onClick={() => void cargarPendientesLio()}
                    disabled={lioLoading}
                    className="p-1.5 rounded-lg border border-[var(--border)] text-[var(--secondary)] hover:text-[var(--foreground)]"
                    title="Actualizar pendientes de LIO"
                  >
                    <RefreshCw size={14} className={lioLoading ? 'animate-spin' : ''} />
                  </button>
                </div>
                <div className="relative">
                  <Search size={13} className="absolute left-2.5 top-1/2 -translate-y-1/2 text-slate-400" />
                  <input
                    type="text"
                    value={lioQ}
                    onChange={(e) => setLioQ(e.target.value)}
                    placeholder="Buscar paciente, DNI, práctica o cirujano..."
                    className="w-full pl-8 pr-2 py-1.5 rounded-lg border border-[var(--border)] bg-[var(--card)] text-xs"
                  />
                </div>
              </div>

              {lioError && (
                <div className="mx-5 mt-3 p-2.5 rounded-xl bg-rose-50 dark:bg-rose-950/40 border border-rose-200 dark:border-rose-800 text-xs text-rose-700 dark:text-rose-300">
                  {lioError}
                </div>
              )}

              <div className="flex-1 overflow-y-auto p-5 space-y-2.5 panel-scroll">
                {lioLoading && lioItems.length === 0 ? (
                  <div className="flex items-center justify-center py-12 text-[var(--secondary)] text-xs gap-2">
                    <Loader2 size={16} className="animate-spin" />
                    <span>Cargando cálculos de LIO pendientes...</span>
                  </div>
                ) : lioItems.length === 0 ? (
                  <div className="text-center py-12 text-xs text-[var(--secondary)]">
                    No hay cálculos de LIO pendientes con los filtros actuales.
                  </div>
                ) : (
                  lioItems.map((it) => {
                    const href = buildCalculoLioUrl({
                      busqueda: it.paciente_dni || it.paciente_nombre || '',
                      turno_id: it.turno_id,
                      asesoria_id: it.asesoria_id,
                      ojo: it.ojo,
                    })
                    return (
                      <div
                        key={it.id_compuesto}
                        className="rounded-xl border border-[var(--border)] bg-[var(--background)] p-3.5 flex items-start justify-between gap-3"
                      >
                        <div className="min-w-0 space-y-1">
                          <div className="flex items-center gap-2 flex-wrap">
                            <span className="text-xs font-extrabold text-[var(--foreground)]">
                              {it.paciente_nombre}
                            </span>
                            {it.paciente_dni && (
                              <span className="text-[10px] text-[var(--secondary)] font-mono">
                                DNI {it.paciente_dni}
                              </span>
                            )}
                            <span className="px-1.5 py-0.5 rounded bg-cyan-500/15 text-cyan-700 dark:text-cyan-300 border border-cyan-500/30 text-[10px] font-black">
                              {it.ojo}
                            </span>
                            <span
                              className={`px-1.5 py-0.5 rounded text-[10px] font-bold uppercase border ${
                                it.estado_lio === 'borrador'
                                  ? 'bg-amber-500/15 text-amber-700 dark:text-amber-300 border-amber-500/30'
                                  : 'bg-rose-500/10 text-rose-700 dark:text-rose-300 border-rose-500/30'
                              }`}
                            >
                              {it.estado_lio === 'borrador' ? 'Borrador' : 'Pendiente'}
                            </span>
                          </div>
                          <div className="text-xs font-semibold text-[var(--foreground)] truncate">
                            {it.practica_nombre}
                          </div>
                          <div className="text-[10.5px] text-[var(--secondary)] flex items-center gap-2 flex-wrap">
                            <span>Cirujano: <b>{it.cirujano_nombre}</b></span>
                            <span>• {it.origen === 'turno' ? 'Turno Qx' : 'Asesoría sin turno'}</span>
                            {it.fecha_cirugia && <span>• Fecha: {it.fecha_cirugia}</span>}
                            {it.lente_comercial_propuesto && (
                              <span className="text-cyan-700 dark:text-cyan-300 font-semibold">
                                • {it.lente_comercial_propuesto}
                              </span>
                            )}
                          </div>
                        </div>

                        <a
                          href={href}
                          className="px-3 py-1.5 rounded-lg bg-cyan-600 hover:bg-cyan-700 text-white text-[11px] font-bold inline-flex items-center gap-1 shrink-0 transition"
                        >
                          <Eye size={12} />
                          Calcular
                          <ExternalLink size={10} className="opacity-80" />
                        </a>
                      </div>
                    )
                  })
                )}
              </div>
            </div>
          ) : activeTab === 'firmas' && canVerFirmas ? (
            <div className="flex-1 flex flex-col min-h-0">
              <BandejaFirmaMedicaContent
                isOpen={isOpen && activeTab === 'firmas'}
                onClose={onClose}
                onPendingCountChange={() => onDataChanged()}
              />
            </div>
          ) : (
            <div className="flex-1 flex flex-col min-h-0">
              {/* Filtros pedidos */}
              <div className="px-5 py-3 border-b border-[var(--border)] bg-slate-50/70 dark:bg-slate-900/40 space-y-2">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-1.5 flex-wrap">
                    <button
                      type="button"
                      onClick={() => setVista('mis_pendientes')}
                      className={`px-2.5 py-1 rounded-lg text-[11px] font-bold border ${
                        vista === 'mis_pendientes'
                          ? 'bg-blue-600 text-white border-blue-600'
                          : 'border-[var(--border)] text-[var(--secondary)] hover:text-[var(--foreground)]'
                      }`}
                    >
                      Mis Pendientes
                    </button>
                    {(canCrear || canVerTodos) && (
                      <>
                        <button
                          type="button"
                          onClick={() => setVista('observados')}
                          className={`px-2.5 py-1 rounded-lg text-[11px] font-bold border ${
                            vista === 'observados'
                              ? 'bg-amber-500 text-white border-amber-500'
                              : 'border-[var(--border)] text-[var(--secondary)] hover:text-[var(--foreground)]'
                          }`}
                        >
                          Observados
                        </button>
                        <button
                          type="button"
                          onClick={() => setVista('devoluciones')}
                          className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-[11px] font-bold border ${
                            vista === 'devoluciones'
                              ? 'bg-violet-600 text-white border-violet-600'
                              : 'border-[var(--border)] text-[var(--secondary)] hover:text-[var(--foreground)]'
                          }`}
                        >
                          <PhoneCall size={11} />
                          Devoluciones
                        </button>
                      </>
                    )}
                    {canVerTodos && (
                      <button
                        type="button"
                        onClick={() => setVista('seguimiento_todos')}
                        className={`px-2.5 py-1 rounded-lg text-[11px] font-bold border ${
                          vista === 'seguimiento_todos'
                            ? 'bg-slate-800 text-white border-slate-800 dark:bg-slate-200 dark:text-slate-900'
                            : 'border-[var(--border)] text-[var(--secondary)] hover:text-[var(--foreground)]'
                        }`}
                      >
                        Seguimiento
                      </button>
                    )}
                  </div>

                  <button
                    type="button"
                    onClick={() => void cargarPedidos()}
                    disabled={loading}
                    className="p-1.5 rounded-lg border border-[var(--border)] text-[var(--secondary)] hover:text-[var(--foreground)]"
                    title="Actualizar"
                  >
                    <RefreshCw size={14} className={loading ? 'animate-spin' : ''} />
                  </button>
                </div>

                <div className="flex flex-wrap items-center gap-2">
                  <div className="relative flex-1 min-w-[160px]">
                    <Search size={13} className="absolute left-2.5 top-1/2 -translate-y-1/2 text-slate-400" />
                    <input
                      type="text"
                      value={pacienteQ}
                      onChange={(e) => setPacienteQ(e.target.value)}
                      placeholder="Buscar paciente o DNI..."
                      className="w-full pl-8 pr-2 py-1.5 rounded-lg border border-[var(--border)] bg-[var(--card)] text-xs"
                    />
                  </div>
                  {vista === 'seguimiento_todos' && (
                    <select
                      value={estadoFiltro}
                      onChange={(e) => setEstadoFiltro(e.target.value)}
                      className="px-2.5 py-1.5 rounded-lg border border-[var(--border)] bg-[var(--card)] text-xs"
                    >
                      <option value="">Todos los estados</option>
                      <option value="pendiente">Pendiente</option>
                      <option value="observado">Observado</option>
                      <option value="pendiente_devolucion">Pendiente devolución</option>
                      <option value="hecho">Hecho</option>
                      <option value="cancelado">Cancelado</option>
                    </select>
                  )}
                  <label className="inline-flex items-center gap-1.5 text-[11px] font-semibold text-[var(--secondary)] cursor-pointer">
                    <input
                      type="checkbox"
                      checked={soloDemorados}
                      onChange={(e) => setSoloDemorados(e.target.checked)}
                      className="rounded"
                    />
                    Solo demorados
                  </label>
                </div>
              </div>

              {error && (
                <div className="mx-5 mt-3 p-2.5 rounded-xl bg-rose-50 dark:bg-rose-950/40 border border-rose-200 dark:border-rose-800 text-xs text-rose-700 dark:text-rose-300">
                  {error}
                </div>
              )}

              {/* Lista de pedidos */}
              <div className="flex-1 overflow-y-auto p-5 space-y-3 panel-scroll">
                {loading && items.length === 0 ? (
                  <div className="flex items-center justify-center py-12 text-[var(--secondary)] text-xs gap-2">
                    <Loader2 size={16} className="animate-spin" />
                    <span>Cargando pedidos...</span>
                  </div>
                ) : items.length === 0 ? (
                  <div className="text-center py-12 text-xs text-[var(--secondary)]">
                    No hay pedidos para mostrar con los filtros actuales.
                  </div>
                ) : (
                  items.map((item) => {
                    const busy = actionId === item.id
                    const canWaReintentar =
                      item.estado === 'hecho' &&
                      (item.wa_estado === 'fallido' || item.wa_estado === 'pendiente') &&
                      Boolean(item.wa_telefono_destino) &&
                      (canCrear || canResolver)
                    const intentos = item.intentos_contacto || 0

                    return (
                      <div
                        key={item.id}
                        className="rounded-xl border border-[var(--border)] bg-[var(--background)] p-3.5 space-y-2.5"
                      >
                        <div className="flex items-start justify-between gap-2">
                          <div className="min-w-0">
                            <div className="flex items-center gap-2 flex-wrap">
                              <button
                                type="button"
                                onClick={() => void openPatientHce(item.paciente_id, () => onDataChanged())}
                                className="text-xs font-extrabold text-blue-600 hover:underline inline-flex items-center gap-1"
                              >
                                <Stethoscope size={13} />
                                {item.paciente_nombre}
                              </button>
                              {item.paciente_dni && (
                                <span className="text-[10px] text-[var(--secondary)]">
                                  DNI {item.paciente_dni}
                                </span>
                              )}
                              {item.paciente_telefono && (
                                <a
                                  href={`tel:${item.paciente_telefono}`}
                                  className="inline-flex items-center gap-1 text-[10px] font-semibold text-violet-600 dark:text-violet-300 hover:underline"
                                  title="Llamar al paciente"
                                >
                                  <PhoneCall size={10} />
                                  {item.paciente_telefono}
                                </a>
                              )}
                            </div>
                            <div className="text-xs font-semibold text-[var(--foreground)] mt-0.5">
                              {item.tipo_nombre}
                            </div>
                          </div>

                          <div className="flex items-center gap-1.5 shrink-0 flex-wrap justify-end">
                            {item.es_demorado && (
                              <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-rose-100 dark:bg-rose-950/60 text-rose-700 dark:text-rose-300 text-[10px] font-bold">
                                <Clock size={10} />
                                +{item.dias_demora}d
                              </span>
                            )}
                            <span
                              className={`px-2 py-0.5 rounded-full border text-[10px] font-bold uppercase ${
                                ESTADO_BADGE[item.estado] || ''
                              }`}
                            >
                              {ESTADO_LABEL[item.estado] || item.estado}
                            </span>
                          </div>
                        </div>

                        <p className="text-xs text-[var(--foreground)] whitespace-pre-wrap">
                          {item.detalle}
                        </p>

                        {item.nota_resolucion && (
                          <div className="p-2.5 rounded-lg bg-violet-50 dark:bg-violet-950/30 border border-violet-200 dark:border-violet-800 text-[11px] text-violet-900 dark:text-violet-200 whitespace-pre-wrap break-words">
                            <strong>Nota del médico:</strong> {item.nota_resolucion}
                          </div>
                        )}

                        {item.nota_comunicacion && (
                          <div className="p-2.5 rounded-lg bg-emerald-50 dark:bg-emerald-950/30 border border-emerald-200 dark:border-emerald-800 text-[11px] text-emerald-900 dark:text-emerald-200 whitespace-pre-wrap break-words">
                            <strong>
                              Nota de recepción
                              {item.comunicado_por_nombre ? ` · ${item.comunicado_por_nombre}` : ''}:
                            </strong>{' '}
                            {item.nota_comunicacion}
                          </div>
                        )}

                        {intentos > 0 && item.estado === 'pendiente_devolucion' && (
                          <div className="p-2 rounded-lg bg-sky-50 dark:bg-sky-950/30 border border-sky-200 dark:border-sky-800 text-[11px] text-sky-900 dark:text-sky-200 flex items-center justify-between gap-2 flex-wrap">
                            <span>
                              <strong>{intentos} {intentos === 1 ? 'intento' : 'intentos'} de contacto</strong>
                              {item.ultimo_intento_contacto_nota ? ` — "${item.ultimo_intento_contacto_nota}"` : ''}
                            </span>
                            {item.ultimo_intento_contacto_at && (
                              <span className="text-[10px] opacity-80">
                                {new Date(item.ultimo_intento_contacto_at).toLocaleString('es-AR', {
                                  day: '2-digit',
                                  month: '2-digit',
                                  hour: '2-digit',
                                  minute: '2-digit',
                                })}
                              </span>
                            )}
                          </div>
                        )}

                        {item.motivo_observacion && item.estado === 'observado' && (
                          <div className="p-2 rounded-lg bg-amber-50 dark:bg-amber-950/30 border border-amber-200 dark:border-amber-800 text-[11px] text-amber-800 dark:text-amber-200">
                            <strong>Observación:</strong> {item.motivo_observacion}
                          </div>
                        )}

                        {item.motivo_cancelacion && item.estado === 'cancelado' && (
                          <div className="p-2 rounded-lg bg-slate-100 dark:bg-slate-800 text-[11px] text-[var(--secondary)]">
                            <strong>Motivo cancelación:</strong> {item.motivo_cancelacion}
                          </div>
                        )}

                        <div className="flex items-center justify-between gap-2 text-[10px] text-[var(--secondary)] flex-wrap">
                          <span>
                            Médico: <strong className="text-[var(--foreground)]">{item.medico_nombre}</strong>
                            {item.creado_por_nombre ? ` · Pedido por: ${item.creado_por_nombre}` : ''}
                          </span>
                          {item.wa_estado !== 'no_aplica' && (
                            <span className={`px-2 py-0.5 rounded-full border font-semibold ${WA_BADGE[item.wa_estado] || ''}`}>
                              WA: {item.wa_estado}
                            </span>
                          )}
                        </div>

                        {/* Acciones */}
                        <div className="pt-2 border-t border-[var(--border)] flex flex-wrap items-center justify-between gap-2">
                          <div className="flex flex-wrap items-center gap-1.5">
                            {/* Médico en estado pendiente */}
                            {item.estado === 'pendiente' && canResolver && (
                              <>
                                <button
                                  type="button"
                                  disabled={busy}
                                  onClick={() => {
                                    setNotaResolucionText(item.nota_resolucion || '')
                                    setRequiereDevolucion(false)
                                    setEnviarWaModal(false)
                                    setResolverError(null)
                                    setResolverDialog(item)
                                  }}
                                  className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white text-[11px] font-bold disabled:opacity-50"
                                >
                                  {busy ? <Loader2 size={12} className="animate-spin" /> : <CheckCircle2 size={12} />}
                                  Hecho
                                </button>
                                <button
                                  type="button"
                                  disabled={busy}
                                  onClick={() => {
                                    setMotivoDialog({ id: item.id, accion: 'observado', detalleActual: item.detalle })
                                    setMotivoText('')
                                    setMotivoError(null)
                                  }}
                                  className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-amber-500 hover:bg-amber-600 text-white text-[11px] font-bold disabled:opacity-50"
                                >
                                  <AlertTriangle size={12} />
                                  Observar
                                </button>
                              </>
                            )}

                            {/* Recepción en estado pendiente_devolucion */}
                            {item.estado === 'pendiente_devolucion' && (canCrear || canResolver) && (
                              <>
                                <button
                                  type="button"
                                  disabled={busy}
                                  onClick={() => {
                                    setNotaComunicacionText('')
                                    setEnviarWaComunicar(false)
                                    setComunicarError(null)
                                    setComunicarDialog(item)
                                  }}
                                  className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white text-[11px] font-bold disabled:opacity-50"
                                >
                                  {busy ? <Loader2 size={12} className="animate-spin" /> : <CheckCircle2 size={12} />}
                                  Marcar comunicado
                                </button>
                                <button
                                  type="button"
                                  disabled={busy}
                                  onClick={() => {
                                    setMotivoText('')
                                    setMotivoError(null)
                                    setMotivoDialog({
                                      id: item.id,
                                      accion: 'intento_contacto',
                                      detalleActual: item.detalle,
                                    })
                                  }}
                                  className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border border-sky-300 dark:border-sky-700 text-sky-700 dark:text-sky-300 hover:bg-sky-50 dark:hover:bg-sky-950/30 text-[11px] font-semibold disabled:opacity-50"
                                >
                                  <PhoneCall size={11} />
                                  Registrar intento
                                </button>
                                {canCrear && (
                                  <button
                                    type="button"
                                    disabled={busy}
                                    onClick={() => {
                                      setMotivoText('')
                                      setMotivoError(null)
                                      setMotivoDialog({
                                        id: item.id,
                                        accion: 'devolver_a_medico',
                                        detalleActual: item.detalle,
                                      })
                                    }}
                                    className="inline-flex items-center gap-1 px-2 py-1 rounded-lg border border-amber-300 dark:border-amber-700 text-amber-700 dark:text-amber-300 hover:bg-amber-50 dark:hover:bg-amber-950/30 text-[11px] font-semibold disabled:opacity-50"
                                  >
                                    <RotateCcw size={11} />
                                    Volver al médico
                                  </button>
                                )}
                              </>
                            )}

                            {/* Recepción en estado observado */}
                            {item.estado === 'observado' && canCrear && (
                              <button
                                type="button"
                                disabled={busy}
                                onClick={() => {
                                  setMotivoDialog({ id: item.id, accion: 'reenviar', detalleActual: item.detalle })
                                  setDetalleCorregido(item.detalle)
                                  setMotivoText('')
                                  setMotivoError(null)
                                }}
                                className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-blue-600 hover:bg-blue-700 text-white text-[11px] font-bold"
                              >
                                <RotateCcw size={12} />
                                Corregir y reenviar
                              </button>
                            )}

                            {(item.estado === 'pendiente' || item.estado === 'observado') && canReasignar && (
                              <button
                                type="button"
                                disabled={busy}
                                onClick={() => {
                                  setReasignarDialog({ id: item.id, medicoActualId: item.medico_asignado_id })
                                  setNuevoMedicoId('')
                                  setMotivoText('')
                                  setReasignarError(null)
                                }}
                                className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border border-[var(--border)] text-[var(--foreground)] hover:bg-slate-100 dark:hover:bg-slate-800 text-[11px] font-semibold"
                              >
                                <UserCheck size={12} />
                                Reasignar
                              </button>
                            )}

                            {(item.estado === 'pendiente' || item.estado === 'observado' || item.estado === 'pendiente_devolucion') &&
                              (canCrear || canResolver) && (
                                <button
                                  type="button"
                                  disabled={busy}
                                  onClick={() => {
                                    setMotivoDialog({ id: item.id, accion: 'cancelado', detalleActual: item.detalle })
                                    setMotivoText('')
                                    setMotivoError(null)
                                  }}
                                  className="inline-flex items-center gap-1 px-2 py-1 rounded-lg text-rose-600 hover:bg-rose-50 dark:hover:bg-rose-950/30 text-[11px] font-semibold"
                                >
                                  <XCircle size={12} />
                                  Cancelar
                                </button>
                              )}

                            {canWaReintentar && (
                              <button
                                type="button"
                                disabled={busy}
                                onClick={() => void handleReintentarWa(item)}
                                className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border border-rose-300 text-rose-700 hover:bg-rose-50 dark:hover:bg-rose-950/30 text-[11px] font-semibold"
                              >
                                <Send size={11} />
                                Reintentar WA
                              </button>
                            )}
                          </div>

                          <button
                            type="button"
                            onClick={() => void toggleAuditoria(item.id)}
                            className="inline-flex items-center gap-1 text-[11px] font-semibold text-[var(--secondary)] hover:text-[var(--foreground)]"
                          >
                            <History size={12} />
                            Historial
                          </button>
                        </div>

                        {auditoriaOpenId === item.id && (
                          <div className="pt-2 border-t border-dashed border-[var(--border)] space-y-1">
                            {loadingAuditoria ? (
                              <div className="text-[11px] text-[var(--secondary)]">Cargando historial...</div>
                            ) : auditoriaError ? (
                              <div className="text-[11px] text-rose-600 dark:text-rose-400">{auditoriaError}</div>
                            ) : auditoriaItems.length === 0 ? (
                              <div className="text-[11px] text-[var(--secondary)]">Sin eventos registrados.</div>
                            ) : (
                              auditoriaItems.map((ev) => (
                                <div key={ev.id} className="text-[10.5px] text-[var(--secondary)] flex items-start justify-between gap-2">
                                  <span>
                                    <strong className="text-[var(--foreground)]">{ev.evento}</strong>
                                    {ev.estado_anterior && ev.estado_nuevo ? ` (${ev.estado_anterior} → ${ev.estado_nuevo})` : ''}
                                    {ev.medico_nuevo_nombre && ev.evento === 'reasignado' ? ` → ${ev.medico_nuevo_nombre}` : ''}
                                    {ev.actor_nombre ? ` · ${ev.actor_nombre}` : ''}
                                    {ev.motivo ? ` — "${ev.motivo}"` : ''}
                                  </span>
                                  <span className="shrink-0">
                                    {new Date(ev.created_at).toLocaleString('es-AR', {
                                      day: '2-digit',
                                      month: '2-digit',
                                      hour: '2-digit',
                                      minute: '2-digit',
                                    })}
                                  </span>
                                </div>
                              ))
                            )}
                          </div>
                        )}
                      </div>
                    )
                  })
                )}

                {items.length > 0 && !loading && (
                  <div className="pt-2 flex flex-col items-center gap-2">
                    <span className="text-[11px] text-[var(--secondary)]">
                      Mostrando {items.length} de {total}
                    </span>
                    {hasMore && (
                      <button
                        type="button"
                        disabled={loadingMore}
                        onClick={() => void cargarPedidos({ append: true })}
                        className="inline-flex items-center gap-1.5 px-4 py-1.5 rounded-lg border border-[var(--border)] bg-[var(--card)] hover:bg-slate-100 dark:hover:bg-slate-800 text-xs font-semibold text-[var(--foreground)] disabled:opacity-50"
                      >
                        {loadingMore && <Loader2 size={13} className="animate-spin" />}
                        {loadingMore ? 'Cargando...' : 'Cargar más'}
                      </button>
                    )}
                  </div>
                )}
              </div>
            </div>
          )}
        </div>
      </div>

      {/* Sub-modal unificado de cierre clínico (Hecho / Derivar a recepción) */}
      {resolverDialog && (
        <div className="fixed inset-0 z-[60] flex items-center justify-center bg-black/50 p-4">
          <div className="w-full max-w-md bg-[var(--card)] border border-[var(--border)] rounded-2xl p-5 space-y-3 shadow-2xl">
            <div>
              <h3 className="text-sm font-bold text-[var(--foreground)]">Completar pedido</h3>
              <p className="text-[11px] text-[var(--secondary)] mt-0.5 truncate">
                {resolverDialog.paciente_nombre} · {resolverDialog.tipo_nombre}
              </p>
            </div>

            <div className="space-y-1">
              <label className="text-xs font-semibold text-[var(--foreground)]">
                Nota / observación para recepción (opcional)
              </label>
              <textarea
                value={notaResolucionText}
                onChange={(e) => setNotaResolucionText(e.target.value)}
                rows={3}
                maxLength={1000}
                placeholder="Ej: Llamar al paciente para coordinar control en 15 días..."
                className="w-full px-3 py-2 rounded-xl border border-[var(--border)] bg-[var(--background)] text-xs"
              />
            </div>

            <div className="space-y-2 pt-1">
              <label className="inline-flex items-start gap-2 text-xs font-medium text-[var(--foreground)] cursor-pointer">
                <input
                  type="checkbox"
                  checked={requiereDevolucion}
                  onChange={(e) => {
                    const checked = e.target.checked
                    setRequiereDevolucion(checked)
                    if (checked) setEnviarWaModal(false)
                  }}
                  className="mt-0.5 rounded"
                />
                <span>Requiere que recepción se comunique con el paciente</span>
              </label>

              {requiereDevolucion ? (
                <p className="text-[11px] text-violet-700 dark:text-violet-300 bg-violet-50 dark:bg-violet-950/30 border border-violet-200 dark:border-violet-800 rounded-lg px-2.5 py-2">
                  Esta tarea aparecerá en el contador <strong>Dev</strong> de recepción hasta que confirmen la comunicación.
                </p>
              ) : (
                resolverDialog.tipo_permite_whatsapp && (
                  <div className="space-y-1">
                    <label
                      className={`inline-flex items-center gap-2 text-xs font-medium ${
                        resolverDialog.paciente_telefono
                          ? 'text-[var(--foreground)] cursor-pointer'
                          : 'text-slate-400 cursor-not-allowed'
                      }`}
                    >
                      <input
                        type="checkbox"
                        disabled={!resolverDialog.paciente_telefono}
                        checked={Boolean(enviarWaModal && resolverDialog.paciente_telefono)}
                        onChange={(e) => setEnviarWaModal(e.target.checked)}
                        className="rounded"
                      />
                      <Send size={12} />
                      <span>Enviar aviso por WhatsApp al paciente</span>
                    </label>
                    {!resolverDialog.paciente_telefono && (
                      <p className="text-[11px] text-slate-400 pl-6">
                        Paciente sin teléfono registrado
                      </p>
                    )}
                  </div>
                )
              )}
            </div>

            {resolverError && (
              <div className="p-2.5 rounded-lg bg-rose-50 dark:bg-rose-950/40 border border-rose-200 dark:border-rose-800 text-[11px] text-rose-700 dark:text-rose-300">
                {resolverError}
              </div>
            )}

            <div className="flex justify-end gap-2 pt-2">
              <button
                type="button"
                disabled={actionId === resolverDialog.id}
                onClick={() => {
                  setResolverError(null)
                  setResolverDialog(null)
                }}
                className="px-3 py-1.5 rounded-lg border border-[var(--border)] text-xs font-semibold disabled:opacity-50"
              >
                Cancelar
              </button>
              <button
                type="button"
                disabled={actionId === resolverDialog.id}
                onClick={() => void handleConfirmResolver()}
                className={`inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg text-white text-xs font-bold disabled:opacity-50 ${
                  requiereDevolucion
                    ? 'bg-violet-600 hover:bg-violet-700'
                    : 'bg-emerald-600 hover:bg-emerald-700'
                }`}
              >
                {actionId === resolverDialog.id && <Loader2 size={12} className="animate-spin" />}
                {requiereDevolucion ? 'Derivar a recepción' : 'Confirmar Hecho'}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Sub-modal de cierre de devolución por recepción (Marcar comunicado) */}
      {comunicarDialog && (
        <div className="fixed inset-0 z-[60] flex items-center justify-center bg-black/50 p-4">
          <div className="w-full max-w-md bg-[var(--card)] border border-[var(--border)] rounded-2xl p-5 space-y-3 shadow-2xl">
            <div>
              <h3 className="text-sm font-bold text-[var(--foreground)]">Confirmar comunicación al paciente</h3>
              <p className="text-[11px] text-[var(--secondary)] mt-0.5 truncate">
                {comunicarDialog.paciente_nombre} · {comunicarDialog.tipo_nombre}
              </p>
            </div>

            {comunicarDialog.nota_resolucion && (
              <div className="p-2.5 rounded-lg bg-violet-50 dark:bg-violet-950/30 border border-violet-200 dark:border-violet-800 text-[11px] text-violet-900 dark:text-violet-200 whitespace-pre-wrap break-words">
                <strong>Nota del médico:</strong> {comunicarDialog.nota_resolucion}
              </div>
            )}

            <div className="space-y-1">
              <div className="flex items-center justify-between gap-2">
                <label className="text-xs font-semibold text-[var(--foreground)]">
                  Observación / estado de situación (opcional)
                </label>
                <span className="text-[10px] text-[var(--secondary)]">
                  {notaComunicacionText.length}/1000
                </span>
              </div>
              <textarea
                value={notaComunicacionText}
                onChange={(e) => setNotaComunicacionText(e.target.value)}
                rows={3}
                maxLength={1000}
                placeholder="Ej: Hablé con el paciente, pasa a retirar la receta mañana..."
                className="w-full px-3 py-2 rounded-xl border border-[var(--border)] bg-[var(--background)] text-xs"
              />
              <p className="text-[11px] text-[var(--secondary)]">
                Registro interno visible en Seguimiento (no se envía al paciente por WhatsApp).
              </p>
            </div>

            {comunicarDialog.tipo_permite_whatsapp && (
              <div className="space-y-1 pt-1">
                <label
                  className={`inline-flex items-center gap-2 text-xs font-medium ${
                    comunicarDialog.paciente_telefono
                      ? 'text-[var(--foreground)] cursor-pointer'
                      : 'text-slate-400 cursor-not-allowed'
                  }`}
                >
                  <input
                    type="checkbox"
                    disabled={!comunicarDialog.paciente_telefono}
                    checked={Boolean(enviarWaComunicar && comunicarDialog.paciente_telefono)}
                    onChange={(e) => setEnviarWaComunicar(e.target.checked)}
                    className="rounded"
                  />
                  <Send size={12} />
                  <span>Enviar aviso estándar por WhatsApp al paciente</span>
                </label>
                {!comunicarDialog.paciente_telefono && (
                  <p className="text-[11px] text-slate-400 pl-6">
                    Paciente sin teléfono registrado
                  </p>
                )}
              </div>
            )}

            {comunicarError && (
              <div className="p-2.5 rounded-lg bg-rose-50 dark:bg-rose-950/40 border border-rose-200 dark:border-rose-800 text-[11px] text-rose-700 dark:text-rose-300">
                {comunicarError}
              </div>
            )}

            <div className="flex justify-end gap-2 pt-2">
              <button
                type="button"
                disabled={actionId === comunicarDialog.id}
                onClick={() => {
                  setComunicarError(null)
                  setComunicarDialog(null)
                }}
                className="px-3 py-1.5 rounded-lg border border-[var(--border)] text-xs font-semibold disabled:opacity-50"
              >
                Cancelar
              </button>
              <button
                type="button"
                disabled={actionId === comunicarDialog.id}
                onClick={() => void handleConfirmComunicar()}
                className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-bold disabled:opacity-50"
              >
                {actionId === comunicarDialog.id && <Loader2 size={12} className="animate-spin" />}
                Confirmar comunicado
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Sub-modal motivo / intento de contacto */}
      {motivoDialog && (
        <div className="fixed inset-0 z-[60] flex items-center justify-center bg-black/50 p-4">
          <div className="w-full max-w-md bg-[var(--card)] border border-[var(--border)] rounded-2xl p-5 space-y-3 shadow-2xl">
            <h3 className="text-sm font-bold text-[var(--foreground)]">
              {motivoDialog.accion === 'observado'
                ? 'Observar pedido (devolver a recepción)'
                : motivoDialog.accion === 'cancelado'
                ? 'Cancelar pedido'
                : motivoDialog.accion === 'devolver_a_medico'
                ? 'Volver al médico'
                : motivoDialog.accion === 'intento_contacto'
                ? 'Registrar intento de contacto'
                : 'Corregir y reenviar pedido'}
            </h3>

            {motivoDialog.accion === 'reenviar' && (
              <div className="space-y-1">
                <label className="text-xs font-semibold text-[var(--foreground)]">Detalle corregido</label>
                <textarea
                  value={detalleCorregido}
                  onChange={(e) => setDetalleCorregido(e.target.value)}
                  rows={3}
                  maxLength={1000}
                  className="w-full px-3 py-2 rounded-xl border border-[var(--border)] bg-[var(--background)] text-xs"
                />
              </div>
            )}

            <div className="space-y-1">
              <label className="text-xs font-semibold text-[var(--foreground)]">
                {motivoDialog.accion === 'reenviar' || motivoDialog.accion === 'intento_contacto'
                  ? 'Nota breve (opcional)'
                  : 'Motivo obligatorio (3–280 caracteres)'}
              </label>
              <textarea
                value={motivoText}
                onChange={(e) => setMotivoText(e.target.value)}
                rows={2}
                maxLength={280}
                placeholder={
                  motivoDialog.accion === 'intento_contacto'
                    ? 'Ej: No atendió el teléfono, se deja pendiente...'
                    : motivoDialog.accion === 'devolver_a_medico'
                    ? 'Ej: Paciente consulta si debe suspender gotas antes del control...'
                    : undefined
                }
                className="w-full px-3 py-2 rounded-xl border border-[var(--border)] bg-[var(--background)] text-xs"
              />
            </div>

            {motivoError && (
              <div className="p-2.5 rounded-lg bg-rose-50 dark:bg-rose-950/40 border border-rose-200 dark:border-rose-800 text-[11px] text-rose-700 dark:text-rose-300">
                {motivoError}
              </div>
            )}

            <div className="flex justify-end gap-2 pt-2">
              <button
                type="button"
                disabled={actionId === motivoDialog.id}
                onClick={() => {
                  setMotivoError(null)
                  setMotivoDialog(null)
                }}
                className="px-3 py-1.5 rounded-lg border border-[var(--border)] text-xs font-semibold disabled:opacity-50"
              >
                Cerrar
              </button>
              <button
                type="button"
                disabled={actionId === motivoDialog.id}
                onClick={() => void handleConfirmMotivoDialog()}
                className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg bg-blue-600 text-white text-xs font-bold disabled:opacity-50"
              >
                {actionId === motivoDialog.id && <Loader2 size={12} className="animate-spin" />}
                Confirmar
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Sub-modal reasignar */}
      {reasignarDialog && (
        <div className="fixed inset-0 z-[60] flex items-center justify-center bg-black/50 p-4">
          <div className="w-full max-w-md bg-[var(--card)] border border-[var(--border)] rounded-2xl p-5 space-y-3 shadow-2xl">
            <h3 className="text-sm font-bold text-[var(--foreground)]">Reasignar pedido a otro médico</h3>
            <select
              value={nuevoMedicoId}
              disabled={loadingPrestadores}
              onChange={(e) => setNuevoMedicoId(e.target.value)}
              className="w-full px-3 py-2 rounded-xl border border-[var(--border)] bg-[var(--background)] text-xs disabled:opacity-60"
            >
              <option value="">
                {loadingPrestadores ? 'Cargando médicos...' : 'Seleccionar nuevo médico...'}
              </option>
              {prestadores
                .filter((p) => p.id !== reasignarDialog.medicoActualId)
                .map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.nombre_apellido}
                  </option>
                ))}
            </select>
            {prestadoresError && (
              <div className="flex items-center justify-between gap-2 text-[11px] text-rose-600 dark:text-rose-400">
                <span>{prestadoresError}</span>
                <button
                  type="button"
                  onClick={() => void cargarPrestadores()}
                  className="font-bold underline shrink-0"
                >
                  Reintentar
                </button>
              </div>
            )}
            <input
              type="text"
              value={motivoText}
              onChange={(e) => setMotivoText(e.target.value)}
              maxLength={280}
              placeholder="Motivo opcional..."
              className="w-full px-3 py-2 rounded-xl border border-[var(--border)] bg-[var(--background)] text-xs"
            />
            {reasignarError && (
              <div className="p-2.5 rounded-lg bg-rose-50 dark:bg-rose-950/40 border border-rose-200 dark:border-rose-800 text-[11px] text-rose-700 dark:text-rose-300">
                {reasignarError}
              </div>
            )}
            <div className="flex justify-end gap-2 pt-2">
              <button
                type="button"
                disabled={actionId === reasignarDialog.id}
                onClick={() => {
                  setReasignarError(null)
                  setReasignarDialog(null)
                }}
                className="px-3 py-1.5 rounded-lg border border-[var(--border)] text-xs font-semibold disabled:opacity-50"
              >
                Cerrar
              </button>
              <button
                type="button"
                disabled={!nuevoMedicoId || actionId === reasignarDialog.id}
                onClick={() => void handleConfirmReasignar()}
                className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg bg-blue-600 text-white text-xs font-bold disabled:opacity-50"
              >
                {actionId === reasignarDialog.id && <Loader2 size={12} className="animate-spin" />}
                Reasignar
              </button>
            </div>
          </div>
        </div>
      )}
    </>
  )
}
