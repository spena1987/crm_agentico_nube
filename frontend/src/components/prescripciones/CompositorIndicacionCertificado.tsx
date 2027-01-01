'use client'

import React, { useEffect, useRef, useState } from 'react'
import { AlertTriangle, FileCheck2, KeyRound, Send, Copy, BookmarkPlus } from 'lucide-react'
import { BACKEND_URL, getAuthHeaders } from '@/lib/api'
import {
  HabilitacionResponse,
  newIdempotencyKey,
  prescripcionesApi,
  PrescripcionElectronica,
  PrestadorDelegacionEstadoItem,
  SesionGeclisaEstado,
} from '@/lib/prescripcionesApi'
import { usePermissions } from '@/context/PermissionsContext'
import SelectorPrestadorDelegado from './SelectorPrestadorDelegado'
import ModalEmitiendoPrescripcion, { useEmisionModal } from './ModalEmitiendoPrescripcion'

interface CompositorIndicacionCertificadoProps {
  pacienteId: string
  pacienteDni?: string | null
  pacienteTelefono?: string | null
  consultaId?: string | null
  indicacionesEvolucion?: string | null
  sesionGeclisa: SesionGeclisaEstado | null
  onSolicitarLoginGeclisa: () => void
  onEmitida: (res: { prescripcion: PrescripcionElectronica; whatsapp?: any }) => void
}

