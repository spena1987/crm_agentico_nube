'use client'

import React, { useEffect, useMemo, useRef, useState } from 'react'
import { ConsultaOftalmo, EstudiosConfigEfectiva, HceConfigMap, PedidoEstudios, PacienteData } from '../types'
import { PRESETS, ESTUDIOS, formatOjoLabel } from '../catalogos'
import { Printer, Trash2, ClipboardList, Send, CheckCircle2, AlertTriangle, RefreshCw } from 'lucide-react'
import { apiFetch } from '@/lib/api'
import { usePermissions } from '@/context/PermissionsContext'
import {
  prescripcionesApi,
  PrescripcionElectronica,
  PrestadorDelegacionEstadoItem,
  newIdempotencyKey,
} from '@/lib/prescripcionesApi'
import SelectorPrestadorDelegado from '@/components/prescripciones/SelectorPrestadorDelegado'
import ModalEmitiendoPrescripcion, { useEmisionModal } from '@/components/prescripciones/ModalEmitiendoPrescripcion'

interface TabPedidosEstudiosProps {
  paciente: PacienteData
  pedidos: PedidoEstudios[]
  prescripciones?: PrescripcionElectronica[]
  consultas?: ConsultaOftalmo[]
  hceConfig?: HceConfigMap
  estudiosConfig?: EstudiosConfigEfectiva | null
  onAddPedido: (pedido: Omit<PedidoEstudios, 'id' | 'paciente_id'>) => Promise<void>
  onAddPedidos?: (
    pedidos: Omit<PedidoEstudios, 'id' | 'paciente_id'>[],
    opts?: { enviarWhatsapp: boolean; telefonoConfirmado: string }
  ) => Promise<void>
  onDeletePedido: (idOrLote: string) => Promise<void>
  onImprimirPedido: (pedido: PedidoEstudios) => void
  onImprimirLotePdf?: (loteId: string) => Promise<void>
  onReenviarLoteWhatsapp?: (loteId: string, telefono: string) => Promise<void>
  onSincronizarLoteGeclisa?: (loteId: string) => Promise<void>
  onRefreshPedidos?: () => Promise<void> | void
}

function getUltimaRxManifiesta(consultas: ConsultaOftalmo[]): { texto: string; fecha: string } | null {
  const sorted = [...consultas].sort((a, b) => (b.fecha || '').localeCompare(a.fecha || ''))
  for (const c of sorted) {
    const od = c.refraccion?.od
    const oi = c.refraccion?.oi
    const hasOd = Boolean(od && (od.esf || od.cil))
    const hasOi = Boolean(oi && (oi.esf || oi.cil))
    if (hasOd || hasOi) {
      const fmt = (o?: any) =>
        o && (o.esf || o.cil)
          ? [o.esf || '0.00', o.cil ? `${o.cil}${o.eje ? `×${o.eje}°` : ''}` : '', o.add ? `Add ${o.add}` : ''].filter(Boolean).join(' ')
          : '—'
      return {
        texto: `OD: ${fmt(od)} | OI: ${fmt(oi)}`,
        fecha: c.fecha ? c.fecha.slice(0, 10) : ''
      }
    }
  }
  return null
}

function isCvcStudy(name: string): boolean {
  return /campo\s*visual|\bcvc\b/i.test(name)
}

