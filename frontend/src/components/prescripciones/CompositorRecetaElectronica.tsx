'use client'

import React, { useEffect, useState } from 'react'
import {
  AlertTriangle,
  CheckCircle2,
  KeyRound,
  Pill,
  Plus,
  Search,
  Send,
  Trash2,
} from 'lucide-react'
import {
  DuracionMedicacionItem,
  EstadoPreflightDelegado,
  FrecuenciaMedicacionItem,
  HabilitacionResponse,
  MedicamentoBuscarItem,
  newIdempotencyKey,
  PlanCoberturaGeclisa,
  prescripcionesApi,
  PrescripcionElectronica,
  PrestadorDelegacionEstadoItem,
  RecetaMedicamentoPayloadItem,
  SesionGeclisaEstado,
} from '@/lib/prescripcionesApi'
import { usePermissions } from '@/context/PermissionsContext'
import ModalSesionGeclisa from './ModalSesionGeclisa'

const ESTADO_PREFLIGHT_LABEL: Record<EstadoPreflightDelegado, { text: string; cls: string }> = {
  listo_receta_c: { text: 'Listo (Receta - Camino C)', cls: 'bg-emerald-100 text-emerald-800 border-emerald-200' },
  listo_indicacion_b: { text: 'Listo (Indicación - Camino B)', cls: 'bg-emerald-100 text-emerald-800 border-emerald-200' },
  sesion_medica_vencida: { text: 'Sesión médica vencida', cls: 'bg-amber-100 text-amber-900 border-amber-200' },
  falta_firma: { text: 'Falta firma', cls: 'bg-red-100 text-red-800 border-red-200' },
  falta_refeps: { text: 'REFEPS incompleto', cls: 'bg-red-100 text-red-800 border-red-200' },
  delegacion_deshabilitada: { text: 'Delegación deshabilitada', cls: 'bg-slate-100 text-slate-700 border-slate-200' },
}

const DEFAULT_FRECUENCIAS: FrecuenciaMedicacionItem[] = [
  { id: 1, value: '1c/8 hs' },
  { id: 2, value: '1c/4hs' },
  { id: 4, value: '1c/6hs' },
  { id: 3, value: '1c/12hs' },
]

const DEFAULT_DURACIONES: DuracionMedicacionItem[] = [
  { madId: 1, madDescripcion: '1 día' },
  { madId: 2, madDescripcion: '3 días' },
  { madId: 3, madDescripcion: '5 días' },
  { madId: 4, madDescripcion: '7 días' },
  { madId: 5, madDescripcion: '10 días' },
  { madId: 6, madDescripcion: '14 días' },
  { madId: 7, madDescripcion: '21 días' },
  { madId: 8, madDescripcion: '30 días' },
  { madId: 9, madDescripcion: '60 días' },
  { madId: 10, madDescripcion: '90 días' },
  { madId: 11, madDescripcion: '180 días' },
  { madId: 12, madDescripcion: '365 días' },
  { madId: 13, madDescripcion: 'Crónico' },
]

interface CompositorRecetaElectronicaProps {
  pacienteId: string
  pacienteDni?: string | null
  pacienteTelefono?: string | null
  consultaId?: string | null
  diagnosticoInicial?: string
  sesionGeclisa: SesionGeclisaEstado | null
  onSolicitarLoginGeclisa: () => void
  onEmitida: (res: { prescripcion: PrescripcionElectronica; whatsapp?: any }) => void
}

