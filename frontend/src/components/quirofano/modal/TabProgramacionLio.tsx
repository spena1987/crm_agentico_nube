'use client'

import React, { useState, useMemo } from 'react'
import Link from 'next/link'
import {
  Calendar,
  Clock,
  User,
  Scissors,
  Stethoscope,
  Eye,
  FileCheck2,
  Sparkles,
  Save,
  Loader2,
  Building2,
  AlertCircle,
  UploadCloud,
  CheckCheck,
  CheckCircle2,
  PackageCheck,
  Package,
  ShieldCheck,
  AlertTriangle,
  ExternalLink,
  Lock,
  Layers,
  Compass,
  Check,
  Barcode,
  FileText
} from 'lucide-react'
import { BACKEND_URL } from '@/lib/api'
import { normalizeDioptriaInput, formatDioptriaDisplay, dioptriasEqual, buildCalculoLioUrl } from '@/lib/lioUtils'
import { formatearHoraDesdeIso } from '@/lib/dateUtils'
import { useSmartScannerEngine } from '@/hooks/useSmartScannerEngine'
import { reproducirBeepExito, reproducirBeepAlerta } from '@/lib/audioFeedback'

interface TabProgramacionLioProps {
  turno: any
  formData: any
  setFormData: React.Dispatch<React.SetStateAction<any>>
  quirofanos: any[]
  modelosLio: any[]
  guardando: boolean
  onGuardar: (e: React.FormEvent) => void
  mensajeExito: string | null
  onGuardarNotasIntra?: (notas: string, descripcionCirugia?: string) => Promise<boolean>
  guardandoNotasIntra?: boolean
  mensajeExitoNotasIntra?: string | null
  onCargarPlantillaDescripcion?: () => Promise<void>
  cargandoPlantillaDesc?: boolean
  motivoOverrideQx?: string
  setMotivoOverrideQx?: (val: string) => void
}

