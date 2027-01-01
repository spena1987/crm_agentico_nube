'use client'

import React, { useRef, useState } from 'react'
import {
  AlertTriangle,
  Ban,
  Check,
  CheckCircle2,
  Clock,
  Copy,
  ExternalLink,
  FileText,
  RefreshCw,
  Send,
  XCircle,
} from 'lucide-react'
import { prescripcionesApi, PrescripcionElectronica, TipoPrescripcion } from '@/lib/prescripcionesApi'
import ModalEmitiendoPrescripcion, { useEmisionModal } from './ModalEmitiendoPrescripcion'

interface HistorialPrescripcionesPacienteProps {
  prescripciones: PrescripcionElectronica[]
  legacyIndicaciones?: any[]
  legacyRecetas?: any[]
  soloTipos?: TipoPrescripcion[]
  onUpdated: () => void
  onSolicitarLoginGeclisa: () => void
}

const TIPO_LABEL: Record<TipoPrescripcion, string> = {
  receta: 'Receta',
  indicacion: 'Indicación',
  certificado: 'Certificado',
  receta_anteojos: 'Anteojos',
  pedido_estudios: 'Orden de Estudios',
}

const ESTADO_BADGE: Record<string, { label: string; cls: string }> = {
  borrador_pendiente: { label: 'Pendiente Firma', cls: 'bg-amber-100 text-amber-800 border-amber-200' },
  emitida_electronica: { label: 'Emitida Electrónica', cls: 'bg-emerald-100 text-emerald-800 border-emerald-200' },
  emitida_fallback_local: { label: 'Sin Validez Electrónica (Fallback)', cls: 'bg-orange-100 text-orange-900 border-orange-200' },
  error_emision: { label: 'Error / Reconciliar', cls: 'bg-red-100 text-red-800 border-red-200' },
  anulada: { label: 'Anulada', cls: 'bg-slate-200 text-slate-600 border-slate-300 line-through' },
}