export default function CompositorIndicacionCertificado({
  pacienteId,
  pacienteDni,
  pacienteTelefono,
  consultaId,
  indicacionesEvolucion,
  sesionGeclisa,
  onSolicitarLoginGeclisa,
  onEmitida,
}: CompositorIndicacionCertificadoProps) {
  const { can } = usePermissions()
  const puedeEmitirDelegado = can('prescripciones', 'emitir_delegado')
  const [prestadorDeleg, setPrestadorDeleg] = useState<PrestadorDelegacionEstadoItem | null>(null)
  const sesionBLista = Boolean(
    prestadorDeleg && prestadorDeleg.permite_emision_delegada && prestadorDeleg.sesion_b_activa
  )

  const [tipo, setTipo] = useState<'indicacion' | 'certificado'>('indicacion')
  const [plantillas, setPlantillas] = useState<any[]>([])
  const [selectedPlantillaId, setSelectedPlantillaId] = useState<string>('')
  const [pimId, setPimId] = useState<number | null>(null)
  const [titulo, setTitulo] = useState<string>('INDICACIÓN MÉDICA')
  const [texto, setTexto] = useState<string>('')

  const [habilitacion, setHabilitacion] = useState<HabilitacionResponse | null>(null)
  const [enviarWhatsapp, setEnviarWhatsapp] = useState(true)
  const [telefonoConfirmado, setTelefonoConfirmado] = useState(pacienteTelefono || '')
  const [idemKey, setIdemKey] = useState<string>(() => newIdempotencyKey())
  const [emitiendo, setEmitiendo] = useState(false)
  const [guardandoPlantilla, setGuardandoPlantilla] = useState(false)
  const [errorMsg, setErrorMsg] = useState<string | null>(null)
  const [avisoFallback, setAvisoFallback] = useState<string | null>(null)
  const emisionModal = useEmisionModal()
  const inFlightRef = useRef(false)

  useEffect(() => {
    setTelefonoConfirmado(pacienteTelefono || '')
  }, [pacienteTelefono])

  useEffect(() => {
    prescripcionesApi
      .listarPlantillas(tipo)
      .then((res) => {
        const list = res.plantillas || []
        setPlantillas(list)
        if (tipo === 'certificado' && list.length === 0) {
          setPimId(55)
          setTitulo('CERTIFICADO DE ASISTENCIA')
        }
      })
      .catch(() => setPlantillas([]))
  }, [tipo])

  useEffect(() => {
    if (!pacienteDni) return
    prescripcionesApi
      .getHabilitacion({ paciente_dni: pacienteDni })
      .then(setHabilitacion)
      .catch(() => {})
  }, [pacienteDni])

  const handleSelectPlantilla = (id: string) => {
    setSelectedPlantillaId(id)
    const found = plantillas.find((p) => p.id === id)
    if (found) {
      setPimId(found.geclisa_pim_id || null)
      setTitulo(found.titulo || (tipo === 'certificado' ? 'CERTIFICADO MÉDICO' : 'INDICACIÓN MÉDICA'))
      const partes = [found.cuerpo_indicaciones, found.cuidados_generales ? `CUIDADOS GENERALES:\n${found.cuidados_generales}` : '', found.pautas_alarma ? `PAUTAS DE ALARMA:\n${found.pautas_alarma}` : '']
        .filter((s) => s && s.trim().length > 0)
      setTexto(partes.join('\n\n'))
    }
  }

  const handleEmitir = async () => {
    if (!texto.trim()) {
      setErrorMsg('Completá el texto de la indicación o certificado.')
      return
    }
    if (puedeEmitirDelegado) {
      if (!prestadorDeleg?.prestador_id) {
        setErrorMsg('Seleccioná el prestador responsable para emitir en modo delegado.')
        return
      }
      if (!sesionBLista) {
        setErrorMsg('Cargá la sesión B del médico seleccionado antes de emitir.')
        return
      }
    } else if (!sesionGeclisa?.activa) {
      onSolicitarLoginGeclisa()
      return
    }

    if (inFlightRef.current) return
    inFlightRef.current = true
    setEmitiendo(true)
    setErrorMsg(null)
    setAvisoFallback(null)
    emisionModal.startLoading()
    const plan = habilitacion?.planes?.[0]
    try {
      const payload: Record<string, any> = {
        tipo,
        origen: 'historia_clinica',
        paciente_id: pacienteId,
        consulta_id: consultaId || null,
        idempotency_key: idemKey,
        geclisa_ficha_id: habilitacion?.ficha?.fichaId || null,
        geclisa_pim_id: pimId,
        titulo_documento: titulo.trim() || undefined,
        plan_id: plan?.plan_id || null,
        os_plan: plan?.obra_social || '',
        nro_afiliado: plan?.nro_afiliado || '',
        texto_indicacion: texto.trim(),
        enviar_whatsapp: enviarWhatsapp,
        telefono_confirmado: enviarWhatsapp ? telefonoConfirmado : null,
      }
      if (puedeEmitirDelegado && prestadorDeleg?.prestador_id) {
        payload.prestador_id = prestadorDeleg.prestador_id
      }
      const res = await prescripcionesApi.emitirDirecto(payload)
      if (res.prescripcion.estado === 'emitida_fallback_local') {
        setAvisoFallback(
          res.prescripcion.fallback_motivo ||
            'Emitida como registro local en Geclisa SIN validez electrónica.'
        )
      }
      emisionModal.showFromPrescripcionResult(res, {
        pdfId:
          res.prescripcion.estado !== 'error_emision' ? res.prescripcion.id : undefined,
      })
      setIdemKey(newIdempotencyKey())
      onEmitida(res)
    } catch (err: any) {
      if (err?.status === 401) {
        emisionModal.close()
        if (!puedeEmitirDelegado) onSolicitarLoginGeclisa()
      } else {
        emisionModal.showFromError(err)
      }
      setErrorMsg(err?.message || 'Error al emitir en Geclisa.')
      if (err?.status && err.status !== 504) {
        setIdemKey(newIdempotencyKey())
      }
    } finally {
      inFlightRef.current = false
      setEmitiendo(false)
    }
  }

  return (
    <div className="space-y-4 rounded-2xl border border-slate-200 bg-white p-4 shadow-xs">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 pb-3">
        <div className="flex items-center gap-2">
          <FileCheck2 className="h-5 w-5 text-indigo-600" />
          <div>
            <h4 className="text-sm font-bold text-slate-900">Indicación Médica / Certificado Electrónico</h4>
            <p className="text-xs text-slate-500">Registro Geclisa + emisión electrónica REFEPS/QBI2</p>
          </div>
        </div>
        <div className="flex items-center gap-2">
          <div className="inline-flex rounded-xl border border-slate-200 bg-slate-50 p-0.5 text-xs">
            <button
              type="button"
              onClick={() => {
                setTipo('indicacion')
                setTitulo('INDICACIÓN MÉDICA')
                setSelectedPlantillaId('')
              }}
              className={`rounded-lg px-3 py-1 font-semibold ${tipo === 'indicacion' ? 'bg-white text-indigo-700 shadow-xs' : 'text-slate-600'}`}
            >
              Indicación
            </button>
            <button
              type="button"
              onClick={() => {
                setTipo('certificado')
                setTitulo('CERTIFICADO DE ASISTENCIA')
                setPimId(55)
                setSelectedPlantillaId('')
              }}
              className={`rounded-lg px-3 py-1 font-semibold ${tipo === 'certificado' ? 'bg-white text-indigo-700 shadow-xs' : 'text-slate-600'}`}
            >
              Certificado
            </button>
          </div>
          {!puedeEmitirDelegado && (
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
              {sesionGeclisa?.activa ? `Geclisa: ${sesionGeclisa.geclisa_username}` : 'Activar Sesión'}
            </button>
          )}
        </div>
      </div>

      {puedeEmitirDelegado && (
        <SelectorPrestadorDelegado
          modo="B"
          selectedPrestadorId={prestadorDeleg?.prestador_id || ''}
          onSelectPrestador={setPrestadorDeleg}
        />
      )}

      {avisoFallback && (
        <div className="flex items-start gap-2 rounded-xl border border-amber-300 bg-amber-50 p-3 text-xs text-amber-900 font-medium">
          <AlertTriangle className="h-4 w-4 shrink-0 mt-0.5" />
          <span>{avisoFallback}</span>
        </div>
      )}

      {errorMsg && (
        <div className="rounded-xl border border-red-200 bg-red-50 p-3 text-xs text-red-800">{errorMsg}</div>
      )}

      <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
        <div>
          <div className="flex items-center justify-between mb-1">
            <label className="block text-xs font-semibold text-slate-700">Plantilla CRM / Geclisa</label>
            <div className="flex items-center gap-1.5">
              {indicacionesEvolucion && indicacionesEvolucion.trim() && (
                <button
                  type="button"
                  onClick={() => {
                    const evo = indicacionesEvolucion.trim()
                    setTexto(prev => (prev.trim() ? `${prev.trim()}\n\n${evo}` : evo))
                  }}
                  className="inline-flex items-center gap-1 text-[11px] font-bold text-[#0e7c86] bg-[#e4f3f4] hover:bg-[#c3e2e4] px-2 py-0.5 rounded transition-colors"
                >
                  <Copy className="h-3 w-3" />
                  Traer indicaciones de la evolución
                </button>
              )}
              <button
                type="button"
                disabled={guardandoPlantilla || !texto.trim()}
                onClick={async () => {
                  const nombre = window.prompt('Nombre para guardar esta plantilla personal:', titulo || 'Mi plantilla')
                  if (!nombre || !nombre.trim()) return
                  setGuardandoPlantilla(true)
                  try {
                    const res = await fetch(`${BACKEND_URL}/api/indicaciones/plantillas`, {
                      method: 'POST',
                      headers: await getAuthHeaders(),
                      body: JSON.stringify({
                        titulo: nombre.trim(),
                        tipo_prescripcion: tipo,
                        cuerpo_indicaciones: texto.trim(),
                        geclisa_pim_id: pimId
                      })
                    })
                    const data = await res.json().catch(() => ({}))
                    if (!res.ok) {
                      alert(data?.detail || 'No se pudo guardar la plantilla')
                    } else {
                      const refreshed = await prescripcionesApi.listarPlantillas(tipo).catch(() => ({ plantillas: [] }))
                      setPlantillas(refreshed.plantillas || [])
                      if (data?.plantilla?.id) setSelectedPlantillaId(data.plantilla.id)
                    }
                  } finally {
                    setGuardandoPlantilla(false)
                  }
                }}
                className="inline-flex items-center gap-1 text-[11px] font-bold text-slate-700 bg-slate-100 hover:bg-slate-200 disabled:opacity-40 px-2 py-0.5 rounded transition-colors"
                title="Guardar texto actual como plantilla personal"
              >
                <BookmarkPlus className="h-3 w-3" />
                Guardar plantilla
              </button>
            </div>
          </div>
          <select
            value={selectedPlantillaId}
            onChange={(e) => handleSelectPlantilla(e.target.value)}
            className="w-full rounded-xl border border-slate-200 px-3 py-2 text-xs bg-white"
          >
            <option value="">-- Texto libre / Selección manual --</option>
            {plantillas.map((p) => (
              <option key={p.id} value={p.id}>
                {p.titulo} {p.usuario_id ? '(Personal)' : ''} {p.geclisa_pim_id ? `(pimId: ${p.geclisa_pim_id})` : ''}
              </option>
            ))}
          </select>
        </div>

        {tipo === 'certificado' && (
          <div>
            <label className="block text-xs font-semibold text-slate-700 mb-1">Tipo Certificado Geclisa (pimId)</label>
            <select
              value={pimId || 55}
              onChange={(e) => {
                const v = Number(e.target.value)
                setPimId(v)
                setTitulo(v === 54 ? 'CERTIFICADO POST QUIRÚRGICO' : 'CERTIFICADO DE ASISTENCIA')
              }}
              className="w-full rounded-xl border border-slate-200 px-3 py-2 text-xs bg-white"
            >
              <option value={55}>55 - CERTIFICADO DE ASISTENCIA</option>
              <option value={54}>54 - CERTIFICADO POST QUIRÚRGICO</option>
            </select>
          </div>
        )}
      </div>

      <div>
        <label className="block text-xs font-semibold text-slate-700 mb-1">Texto del documento</label>
        <textarea
          rows={6}
          value={texto}
          onChange={(e) => setTexto(e.target.value)}
          placeholder={
            tipo === 'certificado'
              ? 'Certifico que el/la paciente asistió a consulta oftalmológica...'
              : 'Detalle de indicaciones médicas...'
          }
          className="w-full rounded-xl border border-slate-200 px-3 py-2 text-xs leading-relaxed"
        />
      </div>

      <div className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-100 pt-3">
        <div className="flex flex-wrap items-center gap-3">
          <label className="inline-flex items-center gap-1.5 text-xs font-medium text-slate-700">
            <input type="checkbox" checked={enviarWhatsapp} onChange={(e) => setEnviarWhatsapp(e.target.checked)} />
            Enviar por WhatsApp al emitir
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

        <button
          type="button"
          onClick={handleEmitir}
          disabled={emitiendo || !texto.trim() || (puedeEmitirDelegado && !sesionBLista)}
          className="inline-flex items-center gap-2 rounded-xl bg-indigo-600 px-4 py-2 text-xs font-bold text-white hover:bg-indigo-700 disabled:opacity-50"
        >
          <Send className="h-3.5 w-3.5" />
          {emitiendo ? 'Emitiendo...' : tipo === 'certificado' ? 'Emitir Certificado' : 'Emitir Indicación'}
        </button>
      </div>

      <ModalEmitiendoPrescripcion state={emisionModal.state} onClose={emisionModal.close} />
    </div>
  )
}
