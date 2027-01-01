'use client'

import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import {
  AlertTriangle,
  CheckCircle2,
  FileCheck2,
  FileDown,
  FileSignature,
  KeyRound,
  Loader2,
  RefreshCw,
  Send,
  ShieldAlert,
  Stethoscope,
  X,
} from 'lucide-react'
import {
  OrigenPrescripcion,
  PrescripcionElectronica,
  prescripcionesApi,
  SesionGeclisaEstado,
  TipoPrescripcion,
} from '@/lib/prescripcionesApi'
import ModalSesionGeclisa from './ModalSesionGeclisa'
import ModalEmitiendoPrescripcion, { useEmisionModal } from './ModalEmitiendoPrescripcion'

interface BandejaFirmaMedicaDrawerProps {
  isOpen: boolean
  onClose: () => void
  onPendingCountChange?: (count: number) => void
}

interface BatchItemResult {
  id: string
  titulo: string
  paciente: string
  status: 'emitida_electronica' | 'emitida_fallback_local' | 'error'
  message: string
  pdfAvailable: boolean
}

const TIPO_LABELS: Record<TipoPrescripcion, string> = {
  receta: 'Receta',
  indicacion: 'Indicación',
  certificado: 'Certificado',
  receta_anteojos: 'Anteojos',
  pedido_estudios: 'Estudios',
}

const ORIGEN_LABELS: Record<OrigenPrescripcion, string> = {
  asesoramiento: 'Asesoramiento',
  quirofano: 'Quirófano',
  historia_clinica: 'Historia Clínica',
}