export default function HistorialPrescripcionesPaciente({
  prescripciones,
  legacyIndicaciones = [],
  legacyRecetas = [],
  soloTipos,
  onUpdated,
  onSolicitarLoginGeclisa,
}: HistorialPrescripcionesPacienteProps) {
  const [busyId, setBusyId] = useState<string | null>(null)
  const [copiedId, setCopiedId] = useState<string | null>(null)
  const [msg, setMsg] = useState<string | null>(null)
  const emisionModal = useEmisionModal()
  const inFlightRef = useRef(false)

  const handleCopyLink = async (p: PrescripcionElectronica) => {
    const url = p.link_electronico || ''
    if (!url) return
    try {
      await navigator.clipboard.writeText(url)
      setCopiedId(p.id)
      setMsg(`Link electrónico copiado: ${url}`)
      setTimeout(() => setCopiedId((prev) => (prev === p.id ? null : prev)), 2500)
    } catch {
      window.prompt('Copiá el link electrónico:', url)
    }
  }

  const filtradas = soloTipos
    ? prescripciones.filter((p) => soloTipos.includes(p.tipo))
    : prescripciones

  const handleOpenPdf = async (id: string) => {
    setBusyId(id)
    setMsg(null)
    try {
      await prescripcionesApi.abrirPdf(id)
    } catch (err: any) {
      setMsg(err?.message || 'Error abriendo PDF.')
    } finally {
      setBusyId(null)
    }
  }

  const handleEnviarWa = async (p: PrescripcionElectronica) => {
    const tel = p.pacientes?.telefono || ''
    const confirmado = window.prompt('Confirmar número de WhatsApp del paciente:', tel)
    if (confirmado === null) return
    setBusyId(p.id)
    setMsg(null)
    try {
      const res = await prescripcionesApi.enviarWhatsapp(p.id, confirmado)
      if (!res?.success) {
        setMsg(res?.error || 'No se pudo enviar por WhatsApp.')
      } else {
        setMsg('Documento enviado por WhatsApp.')
      }
      onUpdated()
    } catch (err: any) {
      setMsg(err?.message || 'Error al enviar WhatsApp.')
    } finally {
      setBusyId(null)
    }
  }

  const handleAnular = (p: PrescripcionElectronica) => {
    const label = TIPO_LABEL[p.tipo] || 'pedido médico'
    const fechaTxt = p.created_at ? new Date(p.created_at).toLocaleDateString('es-AR') : ''
    const firstMed = p.detalle_medicamentos_json?.[0]?.generico
    const snippet = firstMed || (p.texto_indicacion || '').slice(0, 60)
    const summaryParts = [
      p.titulo_documento || label,
      fechaTxt,
      snippet,
    ].filter(Boolean)
    emisionModal.iniciarAnulacion(
      {
        id: p.id,
        version: p.version,
        docLabel: label.toLowerCase(),
        docSummary: summaryParts.join(' • '),
        notificarWhatsapp: true,
        esDelegadaCaminoB: Boolean(p.es_delegada && p.modo_emision === 'delegada_sesion_redis'),
      },
      {
        onUpdated,
        onUnauthorized: onSolicitarLoginGeclisa,
      }
    )
  }

  const handleReintentar = async (p: PrescripcionElectronica) => {
    if (inFlightRef.current) return
    inFlightRef.current = true
    setBusyId(p.id)
    setMsg(null)
    emisionModal.startLoading()
    try {
      const res = await prescripcionesApi.firmarBorrador(p.id, {
        expected_version: p.version,
        enviar_whatsapp: true,
      })
      emisionModal.showFromPrescripcionResult(res, {
        pdfId:
          res.prescripcion.estado !== 'error_emision' ? res.prescripcion.id : undefined,
      })
      setMsg('Reintento / conciliación completada.')
      onUpdated()
    } catch (err: any) {
      if (err?.status === 401) {
        emisionModal.close()
        onSolicitarLoginGeclisa()
      } else {
        emisionModal.showFromError(err)
      }
      setMsg(err?.message || 'Error al reintentar.')
    } finally {
      inFlightRef.current = false
      setBusyId(null)
    }
  }

  const handleForzarFallback = async (p: PrescripcionElectronica) => {
    if (!window.confirm('¿Emitir igual como Contingencia Local (sin validez electrónica Ley 27.553) y enviar por WhatsApp?')) return
    setBusyId(p.id)
    setMsg(null)
    try {
      await prescripcionesApi.forzarFallback(p.id, {
        expected_version: p.version,
        enviar_whatsapp: true,
      })
      setMsg('Emitida en contingencia local y enviada por WhatsApp.')
      onUpdated()
    } catch (err: any) {
      if (err?.status === 401) onSolicitarLoginGeclisa()
      setMsg(err?.message || 'Error al emitir en contingencia local.')
    } finally {
      setBusyId(null)
    }
  }

  return (
    <div className="space-y-3">
      {msg && (
        <div className="rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-xs text-slate-700">{msg}</div>
      )}

      {filtradas.length === 0 ? (
        <p className="text-xs text-slate-500 italic py-2">No hay registros en prescripciones electrónicas.</p>
      ) : (
        <div className="space-y-2.5">
          {filtradas.map((p) => {
            const badge = ESTADO_BADGE[p.estado] || ESTADO_BADGE.borrador_pendiente
            const isBusy = busyId === p.id
            return (
              <div key={p.id} className="rounded-xl border border-slate-200 bg-white p-3 shadow-2xs space-y-2">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <span className="text-xs font-bold uppercase text-slate-800">{TIPO_LABEL[p.tipo] || p.tipo}</span>
                    <span className={`rounded-full border px-2 py-0.5 text-[11px] font-semibold ${badge.cls}`}>
                      {badge.label}
                    </span>
                    <span className="text-[11px] text-slate-500">
                      {new Date(p.created_at).toLocaleString('es-AR')}
                    </span>
                  </div>
                  <div className="flex flex-wrap items-center gap-1.5">
                    {(p.estado === 'emitida_electronica' || p.estado === 'emitida_fallback_local' || p.estado === 'anulada') && (p.geclisa_receta_id || p.geclisa_im_id) && (
                      <button
                        type="button"
                        disabled={isBusy}
                        onClick={() => handleOpenPdf(p.id)}
                        className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50"
                      >
                        <FileText className="h-3.5 w-3.5" /> PDF
                      </button>
                    )}
                    {p.link_electronico && p.estado === 'emitida_electronica' && (
                      <>
                        <a
                          href={p.link_electronico}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="inline-flex items-center gap-1 rounded-lg border border-teal-200 bg-teal-50 px-2.5 py-1 text-xs font-medium text-teal-800 hover:bg-teal-100"
                        >
                          <ExternalLink className="h-3.5 w-3.5" /> Link
                        </a>
                        <button
                          type="button"
                          onClick={() => handleCopyLink(p)}
                          title="Copiar link electrónico"
                          className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-white px-2 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50"
                        >
                          {copiedId === p.id ? (
                            <>
                              <Check className="h-3.5 w-3.5 text-emerald-600" /> Copiado
                            </>
                          ) : (
                            <>
                              <Copy className="h-3.5 w-3.5" /> Copiar
                            </>
                          )}
                        </button>
                      </>
                    )}
                    {(p.estado === 'emitida_electronica' || p.estado === 'emitida_fallback_local') && (
                      <>
                        <button
                          type="button"
                          disabled={isBusy}
                          onClick={() => handleEnviarWa(p)}
                          className="inline-flex items-center gap-1 rounded-lg border border-emerald-200 bg-emerald-50 px-2.5 py-1 text-xs font-medium text-emerald-800 hover:bg-emerald-100"
                        >
                          <Send className="h-3.5 w-3.5" /> WhatsApp ({p.whatsapp_status})
                        </button>
                        <button
                          type="button"
                          disabled={isBusy}
                          onClick={() => handleAnular(p)}
                          className="inline-flex items-center gap-1 rounded-lg border border-red-200 bg-red-50 px-2.5 py-1 text-xs font-medium text-red-700 hover:bg-red-100"
                        >
                          <Ban className="h-3.5 w-3.5" /> Anular
                        </button>
                      </>
                    )}
                    {p.estado === 'error_emision' && (
                      <>
                        <button
                          type="button"
                          disabled={isBusy}
                          onClick={() => handleReintentar(p)}
                          className="inline-flex items-center gap-1 rounded-lg border border-amber-200 bg-amber-50 px-2.5 py-1 text-xs font-medium text-amber-800 hover:bg-amber-100"
                        >
                          <RefreshCw className="h-3.5 w-3.5" /> Reintentar / Conciliar
                        </button>
                        {p.geclisa_im_id && p.tipo !== 'receta' && (
                          <button
                            type="button"
                            disabled={isBusy}
                            onClick={() => handleForzarFallback(p)}
                            className="inline-flex items-center gap-1 rounded-lg border border-orange-300 bg-orange-50 px-2.5 py-1 text-xs font-medium text-orange-900 hover:bg-orange-100"
                          >
                            <AlertTriangle className="h-3.5 w-3.5" /> Contingencia Local + WA
                          </button>
                        )}
                      </>
                    )}
                  </div>
                </div>

                {p.tipo === 'receta' && p.detalle_medicamentos_json?.length > 0 && (
                  <ul className="text-xs text-slate-700 list-disc pl-5 space-y-0.5">
                    {p.detalle_medicamentos_json.map((m, i) => (
                      <li key={i}>
                        <span className="font-semibold">{m.generico}</span> {m.sugerencia ? `(${m.sugerencia})` : ''} — {m.presentacion} • {m.dosis} {m.frecuencia}
                      </li>
                    ))}
                  </ul>
                )}

                {p.texto_indicacion && (
                  <p className="text-xs text-slate-700 whitespace-pre-line line-clamp-3">{p.texto_indicacion}</p>
                )}

                {p.es_delegada && (
                  <div className="flex flex-wrap items-center gap-1.5 text-[11px] text-slate-600 bg-indigo-50/70 border border-indigo-100 rounded-lg px-2.5 py-1.5">
                    <span className="font-semibold text-indigo-800">
                      Emisión delegada ({p.modo_emision === 'delegada_nativa' ? 'Camino C' : 'Camino B'})
                    </span>
                    {p.emitido_por_usuario_id && (
                      <span>• Emitida por usuario {p.emitido_por_usuario_id.slice(0, 8)}</span>
                    )}
                    {p.estado_emision_externa === 'requiere_revision' && (
                      <span className="rounded bg-amber-100 px-1.5 py-0.5 text-[10px] font-bold text-amber-800">
                        Requiere revisión médica
                      </span>
                    )}
                    {p.estado === 'anulada' && p.anulado_por_usuario_id && (
                      <span className="text-red-700">
                        • Anulada por usuario {p.anulado_por_usuario_id.slice(0, 8)}
                        {p.estado_anulacion_externa ? ` (${p.estado_anulacion_externa})` : ''}
                      </span>
                    )}
                  </div>
                )}

                {p.fallback_motivo && p.estado === 'emitida_fallback_local' && (
                  <div className="flex items-center gap-1.5 text-[11px] text-orange-800">
                    <AlertTriangle className="h-3.5 w-3.5 shrink-0" />
                    <span>{p.fallback_motivo}</span>
                  </div>
                )}

                {p.ultimo_error && p.estado === 'error_emision' && (
                  <div className="flex items-center gap-1.5 text-[11px] text-red-700">
                    <XCircle className="h-3.5 w-3.5 shrink-0" />
                    <span>{p.ultimo_error}</span>
                  </div>
                )}
              </div>
            )
          })}
        </div>
      )}

      {/* Histórico solo lectura de tablas legadas */}
      {legacyRecetas.length > 0 && (!soloTipos || soloTipos.includes('receta')) && (
        <div className="pt-2 border-t border-slate-100 space-y-1.5">
          <p className="text-[11px] font-semibold uppercase text-slate-400">Histórico previo (solo lectura)</p>
          {legacyRecetas.map((r: any) => (
            <div key={r.id} className="rounded-lg border border-slate-100 bg-slate-50 px-3 py-2 text-xs text-slate-600">
              <span className="font-semibold">{r.fecha}</span> • {r.diagnostico || 'Receta histórica CRM'}
            </div>
          ))}
        </div>
      )}

      {legacyIndicaciones.length > 0 && (!soloTipos || soloTipos.includes('indicacion')) && (
        <div className="pt-2 border-t border-slate-100 space-y-1.5">
          <p className="text-[11px] font-semibold uppercase text-slate-400">Indicaciones previas (solo lectura)</p>
          {legacyIndicaciones.map((ind: any) => (
            <div key={ind.id} className="rounded-lg border border-slate-100 bg-slate-50 px-3 py-2 text-xs text-slate-600">
              <span className="font-semibold">{ind.practica_nombre || 'Indicación histórica'}</span> • Geclisa #{ind.geclisa_im_id || '-'}
            </div>
          ))}
        </div>
      )}

      <ModalEmitiendoPrescripcion
        state={emisionModal.state}
        onClose={emisionModal.close}
        onConfirmAnulacion={emisionModal.confirmarAnulacion}
      />
    </div>
  )
}