export default function TabPedidosEstudios({
  paciente,
  pedidos,
  prescripciones = [],
  consultas = [],
  estudiosConfig,
  onAddPedido,
  onAddPedidos,
  onDeletePedido,
  onImprimirPedido,
  onImprimirLotePdf,
  onReenviarLoteWhatsapp,
  onSincronizarLoteGeclisa,
  onRefreshPedidos,
}: TabPedidosEstudiosProps) {
  const { can, profile } = usePermissions()
  const puedeEmitirDelegado = can('prescripciones', 'emitir_delegado')
  const canFirmarEmitir = can('prescripciones', 'firmar_emitir') && Boolean(profile?.geclisa_pre_id)
  const [prestadorDeleg, setPrestadorDeleg] = useState<PrestadorDelegacionEstadoItem | null>(null)
  const sesionBLista = Boolean(
    prestadorDeleg && prestadorDeleg.permite_emision_delegada && prestadorDeleg.sesion_b_activa
  )
  const [prestadoresLista, setPrestadoresLista] = useState<Array<{ id: string; nombre_apellido: string }>>([])
  const [prestadorAsignadoId, setPrestadorAsignadoId] = useState('')
  const [borradorMsg, setBorradorMsg] = useState<string | null>(null)
  const emisionModal = useEmisionModal()
  const inFlightRef = useRef(false)
  const [fecha, setFecha] = useState(new Date().toISOString().slice(0, 10))
  const [diagnostico, setDiagnostico] = useState('')
  const [ojo, setOjo] = useState<'OD' | 'OI' | 'AO'>('AO')
  const [observaciones, setObservaciones] = useState('')
  const [estudiosSeleccionados, setEstudiosSeleccionados] = useState<string[]>([])
  const [activePreset, setActivePreset] = useState<string>('')
  const ultimaRx = useMemo(() => getUltimaRxManifiesta(consultas), [consultas])
  const [rxCvcOverride, setRxCvcOverride] = useState<string>('')
  const [rxCvcTouched, setRxCvcTouched] = useState(false)
  const [enviarWhatsapp, setEnviarWhatsapp] = useState(true)
  const [telefonoConfirmado, setTelefonoConfirmado] = useState(paciente?.telefono || '')
  const [guardando, setGuardando] = useState(false)
  const [reenviandoLote, setReenviandoLote] = useState<string | null>(null)
  const [sincronizandoGeclisaLote, setSincronizandoGeclisaLote] = useState<string | null>(null)

  useEffect(() => {
    setTelefonoConfirmado(paciente?.telefono || '')
  }, [paciente?.telefono])

  // Catálogo maestro activo (desde backend, con fallback a ESTUDIOS si aún no cargó)
  const estudiosCatalogo = useMemo(() => {
    if (estudiosConfig && Array.isArray(estudiosConfig.estudios_maestro) && estudiosConfig.estudios_maestro.length > 0) {
      return estudiosConfig.estudios_maestro.filter(e => e.activo !== false)
    }
    return ESTUDIOS.map((e, idx) => ({
      id: `fb_${idx}`,
      nombre: e.t,
      texto_default: '',
      orden: idx + 1,
      activo: true
    }))
  }, [estudiosConfig])

  const textoDefaultByNombre = useMemo(() => {
    const map = new Map<string, string>()
    for (const est of estudiosCatalogo) {
      if (est.texto_default?.trim()) {
        map.set(est.nombre, est.texto_default.trim())
      }
    }
    return map
  }, [estudiosCatalogo])

  // Packs efectivos del prestador logueado (sin fallback a PRESETS cuando el backend respondió explícitamente)
  const packsEfectivos = useMemo(() => {
    if (estudiosConfig && Array.isArray(estudiosConfig.packs_efectivos)) {
      return estudiosConfig.packs_efectivos.filter(p => p.activo !== false).map(p => ({
        key: p.id,
        titulo: p.nombre,
        dx: p.diagnostico_default || '',
        obs: p.observaciones_default || '',
        ordenes: (p.estudios || []).map(e => e.nombre).filter(Boolean)
      }))
    }
    return Object.entries(PRESETS).map(([k, v]) => ({
      key: k,
      titulo: v.titulo,
      dx: v.dx,
      obs: '',
      ordenes: v.ordenes
    }))
  }, [estudiosConfig])

  const aplicarPreset = (presetKey: string) => {
    const preset = packsEfectivos.find(p => p.key === presetKey)
    if (!preset) return
    setActivePreset(preset.titulo)
    setEstudiosSeleccionados(preset.ordenes || [])
    setDiagnostico(preset.dx || '')
    if (preset.obs) {
      setObservaciones(preset.obs)
    }
    if ((preset.ordenes || []).some(isCvcStudy) && ultimaRx && !rxCvcTouched) {
      setRxCvcOverride(`${ultimaRx.texto}${ultimaRx.fecha ? ` (${ultimaRx.fecha})` : ''}`)
    }
  }

  const toggleEstudio = (estudioNombre: string) => {
    if (estudiosSeleccionados.includes(estudioNombre)) {
      setEstudiosSeleccionados(estudiosSeleccionados.filter(e => e !== estudioNombre))
    } else {
      const next = [...estudiosSeleccionados, estudioNombre]
      setEstudiosSeleccionados(next)
      if (isCvcStudy(estudioNombre) && ultimaRx && !rxCvcTouched && !rxCvcOverride) {
        setRxCvcOverride(`${ultimaRx.texto}${ultimaRx.fecha ? ` (${ultimaRx.fecha})` : ''}`)
      }
    }
  }

  const tieneCvc = estudiosSeleccionados.some(isCvcStudy)
  const rxCvcValor = rxCvcTouched
    ? rxCvcOverride
    : (rxCvcOverride || (ultimaRx ? `${ultimaRx.texto}${ultimaRx.fecha ? ` (${ultimaRx.fecha})` : ''}` : ''))

  const estudiosConTextoDefault = useMemo(
    () =>
      estudiosSeleccionados
        .map(nombre => ({ nombre, texto: textoDefaultByNombre.get(nombre) || '' }))
        .filter(x => Boolean(x.texto)),
    [estudiosSeleccionados, textoDefaultByNombre]
  )

  const handleGuardar = async () => {
    if (estudiosSeleccionados.length === 0) {
      alert('Seleccione al menos un estudio para la orden médica.')
      return
    }
    setGuardando(true)
    try {
      const obsTrim = observaciones.trim()
      const batch: Omit<PedidoEstudios, 'id' | 'paciente_id'>[] = estudiosSeleccionados.map(est => {
        const textoEstudio = textoDefaultByNombre.get(est) || ''
        const obsFinal = isCvcStudy(est) && rxCvcValor.trim()
          ? `${obsTrim ? `${obsTrim} · ` : ''}Rx manifiesta: ${rxCvcValor.trim()}`
          : obsTrim
        return {
          fecha,
          grupo_preset: activePreset || undefined,
          titulo: est,
          estudio_nombre: est,
          texto_estudio: textoEstudio,
          diagnostico,
          ojo,
          estudios: [est],
          items: [est],
          observaciones: obsFinal
        }
      })
      if (!canFirmarEmitir) {
        if (!prestadorAsignadoId) {
          alert('Seleccioná el médico firmante para enviar el borrador a la Bandeja de Firma.')
          return
        }
        setBorradorMsg(null)
        await prescripcionesApi.crearBorrador({
          tipo: 'pedido_estudios',
          origen: 'historia_clinica',
          paciente_id: paciente.id,
          prestador_asignado_id: prestadorAsignadoId,
          idempotency_key: newIdempotencyKey(),
          diagnostico: diagnostico || undefined,
          datos_estudios_json: { pedidos: batch },
        })
        setBorradorMsg('Borrador de pedido de estudios enviado a la Bandeja de Firma Médica.')
        setEstudiosSeleccionados([])
        setObservaciones('')
        setActivePreset('')
        await onRefreshPedidos?.()
        return
      }
      // Flujo unificado: médicos (o delegados con sesión B activa) emiten electrónicamente en Geclisa/QBI2
      if (canFirmarEmitir || puedeEmitirDelegado) {
        if (puedeEmitirDelegado && (!prestadorDeleg?.prestador_id || !sesionBLista)) {
          alert('Seleccioná el prestador responsable y cargá su sesión B antes de emitir.')
          return
        }
        if (inFlightRef.current) return
        inFlightRef.current = true
        setBorradorMsg(null)
        emisionModal.startLoading()
        try {
          const payload: Record<string, any> = {
            tipo: 'pedido_estudios',
            origen: 'historia_clinica',
            paciente_id: paciente.id,
            idempotency_key: newIdempotencyKey(),
            diagnostico: diagnostico || undefined,
            datos_estudios_json: { pedidos: batch },
            enviar_whatsapp: enviarWhatsapp,
            telefono_confirmado: telefonoConfirmado.trim() || undefined,
          }
          if (puedeEmitirDelegado && prestadorDeleg?.prestador_id) {
            payload.prestador_id = prestadorDeleg.prestador_id
          }
          const emitRes = await prescripcionesApi.emitirDirecto(payload)
          const p = emitRes.prescripcion
          setBorradorMsg(
            p.estado === 'emitida_electronica'
              ? 'Orden de estudios emitida y firmada electrónicamente en QBI2.'
              : `Orden de estudios emitida en contingencia local: ${p.fallback_motivo || 'sin validación QBI2'}.`
          )
          emisionModal.showFromPrescripcionResult(emitRes, {
            pdfId: p.estado !== 'error_emision' ? p.id : undefined,
          })
          setEstudiosSeleccionados([])
          setObservaciones('')
          setActivePreset('')
          await onRefreshPedidos?.()
          return
        } catch (err: any) {
          if (err?.status === 401) {
            emisionModal.close()
          } else {
            emisionModal.showFromError(err)
          }
          return
        } finally {
          inFlightRef.current = false
        }
      }
      if (onAddPedidos) {
        await onAddPedidos(batch, {
          enviarWhatsapp,
          telefonoConfirmado: telefonoConfirmado.trim()
        })
      } else {
        for (const item of batch) {
          await onAddPedido(item)
        }
      }
    } finally {
      setGuardando(false)
    }
  }

  // Agrupar historial por lote_id (orden cronológico descendente: primero lo más reciente)
  const lotesAgrupados = useMemo(() => {
    const groups = new Map<string, PedidoEstudios[]>()
    for (const p of pedidos) {
      const key = p.lote_id || p.id
      const arr = groups.get(key) || []
      arr.push(p)
      groups.set(key, arr)
    }
    return Array.from(groups.entries())
      .map(([loteId, items]) => ({
        loteId,
        items,
        first: items[0]
      }))
      .sort((a, b) => {
        const fechaA = (a.first.fecha || '').slice(0, 10)
        const fechaB = (b.first.fecha || '').slice(0, 10)
        if (fechaB !== fechaA) return fechaB.localeCompare(fechaA)
        const createdA = a.first.created_at || ''
        const createdB = b.first.created_at || ''
        if (createdB !== createdA) return createdB.localeCompare(createdA)
        return (b.loteId || '').localeCompare(a.loteId || '')
      })
  }, [pedidos])

  return (
    <div className="space-y-4 text-[#16323f]">
      {/* Editor de Orden de Estudios */}
      <div className="bg-white border border-[#dde6ec] rounded-lg p-3 shadow-sm text-xs space-y-3">
        <div className="flex items-center justify-between pb-1.5 border-b border-[#eef3f6]">
          <h2 className="text-xs font-black uppercase text-[#0e7c86] tracking-wider flex items-center gap-1.5">
            <ClipboardList className="w-3.5 h-3.5" />
            Nueva Orden Médica de Estudios (1 orden por estudio)
          </h2>
          <span className="text-[10px] text-[#728a99]">
            PDF multipágina A5 apaisada · envío automático por WhatsApp
          </span>
        </div>

        {/* Packs efectivos del prestador */}
        <div>
          <label className="text-[9.5px] uppercase font-black text-[#728a99] block mb-1">
            Packs asignados al prestador ({packsEfectivos.length})
          </label>
          {packsEfectivos.length === 0 ? (
            <div className="text-[11px] text-[#728a99] italic">
              No tenés packs asignados. Podés seleccionar estudios individuales abajo.
            </div>
          ) : (
            <div className="flex flex-wrap gap-1.5">
              {packsEfectivos.map(pk => (
                <button
                  key={pk.key}
                  type="button"
                  onClick={() => aplicarPreset(pk.key)}
                  className={`px-2.5 py-1 rounded font-bold text-xs border transition-colors ${
                    activePreset === pk.titulo
                      ? 'bg-[#0e7c86] text-white border-[#0e7c86]'
                      : 'bg-[#e4f3f4] hover:bg-[#c3e2e4] text-[#0e7c86] border-[#c3e2e4]'
                  }`}
                >
                  + {pk.titulo}
                </button>
              ))}
            </div>
          )}
        </div>

        {puedeEmitirDelegado && (
          <SelectorPrestadorDelegado
            modo="B"
            selectedPrestadorId={prestadorDeleg?.prestador_id || ''}
            onSelectPrestador={setPrestadorDeleg}
          />
        )}

        <div className="grid grid-cols-1 md:grid-cols-12 gap-2">
          <div className="md:col-span-3">
            <label className="text-[9px] uppercase font-bold text-[#728a99] block mb-0.5">Fecha</label>
            <input
              type="date"
              value={fecha}
              onChange={e => setFecha(e.target.value)}
              className="w-full border border-[#dde6ec] rounded px-2 py-1 text-xs"
            />
          </div>
          <div className="md:col-span-3">
            <label className="text-[9px] uppercase font-bold text-[#728a99] block mb-0.5">Ojo</label>
            <select
              value={ojo}
              onChange={e => setOjo(e.target.value as 'AO' | 'OD' | 'OI')}
              className="w-full border border-[#dde6ec] rounded px-2 py-1 bg-white text-xs font-bold"
            >
              <option value="AO">Ambos ojos</option>
              <option value="OD">Ojo derecho</option>
              <option value="OI">Ojo izquierdo</option>
            </select>
          </div>
          <div className="md:col-span-6">
            <label className="text-[9px] uppercase font-bold text-[#728a99] block mb-0.5">Diagnóstico / Justificación Clínica</label>
            <input
              type="text"
              placeholder="Catarata senil / Evaluación queratocono / Evaluación refractiva..."
              value={diagnostico}
              onChange={e => setDiagnostico(e.target.value)}
              className="w-full border border-[#dde6ec] rounded px-2 py-1 text-xs"
            />
          </div>
        </div>

        {/* Selección individual de estudios desde catálogo maestro */}
        <div>
          <label className="text-[9.5px] uppercase font-black text-[#728a99] block mb-1.5">
            Estudios Solicitados ({estudiosSeleccionados.length})
          </label>
          <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 gap-1.5 bg-[#f7fafb] p-2.5 rounded-lg border border-[#dde6ec] max-h-56 overflow-y-auto">
            {estudiosCatalogo.map(est => {
              const checked = estudiosSeleccionados.includes(est.nombre)
              return (
                <label
                  key={est.id}
                  onClick={() => toggleEstudio(est.nombre)}
                  className={`flex items-center gap-2 p-1.5 rounded cursor-pointer text-xs border transition-colors ${
                    checked
                      ? 'bg-white border-[#0e7c86] font-bold text-[#0e7c86]'
                      : 'border-transparent hover:bg-white text-[#16323f]'
                  }`}
                >
                  <input
                    type="checkbox"
                    checked={checked}
                    onChange={() => {}}
                    className="rounded text-[#0e7c86] accent-[#0e7c86]"
                  />
                  <span>{est.nombre}</span>
                </label>
              )
            })}
          </div>
        </div>

        {estudiosConTextoDefault.length > 0 && (
          <div className="bg-[#f0f7f8] border border-[#bfe0e3] rounded-lg p-2.5 space-y-1">
            <div className="text-[9.5px] uppercase font-black text-[#0e7c86]">
              Texto precargado incluido por estudio
            </div>
            {estudiosConTextoDefault.map(item => (
              <div key={item.nombre} className="text-[11px] text-[#16323f]">
                <strong>{item.nombre}:</strong> {item.texto}
              </div>
            ))}
          </div>
        )}

        {tieneCvc && (
          <div className="bg-amber-50/60 border border-amber-200 rounded-lg p-2.5 space-y-1">
            <label className="text-[9.5px] uppercase font-black text-amber-800 block">
              Refracción manifiesta para Campo Visual Computarizado (CVC)
            </label>
            <input
              type="text"
              value={rxCvcValor}
              onChange={e => {
                setRxCvcTouched(true)
                setRxCvcOverride(e.target.value)
              }}
              placeholder="Ej: OD: -1.50 -0.50×90° | OI: -1.25 (editable)"
              className="w-full border border-amber-300 bg-white rounded px-2 py-1 text-xs font-medium"
            />
            {ultimaRx && (
              <p className="text-[10px] text-amber-700">
                Tomada automáticamente de la última refracción subjetiva ({ultimaRx.fecha || 'reciente'}). Podés editarla manualmente.
              </p>
            )}
          </div>
        )}

        <div>
          <label className="text-[9px] uppercase font-bold text-[#728a99] block mb-0.5">Observaciones adicionales del médico</label>
          <input
            type="text"
            placeholder="Indicaciones o aclaraciones que se sumarán a cada orden..."
            value={observaciones}
            onChange={e => setObservaciones(e.target.value)}
            className="w-full border border-[#dde6ec] rounded px-2 py-1 text-xs"
          />
        </div>

        {/* Patrón WhatsApp al emitir + botón Generar */}
        {borradorMsg && (
          <div className="rounded-md px-3 py-2 text-[11px] bg-emerald-50 border border-emerald-200 text-emerald-800">
            {borradorMsg}
          </div>
        )}
        <div className="flex flex-wrap items-center justify-between gap-3 pt-2 border-t border-[#eef3f6]">
          <div className="flex flex-wrap items-center gap-2">
            {!canFirmarEmitir && (
              <select
                value={prestadorAsignadoId}
                onChange={e => setPrestadorAsignadoId(e.target.value)}
                onFocus={() => {
                  if (prestadoresLista.length === 0) {
                    apiFetch('/api/prestadores?activo=true')
                      .then(r => (r.ok ? r.json() : []))
                      .then(data => {
                        const list = Array.isArray(data) ? data : data?.prestadores || []
                        setPrestadoresLista(list)
                      })
                      .catch(() => {})
                  }
                }}
                className="border border-amber-300 bg-amber-50 rounded px-2 py-1 text-xs font-semibold text-amber-900"
              >
                <option value="">Seleccionar médico firmante...</option>
                {prestadoresLista.map(pr => (
                  <option key={pr.id} value={pr.id}>{pr.nombre_apellido}</option>
                ))}
              </select>
            )}
            {canFirmarEmitir && (
              <>
                <label className="inline-flex items-center gap-1.5 text-xs font-semibold text-[#16323f] cursor-pointer">
                  <input
                    type="checkbox"
                    checked={enviarWhatsapp}
                    onChange={e => setEnviarWhatsapp(e.target.checked)}
                    className="accent-[#0e7c86]"
                  />
                  Enviar por WhatsApp al emitir
                </label>
                {enviarWhatsapp && (
                  <input
                    type="text"
                    value={telefonoConfirmado}
                    onChange={e => setTelefonoConfirmado(e.target.value)}
                    placeholder="Teléfono WhatsApp destino"
                    className="rounded-lg border border-[#dde6ec] px-2.5 py-1 text-xs w-48 focus:border-[#0e7c86] outline-none"
                  />
                )}
              </>
            )}
          </div>

          <button
            type="button"
            disabled={guardando || (puedeEmitirDelegado && !sesionBLista)}
            onClick={handleGuardar}
            className="px-4 py-1.5 bg-[#0e7c86] hover:bg-[#0a636b] text-white rounded text-xs font-bold transition-colors disabled:opacity-50 flex items-center gap-1.5"
          >
            <Send className="w-3.5 h-3.5" />
            {guardando
              ? (canFirmarEmitir ? 'Emitiendo...' : 'Enviando a bandeja...')
              : canFirmarEmitir
              ? `Emitir ${estudiosSeleccionados.length || ''} ${estudiosSeleccionados.length === 1 ? 'Orden' : 'Órdenes'}`
              : 'Enviar a Bandeja de Firma'}
          </button>
        </div>
      </div>

      {/* Historial de Órdenes Agrupadas por Lote */}
      <div className="bg-white border border-[#dde6ec] rounded-lg p-3 shadow-sm text-xs">
        <h2 className="text-xs font-black uppercase text-[#0e7c86] tracking-wider pb-1 mb-3 border-b border-[#eef3f6]">
          Órdenes de Estudios Emitidas ({lotesAgrupados.length} lotes · {pedidos.length} órdenes)
        </h2>

        {lotesAgrupados.length === 0 ? (
          <div className="py-6 text-center text-xs text-[#728a99] italic">
            No hay pedidos de estudios registrados para este paciente.
          </div>
        ) : (
          <div className="space-y-2.5">
            {lotesAgrupados.map(({ loteId, items, first }) => {
              const prescId = first.prescripcion_id || items.find(it => it.prescripcion_id)?.prescripcion_id || null
              const presc = prescId ? prescripciones.find(pr => pr.id === prescId) : undefined
              const esAnulada = presc?.estado === 'anulada' || first.whatsapp_status === 'anulado'
              const waStatus = presc?.whatsapp_status || first.whatsapp_status
              const todosEnGeclisa = items.every(it => Boolean(it.geclisa_im_id))
              const geclisaErrorMsg = items.find(it => it.geclisa_error)?.geclisa_error
              return (
                <div
                  key={loteId}
                  className={`p-3 rounded-lg border space-y-2 ${esAnulada ? 'border-slate-300 bg-slate-50 opacity-75' : 'border-[#dde6ec] bg-[#f7fafb]'}`}
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-mono font-bold text-xs">
                        {first.fecha ? first.fecha.slice(0, 10) : 'Sin fecha'}
                      </span>
                      <span className="text-[10px] font-black px-2 py-0.5 rounded bg-[#e4f3f4] text-[#0e7c86] border border-[#c3e2e4]">
                        {formatOjoLabel(first.ojo)}
                      </span>
                      {first.diagnostico && (
                        <span className="text-[#0e7c86] font-semibold">({first.diagnostico})</span>
                      )}
                      {esAnulada ? (
                        <span className="text-[10px] font-bold px-2 py-0.5 rounded bg-slate-200 text-slate-700 border border-slate-300">
                          Anulada
                        </span>
                      ) : prescId ? (
                        <span className="text-[10px] font-bold px-2 py-0.5 rounded bg-emerald-50 text-emerald-700 border border-emerald-200 inline-flex items-center gap-1">
                          <CheckCircle2 className="w-3 h-3" />
                          {presc?.estado === 'emitida_fallback_local' ? 'Contingencia local' : `Firmada QBI2 (#${first.geclisa_im_id || ''})`}
                        </span>
                      ) : todosEnGeclisa ? (
                        <span className="text-[10px] font-bold px-2 py-0.5 rounded bg-[#e6f5ec] text-[#1a7f4b] border border-[#b8e5cb] inline-flex items-center gap-1">
                          <CheckCircle2 className="w-3 h-3" />
                          Geclisa ({items.length === 1 ? `#${first.geclisa_im_id}` : `${items.length}/${items.length}`})
                        </span>
                      ) : geclisaErrorMsg ? (
                        <span
                          className="text-[10px] font-bold px-2 py-0.5 rounded bg-amber-50 text-amber-800 border border-amber-300 inline-flex items-center gap-1"
                          title={geclisaErrorMsg}
                        >
                          <AlertTriangle className="w-3 h-3" />
                          Geclisa pendiente
                        </span>
                      ) : null}
                      {!esAnulada && waStatus === 'enviado' && (
                        <span className="text-[10px] font-bold px-2 py-0.5 rounded bg-emerald-50 text-emerald-700 border border-emerald-200 inline-flex items-center gap-1">
                          <CheckCircle2 className="w-3 h-3" />
                          WhatsApp enviado
                        </span>
                      )}
                      {!esAnulada && (waStatus === 'error' || waStatus === 'fallido') && (
                        <span
                          className="text-[10px] font-bold px-2 py-0.5 rounded bg-red-50 text-red-700 border border-red-200 inline-flex items-center gap-1"
                          title={presc?.whatsapp_error || first.whatsapp_error || undefined}
                        >
                          <AlertTriangle className="w-3 h-3" />
                          WhatsApp error
                        </span>
                      )}
                    </div>

                    <div className="flex flex-wrap items-center gap-1.5">
                      {prescId ? (
                        <button
                          type="button"
                          onClick={() => void prescripcionesApi.abrirPdf(prescId).catch(err => alert(err?.message || 'No se pudo abrir el PDF firmado.'))}
                          className="px-2.5 py-1 bg-white border border-[#dde6ec] hover:bg-[#e4f3f4] text-[#0e7c86] rounded text-xs font-bold flex items-center gap-1"
                        >
                          <Printer className="w-3.5 h-3.5" />
                          PDF QBI2 ({items.length} {items.length === 1 ? 'hoja' : 'hojas'})
                        </button>
                      ) : onImprimirLotePdf ? (
                        <button
                          type="button"
                          onClick={() => onImprimirLotePdf(loteId)}
                          className="px-2.5 py-1 bg-white border border-[#dde6ec] hover:bg-[#e4f3f4] text-[#0e7c86] rounded text-xs font-bold flex items-center gap-1"
                        >
                          <Printer className="w-3.5 h-3.5" />
                          PDF A5 ({items.length} {items.length === 1 ? 'hoja' : 'hojas'})
                        </button>
                      ) : (
                        <button
                          type="button"
                          onClick={() => onImprimirPedido(first)}
                          className="px-2.5 py-1 bg-white border border-[#dde6ec] hover:bg-[#e4f3f4] text-[#0e7c86] rounded text-xs font-bold flex items-center gap-1"
                        >
                          <Printer className="w-3.5 h-3.5" />
                          Imprimir
                        </button>
                      )}

                      {!prescId && !todosEnGeclisa && onSincronizarLoteGeclisa && (
                        <button
                          type="button"
                          disabled={sincronizandoGeclisaLote === loteId}
                          onClick={async () => {
                            setSincronizandoGeclisaLote(loteId)
                            try {
                              await onSincronizarLoteGeclisa(loteId)
                            } finally {
                              setSincronizandoGeclisaLote(null)
                            }
                          }}
                          className="px-2.5 py-1 bg-amber-50 hover:bg-amber-100 disabled:opacity-50 text-amber-800 border border-amber-300 rounded text-xs font-bold flex items-center gap-1"
                        >
                          <RefreshCw className={`w-3 h-3 ${sincronizandoGeclisaLote === loteId ? 'animate-spin' : ''}`} />
                          {sincronizandoGeclisaLote === loteId ? 'Sincronizando...' : 'Reintentar Geclisa'}
                        </button>
                      )}

                      {!esAnulada && (prescId || onReenviarLoteWhatsapp) && (
                        <button
                          type="button"
                          disabled={reenviandoLote === loteId}
                          onClick={async () => {
                            const tel = window.prompt('Teléfono WhatsApp destino:', telefonoConfirmado || paciente?.telefono || '')
                            if (tel === null) return
                            setReenviandoLote(loteId)
                            try {
                              if (prescId) {
                                await prescripcionesApi.enviarWhatsapp(prescId, tel)
                                await onRefreshPedidos?.()
                                alert('Orden electrónica enviada por WhatsApp con éxito.')
                              } else if (onReenviarLoteWhatsapp) {
                                await onReenviarLoteWhatsapp(loteId, tel)
                              }
                            } catch (err: any) {
                              alert(err?.message || 'Error al reenviar por WhatsApp.')
                            } finally {
                              setReenviandoLote(null)
                            }
                          }}
                          className="px-2.5 py-1 bg-emerald-600 hover:bg-emerald-700 disabled:opacity-50 text-white rounded text-xs font-bold flex items-center gap-1"
                        >
                          <Send className="w-3 h-3" />
                          {reenviandoLote === loteId ? 'Enviando...' : waStatus === 'enviado' ? 'Reenviar WA' : 'Enviar WA'}
                        </button>
                      )}

                      {!esAnulada && (
                        <button
                          type="button"
                          onClick={async () => {
                            if (prescId) {
                              const nombres = items
                                .map((it) => it.estudio_nombre || (it.estudios || it.items)?.join(' · ') || it.titulo)
                                .filter(Boolean)
                                .join(' · ')
                              const fechaTxt = items[0]?.fecha ? String(items[0].fecha).slice(0, 10) : ''
                              emisionModal.iniciarAnulacion(
                                {
                                  id: prescId,
                                  version: presc?.version ?? 1,
                                  docLabel: 'orden de estudios',
                                  docSummary: [fechaTxt, nombres].filter(Boolean).join(' • '),
                                  notificarWhatsapp: waStatus === 'enviado',
                                  esDelegadaCaminoB: Boolean(
                                    presc?.es_delegada && presc?.modo_emision === 'delegada_sesion_redis'
                                  ),
                                },
                                {
                                  onUpdated: onRefreshPedidos,
                                }
                              )
                            } else if (confirm(`¿Eliminar este lote de ${items.length} orden(es)?`)) {
                              await onDeletePedido(loteId)
                            }
                          }}
                          className="p-1 text-[#9db0bc] hover:text-red-600 rounded"
                          title={prescId ? 'Anular orden electrónica' : 'Eliminar lote'}
                        >
                          <Trash2 className="w-3.5 h-3.5" />
                        </button>
                      )}
                    </div>
                  </div>

                  <ul className="space-y-1 pl-2 border-l-2 border-[#bfe0e3]">
                    {items.map(it => (
                      <li key={it.id} className="text-[11px] flex items-center justify-between gap-2">
                        <div>
                          <span className={`font-bold ${esAnulada ? 'line-through text-slate-500' : 'text-[#16323f]'}`}>
                            {it.estudio_nombre || (it.estudios || it.items)?.join(' · ') || it.titulo}
                          </span>
                          {(it.texto_estudio || it.observaciones) && (
                            <span className="text-[#597182] ml-1.5">
                              — {[it.texto_estudio, it.observaciones].filter(Boolean).join(' · ')}
                            </span>
                          )}
                        </div>
                        {!prescId && items.length > 1 && (
                          <button
                            type="button"
                            onClick={() => {
                              if (confirm('¿Eliminar esta orden individual?')) {
                                onDeletePedido(it.id)
                              }
                            }}
                            className="text-[#9db0bc] hover:text-red-600 p-0.5"
                            title="Eliminar esta orden"
                          >
                            <Trash2 className="w-3 h-3" />
                          </button>
                        )}
                      </li>
                    ))}
                  </ul>
                </div>
              )
            })}
          </div>
        )}
      </div>

      <ModalEmitiendoPrescripcion
        state={emisionModal.state}
        onClose={emisionModal.close}
        onConfirmAnulacion={emisionModal.confirmarAnulacion}
      />
    </div>
  )
}