export function BandejaFirmaMedicaContent({
  isOpen,
  onClose,
  onPendingCountChange,
}: BandejaFirmaMedicaDrawerProps) {
  const [items, setItems] = useState<PrescripcionElectronica[]>([])
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [soloMias, setSoloMias] = useState(true)
  const [origenFilter, setOrigenFilter] = useState<'todos' | OrigenPrescripcion>('todos')
  const [tipoFilter, setTipoFilter] = useState<'todos' | TipoPrescripcion>('todos')

  const [sesionEstado, setSesionEstado] = useState<SesionGeclisaEstado | null>(null)
  const [showSesionModal, setShowSesionModal] = useState(false)

  const [selectedIds, setSelectedIds] = useState<Record<string, boolean>>({})
  const [confirmedReassignIds, setConfirmedReassignIds] = useState<Record<string, boolean>>({})
  const [enviarWhatsapp, setEnviarWhatsapp] = useState(true)
  const [signingId, setSigningId] = useState<string | null>(null)

  const [batchProgress, setBatchProgress] = useState<{ current: number; total: number } | null>(null)
  const [batchResults, setBatchResults] = useState<BatchItemResult[]>([])
  const emisionModal = useEmisionModal()
  const inFlightRef = useRef(false)

  const cargarDatos = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const [bandejaRes, sesionRes] = await Promise.all([
        prescripcionesApi.bandejaFirma(soloMias),
        prescripcionesApi.getSesionEstado().catch(() => null),
      ])
      const fetched = bandejaRes.items || []
      setItems(fetched)
      if (sesionRes) setSesionEstado(sesionRes)
      if (soloMias && onPendingCountChange) {
        onPendingCountChange(fetched.length)
      }
    } catch (err: any) {
      setError(err?.message || 'Error al cargar la bandeja de firma médica.')
    } finally {
      setLoading(false)
    }
  }, [soloMias, onPendingCountChange])

  useEffect(() => {
    if (isOpen) {
      void cargarDatos()
    }
  }, [isOpen, cargarDatos])

  const filteredItems = useMemo(() => {
    return items.filter((item) => {
      if (origenFilter !== 'todos' && item.origen !== origenFilter) return false
      if (tipoFilter !== 'todos' && item.tipo !== tipoFilter) return false
      return true
    })
  }, [items, origenFilter, tipoFilter])

  const selectedItems = useMemo(
    () => filteredItems.filter((item) => selectedIds[item.id]),
    [filteredItems, selectedIds]
  )

  const toggleSelect = (id: string) => {
    setSelectedIds((prev) => ({ ...prev, [id]: !prev[id] }))
  }

  const toggleSelectAll = () => {
    if (filteredItems.length === 0) return
    const allSelected = filteredItems.every((i) => selectedIds[i.id])
    const next: Record<string, boolean> = { ...selectedIds }
    for (const item of filteredItems) {
      next[item.id] = !allSelected
    }
    setSelectedIds(next)
  }

  const handleSignSingle = async (item: PrescripcionElectronica) => {
    if (item.prestador_original_id && !confirmedReassignIds[item.id]) {
      setError('Este borrador fue reasignado desde otro profesional. Marcá la casilla de confirmación antes de firmarlo.')
      return
    }
    if (!sesionEstado?.activa) {
      setShowSesionModal(true)
      return
    }

    if (inFlightRef.current) return
    inFlightRef.current = true
    setSigningId(item.id)
    setError(null)
    emisionModal.startLoading()
    try {
      const res = await prescripcionesApi.firmarBorrador(item.id, {
        expected_version: item.version,
        enviar_whatsapp: enviarWhatsapp,
        confirmado_reasignacion: Boolean(confirmedReassignIds[item.id]),
      })
      const emitted = res.prescripcion
      emisionModal.showFromPrescripcionResult(res, {
        pdfId: emitted.estado !== 'error_emision' ? emitted.id : undefined,
      })
      setBatchResults((prev) => [
        {
          id: emitted.id,
          titulo: emitted.titulo_documento || TIPO_LABELS[emitted.tipo],
          paciente: item.pacientes?.nombre || item.pacientes?.nombre_completo || 'Paciente',
          status:
            emitted.estado === 'emitida_fallback_local'
              ? 'emitida_fallback_local'
              : 'emitida_electronica',
          message:
            emitted.estado === 'emitida_fallback_local'
              ? 'Emitida en modo fallback local (contingencia).'
              : 'Emitida oficialmente con firma digital Geclisa.',
          pdfAvailable: Boolean(emitted.pdf_storage_path || emitted.estado !== 'error_emision'),
        },
        ...prev,
      ])
      setSelectedIds((prev) => {
        const next = { ...prev }
        delete next[item.id]
        return next
      })
      await cargarDatos()
    } catch (err: any) {
      if (err?.status === 401) {
        emisionModal.close()
        setShowSesionModal(true)
        setError('Tu sesión Geclisa expiró o no está iniciada. Ingresá tus credenciales para firmar.')
      } else {
        emisionModal.showFromError(err)
        setError(err?.message || 'Error al firmar el borrador.')
      }
    } finally {
      inFlightRef.current = false
      setSigningId(null)
    }
  }

  const handleBatchSign = async () => {
    if (selectedItems.length === 0) return
    const pendingReassign = selectedItems.filter(
      (i) => i.prestador_original_id && !confirmedReassignIds[i.id]
    )
    if (pendingReassign.length > 0) {
      setError(
        `Hay ${pendingReassign.length} borrador(es) reasignado(s) sin confirmar. Confirmalos individualmente antes de firmar en lote.`
      )
      return
    }
    if (!sesionEstado?.activa) {
      setShowSesionModal(true)
      return
    }
    if (inFlightRef.current) return
    inFlightRef.current = true

    setError(null)
    setBatchResults([])
    setBatchProgress({ current: 0, total: selectedItems.length })
    emisionModal.startLoading({ current: 1, total: selectedItems.length })

    const results: BatchItemResult[] = []
    let abortedBy401 = false
    try {
      for (let idx = 0; idx < selectedItems.length; idx++) {
        const item = selectedItems[idx]
        setBatchProgress({ current: idx + 1, total: selectedItems.length })
        emisionModal.startLoading({ current: idx + 1, total: selectedItems.length })
        try {
          const res = await prescripcionesApi.firmarBorrador(item.id, {
            expected_version: item.version,
            enviar_whatsapp: enviarWhatsapp,
            confirmado_reasignacion: Boolean(confirmedReassignIds[item.id]),
          })
          const emitted = res.prescripcion
          results.push({
            id: emitted.id,
            titulo: emitted.titulo_documento || TIPO_LABELS[emitted.tipo],
            paciente: item.pacientes?.nombre || item.pacientes?.nombre_completo || 'Paciente',
            status:
              emitted.estado === 'emitida_fallback_local'
                ? 'emitida_fallback_local'
                : 'emitida_electronica',
            message:
              emitted.estado === 'emitida_fallback_local'
                ? 'Emitida en modo fallback local.'
                : 'Emitida oficialmente en Geclisa.',
            pdfAvailable: true,
          })
        } catch (err: any) {
          if (err?.status === 401) {
            abortedBy401 = true
            results.push({
              id: item.id,
              titulo: item.titulo_documento || TIPO_LABELS[item.tipo],
              paciente: item.pacientes?.nombre || item.pacientes?.nombre_completo || 'Paciente',
              status: 'error',
              message: 'Sesión Geclisa expirada. Reintentá tras iniciar sesión.',
              pdfAvailable: false,
            })
            emisionModal.close()
            setShowSesionModal(true)
            break
          }
          results.push({
            id: item.id,
            titulo: item.titulo_documento || TIPO_LABELS[item.tipo],
            paciente: item.pacientes?.nombre || item.pacientes?.nombre_completo || 'Paciente',
            status: 'error',
            message: err?.message || 'Error al emitir.',
            pdfAvailable: false,
          })
        }
      }

      setBatchResults(results)
      setBatchProgress(null)
      setSelectedIds({})
      await cargarDatos()

      if (!abortedBy401) {
        const okCount = results.filter((r) => r.status === 'emitida_electronica').length
        const fbCount = results.filter((r) => r.status === 'emitida_fallback_local').length
        const errCount = results.filter((r) => r.status === 'error').length
        if (errCount === results.length && errCount > 0) {
          emisionModal.showResult({
            variant: 'error',
            title: 'No se pudo firmar el lote',
            message: `Fallaron los ${errCount} pedido(s). Revisá el detalle en la bandeja.`,
          })
        } else if (fbCount > 0 || errCount > 0) {
          emisionModal.showResult({
            variant: 'warning',
            title: 'Lote procesado con observaciones',
            message: `${okCount} emitida(s) electrónicamente, ${fbCount} en respaldo local y ${errCount} con error. Revisá el detalle en la bandeja.`,
          })
        } else {
          emisionModal.showResult({
            variant: 'success',
            title: 'Lote emitido correctamente',
            message: `Se emitieron ${okCount} pedido(s) electrónico(s) correctamente.`,
          })
        }
      }
    } finally {
      inFlightRef.current = false
    }
  }

  if (!isOpen) return null

  return (
    <>
      <div className="fixed inset-0 z-50 flex justify-end bg-black/50 backdrop-blur-xs">
        <div className="w-full max-w-2xl bg-[var(--card)] h-full border-l border-[var(--border)] shadow-2xl flex flex-col">
          {/* Header */}
          <div className="px-5 py-4 border-b border-[var(--border)] flex items-center justify-between gap-3">
            <div className="flex items-center gap-3 min-w-0">
              <div className="w-9 h-9 rounded-xl bg-blue-600/10 text-blue-600 flex items-center justify-center shrink-0">
                <FileSignature size={18} />
              </div>
              <div className="min-w-0">
                <h2 className="text-sm font-bold text-[var(--foreground)] truncate">
                  Bandeja de Firma Médica
                </h2>
                <p className="text-[11px] text-[var(--secondary)] truncate">
                  Borradores delegados de Asesoramiento y Quirófano pendientes de firma Geclisa
                </p>
              </div>
            </div>
            <div className="flex items-center gap-2 shrink-0">
              <button
                type="button"
                onClick={() => void cargarDatos()}
                disabled={loading || batchProgress !== null}
                className="p-2 rounded-lg border border-[var(--border)] text-[var(--secondary)] hover:text-[var(--foreground)] hover:bg-slate-100 dark:hover:bg-slate-800"
                title="Actualizar bandeja"
              >
                <RefreshCw size={15} className={loading ? 'animate-spin' : ''} />
              </button>
              <button
                type="button"
                onClick={onClose}
                className="p-2 rounded-lg text-slate-400 hover:text-[var(--foreground)] hover:bg-slate-100 dark:hover:bg-slate-800"
                aria-label="Cerrar bandeja"
              >
                <X size={17} />
              </button>
            </div>
          </div>

          {/* Barra Sesión Geclisa + Filtros */}
          <div className="px-5 py-3 border-b border-[var(--border)] bg-slate-50/70 dark:bg-slate-900/40 space-y-2.5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2 text-xs">
                <span
                  className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full font-semibold border ${
                    sesionEstado?.activa
                      ? 'bg-emerald-50 text-emerald-700 border-emerald-200 dark:bg-emerald-950/40 dark:text-emerald-300 dark:border-emerald-800'
                      : 'bg-amber-50 text-amber-700 border-amber-200 dark:bg-amber-950/40 dark:text-amber-300 dark:border-amber-800'
                  }`}
                >
                  <KeyRound size={12} />
                  {sesionEstado?.activa
                    ? `Geclisa activo: @${sesionEstado.geclisa_username}`
                    : 'Sesión Geclisa inactiva'}
                </span>
                <button
                  type="button"
                  onClick={() => setShowSesionModal(true)}
                  className="text-[11px] font-semibold text-blue-600 hover:underline"
                >
                  {sesionEstado?.activa ? 'Gestionar sesión' : 'Iniciar sesión Geclisa'}
                </button>
              </div>

              <label className="inline-flex items-center gap-1.5 text-xs text-[var(--foreground)] cursor-pointer select-none">
                <input
                  type="checkbox"
                  checked={enviarWhatsapp}
                  onChange={(e) => setEnviarWhatsapp(e.target.checked)}
                  className="rounded border-slate-300 text-blue-600 focus:ring-blue-500"
                />
                <Send size={12} className="text-emerald-600" />
                Enviar WhatsApp al firmar
              </label>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <div className="inline-flex rounded-lg border border-[var(--border)] bg-[var(--card)] p-0.5 text-[11px] font-semibold">
                <button
                  type="button"
                  onClick={() => setSoloMias(true)}
                  className={`px-2.5 py-1 rounded-md transition-colors ${
                    soloMias ? 'bg-blue-600 text-white' : 'text-[var(--secondary)] hover:text-[var(--foreground)]'
                  }`}
                >
                  Asignados a mí
                </button>
                <button
                  type="button"
                  onClick={() => setSoloMias(false)}
                  className={`px-2.5 py-1 rounded-md transition-colors ${
                    !soloMias ? 'bg-blue-600 text-white' : 'text-[var(--secondary)] hover:text-[var(--foreground)]'
                  }`}
                >
                  Todos pendientes
                </button>
              </div>

              <select
                value={origenFilter}
                onChange={(e) => setOrigenFilter(e.target.value as any)}
                className="text-xs px-2.5 py-1.5 rounded-lg border border-[var(--border)] bg-[var(--card)] text-[var(--foreground)]"
              >
                <option value="todos">Todos los orígenes</option>
                <option value="asesoramiento">Asesoramiento</option>
                <option value="quirofano">Quirófano</option>
                <option value="historia_clinica">Historia Clínica</option>
              </select>

              <select
                value={tipoFilter}
                onChange={(e) => setTipoFilter(e.target.value as any)}
                className="text-xs px-2.5 py-1.5 rounded-lg border border-[var(--border)] bg-[var(--card)] text-[var(--foreground)]"
              >
                <option value="todos">Todos los tipos</option>
                <option value="receta">Recetas</option>
                <option value="indicacion">Indicaciones</option>
                <option value="certificado">Certificados</option>
                <option value="receta_anteojos">Anteojos</option>
                <option value="pedido_estudios">Pedidos de Estudios</option>
              </select>
            </div>
          </div>

          {/* Feedback / Error / Progreso Lote */}
          <div className="px-5 pt-3 space-y-2">
            {error && (
              <div className="p-2.5 rounded-xl bg-red-50 dark:bg-red-950/30 border border-red-200 dark:border-red-800 text-xs text-red-700 dark:text-red-300 flex items-start gap-2">
                <ShieldAlert size={15} className="shrink-0 mt-0.5" />
                <span>{error}</span>
              </div>
            )}

            {batchProgress && (
              <div className="p-2.5 rounded-xl bg-blue-50 dark:bg-blue-950/30 border border-blue-200 dark:border-blue-800 text-xs text-blue-700 dark:text-blue-300 flex items-center gap-2 font-semibold">
                <Loader2 size={14} className="animate-spin shrink-0" />
                <span>
                  Firmando documento {batchProgress.current} de {batchProgress.total}...
                </span>
              </div>
            )}

            {batchResults.length > 0 && (
              <div className="p-3 rounded-xl bg-slate-50 dark:bg-slate-900/50 border border-[var(--border)] space-y-1.5 max-h-40 overflow-y-auto">
                <div className="flex items-center justify-between text-[11px] font-bold text-[var(--foreground)]">
                  <span>Resultados recientes ({batchResults.length})</span>
                  <button
                    type="button"
                    onClick={() => setBatchResults([])}
                    className="text-[10px] text-[var(--secondary)] hover:underline"
                  >
                    Limpiar
                  </button>
                </div>
                {batchResults.map((res, idx) => (
                  <div
                    key={`${res.id}-${idx}`}
                    className="flex items-center justify-between gap-2 text-[11px] py-1 border-t border-[var(--border)] first:border-t-0"
                  >
                    <div className="min-w-0">
                      <span className="font-semibold text-[var(--foreground)]">
                        {res.paciente} — {res.titulo}:
                      </span>{' '}
                      <span
                        className={
                          res.status === 'error'
                            ? 'text-red-600 dark:text-red-400'
                            : res.status === 'emitida_fallback_local'
                              ? 'text-amber-600 dark:text-amber-400'
                              : 'text-emerald-600 dark:text-emerald-400'
                        }
                      >
                        {res.message}
                      </span>
                    </div>
                    {res.pdfAvailable && (
                      <button
                        type="button"
                        onClick={() => void prescripcionesApi.abrirPdf(res.id)}
                        className="inline-flex items-center gap-1 px-2 py-0.5 rounded-md bg-blue-600/10 text-blue-600 font-semibold hover:bg-blue-600/20 shrink-0"
                      >
                        <FileDown size={11} />
                        PDF
                      </button>
                    )}
                  </div>
                ))}
              </div>
            )}
          </div>

          {/* Lista de borradores */}
          <div className="flex-1 overflow-y-auto p-5 space-y-3">
            {loading && items.length === 0 ? (
              <div className="py-12 flex flex-col items-center justify-center text-xs text-[var(--secondary)] gap-2">
                <Loader2 size={22} className="animate-spin text-blue-600" />
                <span>Cargando borradores pendientes...</span>
              </div>
            ) : filteredItems.length === 0 ? (
              <div className="py-12 flex flex-col items-center justify-center text-center border border-dashed border-[var(--border)] rounded-2xl p-6">
                <CheckCircle2 size={28} className="text-emerald-500 mb-2" />
                <p className="text-sm font-bold text-[var(--foreground)]">
                  Sin borradores pendientes
                </p>
                <p className="text-xs text-[var(--secondary)] mt-1">
                  {soloMias
                    ? 'No tenés prescripciones delegadas pendientes de firma.'
                    : 'No hay prescripciones pendientes de firma con los filtros actuales.'}
                </p>
              </div>
            ) : (
              filteredItems.map((item) => {
                const isReassigned = Boolean(item.prestador_original_id)
                const isSigningThis = signingId === item.id
                return (
                  <div
                    key={item.id}
                    className="rounded-2xl border border-[var(--border)] bg-[var(--card)] p-4 space-y-2.5 hover:border-blue-400/50 transition-colors"
                  >
                    <div className="flex items-start justify-between gap-3">
                      <label className="flex items-start gap-2.5 min-w-0 cursor-pointer">
                        <input
                          type="checkbox"
                          checked={Boolean(selectedIds[item.id])}
                          onChange={() => toggleSelect(item.id)}
                          disabled={batchProgress !== null}
                          className="mt-1 rounded border-slate-300 text-blue-600 focus:ring-blue-500"
                        />
                        <div className="min-w-0">
                          <div className="flex flex-wrap items-center gap-1.5">
                            <span className="text-xs font-bold text-[var(--foreground)]">
                              {item.pacientes?.nombre || item.pacientes?.nombre_completo || 'Paciente'}
                            </span>
                            {item.pacientes?.dni && (
                              <span className="text-[11px] text-[var(--secondary)]">
                                DNI {item.pacientes.dni}
                              </span>
                            )}
                            <span className="px-2 py-0.5 rounded-full text-[10px] font-bold bg-blue-50 text-blue-700 dark:bg-blue-950/40 dark:text-blue-300">
                              {TIPO_LABELS[item.tipo]}
                            </span>
                            <span className="px-2 py-0.5 rounded-full text-[10px] font-semibold bg-slate-100 text-slate-700 dark:bg-slate-800 dark:text-slate-300">
                              {ORIGEN_LABELS[item.origen]}
                            </span>
                          </div>
                          <p className="text-xs font-semibold text-blue-600 dark:text-blue-400 mt-0.5">
                            {item.titulo_documento || TIPO_LABELS[item.tipo]}
                          </p>
                        </div>
                      </label>

                      <div className="flex items-center gap-1.5 shrink-0">
                        <button
                          type="button"
                          onClick={() => void prescripcionesApi.abrirPreviewBorrador(item.id)}
                          disabled={batchProgress !== null}
                          className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-xl border border-[var(--border)] text-[var(--foreground)] text-xs font-semibold hover:bg-slate-100 dark:hover:bg-slate-800 disabled:opacity-50"
                          title="Vista previa PDF marcada como BORRADOR"
                        >
                          <FileDown size={13} />
                          Borrador
                        </button>
                        <button
                          type="button"
                          onClick={() => void handleSignSingle(item)}
                          disabled={isSigningThis || batchProgress !== null}
                          className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-blue-600 text-white text-xs font-bold hover:bg-blue-700 disabled:opacity-50"
                        >
                          {isSigningThis ? (
                            <Loader2 size={13} className="animate-spin" />
                          ) : (
                            <FileCheck2 size={13} />
                          )}
                          Firmar y Emitir
                        </button>
                      </div>
                    </div>

                    <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-[11px] text-[var(--secondary)]">
                      <span className="inline-flex items-center gap-1">
                        <Stethoscope size={12} />
                        Médico asignado: <strong>{item.prestadores?.nombre_apellido || 'Sin asignar'}</strong>
                      </span>
                      {item.os_plan && (
                        <span>
                          Cobertura: <strong>{item.os_plan}</strong>
                        </span>
                      )}
                      {item.diagnostico && (
                        <span>
                          Dx: <strong>{item.diagnostico}</strong>
                        </span>
                      )}
                    </div>

                    {item.tipo === 'receta' && item.detalle_medicamentos_json?.length > 0 && (
                      <div className="text-[11px] bg-slate-50 dark:bg-slate-900/50 rounded-xl p-2.5 space-y-1 border border-[var(--border)]">
                        {item.detalle_medicamentos_json.map((med, i) => (
                          <div key={i} className="text-[var(--foreground)]">
                            • <strong>{med.generico}</strong> ({med.presentacion}) × {med.cant} —{' '}
                            <span className="text-[var(--secondary)]">
                              {med.dosis} / {med.frecuencia}
                            </span>
                          </div>
                        ))}
                      </div>
                    )}

                    {item.texto_indicacion && (
                      <p className="text-[11px] text-[var(--secondary)] bg-slate-50 dark:bg-slate-900/50 rounded-xl p-2.5 border border-[var(--border)] whitespace-pre-line line-clamp-3">
                        {item.texto_indicacion}
                      </p>
                    )}

                    {isReassigned && (
                      <div className="p-2.5 rounded-xl bg-amber-50 dark:bg-amber-950/30 border border-amber-200 dark:border-amber-800 space-y-1.5">
                        <div className="flex items-center gap-1.5 text-[11px] font-bold text-amber-800 dark:text-amber-300">
                          <AlertTriangle size={13} />
                          Borrador reasignado desde otro profesional
                        </div>
                        <label className="flex items-center gap-2 text-[11px] text-amber-900 dark:text-amber-200 cursor-pointer">
                          <input
                            type="checkbox"
                            checked={Boolean(confirmedReassignIds[item.id])}
                            onChange={(e) =>
                              setConfirmedReassignIds((prev) => ({
                                ...prev,
                                [item.id]: e.target.checked,
                              }))
                            }
                            className="rounded border-amber-400 text-amber-600 focus:ring-amber-500"
                          />
                          Confirmo revisar y asumir responsabilidad médica por este borrador reasignado
                        </label>
                      </div>
                    )}
                  </div>
                )
              })
            )}
          </div>

          {/* Footer acciones por lote */}
          <div className="px-5 py-3.5 border-t border-[var(--border)] bg-[var(--card)] flex items-center justify-between gap-3">
            <button
              type="button"
              onClick={toggleSelectAll}
              disabled={filteredItems.length === 0 || batchProgress !== null}
              className="text-xs font-semibold text-[var(--secondary)] hover:text-[var(--foreground)] disabled:opacity-40"
            >
              {filteredItems.length > 0 && filteredItems.every((i) => selectedIds[i.id])
                ? 'Deseleccionar todos'
                : `Seleccionar todos (${filteredItems.length})`}
            </button>

            <button
              type="button"
              onClick={() => void handleBatchSign()}
              disabled={selectedItems.length === 0 || batchProgress !== null}
              className="inline-flex items-center gap-2 px-4 py-2 rounded-xl bg-emerald-600 text-white text-xs font-bold hover:bg-emerald-700 disabled:opacity-50"
            >
              {batchProgress ? <Loader2 size={14} className="animate-spin" /> : <FileSignature size={14} />}
              Firmar seleccionados ({selectedItems.length})
            </button>
          </div>
        </div>
      </div>

      <ModalSesionGeclisa
        isOpen={showSesionModal}
        onClose={() => setShowSesionModal(false)}
        sesionEstado={sesionEstado}
        onSesionActualizada={(nuevo) => setSesionEstado(nuevo)}
      />

      <ModalEmitiendoPrescripcion state={emisionModal.state} onClose={emisionModal.close} />
    </>
  )
}

export default function BandejaFirmaMedicaDrawer(props: BandejaFirmaMedicaDrawerProps) {
  return <BandejaFirmaMedicaContent {...props} />
}
