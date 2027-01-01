'use client'

import React, { useEffect, useRef, useState } from 'react'
import { RecetaAnteojos, ConsultaOftalmo, PacienteData } from '../types'
import { calcDiagnosticoReceta } from '../catalogos'
import { Printer, Copy, Trash2, KeyRound, CheckCircle2, AlertTriangle, Send } from 'lucide-react'
import {
  prescripcionesApi,
  PrescripcionElectronica,
  PrestadorDelegacionEstadoItem,
  SesionGeclisaEstado,
  newIdempotencyKey,
} from '@/lib/prescripcionesApi'
import { apiFetch } from '@/lib/api'
import { usePermissions } from '@/context/PermissionsContext'
import HistorialPrescripcionesPaciente from '@/components/prescripciones/HistorialPrescripcionesPaciente'
import SelectorPrestadorDelegado from '@/components/prescripciones/SelectorPrestadorDelegado'
import ModalEmitiendoPrescripcion, { useEmisionModal } from '@/components/prescripciones/ModalEmitiendoPrescripcion'

interface TabRecetasAnteojosProps {
  paciente: PacienteData
  recetas: RecetaAnteojos[]
  consultaActiva?: ConsultaOftalmo
  prescripciones?: PrescripcionElectronica[]
  sesionGeclisa?: SesionGeclisaEstado | null
  onSolicitarLoginGeclisa?: () => void
  onRefreshPrescripciones?: () => void
  onAddReceta: (receta: Omit<RecetaAnteojos, 'id' | 'paciente_id'>) => Promise<void>
  onDeleteReceta: (id: string) => Promise<void>
  onImprimirReceta: (receta: RecetaAnteojos) => void
}