export default function CompositorRecetaElectronica({
  pacienteId,
  pacienteDni,
  pacienteTelefono,
  consultaId,
  diagnosticoInicial = '',
  sesionGeclisa,
  onSolicitarLoginGeclisa,
  onEmitida,
}: CompositorRecetaElectronicaProps) {
  const { can } = usePermissions()
  const puedeEmitirDelegado = can('prescripciones', 'emitir_delegado')
  const [prestadoresDeleg, setPrestadoresDeleg] = useState<PrestadorDelegacionEstadoItem[]>([])
  const [prestadoresDelegError, setPrestadoresDelegError] = useState<string | null>(null)
  const [selectedPrestadorId, setSelectedPrestadorId] = useState<string>('')
  const [modalDelegadoOpen, setModalDelegadoOpen] = useState(false)
  const [duplicadoPendienteMsg, setDuplicadoPendienteMsg] = useState<string | null>(null)

  const [habilitacion, setHabilitacion] = useState<HabilitacionResponse | null>(null)
  const [selectedPlanIdx, setSelectedPlanIdx] = useState<number>(0)
  const [esParticular, setEsParticular] = useState(false)
  const [forzarMedicacionActiva, setForzarMedicacionActiva] = useState(false)
  const [diagnostico, setDiagnostico] = useState(diagnosticoInicial)
  const [espId, setEspId] = useState<number>(37)
  const [enviarWhatsapp, setEnviarWhatsapp] = useState(true)
  const [telefonoConfirmado, setTelefonoConfirmado] = useState(pacienteTelefono || '')

  const [queryMed, setQueryMed] = useState('')
  const [porDroga, setPorDroga] = useState(false)
  const [buscando, setBuscando] = useState(false)
  const [resultadosMed, setResultadosMed] = useState<MedicamentoBuscarItem[]>([])

  const [items, setItems] = useState<RecetaMedicamentoPayloadItem[]>([])
  const [duraciones, setDuraciones] = useState<DuracionMedicacionItem[]>(DEFAULT_DURACIONES)
  const [frecuencias, setFrecuencias] = useState<FrecuenciaMedicacionItem[]>(DEFAULT_FRECUENCIAS)
  const [idemKey, setIdemKey] = useState<string>(() => newIdempotencyKey())
  const [emitiendo, setEmitiendo] = useState(false)
  const [errorMsg, setErrorMsg] = useState<string | null>(null)
  const [bannerFallback, setBannerFallback] = useState<string | null>(null)

  useEffect(() => {
    setTelefonoConfirmado(pacienteTelefono || '')
  }, [pacienteTelefono])

  useEffect(() => {
    prescripcionesApi
      .listarDuracionesMedicacion()
      .then((res) => {
        if (Array.isArray(res.items) && res.items.length > 0) {
          setDuraciones(res.items)
        }
      })
      .catch(() => {})

    prescripcionesApi
      .listarFrecuenciasMedicacion()
      .then((res) => {
        if (Array.isArray(res.items) && res.items.length > 0) {
          setFrecuencias(res.items)
        }
      })
      .catch(() => {})
  }, [])

  const cargarPrestadoresDelegacion = async () => {
    if (!puedeEmitirDelegado) return
    setPrestadoresDelegError(null)
    try {
      const res = await prescripcionesApi.getEstadoPrestadoresDelegacion()
      const list = Array.isArray(res.items) ? res.items : []
      setPrestadoresDeleg(list)
      if (!selectedPrestadorId) {
        const primeroHabilitado = list.find((p) => p.permite_emision_delegada) || list[0]
        if (primeroHabilitado) setSelectedPrestadorId(primeroHabilitado.prestador_id)
      }
    } catch (err: any) {
      setPrestadoresDeleg([])
      setPrestadoresDelegError(
        err?.message || 'No se pudo cargar la lista de prestadores delegados desde el backend.'
      )
    }
  }

  useEffect(() => {
    if (puedeEmitirDelegado) {
      cargarPrestadoresDelegacion()
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [puedeEmitirDelegado])

  const prestadorDelegSeleccionado =
    puedeEmitirDelegado ? prestadoresDeleg.find((p) => p.prestador_id === selectedPrestadorId) || null : null

  useEffect(() => {
    if (!pacienteDni) return
    prescripcionesApi
      .getHabilitacion({ paciente_dni: pacienteDni })
      .then((h) => setHabilitacion(h))
      .catch(() => {})
  }, [pacienteDni])

  const planes: PlanCoberturaGeclisa[] = habilitacion?.planes || []
  const planActual = !esParticular && planes[selectedPlanIdx] ? planes[selectedPlanIdx] : null

  const handleBuscarMed = async () => {
    if (queryMed.trim().length < 2) return
    setBuscando(true)
    setErrorMsg(null)
    try {
      const res = await prescripcionesApi.buscarMedicamentos(queryMed.trim(), porDroga, planActual?.os_id || null)
      setResultadosMed(res.items || [])
    } catch (err: any) {
      setErrorMsg(err?.message || 'Error consultando vademécum Geclisa.')
    } finally {
      setBuscando(false)
    }
  }

  const handleAgregarMed = (med: MedicamentoBuscarItem) => {
    const defDur = duraciones.find((d) => d.madId === 4) || duraciones[0] || { madId: 4, madDescripcion: '7 días' }
    const defFrec = frecuencias.find((f) => f.value === '1c/8 hs') || frecuencias[0] || { id: 1, value: '1c/8 hs' }
    setItems((prev) => [
      ...prev,
      {
        nroreg: Number(med.nroreg) || 0,
        generico: (med.generico || '').trim(),
        presentacion: (med.presentacion || '').trim(),
        sugerencia: (med.sugerencia || '').trim(),
        cant: 1,
        dosis: '1 gota',
        frecuencia: defFrec.value,
        madId: defDur.madId,
        madDescripcion: defDur.madDescripcion,
        observaciones: '',
      },
    ])
    setResultadosMed([])
    setQueryMed('')
  }

  const handleUpdateItem = (idx: number, patch: Partial<RecetaMedicamentoPayloadItem>) => {
    setItems((prev) => prev.map((it, i) => (i === idx ? { ...it, ...patch } : it)))
  }

  const handleEmitir = async (confirmarDuplicado = false) => {
    if (items.length === 0) {
      setErrorMsg('Agregá al menos un medicamento desde el buscador del vademécum.')
      return
    }
    const sinGenerico = items.findIndex((it) => !it.generico.trim())
    if (sinGenerico >= 0) {
      setErrorMsg(`El medicamento #${sinGenerico + 1} requiere denominación genérica obligatoria (Ley 25.649).`)
      return
    }
    if (puedeEmitirDelegado && !selectedPrestadorId) {
      setErrorMsg('Seleccioná el prestador responsable para emitir la receta delegada.')
      return
    }
    if (!sesionGeclisa?.activa) {
      onSolicitarLoginGeclisa()
      return
    }

    setEmitiendo(true)
    setErrorMsg(null)
    setBannerFallback(null)
    setDuplicadoPendienteMsg(null)
    try {
      const payload: Record<string, any> = {
        tipo: 'receta',
        origen: 'historia_clinica',
        paciente_id: pacienteId,
        consulta_id: consultaId || null,
        idempotency_key: idemKey,
        geclisa_ficha_id: habilitacion?.ficha?.fichaId || null,
        diagnostico: diagnostico.trim() || 'Control oftalmológico',
        plan_id: planActual?.plan_id || null,
        os_plan: esParticular ? 'PARTICULAR' : planActual?.obra_social || '',
        nro_afiliado: esParticular ? '' : planActual?.nro_afiliado || '',
        esp_id: espId,
        detalle_medicamentos: items.map((it) => ({
          ...it,
          forzarNuevoRegistroMedicacionActiva: forzarMedicacionActiva,
        })),
        enviar_whatsapp: enviarWhatsapp,
        telefono_confirmado: enviarWhatsapp ? telefonoConfirmado : null,
      }
      if (puedeEmitirDelegado && selectedPrestadorId) {
        payload.prestador_id = selectedPrestadorId
      }
      if (confirmarDuplicado) {
        payload.confirmar_duplicado = true
      }
      const res = await prescripcionesApi.emitirDirecto(payload)
      if (res.prescripcion.estado === 'emitida_fallback_local') {
        const extra = res.prescripcion.estado_emision_externa === 'requiere_revision'
          ? ' Emisión delegada en revisión: NO se envió automáticamente por WhatsApp.'
          : ''
        setBannerFallback(
          (res.prescripcion.fallback_motivo ||
            'Emitida como registro interno SIN validez electrónica.') + extra
        )
      }
      setItems([])
      setForzarMedicacionActiva(false)
      setIdemKey(newIdempotencyKey())
      onEmitida(res)
    } catch (err: any) {
      if (err?.status === 401) {
        onSolicitarLoginGeclisa()
      }
      if (err?.status === 409 && String(err?.message || '').includes('DUPLICADO_RECIENTE')) {
        setDuplicadoPendienteMsg(
          'Ya existe una receta idéntica para este paciente y médico en los últimos 2 minutos. Confirmá si querés reemitir.'
        )
      } else {
        setErrorMsg(err?.message || 'Error al emitir receta electrónica.')
        if (err?.status && err.status !== 504) {
          setIdemKey(newIdempotencyKey())
        }
      }
    } finally {
      setEmitiendo(false)
    }
  }

  return (
    <div className="space-y-4 rounded-2xl border border-slate-200 bg-white p-4 shadow-xs">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 pb-3">
        <div className="flex items-center gap-2">
          <Pill className="h-5 w-5 text-teal-600" />
          <div>
            <h4 className="text-sm font-bold text-slate-900">Nueva Receta Electrónica (Geclisa v3.25)</h4>
            <p className="text-xs text-slate-500">Vademécum oficial • Denominación genérica Ley 25.649</p>
          </div>
        </div>
        <button
          type="button"
          onClick={onSolicitarLoginGeclisa}
          className={`inline-flex items-center gap-1.5 rounded-xl px-3 py-1.5 text-xs font-semibold border ${
            sesionGeclisa?.activa
              ? 'border-emerald-200 bg-emerald-50 text-emerald-800'
              : 'border-amber-300 bg-amber-50 text-amber-900'
          }`}
        >
          <KeyRound className="h-3.5 w-3.5" />
          {sesionGeclisa?.activa ? `Geclisa: ${sesionGeclisa.geclisa_username}` : 'Activar Sesión Geclisa'}
        </button>
      </div>

      {puedeEmitirDelegado && prestadoresDelegError && (
        <div className="flex items-start gap-2 rounded-xl border border-red-200 bg-red-50 p-3 text-xs text-red-800">
          <AlertTriangle className="h-4 w-4 shrink-0 mt-0.5" />
          <span>
            Error cargando prestadores delegados: {prestadoresDelegError} (verificá que el backend de Railway esté desplegado desde la rama <code>feat/prescripciones-delegacion-hibrida</code>).
          </span>
        </div>
      )}

      {puedeEmitirDelegado && prestadoresDeleg.length > 0 && (
        <div className="rounded-xl border border-indigo-200 bg-indigo-50/50 p-3 space-y-2">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <label className="text-xs font-bold text-indigo-900">
              Emisión delegada — Prestador responsable
            </label>
            {prestadorDelegSeleccionado && (
              <div className="flex flex-wrap items-center gap-1.5">
                {(() => {
                  const st = ESTADO_PREFLIGHT_LABEL[prestadorDelegSeleccionado.estado_receta_c]
                  return (
                    <span className={`rounded-full border px-2 py-0.5 text-[10px] font-semibold ${st.cls}`}>
                      {st.text}
                    </span>
                  )
                })()}
                {prestadorDelegSeleccionado.permite_emision_delegada && (
                  <button
                    type="button"
                    onClick={() => setModalDelegadoOpen(true)}
                    className="inline-flex items-center gap-1 rounded-lg border border-indigo-200 bg-white px-2 py-0.5 text-[10px] font-semibold text-indigo-700 hover:bg-indigo-50"
                  >
                    <KeyRound className="h-3 w-3" />
                    {prestadorDelegSeleccionado.sesion_b_activa ? 'Sesión B activa' : 'Cargar sesión B'}
                  </button>
                )}
              </div>
            )}
          </div>
          <select
            value={selectedPrestadorId}
            onChange={(e) => setSelectedPrestadorId(e.target.value)}
            className="w-full rounded-xl border border-indigo-200 bg-white px-3 py-2 text-xs font-medium text-slate-800 focus:border-indigo-500 focus:outline-none"
          >
            {prestadoresDeleg.map((p) => (
              <option key={p.prestador_id} value={p.prestador_id}>
                {p.nombre_apellido} {p.matricula ? `(MP ${p.matricula})` : ''}
                {!p.permite_emision_delegada ? ' — Delegación deshabilitada' : ''}
              </option>
            ))}
          </select>
        </div>
      )}

      {duplicadoPendienteMsg && (
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-amber-300 bg-amber-50 p-3 text-xs text-amber-900">
          <div className="flex items-start gap-2">
            <AlertTriangle className="h-4 w-4 shrink-0 mt-0.5" />
            <span>{duplicadoPendienteMsg}</span>
          </div>
          <button
            type="button"
            onClick={() => handleEmitir(true)}
            disabled={emitiendo}
            className="rounded-lg bg-amber-600 px-3 py-1 text-xs font-bold text-white hover:bg-amber-700 disabled:opacity-50"
          >
            Confirmar reemisión
          </button>
        </div>
      )}

      {habilitacion && (!habilitacion.os_habilitada || !habilitacion.electronicas_enabled) && (
        <div className="flex items-start gap-2 rounded-xl border border-amber-200 bg-amber-50 p-3 text-xs text-amber-900">
          <AlertTriangle className="h-4 w-4 shrink-0 mt-0.5" />
          <span>
            El pre-chequeo detectó componente electrónico deshabilitado o sin configuración completa. Si Geclisa no emite link electrónico, la receta podría quedar en modo fallback o fallar.
          </span>
        </div>
      )}

      {bannerFallback && (
        <div className="flex items-start gap-2 rounded-xl border border-amber-300 bg-amber-50 p-3 text-xs text-amber-900 font-medium">
          <AlertTriangle className="h-4 w-4 shrink-0 mt-0.5" />
          <span>{bannerFallback}</span>
        </div>
      )}

      {errorMsg && (
        <div className="rounded-xl border border-red-200 bg-red-50 p-3 text-xs text-red-800 space-y-1.5">
          <div>{errorMsg}</div>
          {errorMsg.toLowerCase().includes('renovar la medicación activa') && !forzarMedicacionActiva && (
            <div className="flex flex-wrap items-center justify-between gap-2 pt-1 border-t border-red-200/70 text-amber-900">
              <span>El paciente ya tiene este medicamento activo emitido hoy. Podés forzar un nuevo registro si corresponde clínicamente.</span>
              <button
                type="button"
                onClick={() => setForzarMedicacionActiva(true)}
                className="rounded-lg bg-amber-600 px-2.5 py-1 text-[11px] font-bold text-white hover:bg-amber-700"
              >
                Activar &quot;Forzar nuevo registro&quot;
              </button>
            </div>
          )}
        </div>
      )}

      {/* Cobertura y Diagnóstico */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
        <div>
          <label className="block text-xs font-semibold text-slate-700 mb-1">Cobertura / Plan Geclisa</label>
          <div className="flex items-center gap-2">
            <select
              disabled={esParticular || planes.length === 0}
              value={selectedPlanIdx}
              onChange={(e) => setSelectedPlanIdx(Number(e.target.value))}
              className="w-full rounded-xl border border-slate-200 px-3 py-2 text-xs bg-white disabled:bg-slate-100"
            >
              {planes.length === 0 ? (
                <option value={0}>Sin planes Geclisa cargados</option>
              ) : (
                planes.map((pl, i) => (
                  <option key={`${pl.plan_id}-${i}`} value={i}>
                    {pl.obra_social} - {pl.plan} (Afil: {pl.nro_afiliado || '-'})
                  </option>
                ))
              )}
            </select>
          </div>
          <label className="mt-1.5 inline-flex items-center gap-1.5 text-xs text-slate-600">
            <input type="checkbox" checked={esParticular} onChange={(e) => setEsParticular(e.target.checked)} />
            Atención Particular (sin obra social)
          </label>
        </div>

        <div>
          <label className="block text-xs font-semibold text-slate-700 mb-1">Diagnóstico (texto libre)</label>
          <input
            type="text"
            value={diagnostico}
            onChange={(e) => setDiagnostico(e.target.value)}
            placeholder="Ej: Conjuntivitis bacteriana AO"
            className="w-full rounded-xl border border-slate-200 px-3 py-2 text-xs"
          />
        </div>

        <div>
          <label className="block text-xs font-semibold text-slate-700 mb-1">Especialidad Geclisa (espId)</label>
          <select
            value={espId}
            onChange={(e) => setEspId(Number(e.target.value))}
            className="w-full rounded-xl border border-slate-200 px-3 py-2 text-xs bg-white"
          >
            <option value={37}>Oftalmología (37)</option>
          </select>
        </div>
      </div>

      {/* Buscador de Vademécum Geclisa */}
      <div className="rounded-xl border border-slate-200 bg-slate-50 p-3 space-y-2.5">
        <div className="flex flex-wrap items-center gap-2">
          <div className="relative flex-1 min-w-[200px]">
            <Search className="absolute left-3 top-2.5 h-3.5 w-3.5 text-slate-400" />
            <input
              type="text"
              value={queryMed}
              onChange={(e) => setQueryMed(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter') {
                  e.preventDefault()
                  handleBuscarMed()
                }
              }}
              placeholder="Buscar medicamento o droga en Geclisa (ej: tobramicina)..."
              className="w-full rounded-xl border border-slate-200 bg-white pl-8 pr-3 py-2 text-xs"
            />
          </div>
          <label className="inline-flex items-center gap-1.5 text-xs text-slate-700">
            <input type="checkbox" checked={porDroga} onChange={(e) => setPorDroga(e.target.checked)} />
            Por droga
          </label>
          <button
            type="button"
            onClick={handleBuscarMed}
            disabled={buscando || queryMed.trim().length < 2}
            className="rounded-xl bg-slate-800 px-3.5 py-2 text-xs font-semibold text-white hover:bg-slate-900 disabled:opacity-50"
          >
            {buscando ? 'Buscando...' : 'Buscar'}
          </button>
        </div>

        {resultadosMed.length > 0 && (
          <div className="max-h-48 overflow-y-auto divide-y divide-slate-200 rounded-xl border border-slate-200 bg-white">
            {resultadosMed.map((m, idx) => (
              <div key={`${m.nroreg}-${idx}`} className="flex items-center justify-between px-3 py-2 text-xs hover:bg-teal-50/50">
                <div>
                  <span className="font-bold text-slate-900">{m.generico}</span>
                  {m.sugerencia && <span className="ml-2 text-teal-700 font-medium">({m.sugerencia})</span>}
                  <div className="text-slate-500">{m.presentacion} • NroReg: {m.nroreg}</div>
                </div>
                <button
                  type="button"
                  onClick={() => handleAgregarMed(m)}
                  className="inline-flex items-center gap-1 rounded-lg bg-teal-600 px-2.5 py-1 text-xs font-semibold text-white hover:bg-teal-700"
                >
                  <Plus className="h-3.5 w-3.5" />
                  Agregar
                </button>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Ítems seleccionados */}
      {items.length > 0 && (
        <div className="space-y-2">
          {items.map((it, idx) => (
            <div key={idx} className="rounded-xl border border-slate-200 p-3 space-y-2 bg-slate-50/60">
              <div className="flex items-start justify-between gap-2">
                <div className="text-xs">
                  <span className="font-bold text-slate-900">{it.generico}</span>
                  {it.sugerencia && <span className="ml-1.5 text-teal-700">({it.sugerencia})</span>}
                  <span className="ml-2 text-slate-500">{it.presentacion}</span>
                </div>
                <button
                  type="button"
                  onClick={() => setItems((prev) => prev.filter((_, i) => i !== idx))}
                  className="text-red-500 hover:text-red-700"
                >
                  <Trash2 className="h-4 w-4" />
                </button>
              </div>
              <div className="grid grid-cols-2 md:grid-cols-5 gap-2">
                <input
                  type="number"
                  min={1}
                  value={it.cant}
                  onChange={(e) => handleUpdateItem(idx, { cant: Math.max(1, Number(e.target.value) || 1) })}
                  placeholder="Cant."
                  className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs"
                />
                <input
                  type="text"
                  value={it.dosis}
                  onChange={(e) => handleUpdateItem(idx, { dosis: e.target.value })}
                  placeholder="Dosis (ej: 1 gota)"
                  className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs"
                />
                <select
                  value={it.frecuencia}
                  onChange={(e) => handleUpdateItem(idx, { frecuencia: e.target.value })}
                  title="Frecuencia (catálogo Geclisa)"
                  className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs"
                >
                  {frecuencias.map((f) => (
                    <option key={f.id} value={f.value}>
                      Frec.: {f.value}
                    </option>
                  ))}
                </select>
                <select
                  value={it.madId || 4}
                  onChange={(e) => {
                    const madId = Number(e.target.value)
                    const found = duraciones.find((d) => d.madId === madId)
                    handleUpdateItem(idx, {
                      madId,
                      madDescripcion: found?.madDescripcion || '',
                    })
                  }}
                  title="Duración del tratamiento (obligatorio Geclisa)"
                  className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs"
                >
                  {duraciones.map((d) => (
                    <option key={d.madId} value={d.madId}>
                      Duración: {d.madDescripcion}
                    </option>
                  ))}
                </select>
                <input
                  type="text"
                  value={it.observaciones || ''}
                  onChange={(e) => handleUpdateItem(idx, { observaciones: e.target.value })}
                  placeholder="Obs. (ej: AO)"
                  className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs"
                />
              </div>
            </div>
          ))}
        </div>
      )}

      {/* Despacho WhatsApp y acción */}
      <div className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-100 pt-3">
        <div className="flex flex-wrap items-center gap-3">
          <label className="inline-flex items-center gap-1.5 text-xs font-medium text-slate-700">
            <input type="checkbox" checked={enviarWhatsapp} onChange={(e) => setEnviarWhatsapp(e.target.checked)} />
            Enviar por WhatsApp al emitir
          </label>
          <label
            className="inline-flex items-center gap-1.5 text-xs font-medium text-slate-700"
            title="Activar si Geclisa bloquea la emisión porque el mismo medicamento ya figura como medicación activa hoy"
          >
            <input
              type="checkbox"
              checked={forzarMedicacionActiva}
              onChange={(e) => setForzarMedicacionActiva(e.target.checked)}
            />
            Forzar nuevo registro (si ya está activo hoy)
          </label>
          {enviarWhatsapp && (
            <input
              type="text"
              value={telefonoConfirmado}
              onChange={(e) => setTelefonoConfirmado(e.target.value)}
              placeholder="Teléfono WhatsApp destino"
              className="rounded-xl border border-slate-200 px-3 py-1.5 text-xs w-48"
            />
          )}
        </div>

        <div className="flex flex-col items-end gap-1.5">
          {puedeEmitirDelegado && prestadorDelegSeleccionado && (
            <span className="text-[10px] font-medium text-indigo-700">
              Emitirá en nombre de <strong>{prestadorDelegSeleccionado.nombre_apellido}</strong> (Camino C)
            </span>
          )}
          <button
            type="button"
            onClick={() => handleEmitir(false)}
            disabled={
              emitiendo ||
              items.length === 0 ||
              (puedeEmitirDelegado && Boolean(prestadorDelegSeleccionado) && !prestadorDelegSeleccionado?.permite_emision_delegada)
            }
            className="inline-flex items-center gap-2 rounded-xl bg-teal-600 px-4 py-2 text-xs font-bold text-white hover:bg-teal-700 disabled:opacity-50"
          >
            <Send className="h-3.5 w-3.5" />
            {emitiendo ? 'Emitiendo en Geclisa...' : 'Emitir Receta Electrónica'}
          </button>
        </div>
      </div>

      {modalDelegadoOpen && prestadorDelegSeleccionado && (
        <ModalSesionGeclisa
          isOpen={modalDelegadoOpen}
          onClose={() => setModalDelegadoOpen(false)}
          modo="delegado"
          prestadorId={prestadorDelegSeleccionado.prestador_id}
          prestadorNombre={prestadorDelegSeleccionado.nombre_apellido}
          geclisaUsernameSugerido={prestadorDelegSeleccionado.geclisa_username}
          sesionEstado={{
            activa: prestadorDelegSeleccionado.sesion_b_activa,
            geclisa_username: prestadorDelegSeleccionado.geclisa_username || null,
            expires_at: prestadorDelegSeleccionado.sesion_b_expires_at || null,
          }}
          onSesionActualizada={() => {
            cargarPrestadoresDelegacion()
          }}
        />
      )}
    </div>
  )
}