export default function TabProgramacionLio({
  turno,
  formData,
  setFormData,
  quirofanos,
  modelosLio,
  guardando,
  onGuardar,
  mensajeExito,
  onGuardarNotasIntra,
  guardandoNotasIntra = false,
  mensajeExitoNotasIntra = null,
  onCargarPlantillaDescripcion,
  cargandoPlantillaDesc = false,
  motivoOverrideQx = '',
  setMotivoOverrideQx
}: TabProgramacionLioProps) {
  const paciente = turno.pacientes || {}
  const opcionesCalculadas = turno.lio_calculo_opciones || []
  const tieneOpciones = Array.isArray(opcionesCalculadas) && opcionesCalculadas.length > 0
  const esConfirmado = Boolean(turno.lio_calculado)
  const stockReservado = Boolean(turno.lio_stock_reservado)

  const calculoLioHref = buildCalculoLioUrl({
    busqueda: paciente?.dni || paciente?.nombre || '',
    turno_id: turno?.id || '',
    asesoria_id: turno?.asesoria_id || '',
    ojo: formData?.ojo || turno?.ojo || '',
  })

  const origMed =
    turno?.override_quirofano?.calculo_medico_original ||
    (esConfirmado && turno?.origen_calculo !== 'quirofano' && opcionesCalculadas?.[0]
      ? {
          modelo: opcionesCalculadas[0].modelo,
          dioptria: opcionesCalculadas[0].dioptria,
          es_torico: Boolean(opcionesCalculadas[0].es_torico),
          torico_valor: opcionesCalculadas[0].torico_valor ?? null,
          torico_eje: opcionesCalculadas[0].torico_eje ?? null,
          lente_incision_grados: opcionesCalculadas[0].lente_incision_grados ?? null,
        }
      : null)

  const seModificoRespectoAMedico = Boolean(
    esConfirmado &&
      origMed &&
      ((formData.lente_tipo || '') !== (origMed.modelo || '') ||
        !dioptriasEqual(formData.lente_dioptria, origMed.dioptria) ||
        Boolean(formData.es_torico) !== Boolean(origMed.es_torico) ||
        (Boolean(formData.es_torico) &&
          (String(formData.lente_torico_valor ?? '') !== String(origMed.torico_valor ?? '') ||
            String(formData.lente_torico_eje ?? '') !== String(origMed.torico_eje ?? ''))) ||
        String(formData.lente_incision_grados ?? '').trim() !==
          String(origMed.lente_incision_grados ?? '').trim())
  )

  // Control semántico del estado quirúrgico del LIO
  const estadoTurno = turno.estado || 'programado'
  const esOperado = estadoTurno === 'operado'
  const esEnOperacion = estadoTurno === 'en_operacion'
  const esPreQxOAnterior = estadoTurno === 'programado' || estadoTurno === 'en_espera' || estadoTurno === 'pre_quirofano'

  const [reservandoStock, setReservandoStock] = useState<boolean>(false)
  const [stockLocal, setStockLocal] = useState<boolean>(stockReservado)

  // Escaneo en vivo de caja o blíster de LIO con ProSoft S224
  const [ultimoLioEscaneado, setUltimoLioEscaneado] = useState<any | null>(null)

  const { estaEscaneando } = useSmartScannerEngine({
    enabled: true,
    onScanLio: (gs1) => {
      setFormData((prev: any) => ({
        ...prev,
        lente_lote: gs1.lote || prev.lente_lote,
        lente_serie: gs1.serie || prev.lente_serie,
        lente_vencimiento: gs1.vencimiento || prev.lente_vencimiento
      }))
      setUltimoLioEscaneado(gs1)
      reproducirBeepExito()
    }
  })

  // Resolución de SKU Geclisa y Stock en Vivo
  const [skuResuelto, setSkuResuelto] = useState<any | null>(null)
  const [resolviendoSku, setResolviendoSku] = useState<boolean>(false)

  React.useEffect(() => {
    const resolverSku = async () => {
      const mod = (formData.lente_tipo || '').replace(/\s*\([^)]*\)/g, '').trim()
      const diopNorm = normalizeDioptriaInput(formData.lente_dioptria)
      const diop = diopNorm ? parseFloat(diopNorm) : NaN
      if (!mod) {
        setSkuResuelto(null)
        return
      }

      try {
        setResolviendoSku(true)
        const res = await fetch(`${BACKEND_URL}/api/modelos-lio/resolver-sku`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            modelo_nombre: mod,
            dioptria: isNaN(diop) ? null : diop,
            torico_valor: formData.es_torico ? formData.lente_torico_valor : null,
            es_torico: Boolean(formData.es_torico),
          })
        })
        const data = await res.json()
        if (res.ok && data.success) {
          setSkuResuelto(data)
        } else {
          setSkuResuelto(null)
        }
      } catch (e) {
        console.error('Error resolviendo SKU:', e)
        setSkuResuelto(null)
      } finally {
        setResolviendoSku(false)
      }
    }

    const timer = setTimeout(resolverSku, 300)
    return () => clearTimeout(timer)
  }, [formData.lente_tipo, formData.lente_dioptria, formData.es_torico, formData.lente_torico_valor])

  // Función rápida para reservar stock desde el mismo modal de quirófano
  const handleToggleStock = async () => {
    if (!turno.id) return
    try {
      setReservandoStock(true)
      const nuevoEstado = !stockLocal
      const res = await fetch(`${BACKEND_URL}/api/turnos-quirofano/${turno.id}/reservar-stock`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ reservado: nuevoEstado })
      })
      const data = await res.json()
      if (res.ok && data.success) {
        setStockLocal(nuevoEstado)
      }
    } catch (e) {
      console.error('Error al actualizar reserva de stock:', e)
    } finally {
      setReservandoStock(false)
    }
  }

  // Alerta de Reconciliación Presupuesto vs LIO Implante
  const advertenciaReconciliacion = useMemo(() => {
    const practica = (turno?.practica_nombre || turno?.asesorias_quirurgicas?.practica_nombre || '').toLowerCase()
    const lente = (formData?.lente_tipo || '').toLowerCase()
    const esTorico = Boolean(formData?.es_torico) || lente.includes('tóric') || lente.includes('toric')
    const cotizoMonofocal = practica.includes('monofocal') || practica.includes('estandar') || practica.includes('básic') || practica.includes('basic')
    const programoPremium = lente.includes('panoptix') || lente.includes('trifocal') || lente.includes('vivity') || lente.includes('edof') || lente.includes('bifocal') || esTorico

    if (cotizoMonofocal && programoPremium && lente.length > 0) {
      return {
        tipo: 'warning',
        titulo: 'Discrepancia Presupuesto vs LIO Programado',
        mensaje: `El turno/presupuesto registra una práctica Estándar/Monofocal, pero se está programando un lente Premium (${formData.lente_tipo}${esTorico ? ' Tórico' : ''}). Verifique con Facturación/Asesoría para evitar inconsistencias de cobro y cobertura.`
      }
    }
    return null
  }, [turno?.practica_nombre, turno?.asesorias_quirurgicas?.practica_nombre, formData?.lente_tipo, formData?.es_torico])

  return (
    <form onSubmit={onGuardar} className="space-y-6">
      {/* Resumen del Paciente */}
      <div className="p-4 rounded-2xl bg-slate-50 dark:bg-slate-800/50 border border-[var(--border)] flex flex-wrap items-center justify-between gap-4">
        <div>
          <h4 className="text-sm font-extrabold text-[var(--foreground)] flex items-center gap-2">
            <User size={16} className="text-blue-600" />
            <span>{paciente.nombre || 'Paciente sin nombre'}</span>
          </h4>
          <p className="text-xs text-[var(--secondary)] mt-0.5 font-mono">
            DNI: {paciente.dni || 'S/D'} • Obra Social: {turno.obra_social || paciente.obra_social || 'Particular'}
          </p>
        </div>

        {/* Documentos Médicos Oficiales */}
        <div className="flex flex-wrap items-center gap-2">
          {/* Consentimiento Informado */}
          {turno.consentimiento_estado === 'firmado_digital' ? (
            <a
              href={`${BACKEND_URL}${turno.consentimiento_pdf_url || '/static/consentimiento_' + turno.id + '.pdf'}`}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-emerald-500/10 border border-emerald-500/30 text-emerald-600 dark:text-emerald-400 text-xs font-bold hover:bg-emerald-500/20 transition"
            >
              <FileCheck2 size={14} />
              <span>Consentimiento Firmado (PDF)</span>
            </a>
          ) : (
            <span className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-amber-500/10 border border-amber-500/30 text-amber-600 dark:text-amber-400 text-xs font-bold">
              <AlertCircle size={14} />
              <span>Consentimiento Pendiente</span>
            </span>
          )}

          {/* Protocolo Quirúrgico Oficial */}
          {turno.estado === 'operado' && (
            <a
              href={`${BACKEND_URL}${turno.parte_quirurgico_pdf_url || '/static/parte_quirurgico_' + turno.id + '.pdf'}`}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-blue-500/10 border border-blue-500/30 text-blue-600 dark:text-blue-400 text-xs font-bold hover:bg-blue-500/20 transition"
            >
              <FileCheck2 size={14} />
              <span>Protocolo Qx (PDF)</span>
            </a>
          )}

          {/* Badge Geclisa */}
          {turno.parte_quirurgico_geclisa_archivo_id && (
            <span className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-emerald-500/10 border border-emerald-500/30 text-emerald-600 dark:text-emerald-400 text-xs font-bold">
              <CheckCheck size={14} />
              <span>Geclisa: #{turno.parte_quirurgico_geclisa_archivo_id}</span>
            </span>
          )}
        </div>
      </div>

      {turno?.estado === 'operado' && (
        <div className="p-3 rounded-xl border border-amber-500/40 bg-amber-500/10 text-xs text-amber-800 dark:text-amber-200 font-semibold flex items-center gap-2">
          <AlertTriangle size={15} className="text-amber-500 shrink-0" />
          <span>
            Turno concluido (Operado). La sala de quirófano está bloqueada. Podés seguir editando los datos clínicos post-operatorios, trazabilidad de LIO y notas.
          </span>
        </div>
      )}

      {/* Selector de Quirófano, Ojo y Anestesia */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
        {/* Sala de Quirófano */}
        <div>
          <label className="block text-xs font-bold text-[var(--foreground)] mb-1">Sala de Quirófano</label>
          <select
            disabled={turno?.estado === 'operado'}
            value={formData.quirofano_id}
            onChange={(e) => setFormData({ ...formData, quirofano_id: e.target.value })}
            className="w-full px-3 py-2 rounded-xl border border-[var(--border)] bg-[var(--background)] text-xs font-semibold focus:ring-2 focus:ring-blue-500 outline-none"
          >
            {quirofanos.map((q) => (
              <option key={q.id} value={q.id}>
                {q.nombre} ({q.codigo})
              </option>
            ))}
          </select>
        </div>

        {/* Ojo a Intervenir */}
        <div>
          <label className="block text-xs font-bold text-[var(--foreground)] mb-1">Ojo a Intervenir</label>
          <div className="grid grid-cols-3 gap-2">
            {[
              { id: 'OD', label: 'Ojo Derecho (OD)' },
              { id: 'OI', label: 'Ojo Izquierdo (OI)' },
              { id: 'AO', label: 'Ambos (AO)' }
            ].map((item) => (
              <button
                key={item.id}
                type="button"
                onClick={() => setFormData({ ...formData, ojo: item.id })}
                className={`py-2 rounded-xl text-xs font-bold border transition ${
                  formData.ojo === item.id
                    ? 'bg-blue-600 text-white border-blue-600 shadow-sm'
                    : 'border-[var(--border)] bg-[var(--background)] text-[var(--secondary)] hover:text-[var(--foreground)]'
                }`}
              >
                {item.id}
              </button>
            ))}
          </div>
        </div>

        {/* Tipo de Anestesia */}
        <div>
          <label className="block text-xs font-bold text-[var(--foreground)] mb-1">Tipo de Anestesia</label>
          <select
            value={formData.tipo_anestesia}
            onChange={(e) => setFormData({ ...formData, tipo_anestesia: e.target.value })}
            className="w-full px-3 py-2 rounded-xl border border-[var(--border)] bg-[var(--background)] text-xs font-semibold focus:ring-2 focus:ring-blue-500 outline-none"
          >
            <option value="Tópica + Sedación">Tópica + Sedación</option>
            <option value="Peribulbar / Retrobulbar">Peribulbar / Retrobulbar</option>
            <option value="General">General</option>
            <option value="Tópica Pura">Tópica Pura</option>
          </select>
        </div>
      </div>

      {/* ==================================================================== */}
      {/* CONSOLA QUIRÚRGICA DE LIO: SEMÁFORO DE SEGURIDAD & PLANES MULTILENTE */}
      {/* ==================================================================== */}
      <div className="p-5 rounded-3xl bg-blue-50/40 dark:bg-blue-950/20 border border-blue-200 dark:border-blue-800/60 space-y-5 shadow-sm">
        {/* Encabezado y Checkbox */}
        <div className="flex flex-wrap items-center justify-between gap-3">
          <label className="flex items-center gap-2 cursor-pointer">
            <input
              type="checkbox"
              checked={formData.lleva_lente}
              onChange={(e) => setFormData({ ...formData, lleva_lente: e.target.checked })}
              className="w-4 h-4 rounded text-blue-600 focus:ring-blue-500 border-[var(--border)]"
            />
            <span className="text-xs font-bold text-[var(--foreground)] flex items-center gap-1.5">
              <span>¿Lleva Lente Intraocular (LIO)?</span>
            </span>
          </label>

          <div className="flex items-center gap-2">
            <Link
              href={calculoLioHref}
              target="_blank"
              className="px-2.5 py-1 bg-blue-50 dark:bg-blue-950/50 hover:bg-blue-100 text-blue-600 dark:text-blue-400 border border-blue-200 dark:border-blue-800 rounded-lg text-[10px] font-bold flex items-center gap-1 shadow-xs transition-all"
            >
              <span>Mesa de Cálculo de LIO</span>
              <ExternalLink size={10} />
            </Link>
            <Link
              href="/ajustes?tab=quirurgicos_turnos&sub=ficha_turno"
              target="_blank"
              className="text-[10px] text-[var(--secondary)] hover:text-blue-600 font-semibold flex items-center gap-0.5 hover:underline"
              title="Abrir panel completo de Ajustes de Quirófano en nueva pestaña"
            >
              <ExternalLink size={10} />
              <span>Ajustes</span>
            </Link>
          </div>
        </div>

        {formData.lleva_lente && (
          <div className="space-y-4 animate-fade-in">
            {/* 1. SEMÁFORO DE SEGURIDAD QUIRÚRGICA DE 4 ESTADOS */}
            {esConfirmado && stockLocal ? (
              /* ESTADO 1 (VERDE): Confirmado y Stock OK */
              <div className="p-3.5 rounded-2xl bg-emerald-500/10 border border-emerald-500/30 text-emerald-800 dark:text-emerald-200 flex flex-wrap items-center justify-between gap-3">
                <div className="flex items-center gap-2.5">
                  <div className="w-8 h-8 rounded-xl bg-emerald-500 text-black flex items-center justify-center font-black shrink-0">
                    <CheckCircle2 size={18} />
                  </div>
                  <div>
                    <h5 className="text-xs font-extrabold text-emerald-950 dark:text-emerald-100 flex items-center gap-1.5">
                      <span>LISTO PARA CIRUGÍA — LIO Confirmado & Stock en Quirófano OK</span>
                      <PackageCheck size={14} className="text-emerald-500" />
                    </h5>
                    <p className="text-[11px] text-emerald-700 dark:text-emerald-300 mt-0.5">
                      Cálculo sellado por <b>{turno.lio_calculado_por || turno.cirujano_nombre || 'Cirujano'}</b>
                      {turno.lio_calculado_at && ` (${formatearHoraDesdeIso(turno.lio_calculado_at)})`}
                      {' ' }• Lentes físicamente separados en quirófano.
                    </p>
                  </div>
                </div>

                <span className="px-2.5 py-1 rounded-xl bg-emerald-600 text-white text-[10px] font-black uppercase tracking-wide">
                  Seguridad OMS: OK
                </span>
              </div>
            ) : esConfirmado && !stockLocal ? (
              /* ESTADO 2 (NARANJA/AMBAR): Confirmado pero falta separar Stock */
              <div className="p-3.5 rounded-2xl bg-amber-500/10 border border-amber-500/40 text-amber-900 dark:text-amber-100 flex flex-wrap items-center justify-between gap-3">
                <div className="flex items-center gap-2.5">
                  <div className="w-8 h-8 rounded-xl bg-amber-500 text-black flex items-center justify-center font-black shrink-0">
                    <Package size={18} />
                  </div>
                  <div>
                    <h5 className="text-xs font-extrabold text-amber-950 dark:text-amber-100 flex items-center gap-1.5">
                      <span>ALERTA LOGÍSTICA — LIO Confirmado • Stock Físico Pendiente</span>
                      <AlertTriangle size={14} className="text-amber-500" />
                    </h5>
                    <p className="text-[11px] text-amber-800 dark:text-amber-300 mt-0.5">
                      Cálculo sellado por <b>{turno.lio_calculado_por || turno.cirujano_nombre}</b>, pero las cajas aún no se marcaron como reservadas en quirófano.
                    </p>
                  </div>
                </div>

                <button
                  type="button"
                  disabled={reservandoStock}
                  onClick={handleToggleStock}
                  className="px-3.5 py-1.5 rounded-xl bg-amber-600 hover:bg-amber-700 text-white text-xs font-extrabold flex items-center gap-1.5 shadow-sm transition"
                >
                  {reservandoStock ? <Loader2 size={13} className="animate-spin" /> : <PackageCheck size={14} />}
                  <span>Confirmar Stock en Quirófano</span>
                </button>
              </div>
            ) : tieneOpciones && !esConfirmado ? (
              /* ESTADO 3 (AMARILLO): Guardado como Borrador (No Confirmado) */
              <div className="p-3.5 rounded-2xl bg-amber-500/10 border border-amber-500/30 text-amber-900 dark:text-amber-100 flex flex-wrap items-center justify-between gap-3">
                <div className="flex items-center gap-2.5">
                  <div className="w-8 h-8 rounded-xl bg-amber-400 text-black flex items-center justify-center font-black shrink-0">
                    <Clock size={18} />
                  </div>
                  <div>
                    <h5 className="text-xs font-extrabold text-amber-950 dark:text-amber-100">
                      PRECAUCIÓN — Cálculo de LIO en Borrador (No Confirmado)
                    </h5>
                    <p className="text-[11px] text-amber-800 dark:text-amber-300 mt-0.5">
                      El cirujano cargó {opcionesCalculadas.length} opciones biométricas pero aún no las selló formalmente.
                    </p>
                  </div>
                </div>

                <Link
                  href={calculoLioHref}
                  target="_blank"
                  className="px-3 py-1.5 rounded-xl bg-amber-600 text-white text-xs font-extrabold flex items-center gap-1 hover:bg-amber-700 transition"
                >
                  <span>Revisar en Cálculo LIO</span>
                  <ExternalLink size={12} />
                </Link>
              </div>
            ) : (
              /* ESTADO 4 (ROJO): Sin Iniciar / Sin Cálculo */
              <div className="p-3.5 rounded-2xl bg-rose-500/10 border border-rose-500/30 text-rose-900 dark:text-rose-100 flex flex-wrap items-center justify-between gap-3">
                <div className="flex items-center gap-2.5">
                  <div className="w-8 h-8 rounded-xl bg-rose-500 text-white flex items-center justify-center font-black shrink-0">
                    <AlertCircle size={18} />
                  </div>
                  <div>
                    <h5 className="text-xs font-extrabold text-rose-950 dark:text-rose-100">
                      ALERTA CRÍTICA — LIO Sin Calcular / Sin Iniciar
                    </h5>
                    <p className="text-[11px] text-rose-800 dark:text-rose-300 mt-0.5">
                      Este turno no cuenta con opciones biométricas de LIO registradas en el sistema.
                    </p>
                  </div>
                </div>

                <Link
                  href={calculoLioHref}
                  target="_blank"
                  className="px-3.5 py-1.5 rounded-xl bg-rose-600 hover:bg-rose-700 text-white text-xs font-extrabold flex items-center gap-1.5 shadow-sm transition"
                >
                  <Eye size={14} />
                  <span>Ir a Calcular LIO</span>
                </Link>
              </div>
            )}

            {/* 2. CUADRÍCULA DE PLANES MULTILENTE CARGADOS POR EL CIRUJANO */}
            {tieneOpciones ? (
              <div className="space-y-2.5 pt-1">
                <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-1">
                  <h5 className="text-xs font-extrabold text-[var(--foreground)] flex items-center gap-1.5">
                    <Layers size={14} className="text-cyan-500" />
                    <span>Planes Biométricos del Cirujano ({opcionesCalculadas.length}):</span>
                  </h5>
                  <span className="text-[11px] text-[var(--secondary)]">
                    {esOperado
                      ? 'Cirugía finalizada — Lente intraocular implantado y registrado en protocolo'
                      : esEnOperacion
                      ? 'Paciente en quirófano — Validar blíster físico antes del implante definitivo'
                      : 'Seleccione el plan biométrico acordado para ingresar a quirófano'}
                  </span>
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
                  {opcionesCalculadas.map((op: any, idx: number) => {
                    const esPlanSeleccionado =
                      formData.lente_tipo === op.modelo &&
                      dioptriasEqual(formData.lente_dioptria, op.dioptria) &&
                      Boolean(formData.es_torico) === Boolean(op.es_torico)

                    const estaImplantado = esPlanSeleccionado && esOperado
                    const estaEnValidacionQx = esPlanSeleccionado && esEnOperacion
                    const estaPlanificado = esPlanSeleccionado && !esOperado && !esEnOperacion

                    return (
                      <div
                        key={op.id || idx}
                        className={`p-3.5 rounded-2xl border transition-all relative flex flex-col justify-between gap-3 ${
                          estaImplantado
                            ? 'bg-emerald-500/15 border-emerald-500 ring-2 ring-emerald-500/40 shadow-md'
                            : estaEnValidacionQx
                            ? 'bg-amber-500/15 border-amber-500 ring-2 ring-amber-500/40 shadow-md'
                            : estaPlanificado
                            ? 'bg-blue-500/15 border-blue-500 ring-2 ring-blue-500/40 shadow-md'
                            : 'bg-[var(--card)] border-[var(--border)] hover:border-blue-400/50'
                        }`}
                      >
                        <div>
                          {/* Encabezado del Plan */}
                          <div className="flex items-center justify-between gap-1.5 pb-2 border-b border-[var(--border)]">
                            <span
                              className={`px-2 py-0.5 rounded-md text-[10px] font-black uppercase ${
                                op.tipo_opcion === 'principal'
                                  ? 'bg-cyan-500 text-black'
                                  : op.tipo_opcion === 'torico'
                                  ? 'bg-indigo-600 text-white'
                                  : op.tipo_opcion === 'sulcus'
                                  ? 'bg-purple-600 text-white'
                                  : 'bg-slate-200 dark:bg-slate-800 text-[var(--foreground)]'
                              }`}
                            >
                              {op.etiqueta || `Opción ${idx + 1}`}
                            </span>

                            {estaImplantado && (
                              <span className="px-2.5 py-0.5 rounded-full bg-emerald-500 text-white text-[9px] font-black tracking-wider flex items-center gap-1 shadow-sm">
                                <Check size={10} /> IMPLANTADO
                              </span>
                            )}
                            {estaEnValidacionQx && (
                              <span className="px-2.5 py-0.5 rounded-full bg-amber-500 text-black text-[9px] font-black tracking-wider flex items-center gap-1 shadow-sm">
                                <Loader2 size={10} className="animate-spin" /> EN VALIDACIÓN QX
                              </span>
                            )}
                            {estaPlanificado && (
                              <span className="px-2.5 py-0.5 rounded-full bg-blue-600 text-white text-[9px] font-black tracking-wider flex items-center gap-1 shadow-sm">
                                <Check size={10} /> PLAN SELECCIONADO
                              </span>
                            )}
                          </div>

                          {/* Modelo y Dioptría */}
                          <div className="mt-2.5">
                            <h6 className="text-xs font-extrabold text-[var(--foreground)] leading-snug line-clamp-2">
                              {op.modelo}
                            </h6>
                            <div className="flex items-baseline gap-2 mt-1">
                              <span className="text-lg font-black text-blue-600 dark:text-blue-400 font-mono">
                                {op.dioptria} D
                              </span>
                              {op.target_refractivo && (
                                <span className="text-[10px] text-[var(--secondary)] font-semibold truncate">
                                  Tg: {op.target_refractivo}
                                </span>
                              )}
                            </div>
                          </div>

                          {/* Parámetros Tóricos (si aplica) */}
                          {op.es_torico && (
                            <div className="mt-2 p-2 rounded-xl bg-indigo-50 dark:bg-indigo-950/40 border border-indigo-200 dark:border-indigo-800/60 text-[11px] space-y-0.5">
                              <div className="flex items-center justify-between text-indigo-700 dark:text-indigo-300 font-bold">
                                <span>Cilindro Tórico:</span>
                                <span>T{op.torico_valor || 0}</span>
                              </div>
                              <div className="flex items-center justify-between text-indigo-900 dark:text-indigo-200 font-black">
                                <span className="flex items-center gap-1">
                                  <Compass size={12} /> Eje de Alineación:
                                </span>
                                <span className="text-sm font-mono text-indigo-600 dark:text-indigo-400">
                                  {op.torico_eje || 90}°
                                </span>
                              </div>
                            </div>
                          )}

                          {/* Fórmula & Notas */}
                          <div className="text-[10px] text-[var(--secondary)] mt-2 space-y-0.5">
                            {op.formula && <p>📐 Fórmula: <b>{op.formula}</b></p>}
                            {op.observaciones && (
                              <p className="italic text-slate-600 dark:text-slate-400 line-clamp-2">
                                💬 "{op.observaciones}"
                              </p>
                            )}
                          </div>
                        </div>

                        {/* Botón de Selección del Plan */}
                        <button
                          type="button"
                          onClick={() => {
                            setFormData((prev: any) => ({
                              ...prev,
                              lleva_lente: true,
                              lente_tipo: op.modelo,
                              lente_dioptria: normalizeDioptriaInput(op.dioptria),
                              es_torico: Boolean(op.es_torico),
                              lente_torico_valor: op.torico_valor || 0,
                              lente_torico_eje: op.torico_eje || 90,
                              lente_incision_grados:
                                op.lente_incision_grados !== undefined && op.lente_incision_grados !== null
                                  ? op.lente_incision_grados
                                  : prev.lente_incision_grados
                            }))
                          }}
                          className={`w-full py-2 rounded-xl text-xs font-extrabold flex items-center justify-center gap-1.5 transition ${
                            estaImplantado
                              ? 'bg-emerald-600 text-white shadow-sm font-black'
                              : estaEnValidacionQx
                              ? 'bg-amber-500 text-black shadow-sm font-black'
                              : estaPlanificado
                              ? 'bg-blue-600 text-white shadow-sm font-black'
                              : 'bg-slate-100 dark:bg-slate-800 hover:bg-blue-500/20 text-[var(--foreground)] border border-[var(--border)]'
                          }`}
                        >
                          {esPlanSeleccionado ? <Check size={14} /> : <CheckCircle2 size={14} />}
                          <span>
                            {estaImplantado
                              ? 'Lente Implantado'
                              : estaEnValidacionQx
                              ? 'Lente en Validación Qx'
                              : estaPlanificado
                              ? 'Plan Seleccionado'
                              : 'Elegir este Plan'}
                          </span>
                        </button>
                      </div>
                    )
                  })}
                </div>
              </div>
            ) : null}

            {/* 3. CAJA DE TRAZABILIDAD REAL DEL BLÍSTER (LOTE, SERIE Y VENCIMIENTO) */}
            <div className="p-4 rounded-2xl bg-white dark:bg-slate-900 border border-[var(--border)] space-y-4 pt-3">
              <div className="flex flex-col sm:flex-row sm:items-center justify-between pb-2 border-b border-[var(--border)] gap-2">
                <div className="flex items-center gap-2">
                  <PackageCheck size={16} className="text-blue-600 shrink-0" />
                  <h5 className="text-xs font-extrabold text-[var(--foreground)]">
                    Trazabilidad del Blíster Físico {esOperado ? 'Implantado' : 'Asignado'}
                  </h5>
                  <span className={`text-[10px] font-bold px-2 py-0.5 rounded-full ${
                    esOperado
                      ? 'bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-300'
                      : esEnOperacion
                      ? 'bg-amber-100 text-amber-800 dark:bg-amber-950 dark:text-amber-300'
                      : 'bg-blue-100 text-blue-800 dark:bg-blue-950 dark:text-blue-300'
                  }`}>
                    {esOperado ? '✔ Sello en Protocolo' : esEnOperacion ? '🔍 En Verificación Qx' : '⏳ Previo a Quirófano'}
                  </span>
                </div>

                <div className="flex items-center gap-2">
                  {/* Indicador sutil de Escáner ProSoft S224 */}
                  <div className="flex items-center gap-1.5 px-2.5 py-0.5 rounded-full bg-slate-100 dark:bg-slate-800 border border-[var(--border)] text-[10px] font-semibold text-[var(--secondary)]" title="Lector ProSoft S224 activo en background">
                    <Barcode size={12} className="text-blue-600 dark:text-blue-400" />
                    <span>Escáner S224</span>
                    <span
                      className={`w-1.5 h-1.5 rounded-full ${estaEscaneando ? 'bg-emerald-400 scale-125' : 'bg-emerald-500 animate-pulse'}`}
                    />
                  </div>
                  <span className="text-[10px] text-[var(--secondary)] hidden sm:inline">
                    {esOperado ? 'Datos en Protocolo Qx' : 'Verificación previa al ingreso'}
                  </span>
                </div>
              </div>

              {/* Toast si se acaba de escanear por lector físico */}
              {ultimoLioEscaneado && (
                <div className="p-2.5 rounded-xl bg-emerald-500/10 border border-emerald-500/30 text-emerald-700 dark:text-emerald-300 text-xs flex items-center gap-2 animate-fade-in">
                  <CheckCircle2 size={15} className="text-emerald-600 shrink-0" />
                  <span>
                    ✔ Blíster escaneado con éxito: Lote <b>{ultimoLioEscaneado.lote || 'OK'}</b> • Serie <b>{ultimoLioEscaneado.serie || 'OK'}</b> • Vencimiento <b>{ultimoLioEscaneado.vencimiento || 'OK'}</b>
                  </span>
                </div>
              )}

              {/* Alerta de Reconciliación Presupuesto vs LIO Implante */}
              {advertenciaReconciliacion && (
                <div className="p-3 rounded-xl bg-amber-500/10 border border-amber-500/40 text-amber-900 dark:text-amber-200 flex items-start gap-2.5">
                  <AlertTriangle size={18} className="text-amber-600 shrink-0 mt-0.5" />
                  <div className="text-xs">
                    <p className="font-black text-amber-800 dark:text-amber-300">
                      {advertenciaReconciliacion.titulo}
                    </p>
                    <p className="mt-0.5 text-amber-700 dark:text-amber-400 font-medium">
                      {advertenciaReconciliacion.mensaje}
                    </p>
                  </div>
                </div>
              )}

              {/* Banner de coexistencia cuando ya existe un override auditado de quirófano */}
              {turno?.override_quirofano?.activo && (
                <div className="p-3 rounded-xl bg-amber-500/10 border border-amber-500/40 text-xs space-y-1.5">
                  <div className="font-bold text-amber-800 dark:text-amber-200 flex items-center justify-between gap-2">
                    <span>Cambio Auditado desde Quirófano</span>
                    {turno.override_quirofano.modificado_por && (
                      <span className="text-[10.5px] font-normal opacity-80">
                        por {turno.override_quirofano.modificado_por}
                      </span>
                    )}
                  </div>
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 text-[11px]">
                    <div className="p-2 rounded-lg bg-[var(--card)] border border-[var(--border)]">
                      <span className="text-[10px] text-[var(--secondary)] block">Cálculo original del médico (preservado):</span>
                      <b>
                        {turno.override_quirofano.calculo_medico_original?.modelo || '—'}{' '}
                        {turno.override_quirofano.calculo_medico_original?.dioptria
                          ? `(${formatDioptriaDisplay(turno.override_quirofano.calculo_medico_original.dioptria)})`
                          : ''}
                      </b>
                    </div>
                    <div className="p-2 rounded-lg bg-amber-500/15 border border-amber-500/30">
                      <span className="text-[10px] text-amber-700 dark:text-amber-300 block">Modificado en quirófano:</span>
                      <b>
                        {turno.override_quirofano.lente_aplicado_quirofano?.modelo || '—'}{' '}
                        {turno.override_quirofano.lente_aplicado_quirofano?.dioptria
                          ? `(${formatDioptriaDisplay(turno.override_quirofano.lente_aplicado_quirofano.dioptria)})`
                          : ''}
                      </b>
                    </div>
                  </div>
                </div>
              )}

              {/* Alerta en vivo cuando el usuario edita alguno de los 6 campos respecto al plan del médico */}
              {seModificoRespectoAMedico && (
                <div className="p-3 rounded-xl bg-amber-500/15 border border-amber-500/50 text-amber-900 dark:text-amber-100 text-xs space-y-2">
                  <div className="flex items-start gap-2 font-bold">
                    <AlertTriangle size={15} className="text-amber-500 shrink-0 mt-0.5" />
                    <span>
                      Modificaste el lente respecto al cálculo original del médico ({origMed?.modelo}{' '}
                      {origMed?.dioptria ? formatDioptriaDisplay(origMed.dioptria) : ''}). El cálculo original se preservará y este cambio quedará auditado.
                    </span>
                  </div>
                  {setMotivoOverrideQx && (
                    <input
                      type="text"
                      value={motivoOverrideQx}
                      onChange={(e) => setMotivoOverrideQx(e.target.value)}
                      placeholder="Motivo del cambio en Quirófano (opcional, ej: indicación del cirujano, falta stock...)"
                      className="w-full px-3 py-1.5 rounded-lg bg-[var(--card)] border border-amber-500/40 text-xs outline-none focus:border-amber-500"
                    />
                  )}
                </div>
              )}

              {/* FILA ÓPTICA UNIFICADA (siempre editable): MODELO + DIOPTRÍA (0.25) + TÓRICO + INCISIÓN */}
              <div className="grid grid-cols-1 md:grid-cols-5 gap-3.5 items-start">
                  {/* 1. Selector de Modelo de LIO */}
                  <div className="md:col-span-2">
                    <label className="text-[11px] font-semibold text-[var(--secondary)] flex items-center justify-between">
                      <span>Modelo de Lente Intraocular *</span>
                      {resolviendoSku && (
                        <span className="text-[10px] text-blue-600 flex items-center gap-1 animate-pulse">
                          <Loader2 size={10} className="animate-spin" /> Verificando stock...
                        </span>
                      )}
                    </label>
                    <select
                      value={formData.lente_tipo}
                      onChange={(e) => {
                        const val = e.target.value
                        const modObj = modelosLio.find((m: any) => `${m.modelo} (${m.marca})` === val || m.modelo === val)
                        setFormData((prev: any) => ({
                          ...prev,
                          lente_tipo: val,
                          es_torico: modObj && modObj.tipo_optica && modObj.tipo_optica.toLowerCase().includes('tóric') ? true : prev.es_torico
                        }))
                      }}
                      className="w-full mt-1 px-3 py-2 rounded-xl bg-[var(--card)] border border-[var(--border)] text-xs text-[var(--foreground)] font-bold outline-none focus:border-blue-500"
                    >
                      <option value="">-- Seleccionar Modelo de LIO --</option>
                      {modelosLio.length > 0 ? (
                        modelosLio.map((m: any) => (
                          <option key={m.id || m.modelo} value={`${m.modelo} (${m.marca})`}>
                            {m.marca} - {m.modelo} ({m.tipo_optica || 'LIO'})
                          </option>
                        ))
                      ) : (
                        <>
                          <option value="AcrySof IQ SN60WF (Alcon)">Alcon - AcrySof IQ SN60WF (Monofocal)</option>
                          <option value="Clareon CNA0T0 (Alcon)">Alcon - Clareon CNA0T0 (Monofocal Asférico)</option>
                          <option value="PanOptix TFNT00 (Alcon)">Alcon - PanOptix TFNT00 (Trifocal)</option>
                          <option value="TECNIS ZCB00 (J&J)">Johnson & Johnson - TECNIS ZCB00 (Monofocal)</option>
                          <option value="TECNIS Eyhance ICB00 (J&J)">Johnson & Johnson - TECNIS Eyhance ICB00 (Monofocal Plus)</option>
                          <option value="RayOne EMV (Rayner)">Rayner - RayOne EMV (EDOF)</option>
                          <option value="AT LISA tri 839MP (Zeiss)">Zeiss - AT LISA tri 839MP (Trifocal)</option>
                        </>
                      )}
                      {formData.lente_tipo && !modelosLio.some((m: any) => `${m.modelo} (${m.marca})` === formData.lente_tipo) && (
                        <option value={formData.lente_tipo}>{formData.lente_tipo}</option>
                      )}
                    </select>
                  </div>

                  {/* 2. Dioptría Esférica (Saltos de 0.25) */}
                  <div>
                    <label className="text-[11px] font-semibold text-[var(--secondary)] flex items-center justify-between">
                      <span>Dioptría (Esfera) *</span>
                      <span className="text-[10px] font-mono text-blue-600 dark:text-blue-400">Paso 0.25 D</span>
                    </label>
                    <input
                      type="number"
                      step="0.25"
                      min="-15.00"
                      max="45.00"
                      value={normalizeDioptriaInput(formData.lente_dioptria)}
                      onChange={(e) => setFormData({ ...formData, lente_dioptria: e.target.value })}
                      placeholder="+21.50"
                      className="w-full mt-1 px-3 py-2 rounded-xl bg-[var(--card)] border border-[var(--border)] text-xs text-blue-600 dark:text-blue-400 font-mono font-extrabold text-center outline-none focus:border-blue-500"
                    />
                  </div>

                  {/* 3. Tórico (Checkbox + Input Entero de Toricidad + Eje 0-180°) */}
                  <div className="space-y-1.5">
                    <label className="flex items-center gap-1.5 cursor-pointer text-[11px] font-semibold text-[var(--secondary)]">
                      <input
                        type="checkbox"
                        checked={formData.es_torico}
                        onChange={(e) => setFormData({ ...formData, es_torico: e.target.checked })}
                        className="w-3.5 h-3.5 rounded text-blue-600 focus:ring-blue-500"
                      />
                      <span>¿Es Tórico?</span>
                    </label>

                    {formData.es_torico ? (
                      <div className="flex items-center gap-2">
                        <div className="w-1/2">
                          <input
                            type="number"
                            step="1"
                            min="0"
                            max="9"
                            value={formData.lente_torico_valor}
                            onChange={(e) => setFormData({ ...formData, lente_torico_valor: parseInt(e.target.value) || 0 })}
                            placeholder="T3"
                            className="w-full px-2 py-1.5 rounded-xl bg-[var(--card)] border border-blue-500/50 text-xs font-mono font-bold text-center outline-none"
                            title="Valor tórico cilíndrico (salto discreto de 1)"
                          />
                        </div>
                        <div className="w-1/2">
                          <input
                            type="number"
                            step="1"
                            min="0"
                            max="180"
                            value={formData.lente_torico_eje}
                            onChange={(e) => setFormData({ ...formData, lente_torico_eje: parseInt(e.target.value) || 0 })}
                            placeholder="Eje 90°"
                            className="w-full px-2 py-1.5 rounded-xl bg-[var(--card)] border border-purple-500/50 text-xs font-mono font-bold text-center outline-none"
                            title="Eje de alineación tórica en grados (0° a 180°)"
                          />
                        </div>
                      </div>
                    ) : (
                      <div className="px-3 py-1.5 rounded-xl bg-slate-100 dark:bg-slate-800 text-[10px] text-slate-400 font-medium text-center">
                        No Tórico
                      </div>
                    )}
                  </div>

                  {/* 4. Grado de Incisión Quirúrgica (0° a 360°) */}
                  <div>
                    <label className="text-[11px] font-semibold text-[var(--secondary)] flex items-center justify-between">
                      <span className="flex items-center gap-1">
                        <Compass size={12} className="text-blue-500" />
                        <span>Incisión (°)</span>
                      </span>
                      <span className="text-[10px] text-slate-400 font-mono">0° - 360°</span>
                    </label>
                    <input
                      type="number"
                      step="1"
                      min="0"
                      max="360"
                      value={formData.lente_incision_grados ?? ''}
                      onChange={(e) => setFormData({ ...formData, lente_incision_grados: e.target.value === '' ? '' : parseInt(e.target.value) || 0 })}
                      placeholder="Ej: 120°"
                      className="w-full mt-1 px-2.5 py-2 rounded-xl bg-[var(--card)] border border-[var(--border)] text-xs text-blue-600 dark:text-blue-400 font-mono font-extrabold text-center outline-none focus:border-blue-500"
                      title="Meridiano o grado angular por donde el cirujano realiza la incisión principal (0° a 360°)"
                    />
                    <div className="flex items-center justify-between gap-1 mt-1">
                      {[90, 120, 135, 180].map((deg) => (
                        <button
                          key={deg}
                          type="button"
                          onClick={() => setFormData({ ...formData, lente_incision_grados: deg })}
                          className={`px-1.5 py-0.5 rounded text-[10px] font-mono font-bold transition border ${
                            Number(formData.lente_incision_grados) === deg
                              ? 'bg-blue-600 text-white border-blue-600 shadow-xs'
                              : 'bg-slate-100 dark:bg-slate-800 text-[var(--secondary)] hover:text-blue-600 border-[var(--border)]'
                          }`}
                          title={`Fijar meridiano de incisión en ${deg}°`}
                        >
                          {deg}°
                        </button>
                      ))}
                    </div>
                  </div>
                </div>

              {/* Banner de Sincronización con Geclisa (GTIN & Stock en Vivo) */}
              {resolviendoSku ? (
                <div className="p-3 rounded-xl bg-slate-50 dark:bg-slate-800/40 border border-[var(--border)] flex items-center gap-2 text-xs text-blue-600">
                  <Loader2 size={14} className="animate-spin" />
                  <span>Verificando SKU y Stock en Geclisa...</span>
                </div>
              ) : skuResuelto?.mapeado ? (
                <div className="p-3.5 rounded-2xl bg-cyan-50/50 dark:bg-cyan-950/20 border border-cyan-200 dark:border-cyan-800/60 space-y-2.5 animate-fade-in">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <span className="p-1.5 rounded-lg bg-cyan-500 text-black">
                        <Check size={14} />
                      </span>
                      <div>
                        <span className="text-xs font-black text-cyan-950 dark:text-cyan-100 flex items-center gap-1.5">
                          <span>Geclisa: #{skuResuelto.item.geclisa_ele_id}</span>
                          <span className="font-mono text-[10px] bg-cyan-100 dark:bg-cyan-900/60 text-cyan-800 dark:text-cyan-200 px-1.5 py-0.5 rounded">
                            GTIN: {skuResuelto.item.geclisa_ele_cod}
                          </span>
                        </span>
                        <p className="text-[10px] text-[var(--secondary)] truncate max-w-md">
                          {skuResuelto.item.geclisa_nombre}
                        </p>
                      </div>
                    </div>

                    {/* Semáforo Logístico Inteligente de Stock */}
                    <div className="flex flex-wrap items-center gap-2">
                      {/* Quirófano */}
                      {(skuResuelto.stock?.stock_quirofano ?? 0) > 0 ? (
                        <span className="px-2.5 py-1 rounded-xl text-[11px] font-black bg-emerald-500/15 border border-emerald-500/40 text-emerald-700 dark:text-emerald-300 flex items-center gap-1.5 shadow-sm">
                          <CheckCircle2 size={13} className="text-emerald-600" />
                          <span>En Quirófano: {skuResuelto.stock.stock_quirofano} un (Listo en Sala)</span>
                        </span>
                      ) : (
                        <span className="px-2.5 py-1 rounded-xl text-[11px] font-bold bg-amber-500/10 border border-amber-500/30 text-amber-700 dark:text-amber-400 flex items-center gap-1">
                          <AlertCircle size={13} />
                          <span>Quirófano: 0 un</span>
                        </span>
                      )}

                      {/* Farmacia Central */}
                      {(skuResuelto.stock?.stock_farmacia ?? 0) > 0 && (
                        <span className={`px-2.5 py-1 rounded-xl text-[11px] font-extrabold flex items-center gap-1.5 ${
                          (skuResuelto.stock?.stock_quirofano ?? 0) === 0
                            ? 'bg-blue-500/15 border border-blue-500/40 text-blue-700 dark:text-blue-300 animate-pulse'
                            : 'bg-slate-100 dark:bg-slate-800 border border-[var(--border)] text-[var(--secondary)]'
                        }`} title="Depósito Central / Farmacia">
                          <Building2 size={13} />
                          <span>
                            Farmacia Central: {skuResuelto.stock.stock_farmacia} un
                            {(skuResuelto.stock?.stock_quirofano ?? 0) === 0 ? ' (⚠️ Trasladar a Quirófano)' : ''}
                          </span>
                        </span>
                      )}

                      {/* Consignación */}
                      {(skuResuelto.stock?.stock_consignacion ?? 0) > 0 && (
                        <span className="px-2.5 py-1 rounded-xl text-[11px] font-extrabold bg-purple-500/10 border border-purple-500/30 text-purple-600 dark:text-purple-400 flex items-center gap-1">
                          <Package size={13} />
                          <span>Consignación: {skuResuelto.stock.stock_consignacion} un</span>
                        </span>
                      )}

                      {/* Sin Stock Absoluto */}
                      {(skuResuelto.stock?.stock_total ?? 0) === 0 && (skuResuelto.stock?.stock_quirofano ?? 0) === 0 && (skuResuelto.stock?.stock_farmacia ?? 0) === 0 && (
                        <span className="px-2.5 py-1 rounded-xl text-[11px] font-black bg-rose-500/10 border border-rose-500/30 text-rose-600 dark:text-rose-400 flex items-center gap-1">
                          <AlertTriangle size={13} />
                          <span>Sin Stock en Clínica</span>
                        </span>
                      )}
                    </div>
                  </div>

                  {/* Lotes disponibles clasificados por ubicación (1-clic) */}
                  {(() => {
                    const lotesConOrigen = [
                      ...(skuResuelto.stock?.lotes_quirofano || []).map((l: any) => ({ ...l, origen: 'Quirófano', color: 'border-emerald-400 text-emerald-800 dark:text-emerald-200 bg-emerald-50 dark:bg-emerald-950/40' })),
                      ...(skuResuelto.stock?.lotes_farmacia || []).map((l: any) => ({ ...l, origen: 'Farmacia', color: 'border-blue-400 text-blue-800 dark:text-blue-200 bg-blue-50 dark:bg-blue-950/40' })),
                      ...(skuResuelto.stock?.lotes_consignacion || []).map((l: any) => ({ ...l, origen: 'Consignación', color: 'border-purple-400 text-purple-800 dark:text-purple-200 bg-purple-50 dark:bg-purple-950/40' }))
                    ]
                    if (lotesConOrigen.length === 0) return null
                    return (
                      <div className="pt-2 border-t border-cyan-200/60 dark:border-cyan-800/40 flex flex-wrap items-center gap-2">
                        <span className="text-[10px] font-bold text-cyan-800 dark:text-cyan-300">
                          Lotes físicos disponibles (Clic para cargar):
                        </span>
                        {lotesConOrigen.map((lot: any, lIdx: number) => (
                          <button
                            key={lIdx}
                            type="button"
                            onClick={() => {
                              setFormData((prev: any) => ({
                                ...prev,
                                lente_lote: lot.lote !== 'S/D' ? lot.lote : prev.lente_lote,
                                lente_serie: lot.nroSerie || prev.lente_serie,
                                lente_vencimiento: lot.fechaVto && !lot.fechaVto.startsWith('9999') ? lot.fechaVto.split('T')[0] : prev.lente_vencimiento
                              }))
                            }}
                            className={`px-2 py-0.5 rounded-lg border text-[10px] font-mono font-bold hover:brightness-95 transition cursor-pointer flex items-center gap-1 ${lot.color}`}
                            title={`Ubicación: ${lot.origen} - Cant: ${lot.cantidad}`}
                          >
                            <span className="text-[9px] font-sans uppercase font-black opacity-90">[{lot.origen}]</span>
                            <span>Lote: {lot.lote} ({lot.cantidad} un)</span>
                          </button>
                        ))}
                      </div>
                    )
                  })()}
                </div>
              ) : formData.lente_tipo && formData.lente_dioptria ? (
                <div className="p-2.5 rounded-xl bg-slate-50 dark:bg-slate-800/40 border border-dashed border-[var(--border)] text-[11px] text-[var(--secondary)] flex items-center justify-between">
                  <span>ℹ Graduación ({formData.lente_tipo} {formData.lente_dioptria}D) sin GTIN Geclisa mapeado.</span>
                  <Link href="/ajustes?tab=lios" target="_blank" className="text-blue-600 font-bold hover:underline flex items-center gap-1">
                    <span>Mapear en Ajustes</span>
                    <ExternalLink size={11} />
                  </Link>
                </div>
              ) : null}

              {/* FILA DE TRAZABILIDAD FÍSICA LIMPIA (3 COLUMNAS) */}
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 pt-2">
                <div>
                  <label className="text-[11px] font-semibold text-[var(--secondary)] flex items-center justify-between mb-1">
                    <span>N° de Lote LIO</span>
                    <span className="text-[10px] text-slate-400 font-mono">Físico</span>
                  </label>
                  <input
                    type="text"
                    value={formData.lente_lote || ''}
                    onChange={(e) => setFormData({ ...formData, lente_lote: e.target.value })}
                    placeholder="Ej: LOT-98214"
                    className="w-full px-3 py-2 rounded-xl border border-[var(--border)] bg-[var(--card)] font-mono text-xs font-bold text-[var(--foreground)] outline-none focus:border-blue-500"
                  />
                </div>

                <div>
                  <label className="text-[11px] font-semibold text-[var(--secondary)] flex items-center justify-between mb-1">
                    <span>N° de Serie LIO</span>
                    <span className="text-[10px] text-slate-400 font-mono">SN</span>
                  </label>
                  <input
                    type="text"
                    value={formData.lente_serie || ''}
                    onChange={(e) => setFormData({ ...formData, lente_serie: e.target.value })}
                    placeholder="Ej: SN-44120"
                    className="w-full px-3 py-2 rounded-xl border border-[var(--border)] bg-[var(--card)] font-mono text-xs font-bold text-[var(--foreground)] outline-none focus:border-blue-500"
                  />
                </div>

                <div>
                  <label className="text-[11px] font-semibold text-[var(--secondary)] flex items-center justify-between mb-1">
                    <span>Vencimiento LIO</span>
                    {ultimoLioEscaneado && (
                      <span className="text-[10px] text-emerald-600 font-bold flex items-center gap-0.5">
                        <CheckCircle2 size={10} /> Escáner
                      </span>
                    )}
                  </label>
                  <input
                    type="date"
                    value={formData.lente_vencimiento || ''}
                    onChange={(e) => setFormData({ ...formData, lente_vencimiento: e.target.value })}
                    className="w-full px-3 py-2 rounded-xl border border-[var(--border)] bg-[var(--card)] font-mono text-xs text-[var(--foreground)] outline-none focus:border-blue-500"
                  />
                </div>
              </div>
            </div>
          </div>
        )}
      </div>

      {/* Equipo Médico */}
      <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-4 gap-3 text-xs">
        <div>
          <label className="block font-bold text-[var(--foreground)] mb-1">Cirujano Principal</label>
          <input
            type="text"
            value={formData.cirujano_nombre}
            onChange={(e) => setFormData({ ...formData, cirujano_nombre: e.target.value })}
            className="w-full px-3 py-2 rounded-xl border border-[var(--border)] bg-[var(--background)] font-medium outline-none focus:ring-2 focus:ring-blue-500"
          />
        </div>
        <div>
          <label className="block font-bold text-[var(--foreground)] mb-1">Cirujano Ayudante</label>
          <input
            type="text"
            value={formData.ayudante_nombre}
            onChange={(e) => setFormData({ ...formData, ayudante_nombre: e.target.value })}
            className="w-full px-3 py-2 rounded-xl border border-[var(--border)] bg-[var(--background)] font-medium outline-none focus:ring-2 focus:ring-blue-500"
          />
        </div>
        <div>
          <label className="block font-bold text-[var(--foreground)] mb-1">Anestesiólogo</label>
          <input
            type="text"
            value={formData.anestesiologo_nombre}
            onChange={(e) => setFormData({ ...formData, anestesiologo_nombre: e.target.value })}
            className="w-full px-3 py-2 rounded-xl border border-[var(--border)] bg-[var(--background)] font-medium outline-none focus:ring-2 focus:ring-blue-500"
          />
        </div>
        <div>
          <label className="block font-bold text-[var(--foreground)] mb-1">Instrumentador/a</label>
          <input
            type="text"
            value={formData.instrumentador_nombre}
            onChange={(e) => setFormData({ ...formData, instrumentador_nombre: e.target.value })}
            className="w-full px-3 py-2 rounded-xl border border-[var(--border)] bg-[var(--background)] font-medium outline-none focus:ring-2 focus:ring-blue-500"
          />
        </div>
      </div>

      {/* Observaciones Internas de Quirófano (No Protocolares) */}
      <div className="w-full p-3.5 rounded-2xl bg-amber-500/5 dark:bg-amber-950/20 border border-amber-500/30 space-y-2 text-xs">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
          <label className="font-bold text-amber-800 dark:text-amber-300 flex items-center gap-1.5">
            <AlertCircle size={15} className="text-amber-600 shrink-0" />
            <span>Observaciones y Particularidades de Quirófano (Uso Interno de Sala)</span>
          </label>
          <span className="text-[10px] uppercase font-bold px-2.5 py-0.5 rounded-md bg-amber-500/20 text-amber-800 dark:text-amber-300 border border-amber-500/30 self-start sm:self-auto">
            🔒 No va al Protocolo Quirúrgico Oficial
          </span>
        </div>
        <p className="text-[11px] text-[var(--secondary)]">
          Notas operativas exclusivas para el equipo de sala (circulante, instrumentadora, enfermería).
        </p>
        <textarea
          rows={2}
          value={formData.observaciones_quirofano || ''}
          onChange={(e) => setFormData({ ...formData, observaciones_quirofano: e.target.value })}
          placeholder="Ej: Paciente con hipoacusia en oído izquierdo, requiere almohadilla cervical, lente en custodia del paciente, etc..."
          className="w-full mt-1 p-2.5 rounded-xl border border-amber-500/30 bg-[var(--background)] text-xs text-[var(--foreground)] font-medium outline-none focus:ring-2 focus:ring-amber-500 resize-none"
        />
      </div>

      {/* Observaciones y Notas */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-4 text-xs">
        <div>
          <label className="block font-bold text-[var(--foreground)] mb-1">Observaciones Prequirúrgicas</label>
          <textarea
            rows={3}
            value={formData.observaciones}
            onChange={(e) => setFormData({ ...formData, observaciones: e.target.value })}
            placeholder="Antecedentes, indicaciones especiales, requerimientos de anestesia..."
            className="w-full p-3 rounded-xl border border-[var(--border)] bg-[var(--background)] font-medium outline-none focus:ring-2 focus:ring-blue-500 resize-none"
          />
        </div>

        <div>
          <div className="flex items-center justify-between mb-1.5 gap-2">
            <label className="font-bold text-[var(--foreground)] flex items-center gap-1.5 text-sky-700 dark:text-sky-300">
              <FileText size={14} />
              <span>Descripción de la Cirugía (Técnica Estándar Editable)</span>
            </label>
            {onCargarPlantillaDescripcion && (
              <button
                type="button"
                onClick={onCargarPlantillaDescripcion}
                disabled={cargandoPlantillaDesc}
                className="px-2.5 py-1 text-[11px] font-bold rounded-lg bg-sky-600 hover:bg-sky-700 text-white flex items-center gap-1.5 transition shadow-xs disabled:opacity-50 cursor-pointer"
                title="Cargar plantilla estándar desde el nomenclador"
              >
                {cargandoPlantillaDesc ? <Loader2 size={12} className="animate-spin" /> : <FileText size={12} />}
                <span>{cargandoPlantillaDesc ? 'Cargando...' : 'Cargar plantilla'}</span>
              </button>
            )}
          </div>
          <textarea
            rows={5}
            value={formData.descripcion_cirugia || ''}
            onChange={(e) => setFormData({ ...formData, descripcion_cirugia: e.target.value })}
            placeholder="Pasos estándar de la técnica quirúrgica (se pre-carga automáticamente desde el nomenclador al crear el turno)..."
            className="w-full p-3 rounded-xl border border-sky-300 dark:border-sky-800 bg-[var(--background)] font-medium outline-none focus:ring-2 focus:ring-sky-500 resize-y"
          />
        </div>

        <div>
          <div className="flex items-center justify-between mb-1.5">
            <label className="font-bold text-[var(--foreground)] flex items-center gap-1.5 text-purple-700 dark:text-purple-300">
              <Scissors size={14} />
              <span>Hallazgos / Notas Intraoperatorias</span>
            </label>
            {onGuardarNotasIntra && (
              <button
                type="button"
                onClick={() => onGuardarNotasIntra(formData.observaciones_intraoperatorias || '', formData.descripcion_cirugia || '')}
                disabled={guardandoNotasIntra}
                className="px-2.5 py-1 text-[11px] font-bold rounded-lg bg-purple-600 hover:bg-purple-700 text-white flex items-center gap-1.5 transition shadow-xs disabled:opacity-50 cursor-pointer"
                title="Guardar descripción de la cirugía y hallazgos intraoperatorios"
              >
                {guardandoNotasIntra ? <Loader2 size={12} className="animate-spin" /> : <Save size={12} />}
                <span>Guardar Protocolo</span>
              </button>
            )}
          </div>
          <textarea
            rows={3}
            value={formData.observaciones_intraoperatorias || ''}
            onChange={(e) => setFormData({ ...formData, observaciones_intraoperatorias: e.target.value })}
            placeholder="Hallazgos particulares, rotura capsular, suturas, complicaciones..."
            className="w-full p-3 rounded-xl border border-purple-300 dark:border-purple-800 bg-[var(--background)] font-medium outline-none focus:ring-2 focus:ring-purple-500 resize-none"
          />
          {mensajeExitoNotasIntra && (
            <p className="mt-1 text-[11px] font-bold text-emerald-600 dark:text-emerald-400 flex items-center gap-1">
              <CheckCircle2 size={12} /> {mensajeExitoNotasIntra}
            </p>
          )}
        </div>
      </div>

      {/* Botón de Guardado */}
      <div className="flex items-center justify-between pt-4 border-t border-[var(--border)]">
        {mensajeExito ? (
          <span className="text-xs font-bold text-emerald-600 flex items-center gap-1">
            <CheckCircle2 size={14} /> {mensajeExito}
          </span>
        ) : <span />}

        <button
          type="submit"
          disabled={guardando}
          className="px-6 py-2.5 rounded-xl bg-blue-600 hover:bg-blue-700 text-white text-xs font-extrabold flex items-center gap-2 shadow-md shadow-blue-500/20 transition disabled:opacity-50"
        >
          {guardando ? <Loader2 size={15} className="animate-spin" /> : <Save size={15} />}
          <span>Guardar Cambios de Programación</span>
        </button>
      </div>
    </form>
  )
}