export default function TabRecetasAnteojos({
  paciente,
  recetas,
  consultaActiva,
  prescripciones = [],
  sesionGeclisa = null,
  onSolicitarLoginGeclisa,
  onRefreshPrescripciones,
  onDeleteReceta,
  onImprimirReceta
}: TabRecetasAnteojosProps) {
  const { can, profile } = usePermissions()
  const puedeEmitirDelegado = can('prescripciones', 'emitir_delegado')
  const canFirmarEmitir = can('prescripciones', 'firmar_emitir') && Boolean(profile?.geclisa_pre_id)
  const [prestadorDeleg, setPrestadorDeleg] = useState<PrestadorDelegacionEstadoItem | null>(null)
  const sesionBLista = Boolean(
    prestadorDeleg && prestadorDeleg.permite_emision_delegada && prestadorDeleg.sesion_b_activa
  )
  const [prestadoresLista, setPrestadoresLista] = useState<Array<{ id: string; nombre_apellido: string }>>([])
  const [prestadorAsignadoId, setPrestadorAsignadoId] = useState('')
  const [fecha, setFecha] = useState(new Date().toISOString().slice(0, 10))
  const [lejosOd, setLejosOd] = useState({ esf: '', cil: '', eje: '', dnp: '' })
  const [lejosOi, setLejosOi] = useState({ esf: '', cil: '', eje: '', dnp: '' })
  const [cercaOd, setCercaOd] = useState({ esf: '', cil: '', eje: '', dnp: '' })
  const [cercaOi, setCercaOi] = useState({ esf: '', cil: '', eje: '', dnp: '' })
  const [tipoCristal, setTipoCristal] = useState('Monofocales')
  const [diagnostico, setDiagnostico] = useState('')
  const [diagnosticoEditadoManual, setDiagnosticoEditadoManual] = useState(false)
  const [notaOptica, setNotaOptica] = useState('Medir centros')
  const [observaciones, setObservaciones] = useState('Filtro antirreflejo + protección Blue Light')
  const [enviarWhatsapp, setEnviarWhatsapp] = useState(true)
  const [telefonoConfirmado, setTelefonoConfirmado] = useState(paciente?.telefono || '')
  const [guardando, setGuardando] = useState(false)
  const [idemKey, setIdemKey] = useState<string>(() => newIdempotencyKey())
  const [estadoMsg, setEstadoMsg] = useState<{ type: 'ok' | 'warn' | 'err'; text: string } | null>(null)
  const emisionModal = useEmisionModal()
  const inFlightRef = useRef(false)

  useEffect(() => {
    setTelefonoConfirmado(paciente?.telefono || '')
  }, [paciente?.id, paciente?.telefono])

  // Copiar de la consulta activa
  const copiarRefraccion = () => {
    if (!consultaActiva?.refraccion) {
      alert('La consulta actual no tiene refracción registrada.')
      return
    }
    const od = consultaActiva.refraccion.od || {}
    const oi = consultaActiva.refraccion.oi || {}

    setLejosOd({ esf: od.esf || '', cil: od.cil || '', eje: od.eje || '', dnp: '' })
    setLejosOi({ esf: oi.esf || '', cil: oi.cil || '', eje: oi.eje || '', dnp: '' })

    // Calcular cerca sumando la adición si existe
    const addOd = parseFloat(String(od.add || '0').replace(',', '.')) || 0
    const esfNumOd = parseFloat(String(od.esf || '0').replace(',', '.')) || 0
    const addOi = parseFloat(String(oi.add || '0').replace(',', '.')) || 0
    const esfNumOi = parseFloat(String(oi.esf || '0').replace(',', '.')) || 0

    if (addOd || addOi) {
      setCercaOd({
        esf: (esfNumOd + addOd).toFixed(2),
        cil: od.cil || '',
        eje: od.eje || '',
        dnp: ''
      })
      setCercaOi({
        esf: (esfNumOi + addOi).toFixed(2),
        cil: oi.cil || '',
        eje: oi.eje || '',
        dnp: ''
      })
      setTipoCristal('Multifocales / Progresivos')
    }
  }

  const legacyRecetas = [...recetas]
    .filter((r) => !r.prescripcion_id)
    .sort((a, b) => (b.fecha || '').localeCompare(a.fecha || ''))
  const sortedRecetas = legacyRecetas
  const dxAuto = calcDiagnosticoReceta(lejosOd, lejosOi, cercaOd, cercaOi)

  useEffect(() => {
    if (!diagnosticoEditadoManual) {
      setDiagnostico(dxAuto || '')
    }
  }, [dxAuto, diagnosticoEditadoManual])

  const copiarRecetaAnterior = () => {
    const prev = sortedRecetas[0]
    if (!prev) {
      alert('No hay recetas anteriores registradas para este paciente.')
      return
    }
    const pLejosOd = prev.lejos?.od || { esf: prev.od_esfera || '', cil: prev.od_cilindro || '', eje: prev.od_eje || '', dnp: '' }
    const pLejosOi = prev.lejos?.oi || { esf: prev.oi_esfera || '', cil: prev.oi_cilindro || '', eje: prev.oi_eje || '', dnp: '' }
    setLejosOd({ esf: pLejosOd.esf || '', cil: pLejosOd.cil || '', eje: pLejosOd.eje || '', dnp: pLejosOd.dnp || '' })
    setLejosOi({ esf: pLejosOi.esf || '', cil: pLejosOi.cil || '', eje: pLejosOi.eje || '', dnp: pLejosOi.dnp || '' })
    setCercaOd({
      esf: prev.cerca?.od?.esf || '',
      cil: prev.cerca?.od?.cil || '',
      eje: prev.cerca?.od?.eje || '',
      dnp: prev.cerca?.od?.dnp || ''
    })
    setCercaOi({
      esf: prev.cerca?.oi?.esf || '',
      cil: prev.cerca?.oi?.cil || '',
      eje: prev.cerca?.oi?.eje || '',
      dnp: prev.cerca?.oi?.dnp || ''
    })
    if (prev.tipo_cristal) setTipoCristal(prev.tipo_cristal)
    if (prev.observaciones) setObservaciones(prev.observaciones)
  }

  const tieneCerca = Boolean(
    cercaOd.esf || cercaOd.cil || cercaOd.eje || cercaOd.dnp ||
    cercaOi.esf || cercaOi.cil || cercaOi.eje || cercaOi.dnp
  )

  const tieneGraduacion = Boolean(
    lejosOd.esf.trim() || lejosOd.cil.trim() ||
    lejosOi.esf.trim() || lejosOi.cil.trim() ||
    cercaOd.esf.trim() || cercaOd.cil.trim() ||
    cercaOi.esf.trim() || cercaOi.cil.trim()
  )

  const handleGuardar = async () => {
    if (!tieneGraduacion) {
      setEstadoMsg({ type: 'err', text: 'Cargá al menos un valor de Esfera o Cilindro (Lejos o Cerca) antes de emitir.' })
      return
    }
    if (!diagnostico.trim()) {
      setEstadoMsg({ type: 'err', text: 'El diagnóstico es obligatorio para emitir la receta.' })
      return
    }
    if (!tipoCristal.trim()) {
      setEstadoMsg({ type: 'err', text: 'El tipo de lentes es obligatorio para emitir la receta.' })
      return
    }
    if (!notaOptica.trim()) {
      setEstadoMsg({ type: 'err', text: 'La nota a la óptica es obligatoria para emitir la receta.' })
      return
    }
    if (enviarWhatsapp && !telefonoConfirmado.trim()) {
      setEstadoMsg({ type: 'err', text: 'Ingresá un teléfono válido para enviar por WhatsApp o desactivá el envío.' })
      return
    }
    if (!canFirmarEmitir) {
      if (!prestadorAsignadoId) {
        setEstadoMsg({ type: 'err', text: 'Seleccioná el médico firmante para enviar el borrador a la Bandeja de Firma.' })
        return
      }
      setGuardando(true)
      setEstadoMsg(null)
      try {
        await prescripcionesApi.crearBorrador({
          tipo: 'receta_anteojos',
          origen: 'historia_clinica',
          paciente_id: paciente.id,
          consulta_id: consultaActiva?.id || undefined,
          prestador_asignado_id: prestadorAsignadoId,
          idempotency_key: idemKey,
          datos_opticos: {
            fecha,
            lejos: { od: lejosOd, oi: lejosOi },
            cerca: tieneCerca ? { od: cercaOd, oi: cercaOi } : null,
            tipo_cristal: tipoCristal.trim(),
            diagnostico: diagnostico.trim(),
            diagnostico_auto: dxAuto || null,
            nota_optica: notaOptica.trim(),
            observaciones,
          },
        })
        setIdemKey(newIdempotencyKey())
        onRefreshPrescripciones?.()
        setEstadoMsg({
          type: 'ok',
          text: 'Borrador de receta de anteojos enviado a la Bandeja de Firma Médica.',
        })
      } catch (err: any) {
        setEstadoMsg({ type: 'err', text: err?.message || 'Error al crear el borrador.' })
      } finally {
        setGuardando(false)
      }
      return
    }
    if (puedeEmitirDelegado) {
      if (!prestadorDeleg?.prestador_id) {
        setEstadoMsg({ type: 'warn', text: 'Seleccioná el prestador responsable para emitir la receta delegada.' })
        return
      }
      if (!sesionBLista) {
        setEstadoMsg({ type: 'warn', text: 'Cargá la sesión B del médico seleccionado antes de emitir.' })
        return
      }
    } else if (!sesionGeclisa?.activa) {
      setEstadoMsg({ type: 'warn', text: 'Activá tu sesión personal de Geclisa para emitir y firmar la receta.' })
      onSolicitarLoginGeclisa?.()
      return
    }
    if (inFlightRef.current) return
    inFlightRef.current = true
    setGuardando(true)
    setEstadoMsg(null)
    emisionModal.startLoading()
    try {
      const payload: Record<string, any> = {
        tipo: 'receta_anteojos',
        origen: 'historia_clinica',
        paciente_id: paciente.id,
        consulta_id: consultaActiva?.id || undefined,
        idempotency_key: idemKey,
        datos_opticos: {
          fecha,
          lejos: { od: lejosOd, oi: lejosOi },
          cerca: tieneCerca ? { od: cercaOd, oi: cercaOi } : null,
          tipo_cristal: tipoCristal.trim(),
          diagnostico: diagnostico.trim(),
          diagnostico_auto: dxAuto || null,
          nota_optica: notaOptica.trim(),
          observaciones,
        },
        enviar_whatsapp: enviarWhatsapp,
        telefono_confirmado: telefonoConfirmado || undefined,
      }
      if (puedeEmitirDelegado && prestadorDeleg?.prestador_id) {
        payload.prestador_id = prestadorDeleg.prestador_id
      }
      const res = await prescripcionesApi.emitirDirecto(payload)

      setIdemKey(newIdempotencyKey())
      onRefreshPrescripciones?.()

      const p = res.prescripcion
      if (p.estado === 'error_emision') {
        setEstadoMsg({
          type: 'warn',
          text: 'Geclisa guardó la indicación, pero QBI2 demoró en responder. Se reintentará automáticamente en segundo plano y se enviará el WhatsApp validado apenas firme (no se envió un PDF inválido al paciente).',
        })
      } else if (p.estado === 'emitida_fallback_local') {
        setEstadoMsg({
          type: 'warn',
          text: `Receta guardada en Geclisa en contingencia local (sin firma QBI2): ${p.fallback_motivo || 'Reintentar desde el historial.'}`,
        })
      } else if (res.whatsapp && res.whatsapp.success === false) {
        setEstadoMsg({
          type: 'warn',
          text: `Receta firmada electrónicamente (QBI2), pero falló el envío por WhatsApp: ${res.whatsapp.error || 'Error de envío'}.`,
        })
      } else {
        setEstadoMsg({
          type: 'ok',
          text: enviarWhatsapp
            ? 'Receta firmada electrónicamente en QBI2 y enviada por WhatsApp con PDF A5.'
            : 'Receta firmada electrónicamente en QBI2 y PDF A5 generado.',
        })
      }

      emisionModal.showFromPrescripcionResult(res, {
        pdfId: p.estado !== 'error_emision' ? p.id : undefined,
      })
    } catch (err: any) {
      if (err?.status === 401) {
        emisionModal.close()
        if (!puedeEmitirDelegado) onSolicitarLoginGeclisa?.()
      } else {
        emisionModal.showFromError(err)
      }
      setEstadoMsg({ type: 'err', text: err?.message || 'Error al emitir receta de anteojos.' })
    } finally {
      inFlightRef.current = false
      setGuardando(false)
    }
  }

  return (
    <div className="space-y-4 text-[#16323f]">
      {/* Editor de Receta */}
      <div className="bg-white border border-[#dde6ec] rounded-lg p-3 shadow-sm text-xs space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2 pb-1.5 border-b border-[#eef3f6]">
          <div className="flex items-center gap-2">
            <h2 className="text-xs font-black uppercase text-[#0e7c86] tracking-wider">
              Nueva Prescripción Óptica (QBI2 + A5)
            </h2>
            {!puedeEmitirDelegado && (
              sesionGeclisa?.activa ? (
                <span className="inline-flex items-center gap-1 rounded-full bg-emerald-50 border border-emerald-200 px-2 py-0.5 text-[10px] font-bold text-emerald-700">
                  <CheckCircle2 className="w-3 h-3" /> Geclisa: {sesionGeclisa.geclisa_username}
                </span>
              ) : (
                <button
                  type="button"
                  onClick={() => onSolicitarLoginGeclisa?.()}
                  className="inline-flex items-center gap-1 rounded-full bg-amber-50 border border-amber-300 px-2 py-0.5 text-[10px] font-bold text-amber-800 hover:bg-amber-100"
                >
                  <KeyRound className="w-3 h-3" /> Activar Sesión Geclisa
                </button>
              )
            )}
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {sortedRecetas.length > 0 && (
              <button
                type="button"
                onClick={copiarRecetaAnterior}
                className="px-2.5 py-1 bg-[#f7fafb] hover:bg-[#e4f3f4] text-[#16323f] border border-[#dde6ec] font-bold rounded flex items-center gap-1.5"
              >
                <Copy className="w-3.5 h-3.5 text-[#0e7c86]" />
                Copiar valores de receta anterior
              </button>
            )}
            <button
              type="button"
              onClick={copiarRefraccion}
              className="px-2.5 py-1 bg-[#e4f3f4] hover:bg-[#c3e2e4] text-[#0e7c86] font-bold rounded flex items-center gap-1.5"
            >
              <Copy className="w-3.5 h-3.5" />
              Copiar valores de refracción actual
            </button>
          </div>
        </div>

        {puedeEmitirDelegado && (
          <SelectorPrestadorDelegado
            modo="B"
            selectedPrestadorId={prestadorDeleg?.prestador_id || ''}
            onSelectPrestador={setPrestadorDeleg}
          />
        )}

        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          {/* Lejos */}
          <div className="border border-[#dde6ec] rounded-lg p-2.5 bg-[#f7fafb]">
            <div className="text-[10px] uppercase font-black text-[#0e7c86] mb-1.5">
              Visión de Lejos
            </div>
            <table className="w-full border-collapse text-center">
              <thead>
                <tr className="text-[8.5px] uppercase text-[#728a99] font-extrabold">
                  <th className="w-7"></th>
                  <th>Esfera</th>
                  <th>Cilindro</th>
                  <th>Eje</th>
                  <th>DNP (mm)</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#eef3f6]">
                <tr>
                  <td className="p-1 font-bold text-[#0e7c86]">OD</td>
                  <td className="p-0.5">
                    <input
                      type="text"
                      value={lejosOd.esf}
                      onChange={e => setLejosOd({ ...lejosOd, esf: e.target.value })}
                      className="w-full border border-[#dde6ec] rounded py-0.5 text-center font-bold text-xs"
                    />
                  </td>
                  <td className="p-0.5">
                    <input
                      type="text"
                      value={lejosOd.cil}
                      onChange={e => setLejosOd({ ...lejosOd, cil: e.target.value })}
                      className="w-full border border-[#dde6ec] rounded py-0.5 text-center font-bold text-xs"
                    />
                  </td>
                  <td className="p-0.5">
                    <input
                      type="text"
                      value={lejosOd.eje}
                      onChange={e => setLejosOd({ ...lejosOd, eje: e.target.value })}
                      className="w-full border border-[#dde6ec] rounded py-0.5 text-center font-bold text-xs"
                    />
                  </td>
                  <td className="p-0.5">
                    <input
                      type="text"
                      value={lejosOd.dnp}
                      onChange={e => setLejosOd({ ...lejosOd, dnp: e.target.value })}
                      className="w-full border border-[#dde6ec] rounded py-0.5 text-center text-xs"
                    />
                  </td>
                </tr>
                <tr>
                  <td className="p-1 font-bold text-[#0e7c86]">OI</td>
                  <td className="p-0.5">
                    <input
                      type="text"
                      value={lejosOi.esf}
                      onChange={e => setLejosOi({ ...lejosOi, esf: e.target.value })}
                      className="w-full border border-[#dde6ec] rounded py-0.5 text-center font-bold text-xs"
                    />
                  </td>
                  <td className="p-0.5">
                    <input
                      type="text"
                      value={lejosOi.cil}
                      onChange={e => setLejosOi({ ...lejosOi, cil: e.target.value })}
                      className="w-full border border-[#dde6ec] rounded py-0.5 text-center font-bold text-xs"
                    />
                  </td>
                  <td className="p-0.5">
                    <input
                      type="text"
                      value={lejosOi.eje}
                      onChange={e => setLejosOi({ ...lejosOi, eje: e.target.value })}
                      className="w-full border border-[#dde6ec] rounded py-0.5 text-center font-bold text-xs"
                    />
                  </td>
                  <td className="p-0.5">
                    <input
                      type="text"
                      value={lejosOi.dnp}
                      onChange={e => setLejosOi({ ...lejosOi, dnp: e.target.value })}
                      className="w-full border border-[#dde6ec] rounded py-0.5 text-center text-xs"
                    />
                  </td>
                </tr>
              </tbody>
            </table>
          </div>

          {/* Cerca */}
          <div className="border border-[#dde6ec] rounded-lg p-2.5 bg-[#f7fafb]">
            <div className="text-[10px] uppercase font-black text-[#0e7c86] mb-1.5">
              Visión de Cerca
            </div>
            <table className="w-full border-collapse text-center">
              <thead>
                <tr className="text-[8.5px] uppercase text-[#728a99] font-extrabold">
                  <th className="w-7"></th>
                  <th>Esfera</th>
                  <th>Cilindro</th>
                  <th>Eje</th>
                  <th>DNP (mm)</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#eef3f6]">
                <tr>
                  <td className="p-1 font-bold text-[#0e7c86]">OD</td>
                  <td className="p-0.5">
                    <input
                      type="text"
                      value={cercaOd.esf}
                      onChange={e => setCercaOd({ ...cercaOd, esf: e.target.value })}
                      className="w-full border border-[#dde6ec] rounded py-0.5 text-center font-bold text-xs"
                    />
                  </td>
                  <td className="p-0.5">
                    <input
                      type="text"
                      value={cercaOd.cil}
                      onChange={e => setCercaOd({ ...cercaOd, cil: e.target.value })}
                      className="w-full border border-[#dde6ec] rounded py-0.5 text-center font-bold text-xs"
                    />
                  </td>
                  <td className="p-0.5">
                    <input
                      type="text"
                      value={cercaOd.eje}
                      onChange={e => setCercaOd({ ...cercaOd, eje: e.target.value })}
                      className="w-full border border-[#dde6ec] rounded py-0.5 text-center font-bold text-xs"
                    />
                  </td>
                  <td className="p-0.5">
                    <input
                      type="text"
                      value={cercaOd.dnp}
                      onChange={e => setCercaOd({ ...cercaOd, dnp: e.target.value })}
                      className="w-full border border-[#dde6ec] rounded py-0.5 text-center text-xs"
                    />
                  </td>
                </tr>
                <tr>
                  <td className="p-1 font-bold text-[#0e7c86]">OI</td>
                  <td className="p-0.5">
                    <input
                      type="text"
                      value={cercaOi.esf}
                      onChange={e => setCercaOi({ ...cercaOi, esf: e.target.value })}
                      className="w-full border border-[#dde6ec] rounded py-0.5 text-center font-bold text-xs"
                    />
                  </td>
                  <td className="p-0.5">
                    <input
                      type="text"
                      value={cercaOi.cil}
                      onChange={e => setCercaOi({ ...cercaOi, cil: e.target.value })}
                      className="w-full border border-[#dde6ec] rounded py-0.5 text-center font-bold text-xs"
                    />
                  </td>
                  <td className="p-0.5">
                    <input
                      type="text"
                      value={cercaOi.eje}
                      onChange={e => setCercaOi({ ...cercaOi, eje: e.target.value })}
                      className="w-full border border-[#dde6ec] rounded py-0.5 text-center font-bold text-xs"
                    />
                  </td>
                  <td className="p-0.5">
                    <input
                      type="text"
                      value={cercaOi.dnp}
                      onChange={e => setCercaOi({ ...cercaOi, dnp: e.target.value })}
                      className="w-full border border-[#dde6ec] rounded py-0.5 text-center text-xs"
                    />
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-12 gap-2">
          <div className="md:col-span-4">
            <label className="text-[9px] uppercase font-bold text-[#728a99] block mb-0.5">
              Tipo de lentes *
            </label>
            <input
              type="text"
              list="tipos-lentes-sugerencias"
              value={tipoCristal}
              onChange={e => setTipoCristal(e.target.value)}
              placeholder="Ej. Monofocales, Multifocales..."
              className="w-full border border-[#dde6ec] rounded px-2 py-1 bg-white text-xs font-bold"
            />
            <datalist id="tipos-lentes-sugerencias">
              <option value="Monofocales" />
              <option value="Multifocales / Progresivos" />
              <option value="Bifocales" />
              <option value="Ocupacionales" />
              <option value="Para descanso / Pantallas" />
            </datalist>
          </div>
          <div className="md:col-span-4">
            <div className="flex items-center justify-between mb-0.5">
              <label className="text-[9px] uppercase font-bold text-[#728a99]">
                Diagnóstico *
              </label>
              {diagnosticoEditadoManual && dxAuto && (
                <button
                  type="button"
                  onClick={() => {
                    setDiagnosticoEditadoManual(false)
                    setDiagnostico(dxAuto)
                  }}
                  className="text-[9px] font-bold text-[#0e7c86] hover:underline"
                >
                  Usar automático
                </button>
              )}
            </div>
            <input
              type="text"
              value={diagnostico}
              onChange={e => {
                setDiagnosticoEditadoManual(true)
                setDiagnostico(e.target.value)
              }}
              placeholder={dxAuto || 'Ingresá diagnóstico...'}
              className="w-full border border-[#dde6ec] rounded px-2 py-1 text-xs font-semibold"
            />
          </div>
          <div className="md:col-span-4">
            <label className="text-[9px] uppercase font-bold text-[#728a99] block mb-0.5">
              Nota a la óptica *
            </label>
            <input
              type="text"
              value={notaOptica}
              onChange={e => setNotaOptica(e.target.value)}
              placeholder="Ej. Medir centros"
              className="w-full border border-[#dde6ec] rounded px-2 py-1 text-xs"
            />
          </div>
          <div className="md:col-span-12">
            <label className="text-[9px] uppercase font-bold text-[#728a99] block mb-0.5">Tratamientos / Indicaciones ópticas</label>
            <input
              type="text"
              value={observaciones}
              onChange={e => setObservaciones(e.target.value)}
              className="w-full border border-[#dde6ec] rounded px-2 py-1 text-xs"
            />
          </div>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-3 pt-2 border-t border-[#eef3f6]">
          <div className="space-y-1">
            <div className="text-[11px] text-[#597182]">
              {dxAuto ? (
                <span>
                  Diagnóstico sugerido: <strong className="text-[#0e7c86]">{dxAuto}</strong>
                </span>
              ) : (
                <span className="italic">Completá Esf/Cil/Add para calcular diagnóstico automático</span>
              )}
            </div>
            <div className="flex flex-wrap items-center gap-2 text-[11px]">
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
                  className="border border-amber-300 bg-amber-50 rounded px-2 py-1 text-[11px] font-semibold text-amber-900"
                >
                  <option value="">Seleccionar médico firmante...</option>
                  {prestadoresLista.map(pr => (
                    <option key={pr.id} value={pr.id}>{pr.nombre_apellido}</option>
                  ))}
                </select>
              )}
              {canFirmarEmitir && (
                <>
                  <label className="inline-flex items-center gap-1.5 font-semibold text-[#16323f] cursor-pointer">
                    <input
                      type="checkbox"
                      checked={enviarWhatsapp}
                      onChange={e => setEnviarWhatsapp(e.target.checked)}
                      className="rounded border-[#cbd5e1] text-[#0e7c86] focus:ring-[#0e7c86]"
                    />
                    <Send className="w-3 h-3 text-[#0e7c86]" />
                    Enviar por WhatsApp al emitir
                  </label>
                  {enviarWhatsapp && (
                    <input
                      type="text"
                      value={telefonoConfirmado}
                      onChange={e => setTelefonoConfirmado(e.target.value)}
                      placeholder="Teléfono WhatsApp"
                      className="border border-[#dde6ec] rounded px-2 py-0.5 text-[11px] w-40 font-mono"
                    />
                  )}
                </>
              )}
            </div>
          </div>
          <button
            type="button"
            disabled={guardando || (puedeEmitirDelegado && !sesionBLista)}
            onClick={handleGuardar}
            className="px-4 py-1.5 bg-[#0e7c86] hover:bg-[#0a636b] text-white rounded text-xs font-bold transition-colors disabled:opacity-50"
          >
            {guardando
              ? (canFirmarEmitir ? 'Emitiendo en Geclisa/QBI2...' : 'Enviando a bandeja...')
              : (canFirmarEmitir ? 'Emitir, Firmar QBI2 e Imprimir' : 'Enviar a Bandeja de Firma')}
          </button>
        </div>

        {estadoMsg && (
          <div
            className={`rounded-md px-3 py-2 text-[11px] flex items-center gap-2 border ${
              estadoMsg.type === 'ok'
                ? 'bg-emerald-50 border-emerald-200 text-emerald-800'
                : estadoMsg.type === 'warn'
                ? 'bg-amber-50 border-amber-200 text-amber-900'
                : 'bg-red-50 border-red-200 text-red-800'
            }`}
          >
            {estadoMsg.type === 'ok' ? <CheckCircle2 className="w-4 h-4 shrink-0" /> : <AlertTriangle className="w-4 h-4 shrink-0" />}
            <span>{estadoMsg.text}</span>
          </div>
        )}
      </div>

      {/* Historial Electrónico (Geclisa / QBI2 / WhatsApp) */}
      <div className="bg-white border border-[#dde6ec] rounded-lg p-3 shadow-sm text-xs space-y-2">
        <h2 className="text-xs font-black uppercase text-[#0e7c86] tracking-wider pb-1 border-b border-[#eef3f6]">
          Recetas Electrónicas Emitidas (Geclisa / QBI2)
        </h2>
        <HistorialPrescripcionesPaciente
          prescripciones={prescripciones}
          soloTipos={['receta_anteojos']}
          onUpdated={() => onRefreshPrescripciones?.()}
          onSolicitarLoginGeclisa={() => onSolicitarLoginGeclisa?.()}
        />
      </div>

      {/* Historial Legado (solo recetas previas sin prescripcion_id) */}
      {sortedRecetas.length > 0 && (
        <div className="bg-white border border-[#dde6ec] rounded-lg p-3 shadow-sm text-xs">
          <h2 className="text-xs font-black uppercase text-[#597182] tracking-wider pb-1 mb-3 border-b border-[#eef3f6]">
            Recetas Históricas Locales ({sortedRecetas.length})
          </h2>
          <div className="overflow-x-auto">
            <table className="w-full border-collapse text-xs">
              <thead>
                <tr className="bg-[#f7fafb] text-[#728a99] uppercase text-[9px] font-extrabold border-b border-[#dde6ec]">
                  <th className="p-2 text-left">Fecha</th>
                  <th className="p-2 text-left">Cristales / Dx</th>
                  <th className="p-2 text-center">Ojo</th>
                  <th className="p-2 text-center">Esf</th>
                  <th className="p-2 text-center">Cil</th>
                  <th className="p-2 text-center">Eje</th>
                  <th className="p-2 text-center">Cerca</th>
                  <th className="p-2 text-right">Acciones</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#eef3f6]">
                {sortedRecetas.map(r => {
                  const lod = r.lejos?.od || { esf: r.od_esfera, cil: r.od_cilindro, eje: r.od_eje }
                  const loi = r.lejos?.oi || { esf: r.oi_esfera, cil: r.oi_cilindro, eje: r.oi_eje }
                  const cod = r.cerca?.od
                  const coi = r.cerca?.oi
                  const rDx = calcDiagnosticoReceta(lod, loi, cod, coi)
                  const fmtCerca = (eye?: any) =>
                    eye && (eye.esf || eye.cil) ? `${eye.esf || '0'}${eye.cil ? ` ${eye.cil}×${eye.eje || ''}°` : ''}` : '—'

                  return (
                    <React.Fragment key={r.id}>
                      <tr className="hover:bg-[#f7fafb]">
                        <td rowSpan={2} className="p-2 font-mono font-bold text-[#16323f] align-top">
                          {r.fecha ? r.fecha.slice(0, 10) : 'Sin fecha'}
                        </td>
                        <td rowSpan={2} className="p-2 align-top">
                          <div className="font-extrabold text-[#0e7c86]">{r.tipo_cristal || 'Monofocales'}</div>
                          {rDx && <div className="text-[10px] text-[#597182]">{rDx}</div>}
                        </td>
                        <td className="p-1.5 text-center font-bold text-[#0e7c86]">OD</td>
                        <td className="p-1.5 text-center font-mono">{lod?.esf || '—'}</td>
                        <td className="p-1.5 text-center font-mono">{lod?.cil || '—'}</td>
                        <td className="p-1.5 text-center font-mono">{lod?.eje ? `${lod.eje}°` : '—'}</td>
                        <td className="p-1.5 text-center font-mono text-[11px]">{fmtCerca(cod)}</td>
                        <td rowSpan={2} className="p-2 text-right align-middle">
                          <div className="inline-flex items-center gap-1.5">
                            <button
                              type="button"
                              onClick={() => onImprimirReceta(r)}
                              className="px-2.5 py-1 bg-white border border-[#dde6ec] hover:bg-[#e4f3f4] text-[#0e7c86] rounded text-xs font-bold inline-flex items-center gap-1"
                            >
                              <Printer className="w-3.5 h-3.5" />
                              Imprimir
                            </button>
                            <button
                              type="button"
                              onClick={() => {
                                if (confirm('¿Eliminar esta receta?')) {
                                  onDeleteReceta(r.id)
                                }
                              }}
                              className="p-1 text-[#9db0bc] hover:text-red-600 rounded"
                            >
                              <Trash2 className="w-3.5 h-3.5" />
                            </button>
                          </div>
                        </td>
                      </tr>
                      <tr className="hover:bg-[#f7fafb] border-b border-[#dde6ec]">
                        <td className="p-1.5 text-center font-bold text-[#0e7c86]">OI</td>
                        <td className="p-1.5 text-center font-mono">{loi?.esf || '—'}</td>
                        <td className="p-1.5 text-center font-mono">{loi?.cil || '—'}</td>
                        <td className="p-1.5 text-center font-mono">{loi?.eje ? `${loi.eje}°` : '—'}</td>
                        <td className="p-1.5 text-center font-mono text-[11px]">{fmtCerca(coi)}</td>
                      </tr>
                    </React.Fragment>
                  )
                })}
              </tbody>
            </table>
          </div>
        </div>
      )}

      <ModalEmitiendoPrescripcion state={emisionModal.state} onClose={emisionModal.close} />
    </div>
  )
}

