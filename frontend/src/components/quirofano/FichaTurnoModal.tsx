'use client'

import React, { useState, useEffect, useMemo } from 'react'
import {
  X,
  Download,
  FileCheck,
  CalendarClock,
  CalendarX,
  Trash2,
  Calendar,
  Clock,
  User,
  Scissors,
  FileCheck2,
  Send,
  Loader2,
  Building2,
  AlertCircle,
  AlertTriangle,
  Eye,
  CreditCard,
  ShieldCheck,
  Stethoscope,
  Sparkles,
  Link2,
  CheckCircle2,
  Search,
  Timer,
  Check,
  Layers,
  UserCheck,
  Syringe,
  FileText,
  Plus,
  ExternalLink,
  Save,
  UploadCloud,
  Package,
  Barcode,
  Compass
} from 'lucide-react'
import { BACKEND_URL, apiFetch } from '@/lib/api'
import { normalizeDioptriaInput, formatDioptriaDisplay, dioptriasEqual, buildCalculoLioUrl } from '@/lib/lioUtils'
import { supabase } from '@/lib/supabase'
import ModalImprimirPulsera from '@/components/quirofano/ModalImprimirPulsera'
import ModalEnviarConsentimientoWhatsApp from '@/components/ModalEnviarConsentimientoWhatsApp'
import ModalCartelesPechoA4 from '@/components/quirofano/modal/ModalCartelesPechoA4'
import ModalSuspenderReprogramarTurno from '@/components/quirofano/ModalSuspenderReprogramarTurno'
import { Printer } from 'lucide-react'
import { useAuth } from '@/context/AuthContext'
import { usePermissions } from '@/hooks/usePermissions'
import { formatDateArg } from '@/lib/dateUtils'
import { ExclusionEncuestaToggle } from '@/components/quirofano/ExclusionEncuestaToggle'

interface FichaTurnoModalProps {
  turno?: any
  asesoriaIdInicial?: string
  pacienteIdInicial?: string
  casoConfirmadoInicial?: any
  casosConfirmadosIniciales?: any[]
  quirofanos: any[]
  quirofanoDefectoId?: string
  fechaDefecto?: string
  horaDefecto?: string
  slotSeleccionado?: { quirofanoId: string; hora: string; fecha?: string } | null
  turnosExistentes?: any[]
  bloqueosExistentes?: any[]
  onClose: () => void
  onSaved: () => void
}

export default function FichaTurnoModal({
  turno,
  asesoriaIdInicial,
  pacienteIdInicial,
  casoConfirmadoInicial,
  casosConfirmadosIniciales,
  quirofanos,
  quirofanoDefectoId,
  fechaDefecto,
  horaDefecto,
  slotSeleccionado,
  turnosExistentes = [],
  bloqueosExistentes = [],
  onClose,
  onSaved
}: FichaTurnoModalProps) {
  const { user } = useAuth()
  const { isAdmin, can } = usePermissions()
  const currentUserName = user?.user_metadata?.nombre_completo || user?.user_metadata?.full_name || user?.email?.split("@")[0] || null
  const esEdicion = !!turno?.id

  // Casos confirmados desde Asesoramiento Quirúrgico
  const [casosConfirmados, setCasosConfirmados] = useState<any[]>(casosConfirmadosIniciales || [])

  useEffect(() => {
    if (casosConfirmadosIniciales && casosConfirmadosIniciales.length > 0) {
      setCasosConfirmados(casosConfirmadosIniciales)
    }
  }, [casosConfirmadosIniciales])
  const [cargandoCasos, setCargandoCasos] = useState(false)
  const [casoSeleccionadoId, setCasoSeleccionadoId] = useState<string>(
    casoConfirmadoInicial
      ? (casoConfirmadoInicial.id_compuesto || (casoConfirmadoInicial.sub_ojo ? `${casoConfirmadoInicial.id}_${casoConfirmadoInicial.sub_ojo}` : casoConfirmadoInicial.id))
      : (turno?.asesoria_id || asesoriaIdInicial || '')
  )
  const [modoCarga, setModoCarga] = useState<'asesoria' | 'manual'>('asesoria')

  // Catálogo de Modelos de LIO cargados desde Ajustes
  const [modelosLio, setModelosLio] = useState<any[]>([])
  // Estado para resolución reactiva de SKU Geclisa y Stock físico multi-depósito
  const [skuResuelto, setSkuResuelto] = useState<any | null>(null)
  const [resolviendoSku, setResolviendoSku] = useState(false)
  // Modal flotante para Administrar Modelos de LIO sin salir de la ficha
  const [mostrarModalConfigLio, setMostrarModalConfigLio] = useState(false)
  const [mostrarModalPulsera, setMostrarModalPulsera] = useState(false)
  const [mostrarCartelPecho, setMostrarCartelPecho] = useState(false)
  const [modalConsentimientoWhatsAppOpen, setModalConsentimientoWhatsAppOpen] = useState(false)
  const [nuevoModeloLio, setNuevoModeloLio] = useState({
    marca: '',
    modelo: '',
    tipo_optica: 'Monofocal Asférico',
    descripcion: ''
  })
  const [guardandoNuevoLio, setGuardandoNuevoLio] = useState(false)
  const [mostrarModalSuspenderReprogramar, setMostrarModalSuspenderReprogramar] = useState(false)

  const handleCrearModeloLioRapido = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!nuevoModeloLio.marca.trim() || !nuevoModeloLio.modelo.trim()) {
      setError('Marca y modelo de LIO son obligatorios.')
      return
    }
    try {
      setGuardandoNuevoLio(true)
      const res = await apiFetch('/api/modelos-lio', {
        method: 'POST',
        body: JSON.stringify({ ...nuevoModeloLio, activo: true })
      })
      const data = await res.json()
      if (res.ok && data.success) {
        const itemCreado = data.modelo
        setModelosLio((prev) => [itemCreado, ...prev])
        setFormData((prev) => ({ ...prev, lente_tipo: `${itemCreado.modelo} (${itemCreado.marca})` }))
        setNuevoModeloLio({ marca: '', modelo: '', tipo_optica: 'Monofocal Asférico', descripcion: '' })
        setMostrarModalConfigLio(false)
      } else {
        throw new Error(data.detail || 'Error al guardar modelo de LIO')
      }
    } catch (err: any) {
      setError(err.message || 'Error al registrar modelo')
    } finally {
      setGuardandoNuevoLio(false)
    }
  }


  // Prestadores cargados desde Ajustes (Cirujanos/Otro, Instrumentadores y Anestesistas)
  const [cirujanosActivos, setCirujanosActivos] = useState<any[]>([])
  const [instrumentadores, setInstrumentadores] = useState<any[]>([])
  const [anestesistas, setAnestesistas] = useState<any[]>([])

  // Catálogo de Cirugías con duración
  const [catalogoPracticas, setCatalogoPracticas] = useState<{ id: string; nombre: string; minutos: number }[]>([
    { id: 'inyeccion', nombre: 'Inyección Intravítrea (Antiangiogénico)', minutos: 10 },
    { id: 'catarata_faco', nombre: 'Catarata con Facoemulsificación Estándar', minutos: 20 },
    { id: 'catarata_compleja', nombre: 'Catarata Compleja / Combinada', minutos: 30 },
    { id: 'vitrectomia', nombre: 'Vitrectomía Posterior / Retina', minutos: 60 },
    { id: 'lasik', nombre: 'Cirugía Refractiva LASIK / PRK', minutos: 15 }
  ])

  // Formulario de Turno Quirúrgico inicializado directamente si viene un caso confirmado o slot seleccionado
  const pacInit = casoConfirmadoInicial?.pacientes || {}
  const [formData, setFormData] = useState({
    asesoria_id: turno?.asesoria_id || casoConfirmadoInicial?.id || asesoriaIdInicial || '',
    paciente_id: turno?.paciente_id || casoConfirmadoInicial?.paciente_id || pacInit.id || pacienteIdInicial || '',
    paciente_nombre: turno?.pacientes?.nombre || pacInit.nombre || '',
    paciente_dni: turno?.pacientes?.dni || pacInit.dni || '',
    paciente_telefono: turno?.pacientes?.telefono || pacInit.telefono || '',
    quirofano_id: turno?.quirofano_id || slotSeleccionado?.quirofanoId || quirofanoDefectoId || quirofanos[0]?.id || '',
    fecha_cirugia: turno?.fecha_cirugia || slotSeleccionado?.fecha || (casoConfirmadoInicial ? (casoConfirmadoInicial.fecha_sugerida || casoConfirmadoInicial.fecha_definitiva_cirugia || casoConfirmadoInicial.fecha_probable_cirugia) : null) || fechaDefecto || new Date().toISOString().slice(0, 10),
    hora_inicio: (turno?.hora_inicio || slotSeleccionado?.hora || horaDefecto || '08:30').slice(0, 5),
    duracion_minutos: turno?.duracion_minutos || 20,
    ojo: turno?.ojo || casoConfirmadoInicial?.sub_ojo || casoConfirmadoInicial?.ojo || 'OD',
    es_bilateral_escalonada: turno?.es_bilateral_escalonada || false,
    cirujano_id: turno?.cirujano_id ?? casoConfirmadoInicial?.medico_cirujano_id ?? casoConfirmadoInicial?.cirujano_id ?? null,
    cirujano_nombre: turno?.cirujano_nombre || casoConfirmadoInicial?.medico_cirujano_nombre || casoConfirmadoInicial?.cirujano_nombre || '',
    medico_derivador_nombre: turno?.medico_derivador_nombre || turno?.asesorias_quirurgicas?.medico_derivador_nombre || casoConfirmadoInicial?.medico_derivador_nombre || '',
    instrumentador_nombre: turno?.instrumentador_nombre || '',
    anestesiologo_nombre: turno?.anestesiologo_nombre || '',
    practica_codigo: turno?.practica_codigo || casoConfirmadoInicial?.practica_codigo || '',
    practica_nombre: turno?.practica_nombre || turno?.asesorias_quirurgicas?.practica_nombre || casoConfirmadoInicial?.practica_nombre || '',
    obra_social: turno?.obra_social || casoConfirmadoInicial?.cobertura_obra_social || pacInit.obra_social || '',
    plan_obra_social: turno?.plan_obra_social || pacInit.plan_obra_social || '',
    lleva_lente: turno?.lleva_lente ?? (
      casoConfirmadoInicial?.lleva_lente ?? (
        (turno?.practica_nombre || casoConfirmadoInicial?.practica_nombre || '').toLowerCase().includes('catarata') ||
        (turno?.practica_nombre || casoConfirmadoInicial?.practica_nombre || '').toLowerCase().includes('faco') ||
        (turno?.practica_nombre || casoConfirmadoInicial?.practica_nombre || '').toLowerCase().includes('lio') ||
        false
      )
    ),
    lente_tipo:
      turno?.lente_tipo ||
      casoConfirmadoInicial?.lente_tipo ||
      casoConfirmadoInicial?.lio_propuesto?.modelo_lio_defecto_nombre ||
      '',
    lente_dioptria:
      turno?.lente_dioptria !== undefined &&
      turno?.lente_dioptria !== null &&
      String(turno.lente_dioptria).trim() !== ''
        ? normalizeDioptriaInput(turno.lente_dioptria)
        : casoConfirmadoInicial?.lente_dioptria !== undefined &&
          casoConfirmadoInicial?.lente_dioptria !== null &&
          String(casoConfirmadoInicial.lente_dioptria).trim() !== ''
        ? normalizeDioptriaInput(casoConfirmadoInicial.lente_dioptria)
        : '',
    es_torico:
      turno?.es_torico !== undefined && turno?.es_torico !== null
        ? Boolean(turno.es_torico)
        : casoConfirmadoInicial?.es_torico !== undefined && casoConfirmadoInicial?.es_torico !== null
        ? Boolean(casoConfirmadoInicial.es_torico)
        : casoConfirmadoInicial?.lio_propuesto?.condicion_toricidad === 'torico',
    lente_torico_valor: turno?.lente_torico_valor !== undefined && turno?.lente_torico_valor !== null ? turno.lente_torico_valor : (casoConfirmadoInicial?.lente_torico_valor ?? 0),
    lente_torico_eje: turno?.lente_torico_eje !== undefined && turno?.lente_torico_eje !== null ? turno.lente_torico_eje : (casoConfirmadoInicial?.lente_torico_eje ?? 90),
    lente_incision_grados: turno?.lente_incision_grados !== undefined && turno?.lente_incision_grados !== null ? turno.lente_incision_grados : (casoConfirmadoInicial?.lente_incision_grados ?? ''),
    lente_lote: turno?.lente_lote || '',
    lente_serie: turno?.lente_serie || '',
    lente_vencimiento: turno?.lente_vencimiento || '',
    tipo_anestesia: turno?.tipo_anestesia || 'Tópica + Sedación',
    observaciones: turno?.observaciones || '',
    observaciones_quirofano: turno?.observaciones_quirofano || '',
    descripcion_cirugia: turno?.descripcion_cirugia || '',
    observaciones_intraoperatorias: turno?.observaciones_intraoperatorias || '',
    estado: turno?.estado || 'programado',
    lio_calculado: turno?.lio_calculado ?? (casoConfirmadoInicial?.lio_calculado ?? false),
    lio_calculado_por: turno?.lio_calculado_por || casoConfirmadoInicial?.lio_calculado_por || '',
    lio_calculo_opciones: turno?.lio_calculo_opciones || casoConfirmadoInicial?.lio_calculo_opciones || [],
    lio_formula: turno?.lio_formula || casoConfirmadoInicial?.lio_formula || '',
    lio_target_refractivo: turno?.lio_target_refractivo || casoConfirmadoInicial?.lio_target_refractivo || '',
    hora_citacion_paciente: turno?.hora_citacion_paciente ? turno.hora_citacion_paciente.slice(0, 5) : '',
    secuencia_ojo: turno?.secuencia_ojo || ''
  })
  const [motivoOverrideQx, setMotivoOverrideQx] = useState<string>(turno?.override_quirofano?.motivo || '')
  const [casoLioPropuesto, setCasoLioPropuesto] = useState<any>(
    turno?.lio_propuesto || casoConfirmadoInicial?.lio_propuesto || null
  )

  const sugerirHoraCitacion = (horaCir: string, duracionAntes = 50) => {
    if (!horaCir) return ''
    try {
      const [hh, mm] = horaCir.slice(0, 5).split(':').map(Number)
      let tot = hh * 60 + mm - duracionAntes
      if (tot < 0) tot += 24 * 60
      const hRes = Math.floor(tot / 60) % 24
      const mRes = tot % 60
      return `${String(hRes).padStart(2, '0')}:${String(mRes).padStart(2, '0')}`
    } catch {
      return ''
    }
  }

  // Sincronizar reactivamente formData si cambian las props de slot seleccionado o defecto
  useEffect(() => {
    if (slotSeleccionado) {
      setFormData((prev) => {
        const hIni = (slotSeleccionado.hora || prev.hora_inicio).slice(0, 5)
        return {
          ...prev,
          quirofano_id: slotSeleccionado.quirofanoId || prev.quirofano_id,
          fecha_cirugia: slotSeleccionado.fecha || prev.fecha_cirugia,
          hora_inicio: hIni,
          hora_citacion_paciente: prev.hora_citacion_paciente || sugerirHoraCitacion(hIni)
        }
      })
    } else if (quirofanoDefectoId || fechaDefecto || horaDefecto) {
      setFormData((prev) => {
        const hIni = prev.hora_inicio || (horaDefecto ? horaDefecto.slice(0, 5) : '08:30')
        return {
          ...prev,
          quirofano_id: prev.quirofano_id || quirofanoDefectoId || '',
          fecha_cirugia: prev.fecha_cirugia || fechaDefecto || '',
          hora_inicio: hIni,
          hora_citacion_paciente: prev.hora_citacion_paciente || sugerirHoraCitacion(hIni)
        }
      })
    }
  }, [slotSeleccionado, quirofanoDefectoId, fechaDefecto, horaDefecto])

  // Consulta en tiempo real de SKU en Geclisa y existencias multi-depósito (Quirófano, Farmacia, Consignación)
  useEffect(() => {
    if (!formData.lleva_lente) {
      setSkuResuelto(null)
      return
    }
    const mod = (formData.lente_tipo || '').replace(/\s*\([^)]*\)/g, '').trim()
    const diop = parseFloat(String(formData.lente_dioptria || '').replace('+', '').trim())
    if (!mod) {
      setSkuResuelto(null)
      return
    }

    const resolverSku = async () => {
      try {
        setResolviendoSku(true)
        const res = await apiFetch('/api/modelos-lio/resolver-sku', {
          method: 'POST',
          body: JSON.stringify({
            modelo_nombre: mod,
            dioptria: isNaN(diop) ? null : diop,
            torico_valor: formData.es_torico && formData.lente_torico_valor ? `T${formData.lente_torico_valor}` : null,
            es_torico: Boolean(formData.es_torico)
          })
        })
        const data = await res.json()
        if (res.ok && data.success) {
          setSkuResuelto(data)
        } else {
          setSkuResuelto(null)
        }
      } catch (e) {
        console.error('Error resolviendo SKU en FichaTurnoModal:', e)
        setSkuResuelto(null)
      } finally {
        setResolviendoSku(false)
      }
    }

    const timer = setTimeout(resolverSku, 300)
    return () => clearTimeout(timer)
  }, [formData.lleva_lente, formData.lente_tipo, formData.lente_dioptria, formData.es_torico, formData.lente_torico_valor])

  const [guardando, setGuardando] = useState(false)
  const [cancelando, setCancelando] = useState(false)
  const [enviandoWA, setEnviandoWA] = useState(false)
  const [enviandoPrepWA, setEnviandoPrepWA] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [mensajeExito, setMensajeExito] = useState<string | null>(null)
  const [confirmadoConflictoCirujano, setConfirmadoConflictoCirujano] = useState<boolean>(false)

  // Aplicar datos heredados desde la asesoría quirúrgica confirmada
  const aplicarCasoConfirmado = (caso: any) => {
    if (!caso) return
    const pac = caso.pacientes || {}

    let duracionSugerida = 20
    const practicaMatch = catalogoPracticas.find(
      (p) => p.nombre.toLowerCase().includes((caso.practica_nombre || '').toLowerCase()) ||
             (caso.practica_nombre || '').toLowerCase().includes(p.nombre.toLowerCase())
    )
    if (practicaMatch) {
      duracionSugerida = practicaMatch.minutos
    }

    const nomPractica = (caso.practica_nombre || '').toLowerCase()
    const requiereLio = nomPractica.includes('catarata') || nomPractica.includes('faco') || nomPractica.includes('lio')
    const llevaLio = caso.lleva_lente !== undefined ? Boolean(caso.lleva_lente) : (requiereLio || Boolean(caso.lente_tipo))

    setFormData((prev) => {
      const ojoSugerido = caso.sub_ojo || caso.ojo || prev.ojo || 'OD'
      // REGLA CLAVE DE PRIORIDAD:
      // Si el turno proviene de un slot seleccionado en la grilla (slotSeleccionado),
      // o si el usuario ya tiene una fecha y horario activos, SE PRESERVA la asignación de sala, fecha y hora.
      // Solo si NO hay un slot fijado se toma la fecha sugerida de la asesoría.
      const fechaAsignada = slotSeleccionado?.fecha || prev.fecha_cirugia || caso.fecha_sugerida || caso.fecha_definitiva_cirugia || caso.fecha_probable_cirugia || new Date().toISOString().slice(0, 10)
      const quirofanoAsignado = slotSeleccionado?.quirofanoId || prev.quirofano_id || quirofanoDefectoId || quirofanos[0]?.id || ''
      const horaAsignada = (slotSeleccionado?.hora || prev.hora_inicio || horaDefecto || '08:30').slice(0, 5)

      setCasoLioPropuesto(caso.lio_propuesto || null)
      return {
        ...prev,
        asesoria_id: caso.id,
        paciente_id: caso.paciente_id || pac.id || '',
        paciente_nombre: pac.nombre || '',
        paciente_dni: pac.dni || '',
        paciente_telefono: pac.telefono || '',
        practica_nombre: caso.practica_nombre || prev.practica_nombre,
        practica_codigo: caso.practica_codigo || prev.practica_codigo,
        cirujano_nombre: caso.medico_cirujano_nombre || caso.cirujano_nombre || prev.cirujano_nombre,
        cirujano_id: caso.medico_cirujano_id || caso.cirujano_id || prev.cirujano_id,
        medico_derivador_nombre: caso.medico_derivador_nombre || prev.medico_derivador_nombre || '',
        obra_social: caso.cobertura_obra_social || pac.obra_social || '',
        plan_obra_social: pac.plan_obra_social || '',
        ojo: ojoSugerido,
        duracion_minutos: duracionSugerida,
        lleva_lente: llevaLio,
        fecha_cirugia: fechaAsignada,
        quirofano_id: quirofanoAsignado,
        hora_inicio: horaAsignada,
        lente_tipo: caso.lente_tipo || caso.lio_propuesto?.modelo_lio_defecto_nombre || '',
        lente_dioptria:
          caso.lente_dioptria !== undefined && caso.lente_dioptria !== null && String(caso.lente_dioptria).trim() !== ''
            ? normalizeDioptriaInput(caso.lente_dioptria)
            : '',
        es_torico:
          caso.es_torico !== undefined && caso.es_torico !== null
            ? Boolean(caso.es_torico)
            : caso.lio_propuesto?.condicion_toricidad === 'torico',
        lente_torico_valor: caso.lente_torico_valor !== undefined && caso.lente_torico_valor !== null ? caso.lente_torico_valor : prev.lente_torico_valor,
        lente_torico_eje: caso.lente_torico_eje !== undefined && caso.lente_torico_eje !== null ? caso.lente_torico_eje : prev.lente_torico_eje,
        lente_incision_grados:
          caso.lente_incision_grados !== undefined && caso.lente_incision_grados !== null
            ? caso.lente_incision_grados
            : (caso.lio_calculo_opciones?.[0]?.lente_incision_grados ?? prev.lente_incision_grados),
        lio_calculado: Boolean(caso.lio_calculado),
        lio_calculado_por: caso.lio_calculado_por || '',
        lio_calculo_opciones: caso.lio_calculo_opciones || [],
        lio_formula: caso.lio_formula || '',
        lio_target_refractivo: caso.lio_target_refractivo || ''
      }
    })

    const optId = caso.sub_ojo ? `${caso.id}_${caso.sub_ojo}` : caso.id
    setCasoSeleccionadoId(optId)
    setMensajeExito(`✓ Datos heredados de la asesoría de ${pac.nombre || 'Paciente'}${caso.sub_ojo_etiqueta ? ' (' + caso.sub_ojo_etiqueta + ')' : ''}`)
    setTimeout(() => setMensajeExito(null), 3000)
  }

  // Cargar prestadores, catálogo y casos confirmados
  useEffect(() => {
    const cargarDatos = async () => {
      try {
        setCargandoCasos(true)
        
        const [resCasos, resPipe, resPrestadores, resLio, resConf] = await Promise.all([
          apiFetch('/api/asesorias-quirurgicas/pendientes-quirofano').catch(() => null),
          apiFetch('/api/pipeline-quirurgico').catch(() => null),
          apiFetch('/api/prestadores?solo_activos=true').catch(() => null),
          apiFetch('/api/modelos-lio?solo_activos=true').catch(() => null),
          apiFetch('/api/configuracion-quirofano').catch(() => null)
        ])

        const dataCasos = resCasos ? await resCasos.json().catch(() => ({})) : {}
        const dataPipe = resPipe ? await resPipe.json().catch(() => ({})) : {}
        const dataPrestadores = resPrestadores ? await resPrestadores.json().catch(() => ({})) : {}
        const dataLio = resLio ? await resLio.json().catch(() => ({})) : {}
        const dataConf = resConf ? await resConf.json().catch(() => ({})) : {}

        // Prestadores por rol
        if (dataLio.success && dataLio.modelos) {
          setModelosLio(dataLio.modelos)
        }
        if (dataPrestadores.success && dataPrestadores.prestadores) {
          const allPrestadores = dataPrestadores.prestadores
          setCirujanosActivos(allPrestadores.filter((p: any) => p.rol === 'Cirujano' || p.rol === 'Otro'))
          setInstrumentadores(allPrestadores.filter((p: any) => p.rol === 'Instrumentador'))
          setAnestesistas(allPrestadores.filter((p: any) => p.rol === 'Anestesista'))
        }

        let listaCasos: any[] = []
        if (dataCasos.success && Array.isArray(dataCasos.casos) && dataCasos.casos.length > 0) {
          listaCasos = dataCasos.casos
        } else if (dataPipe.success && dataPipe.etapas?.confirmado) {
          listaCasos = dataPipe.etapas.confirmado
        } else if (casosConfirmadosIniciales && casosConfirmadosIniciales.length > 0) {
          listaCasos = casosConfirmadosIniciales
        } else {
          // Fallback directo resiliente con cliente Supabase
          try {
            const { data: directAs } = await supabase
              .from('asesorias_quirurgicas')
              .select('*, pacientes(*)')
              .in('estado', ['confirmado', 'programado'])
              .order('created_at', { ascending: false })
            if (directAs && directAs.length > 0) {
              listaCasos = directAs
            }
          } catch (e) {
            console.warn('Fallback Supabase:', e)
          }
        }

        setCasosConfirmados(listaCasos)

        if (casoConfirmadoInicial) {
          aplicarCasoConfirmado(casoConfirmadoInicial)
        } else if (asesoriaIdInicial) {
          const match = listaCasos.find((c) => c.id === asesoriaIdInicial)
          if (match) aplicarCasoConfirmado(match)
        }

        if (dataConf.success && dataConf.configuracion?.duraciones_prestaciones) {
          const dur = dataConf.configuracion.duraciones_prestaciones
          if (Array.isArray(dur)) {
            setCatalogoPracticas(dur)
          } else {
            const items = Object.entries(dur).map(([k, v]) => ({
              id: k,
              nombre: k.replace(/_/g, ' ').toUpperCase(),
              minutos: Number(v) || 20
            }))
            if (items.length > 0) setCatalogoPracticas(items)
          }
        }
      } catch (err) {
        console.error('Error cargando datos iniciales:', err)
      } finally {
        setCargandoCasos(false)
      }
    }

    cargarDatos()
  }, [asesoriaIdInicial, casoConfirmadoInicial])

  // Calcular hora de fin estimada
  const calcularHoraFin = () => {
    if (!formData.hora_inicio) return ''
    const [h, m] = formData.hora_inicio.split(':').map(Number)
    const dur = Number(formData.duracion_minutos) || 20
    const totalMin = h * 60 + m + dur
    const hFin = Math.floor(totalMin / 60) % 24
    const mFin = totalMin % 60
    return `${hFin.toString().padStart(2, '0')}:${mFin.toString().padStart(2, '0')}`
  }

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!formData.paciente_nombre.trim()) {
      setError('Debe especificar el paciente o seleccionar un caso confirmado.')
      return
    }

    if (!esDiaOperativo(formData.fecha_cirugia, quirofanoActual)) {
      const continuar = confirm(
        `Atención: La sala seleccionada (${quirofanoActual?.nombre}) no opera habitualmente los días ${diaSeleccionadoNombre}s.\n\n` +
        `¿Desea registrar esta cirugía como Jornada Extraordinaria / Urgencia en día no operativo?`
      )
      if (!continuar) {
        setError(`La sala seleccionada (${quirofanoActual?.nombre}) no se encuentra operativa los ${diaSeleccionadoNombre}s.`)
        return
      }
    }

    if (conflictoHorario && conflictoHorario.tipo === 'bloqueo') {
      setError(conflictoHorario.mensaje)
      return
    }

    if (conflictoHorario && conflictoHorario.tipo === 'turno') {
      const continuar = confirm(`Advertencia de superposición de horario:\n\n${conflictoHorario.mensaje}\n\n¿Desea continuar y agendar este turno igualmente?`)
      if (!continuar) return
    }

    if (conflictoCirujanoCrossRoom && !confirmadoConflictoCirujano) {
      const continuar = confirm(
        `ALERTA DE CIRUJANO EN MÚLTIPLES SALAS SIMULTÁNEAS:\n\n` +
        `${conflictoCirujanoCrossRoom.mensaje}\n\n` +
        `¿Confirma explícitamente esta superposición (equipo médico compartido / autorización médica) y desea proceder a guardar el turno?`
      )
      if (!continuar) {
        setError(`Operación cancelada: Se detectó superposición del cirujano en múltiples salas simultáneas sin confirmación explícita.`)
        return
      }
      setConfirmadoConflictoCirujano(true)
    }

    try {
      setGuardando(true)
      setError(null)

      const diopStr = String(formData.lente_dioptria ?? '').trim()
      const modeloStr = String(formData.lente_tipo ?? '').trim()
      if (formData.lleva_lente && diopStr && !modeloStr) {
        setError('Si ingresas una dioptría intraocular, debes seleccionar el Modelo de LIO.')
        setGuardando(false)
        return
      }
      const modeloLioMatch = modelosLio.find(
        (m) =>
          `${m.modelo} (${m.marca})` === modeloStr ||
          m.modelo === modeloStr ||
          `${m.marca} - ${m.modelo}` === modeloStr
      )

      const payload = {
        ...formData,
        ...(esEdicion ? {} : { usuario_alta: currentUserName || (formData as any).usuario_alta || null }),
        forzar_conflicto_cirujano: confirmadoConflictoCirujano || !!conflictoCirujanoCrossRoom,
        obra_social: formData.obra_social?.trim() || 'Particular',
        duracion_minutos: Number(formData.duracion_minutos) || 20,
        fecha_cirugia: formData.fecha_cirugia || fechaDefecto || new Date().toISOString().slice(0, 10),
        hora_inicio: (formData.hora_inicio || horaDefecto || '08:30').slice(0, 5),
        hora_citacion_paciente: formData.hora_citacion_paciente ? formData.hora_citacion_paciente.slice(0, 5) : null,
        secuencia_ojo: formData.secuencia_ojo || null,
        lleva_lente: !!formData.lleva_lente,
        es_torico: !!formData.es_torico,
        lente_torico_valor: formData.es_torico ? Number(formData.lente_torico_valor) || 0 : null,
        lente_dioptria: formData.lleva_lente && diopStr ? diopStr : null,
        lente_tipo: formData.lleva_lente && modeloStr ? modeloStr : null,
        modelo_lio_id: formData.lleva_lente ? modeloLioMatch?.id || null : null,
        motivo_override: motivoOverrideQx.trim() || null,
        lente_incision_grados: formData.lleva_lente && formData.lente_incision_grados !== '' && formData.lente_incision_grados !== null ? Number(formData.lente_incision_grados) : null,
        observaciones_quirofano: formData.observaciones_quirofano?.trim() || null,
        lente_lote: formData.lleva_lente ? formData.lente_lote : null,
        lente_serie: formData.lleva_lente ? formData.lente_serie : null,
        lente_vencimiento: formData.lleva_lente && formData.lente_vencimiento ? formData.lente_vencimiento : null
      }

      const endpoint = esEdicion
        ? `/api/turnos-quirofano/${turno.id}`
        : '/api/turnos-quirofano'
      const method = esEdicion ? 'PUT' : 'POST'

      const res = await apiFetch(endpoint, {
        method,
        body: JSON.stringify(payload)
      })

      const data = await res.json()
      if (!res.ok || !data.success) {
        throw new Error(data.detail || 'Error al guardar el turno de quirófano')
      }

      onSaved()
      onClose()
    } catch (err: any) {
      console.error('Error guardando turno:', err)
      setError(err.message || 'Error al guardar')
    } finally {
      setGuardando(false)
    }
  }

  const handleCancelarTurno = async () => {
    if (!turno?.id) return
    const confirmacion = confirm(
      '¿Está seguro de que desea cancelar este turno quirúrgico?\n\n' +
      '• El paciente saldrá del turnero de quirófano.\n' +
      '• El estado volverá automáticamente a "Caso Confirmado" en Asesoramiento Quirúrgico.\n' +
      '• Podrá volver a asignarle una nueva fecha y sala en cualquier momento.'
    )
    if (!confirmacion) return

    try {
      setCancelando(true)
      setError(null)
      const res = await apiFetch(`/api/turnos-quirofano/${turno.id}`, {
        method: 'DELETE'
      })
      const data = await res.json()
      if (!res.ok || !data.success) {
        throw new Error(data.detail || 'Error al cancelar el turno de quirófano')
      }
      onSaved()
      onClose()
    } catch (err: any) {
      console.error('Error cancelando turno:', err)
      setError(err.message || 'Error al cancelar el turno')
    } finally {
      setCancelando(false)
    }
  }

  const handleEnviarConsentimientoWA = async () => {
    if (!turno?.id) return
    try {
      setEnviandoWA(true)
      setError(null)
      const res = await apiFetch(`/api/turnos-quirofano/${turno.id}/enviar-consentimiento-wa`, {
        method: 'POST'
      })
      const data = await res.json()
      if (!res.ok || !data.success) {
        throw new Error(data.detail || 'Error enviando WhatsApp')
      }
      setMensajeExito('✔ Consentimiento enviado al WhatsApp del paciente.')
      onSaved()
      setTimeout(() => setMensajeExito(null), 3500)
    } catch (err: any) {
      setError(err.message || 'Error al enviar WhatsApp')
    } finally {
      setEnviandoWA(false)
    }
  }

  const handleEnviarPreparacionWA = async () => {
    if (!turno?.id) return
    try {
      setEnviandoPrepWA(true)
      setError(null)
      const res = await apiFetch(`/api/turnos-quirofano/${turno.id}/enviar-preparacion-wa`, {
        method: 'POST'
      })
      const data = await res.json()
      if (!res.ok || !data.success) {
        throw new Error(data.detail || data.error || 'Error enviando indicaciones por WhatsApp')
      }
      setMensajeExito(`✔ Indicaciones de preparación y ayuno (${data.ayuno_horas || 8}h) enviadas al WhatsApp del paciente.`)
      onSaved()
      setTimeout(() => setMensajeExito(null), 4000)
    } catch (err: any) {
      setError(err.message || 'Error al enviar preparación por WhatsApp')
    } finally {
      setEnviandoPrepWA(false)
    }
  }

  const [subiendoConsentimientoGeclisa, setSubiendoConsentimientoGeclisa] = useState(false)
  const [subiendoParteGeclisa, setSubiendoParteGeclisa] = useState(false)

  const handleSubirConsentimientoGeclisa = async () => {
    if (!turno?.id) return
    try {
      setSubiendoConsentimientoGeclisa(true)
      setError(null)
      const res = await apiFetch(`/api/turnos-quirofano/${turno.id}/subir-consentimiento-geclisa`, {
        method: 'POST'
      })
      const data = await res.json()
      if (!res.ok || !data.success) {
        throw new Error(data.detail || data.error || 'Error al subir consentimiento a Geclisa.')
      }
      setMensajeExito(`✔ ${data.mensaje || 'Consentimiento subido exitosamente a Geclisa.'}`)
      onSaved()
      setTimeout(() => setMensajeExito(null), 4000)
    } catch (err: any) {
      setError(err.message || 'Error al conectar con Geclisa')
    } finally {
      setSubiendoConsentimientoGeclisa(false)
    }
  }

  const handleSubirParteGeclisa = async () => {
    if (!turno?.id) return
    try {
      setSubiendoParteGeclisa(true)
      setError(null)
      const res = await apiFetch(`/api/turnos-quirofano/${turno.id}/subir-parte-quirurgico-geclisa`, {
        method: 'POST'
      })
      const data = await res.json()
      if (!res.ok || !data.success) {
        throw new Error(data.detail || data.error || 'Error al subir protocolo quirúrgico a Geclisa.')
      }
      setMensajeExito(`✔ ${data.mensaje || 'Protocolo Quirúrgico subido exitosamente a Geclisa.'}`)
      onSaved()
      setTimeout(() => setMensajeExito(null), 4000)
    } catch (err: any) {
      setError(err.message || 'Error al conectar con Geclisa')
    } finally {
      setSubiendoParteGeclisa(false)
    }
  }

  const [eliminandoConsentimientoGeclisa, setEliminandoConsentimientoGeclisa] = useState(false)
  const [eliminandoParteGeclisa, setEliminandoParteGeclisa] = useState(false)

  const handleEliminarConsentimientoGeclisa = async () => {
    if (!turno?.id) return
    if (!confirm('¿Está seguro de eliminar el Consentimiento Informado de la Historia Clínica en Geclisa? Podrá volver a subirlo tras realizar correcciones.')) {
      return
    }
    try {
      setEliminandoConsentimientoGeclisa(true)
      setError(null)
      const res = await apiFetch(`/api/turnos-quirofano/${turno.id}/desvincular-documento-geclisa/consentimiento`, {
        method: 'DELETE'
      })
      const data = await res.json()
      if (!res.ok || !data.success) {
        throw new Error(data.detail || data.error || 'Error al eliminar consentimiento de Geclisa.')
      }
      setMensajeExito(`✔ ${data.mensaje || 'Consentimiento eliminado de Geclisa correctamente.'}`)
      onSaved()
      setTimeout(() => setMensajeExito(null), 4000)
    } catch (err: any) {
      setError(err.message || 'Error al conectar con Geclisa')
    } finally {
      setEliminandoConsentimientoGeclisa(false)
    }
  }

  const handleEliminarParteGeclisa = async () => {
    if (!turno?.id) return
    if (!confirm('¿Está seguro de eliminar el Protocolo Quirúrgico de la Historia Clínica en Geclisa? Podrá volver a subirlo tras realizar correcciones.')) {
      return
    }
    try {
      setEliminandoParteGeclisa(true)
      setError(null)
      const res = await apiFetch(`/api/turnos-quirofano/${turno.id}/desvincular-documento-geclisa/parte_quirurgico`, {
        method: 'DELETE'
      })
      const data = await res.json()
      if (!res.ok || !data.success) {
        throw new Error(data.detail || data.error || 'Error al eliminar protocolo de Geclisa.')
      }
      setMensajeExito(`✔ ${data.mensaje || 'Protocolo Quirúrgico eliminado de Geclisa correctamente.'}`)
      onSaved()
      setTimeout(() => setMensajeExito(null), 4000)
    } catch (err: any) {
      setError(err.message || 'Error al conectar con Geclisa')
    } finally {
      setEliminandoParteGeclisa(false)
    }
  }

  // Quirófano actual seleccionado
  const quirofanoActual = quirofanos.find((q) => q.id === formData.quirofano_id) || quirofanos[0]

  // Generar slots de horario discretos configurados para la sala seleccionada
  const generarSlotsHorarios = (q: any) => {
    if (!q) return []
    const horaIni = q.hora_inicio || '08:00'
    const horaFin = q.hora_fin || '19:00'
    const slotMin = Number(q.duracion_slot_minutos) || 15

    const [hI, mI] = horaIni.split(':').map(Number)
    const [hF, mF] = horaFin.split(':').map(Number)

    const startMin = hI * 60 + mI
    const endMin = hF * 60 + mF

    const slots: string[] = []
    for (let m = startMin; m < endMin; m += slotMin) {
      const h = Math.floor(m / 60)
      const min = m % 60
      slots.push(`${h.toString().padStart(2, '0')}:${min.toString().padStart(2, '0')}`)
    }
    return slots
  }

  const slotsDisponibles = generarSlotsHorarios(quirofanoActual)

  const horaAMinutos = (horaStr: string) => {
    if (!horaStr) return 0
    const [h, m] = horaStr.split(':').map(Number)
    return (h || 0) * 60 + (m || 0)
  }

  const minutosAHora = (min: number) => {
    const h = Math.floor(min / 60) % 24
    const m = min % 60
    return `${h.toString().padStart(2, '0')}:${m.toString().padStart(2, '0')}`
  }

  // Estado de cada slot disponible (Libre vs Ocupado vs Bloqueado)
  const getSlotEstado = (slotHora: string) => {
    const slotMin = horaAMinutos(slotHora)
    const qId = formData.quirofano_id
    const fecha = formData.fecha_cirugia

    const turnoSolapado = (turnosExistentes || []).find((t: any) => {
      if (turno?.id && t.id === turno.id) return false
      if (t.quirofano_id !== qId || t.fecha_cirugia !== fecha) return false
      const tIni = horaAMinutos(t.hora_inicio)
      const dur = Number(t.duracion_minutos) || 20
      const tFin = tIni + dur
      return slotMin >= tIni && slotMin < tFin
    })

    if (turnoSolapado) {
      const pacNombre = turnoSolapado.pacientes?.nombre || 'Turno agendado'
      return { estado: 'ocupado', label: `🔴 Ocupado (${pacNombre})`, detalle: turnoSolapado }
    }

    const bloqueoSolapado = (bloqueosExistentes || []).find((b: any) => {
      if (b.quirofano_id !== qId || b.fecha !== fecha) return false
      const bIni = horaAMinutos(b.hora_desde)
      const bFin = horaAMinutos(b.hora_hasta)
      return slotMin >= bIni && slotMin < bFin
    })

    if (bloqueoSolapado) {
      return { estado: 'bloqueado', label: `⛔ Bloqueado (${bloqueoSolapado.motivo || 'No disponible'})`, detalle: bloqueoSolapado }
    }

    return { estado: 'libre', label: '🟢 Disponible', detalle: null }
  }

  // Conflicto de superposición global para el turno y horario actual configurado
  const conflictoHorario = useMemo(() => {
    if (!formData.hora_inicio || !formData.fecha_cirugia || !formData.quirofano_id) return null
    const horaIniMin = horaAMinutos(formData.hora_inicio)
    const durMin = Number(formData.duracion_minutos) || 20
    const horaFinMin = horaIniMin + durMin

    // Comprobar con turnos existentes
    const permiteSimultaneos = Boolean(quirofanoActual?.permite_simultaneos)
    const capacidadMax = permiteSimultaneos ? Math.max(1, Number(quirofanoActual?.capacidad_simultanea) || 3) : 1

    const turnosChocando = (turnosExistentes || []).filter((t: any) => {
      if (turno?.id && t.id === turno.id) return false
      if (t.quirofano_id !== formData.quirofano_id || t.fecha_cirugia !== formData.fecha_cirugia) return false
      if (t.estado === 'cancelado') return false
      const tIni = horaAMinutos(t.hora_inicio)
      const tDur = Number(t.duracion_minutos) || 20
      const tFin = tIni + tDur
      return horaIniMin < tFin && horaFinMin > tIni
    })

    if (permiteSimultaneos) {
      if (turnosChocando.length >= capacidadMax) {
        const nombres = turnosChocando.map((t: any) => t.pacientes?.nombre || t.paciente_nombre || 'Paciente').slice(0, 3).join(', ')
        return {
          tipo: 'turno',
          mensaje: `Cupo Completo: La sala '${quirofanoActual?.nombre || 'Sala'}' ya alcanzó su capacidad máxima de ${capacidadMax} pacientes simultáneos en este horario (${nombres}).`
        }
      }
    } else {
      if (turnosChocando.length > 0) {
        const turnoChocando = turnosChocando[0]
        const pNombre = turnoChocando.pacientes?.nombre || 'Otro Paciente'
        const tIni = (turnoChocando.hora_inicio || '').slice(0, 5)
        const tFin = minutosAHora(horaAMinutos(tIni) + (Number(turnoChocando.duracion_minutos) || 20))
        return {
          tipo: 'turno',
          mensaje: `Superposición de Horario: Se solapa con el turno de ${pNombre} (${tIni} a ${tFin} hs, ${turnoChocando.practica_nombre || 'Cirugía'}) en este mismo quirófano.`
        }
      }
    }

    // Comprobar con bloqueos existentes
    const bloqueoChocando = (bloqueosExistentes || []).find((b: any) => {
      if (b.quirofano_id !== formData.quirofano_id || b.fecha !== formData.fecha_cirugia) return false
      const bIni = horaAMinutos(b.hora_desde)
      const bFin = horaAMinutos(b.hora_hasta)
      return horaIniMin < bFin && horaFinMin > bIni
    })

    if (bloqueoChocando) {
      const bIni = (bloqueoChocando.hora_desde || '').slice(0, 5)
      const bFin = (bloqueoChocando.hora_hasta || '').slice(0, 5)
      return {
        tipo: 'bloqueo',
        mensaje: `Horario Bloqueado: Este quirófano se encuentra reservado/bloqueado de ${bIni} a ${bFin} hs (${bloqueoChocando.motivo || 'Mantenimiento / Asignación'}).`
      }
    }

    return null
  }, [formData.hora_inicio, formData.duracion_minutos, formData.fecha_cirugia, formData.quirofano_id, turnosExistentes, bloqueosExistentes, turno])

  // Conflicto de cirujano asignado en múltiples salas simultáneas (Cross-Room)
  const conflictoCirujanoCrossRoom = useMemo(() => {
    if (!formData.hora_inicio || !formData.fecha_cirugia || !formData.quirofano_id) return null
    const nombreCirujano = (formData.cirujano_nombre || '').trim().toLowerCase()
    if (!nombreCirujano && !formData.cirujano_id) return null

    const horaIniMin = horaAMinutos(formData.hora_inicio)
    const durMin = Number(formData.duracion_minutos) || 20
    const horaFinMin = horaIniMin + durMin

    const turnoChocando = (turnosExistentes || []).find((t: any) => {
      if (turno?.id && t.id === turno.id) return false
      if (t.fecha_cirugia !== formData.fecha_cirugia) return false
      if (t.quirofano_id === formData.quirofano_id) return false // Misma sala ya se evalúa en conflictoHorario

      const mismoId = formData.cirujano_id && t.cirujano_id && String(t.cirujano_id) === String(formData.cirujano_id)
      const mismoNombre = nombreCirujano && t.cirujano_nombre && t.cirujano_nombre.trim().toLowerCase() === nombreCirujano

      if (!mismoId && !mismoNombre) return false

      const tIni = horaAMinutos(t.hora_inicio)
      const tDur = Number(t.duracion_minutos) || 20
      const tFin = tIni + tDur
      return horaIniMin < tFin && horaFinMin > tIni
    })

    if (turnoChocando) {
      const salaOtra = quirofanos.find((q: any) => q.id === turnoChocando.quirofano_id)
      const pNombre = turnoChocando.pacientes?.nombre || turnoChocando.paciente_nombre || 'Otro Paciente'
      const tIni = (turnoChocando.hora_inicio || '').slice(0, 5)
      const tFin = minutosAHora(horaAMinutos(tIni) + (Number(turnoChocando.duracion_minutos) || 20))
      const nombreMostrar = formData.cirujano_nombre || turnoChocando.cirujano_nombre || 'El cirujano'
      const salaNombre = salaOtra?.nombre || 'Otra sala'

      return {
        turno: turnoChocando,
        salaNombre,
        cirujanoNombre: nombreMostrar,
        pacienteNombre: pNombre,
        horaInicio: tIni,
        horaFin: tFin,
        practicaNombre: turnoChocando.practica_nombre || 'Cirugía',
        mensaje: `Conflicto de Cirujano Simultáneo: ${nombreMostrar} ya tiene asignada una cirugía (${turnoChocando.practica_nombre || 'Cirugía'}) con ${pNombre} en la sala "${salaNombre}" de ${tIni} a ${tFin} hs.`
      }
    }

    return null
  }, [formData.hora_inicio, formData.duracion_minutos, formData.fecha_cirugia, formData.quirofano_id, formData.cirujano_id, formData.cirujano_nombre, turnosExistentes, quirofanos, turno])

  // Nombres y validación de días operativos (1=Lun .. 7=Dom)
  const nombresDiasMap: Record<number, string> = {
    1: 'Lunes', 2: 'Martes', 3: 'Miércoles', 4: 'Jueves', 5: 'Viernes', 6: 'Sábado', 7: 'Domingo'
  }

  const getDiaSemanaNumero = (fechaStr: string) => {
    if (!fechaStr) return 1
    const d = new Date(fechaStr + 'T12:00:00')
    const dow = d.getDay()
    return dow === 0 ? 7 : dow
  }

  const esDiaOperativo = (fechaStr: string, q: any) => {
    if (!fechaStr || !q) return true
    const diasOp: number[] = q.dias_operativos || [1, 2, 3, 4, 5]
    const numDia = getDiaSemanaNumero(fechaStr)
    return diasOp.includes(numDia)
  }

  const fechaEsValida = esDiaOperativo(formData.fecha_cirugia, quirofanoActual)
  const diaSeleccionadoNombre = nombresDiasMap[getDiaSemanaNumero(formData.fecha_cirugia)]

  // Función para mover al próximo día operativo
  const moverAProximoDiaOperativo = () => {
    if (!formData.fecha_cirugia) return
    let d = new Date(formData.fecha_cirugia + 'T12:00:00')
    for (let i = 1; i <= 7; i++) {
      d.setDate(d.getDate() + 1)
      const iso = d.toISOString().slice(0, 10)
      if (esDiaOperativo(iso, quirofanoActual)) {
        setFormData({ ...formData, fecha_cirugia: iso })
        break
      }
    }
  }

  const casoSeleccionadoActual = casosConfirmados.find(
    (c) => (c.id_compuesto || (c.sub_ojo ? `${c.id}_${c.sub_ojo}` : c.id)) === casoSeleccionadoId || c.id === casoSeleccionadoId
  )

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-slate-950/70 backdrop-blur-sm animate-fade-in">
      <div className="bg-[var(--card)] border border-[var(--border)] rounded-2xl w-full max-w-4xl max-h-[92vh] flex flex-col shadow-2xl overflow-hidden">
        {/* Cabecera del Modal */}
        <div className="p-4 md:p-5 border-b border-[var(--border)] flex items-center justify-between bg-slate-50 dark:bg-slate-800/60">
          <div className="flex items-center gap-3">
            <div className="p-2.5 bg-blue-500/10 text-blue-600 rounded-xl border border-blue-500/20">
              <Scissors size={20} />
            </div>
            <div>
              <h3 className="text-base font-bold text-[var(--foreground)] flex items-center gap-2">
                <span>{esEdicion ? 'Ficha de Turno Quirúrgico' : 'Programar Cirugía en Quirófano'}</span>
                {formData.asesoria_id && (
                  <span className="text-[10px] px-2 py-0.5 rounded-full bg-emerald-100 dark:bg-emerald-950 text-emerald-700 dark:text-emerald-300 font-bold border border-emerald-300/40 flex items-center gap-1">
                    <Link2 size={10} /> Sincronizado con Asesoramiento
                  </span>
                )}
              </h3>
              <p className="text-xs text-[var(--secondary)]">
                Complete o edite los datos de sala, horario y equipo. Se mantendrán sincronizados con la ficha del paciente.
              </p>
            </div>
          </div>
          <button
            onClick={onClose}
            className="p-2 text-slate-400 hover:text-slate-600 dark:hover:text-white rounded-xl transition-colors"
          >
            <X size={20} />
          </button>
        </div>

        {/* Notificaciones */}
        {error && (
          <div className="m-4 p-3 rounded-xl bg-red-500/10 border border-red-500/20 text-red-600 dark:text-red-400 text-xs flex items-center gap-2">
            <AlertCircle size={16} className="shrink-0" />
            <span>{error}</span>
          </div>
        )}
        {mensajeExito && (
          <div className="m-4 p-3 rounded-xl bg-emerald-500/10 border border-emerald-500/20 text-emerald-600 dark:text-emerald-400 text-xs flex items-center gap-2">
            <CheckCircle2 size={16} className="shrink-0" />
            <span>{mensajeExito}</span>
          </div>
        )}

        {/* Formulario con Scroll */}
        <form onSubmit={handleSubmit} className="flex-1 overflow-y-auto p-4 md:p-6 space-y-6">
          
          {/* BANNER: SELECTOR DE CASOS CONFIRMADOS */}
          {!esEdicion && (
            <div className="p-4 rounded-2xl bg-gradient-to-br from-blue-500/10 via-indigo-500/5 to-purple-500/10 border-2 border-blue-500/40 space-y-3 shadow-sm">
              <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
                <div className="flex items-center gap-2 text-xs font-bold text-blue-700 dark:text-blue-300">
                  <Sparkles size={16} className="text-blue-600 animate-pulse" />
                  <span>Casos Confirmados desde Asesoramiento Quirúrgico</span>
                </div>

                <div className="flex items-center gap-1 bg-white dark:bg-slate-900 p-1 rounded-xl border border-[var(--border)] text-[11px]">
                  <button
                    type="button"
                    onClick={() => setModoCarga('asesoria')}
                    className={`px-3 py-1 rounded-lg font-bold transition-all ${
                      modoCarga === 'asesoria'
                        ? 'bg-blue-600 text-white shadow-sm'
                        : 'text-[var(--secondary)] hover:text-[var(--foreground)]'
                    }`}
                  >
                    ⚡ Seleccionar de Asesoría ({casosConfirmados.length})
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      setModoCarga('manual')
                      setCasoSeleccionadoId('')
                    }}
                    className={`px-3 py-1 rounded-lg font-bold transition-all ${
                      modoCarga === 'manual'
                        ? 'bg-blue-600 text-white shadow-sm'
                        : 'text-[var(--secondary)] hover:text-[var(--foreground)]'
                    }`}
                  >
                    ✍ Carga Manual
                  </button>
                </div>
              </div>

              {modoCarga === 'asesoria' && (
                <div className="space-y-3 pt-1">
                  <div>
                    <label className="text-[11px] font-bold text-[var(--foreground)] block mb-1">
                      Seleccione el paciente confirmado a programar:
                    </label>
                    <select
                      value={casoSeleccionadoId}
                      onChange={(e) => {
                        const optVal = e.target.value
                        setCasoSeleccionadoId(optVal)
                        const match = casosConfirmados.find((c) => {
                          const optKey = c.id_compuesto || (c.sub_ojo ? `${c.id}_${c.sub_ojo}` : c.id)
                          return optKey === optVal || c.id === optVal
                        })
                        if (match) aplicarCasoConfirmado(match)
                      }}
                      className="w-full p-2.5 rounded-xl bg-[var(--card)] border-2 border-blue-500/50 text-xs font-bold text-blue-600 dark:text-blue-400 outline-none focus:border-blue-600 shadow-sm"
                    >
                      <option value="">-- Seleccionar de la lista ({casosConfirmados.length} cirugías confirmadas) --</option>
                      {casosConfirmados.map((c, idx) => {
                        const pac = c.pacientes || {}
                        const subOjoTxt = c.sub_ojo_etiqueta ? ` [${c.sub_ojo_etiqueta}]` : (c.ojo ? ` [Ojo: ${c.ojo}]` : '')
                        const optKey = c.id_compuesto || (c.sub_ojo ? `${c.id}_${c.sub_ojo}` : `${c.id}_${idx}`)
                        const codigoTxt = c.codigo_turno || (c.codigo_caso ? (c.sub_ojo ? `${c.codigo_caso}-${c.sub_ojo}` : `${c.codigo_caso}-${c.ojo || 'OD'}`) : 'QX-26-0012')
                        return (
                          <option key={optKey} value={optKey}>
                            [{codigoTxt}] {pac.nombre || 'Paciente'} (DNI: {pac.dni || 'S/D'}) — {c.practica_nombre}{subOjoTxt} — Cirujano: {c.medico_cirujano_nombre || 'Sin cirujano'}
                          </option>
                        )
                      })}
                    </select>
                  </div>

                  {casoSeleccionadoActual && (
                    <div className="p-3 rounded-xl bg-blue-600 text-white flex flex-col sm:flex-row sm:items-center justify-between gap-2 shadow">
                      <div className="flex items-center gap-3">
                        <div className="p-2 rounded-lg bg-white/20">
                          <UserCheck size={20} />
                        </div>
                        <div>
                          <div className="flex items-center gap-1.5 mb-0.5">
                            <span className="px-1.5 py-0.5 rounded bg-white/20 text-white font-mono font-bold text-[10px]">
                              {casoSeleccionadoActual.codigo_turno || (casoSeleccionadoActual.codigo_caso ? (casoSeleccionadoActual.sub_ojo ? `${casoSeleccionadoActual.codigo_caso}-${casoSeleccionadoActual.sub_ojo}` : `${casoSeleccionadoActual.codigo_caso}-${casoSeleccionadoActual.ojo || 'OD'}`) : 'QX-26-0012')}
                            </span>
                          </div>
                          <p className="font-bold text-xs">
                            {casoSeleccionadoActual.pacientes?.nombre || 'Paciente'}
                          </p>
                          <p className="text-[11px] text-white/80">
                            DNI: {casoSeleccionadoActual.pacientes?.dni || 'S/D'} • Tel: {casoSeleccionadoActual.pacientes?.telefono || 'S/D'}
                          </p>
                        </div>
                      </div>
                      <div className="text-right text-[11px] text-white/90">
                        <p className="font-semibold">{casoSeleccionadoActual.practica_nombre}</p>
                        {casoSeleccionadoActual.sub_ojo_etiqueta ? (
                          <span className="inline-block mt-0.5 px-2 py-0.5 rounded-full bg-white text-blue-900 font-bold text-[10px] uppercase font-mono shadow-sm">
                            👁️ {casoSeleccionadoActual.sub_ojo_etiqueta}
                          </span>
                        ) : (
                          <span className="inline-block mt-0.5 px-2 py-0.5 rounded-full bg-white/20 text-white font-bold text-[10px] uppercase font-mono">
                            {casoSeleccionadoActual.ojo === 'AO' ? '👁️👁️ AO Simultáneo' : `👁️ ${casoSeleccionadoActual.ojo || 'OD'}`}
                          </span>
                        )}
                        <p className="text-white/80 mt-0.5">Derivador: {casoSeleccionadoActual.medico_derivador_nombre || 'S/D'}</p>
                      </div>
                    </div>
                  )}
                </div>
              )}
            </div>
          )}

          {/* SECCIÓN ESTADO DE CONSENTIMIENTO INFORMADO & GECLISA */}
          {esEdicion && turno && (
            <div className={`p-4 rounded-2xl border transition-all space-y-2.5 shadow-sm ${
              turno.consentimiento_estado === 'firmado_digital'
                ? 'bg-emerald-500/10 border-emerald-500/30'
                : turno.consentimiento_estado === 'enviado_whatsapp'
                ? 'bg-amber-500/10 border-amber-500/30'
                : 'bg-slate-500/10 border-slate-500/20'
            }`}>
              <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                <div className="flex items-center gap-2.5">
                  <div className={`p-2 rounded-xl ${
                    turno.consentimiento_estado === 'firmado_digital'
                      ? 'bg-emerald-600 text-white'
                      : turno.consentimiento_estado === 'enviado_whatsapp'
                      ? 'bg-amber-600 text-white'
                      : 'bg-slate-600 text-white'
                  }`}>
                    {turno.consentimiento_estado === 'firmado_digital' ? <ShieldCheck size={18} /> : <FileCheck2 size={18} />}
                  </div>
                  <div>
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="text-xs font-bold text-[var(--foreground)]">Consentimiento Informado:</span>
                      <span className={`text-[11px] font-bold px-2 py-0.5 rounded-full ${
                        turno.consentimiento_estado === 'firmado_digital'
                          ? 'bg-emerald-100 dark:bg-emerald-950 text-emerald-700 dark:text-emerald-300'
                          : turno.consentimiento_estado === 'enviado_whatsapp'
                          ? 'bg-amber-100 dark:bg-amber-950 text-amber-700 dark:text-amber-300'
                          : 'bg-slate-200 dark:bg-slate-800 text-slate-700 dark:text-slate-300'
                      }`}>
                        {turno.consentimiento_estado === 'firmado_digital'
                          ? '✔ Firmado Digitalmente'
                          : turno.consentimiento_estado === 'enviado_whatsapp'
                          ? '⏳ Enviado por WhatsApp (Pendiente Firma)'
                          : '⚪ Pendiente de Envío'}
                      </span>

                      {/* Badge de Sincronización Geclisa */}
                      {turno.consentimiento_geclisa_archivo_id && (
                        <span className="text-[10px] font-mono px-2 py-0.5 rounded-full bg-blue-950 text-blue-300 border border-blue-800/60 flex items-center gap-1 font-bold">
                          <Check size={10} className="text-blue-400" />
                          Geclisa HC #{turno.consentimiento_geclisa_archivo_id}
                        </span>
                      )}
                    </div>
                    {turno.consentimiento_firmado_at && (
                      <p className="text-[11px] text-[var(--secondary)] font-mono mt-0.5">
                        Firmado el: {new Date(turno.consentimiento_firmado_at).toLocaleString('es-AR')} • IP: {turno.consentimiento_firma_ip || 'Móvil'}
                      </p>
                    )}
                  </div>
                </div>

                <div className="flex flex-wrap items-center gap-2">
                  {turno.consentimiento_estado === 'firmado_digital' && (
                    <>
                      <a
                        href={`${BACKEND_URL}${turno.consentimiento_pdf_url || '/static/consentimiento_' + turno.id + '.pdf'}`}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="px-3 py-1.5 bg-emerald-600 hover:bg-emerald-700 text-white rounded-xl text-xs font-bold flex items-center gap-1.5 shadow transition-all"
                      >
                        <Download size={13} />
                        <span>Ver PDF</span>
                      </a>

                      {/* Botón Subir a Geclisa (Opción 2) */}
                      {!turno.consentimiento_geclisa_archivo_id ? (
                        <button
                          type="button"
                          onClick={handleSubirConsentimientoGeclisa}
                          disabled={subiendoConsentimientoGeclisa}
                          className="px-3 py-1.5 bg-blue-600 hover:bg-blue-700 text-white rounded-xl text-xs font-bold flex items-center gap-1.5 shadow transition-all disabled:opacity-50"
                          title="Subir archivo PDF a la Historia Clínica de Geclisa"
                        >
                          {subiendoConsentimientoGeclisa ? (
                            <>
                              <Loader2 size={13} className="animate-spin" />
                              <span>Subiendo...</span>
                            </>
                          ) : (
                            <>
                              <UploadCloud size={13} />
                              <span>Subir a Geclisa</span>
                            </>
                          )}
                        </button>
                      ) : (
                        <button
                          type="button"
                          onClick={handleEliminarConsentimientoGeclisa}
                          disabled={eliminandoConsentimientoGeclisa}
                          className="px-2.5 py-1.5 bg-red-500/10 hover:bg-red-500/20 text-red-500 dark:text-red-400 border border-red-500/30 rounded-xl text-xs font-semibold flex items-center gap-1 transition-all disabled:opacity-50"
                          title="Eliminar consentimiento de la Historia Clínica en Geclisa para corregirlo"
                        >
                          {eliminandoConsentimientoGeclisa ? (
                            <>
                              <Loader2 size={13} className="animate-spin" />
                              <span>Eliminando...</span>
                            </>
                          ) : (
                            <>
                              <Trash2 size={13} />
                              <span>Eliminar de Geclisa</span>
                            </>
                          )}
                        </button>
                      )}
                    </>
                  )}

                  {turno.consentimiento_token && (
                    <a
                      href={`/consentimiento/${turno.consentimiento_token}`}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="px-2.5 py-1.5 bg-slate-100 dark:bg-slate-800 hover:bg-slate-200 text-slate-700 dark:text-slate-200 rounded-xl text-xs font-semibold flex items-center gap-1 border border-[var(--border)] transition-all"
                    >
                      <Eye size={12} />
                      <span>Portal</span>
                    </a>
                  )}
                </div>
              </div>
            </div>
          )}

          {/* SECCIÓN PROTOCOLO / PARTE QUIRÚRGICO OFICIAL & GECLISA */}
          {esEdicion && turno && (turno.estado === 'operado' || turno.parte_quirurgico_pdf_url) && (
            <div className="p-4 rounded-2xl border bg-indigo-500/10 border-indigo-500/30 transition-all space-y-2.5 shadow-sm">
              <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                <div className="flex items-center gap-2.5">
                  <div className="p-2 rounded-xl bg-indigo-600 text-white shadow-sm">
                    <FileText size={18} />
                  </div>
                  <div>
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="text-xs font-bold text-[var(--foreground)]">Protocolo / Parte Quirúrgico:</span>
                      <span className="text-[11px] font-bold px-2 py-0.5 rounded-full bg-indigo-100 dark:bg-indigo-950 text-indigo-700 dark:text-indigo-300">
                        ✔ Cirugía Completada
                      </span>

                      {/* Badge de Sincronización Geclisa */}
                      {turno.parte_quirurgico_geclisa_archivo_id ? (
                        <span className="text-[10px] font-mono px-2 py-0.5 rounded-full bg-blue-950 text-blue-300 border border-blue-800/60 flex items-center gap-1 font-bold">
                          <Check size={10} className="text-blue-400" />
                          Geclisa HC #{turno.parte_quirurgico_geclisa_archivo_id}
                        </span>
                      ) : (
                        <span className="text-[10px] px-2 py-0.5 rounded-full bg-slate-200 dark:bg-slate-800 text-slate-600 dark:text-slate-400">
                          ⚪ Pendiente en Geclisa
                        </span>
                      )}
                    </div>
                    <p className="text-[11px] text-[var(--secondary)] font-mono mt-0.5">
                      Cirujano: {turno.cirujano_nombre || 'N/A'} • Ojo: {turno.ojo || 'OD'} • LIO: {turno.lente_tipo || 'N/A'} ({turno.lente_dioptria ? formatDioptriaDisplay(turno.lente_dioptria) : 'N/A'})
                    </p>
                  </div>
                </div>

                <div className="flex flex-wrap items-center gap-2">
                  <a
                    href={`${BACKEND_URL}/api/turnos-quirofano/${turno.id}/parte-quirurgico`}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="px-3 py-1.5 bg-indigo-600 hover:bg-indigo-700 text-white rounded-xl text-xs font-bold flex items-center gap-1.5 shadow transition-all"
                  >
                    <Download size={13} />
                    <span>Ver Protocolo PDF</span>
                  </a>

                  {/* Botón Subir Parte a Geclisa / Eliminar */}
                  {!turno.parte_quirurgico_geclisa_archivo_id ? (
                    <button
                      type="button"
                      onClick={handleSubirParteGeclisa}
                      disabled={subiendoParteGeclisa}
                      className="px-3 py-1.5 bg-blue-600 hover:bg-blue-700 text-white rounded-xl text-xs font-bold flex items-center gap-1.5 shadow transition-all disabled:opacity-50"
                      title="Subir Protocolo Quirúrgico a la Historia Clínica de Geclisa"
                    >
                      {subiendoParteGeclisa ? (
                        <>
                          <Loader2 size={13} className="animate-spin" />
                          <span>Subiendo...</span>
                        </>
                      ) : (
                        <>
                          <UploadCloud size={13} />
                          <span>Subir a Geclisa</span>
                        </>
                      )}
                    </button>
                  ) : (
                    <button
                      type="button"
                      onClick={handleEliminarParteGeclisa}
                      disabled={eliminandoParteGeclisa}
                      className="px-2.5 py-1.5 bg-red-500/10 hover:bg-red-500/20 text-red-500 dark:text-red-400 border border-red-500/30 rounded-xl text-xs font-semibold flex items-center gap-1 transition-all disabled:opacity-50"
                      title="Eliminar protocolo de la Historia Clínica en Geclisa para corregirlo"
                    >
                      {eliminandoParteGeclisa ? (
                        <>
                          <Loader2 size={13} className="animate-spin" />
                          <span>Eliminando...</span>
                        </>
                      ) : (
                        <>
                          <Trash2 size={13} />
                          <span>Eliminar de Geclisa</span>
                        </>
                      )}
                    </button>
                  )}
                </div>
              </div>
            </div>
          )}

          {/* BANNER DINÁMICO DE ASIGNACIÓN QUIRÚRGICA */}
          <div className="p-3.5 rounded-2xl bg-gradient-to-r from-blue-500/10 via-indigo-500/10 to-purple-500/10 border border-blue-500/20 flex flex-wrap items-center justify-between gap-3 text-xs">
            <div className="flex flex-wrap items-center gap-4">
              <div className="flex items-center gap-1.5 font-bold text-[var(--foreground)]">
                <Building2 size={16} className="text-blue-600 shrink-0" />
                <span>Sala: <span className="text-blue-600 font-extrabold">{quirofanoActual?.nombre || 'Sin sala'}</span></span>
              </div>
              <div className="flex items-center gap-1.5 font-bold text-[var(--foreground)]">
                <Calendar size={15} className="text-indigo-600 shrink-0" />
                <span>Fecha: <span className="text-indigo-600 font-extrabold">{diaSeleccionadoNombre}, {formatDateArg(formData.fecha_cirugia, 'Sin fecha')}</span></span>
              </div>
              <div className="flex items-center gap-1.5">
                <Clock size={15} className="text-blue-600 shrink-0" />
                <span className="font-bold text-[var(--foreground)]">
                  Horario:{' '}
                  <span className="font-mono text-blue-600 font-extrabold text-sm">
                    {formData.hora_inicio} hs ➔ {calcularHoraFin()} hs
                  </span>
                </span>
              </div>
            </div>
            <div className="flex items-center gap-2 font-semibold text-[var(--secondary)]">
              <Timer size={14} className="text-purple-500" />
              <span>Duración: <b className="text-purple-600 dark:text-purple-400 font-mono">{formData.duracion_minutos} min</b></span>
            </div>
          </div>

          {/* SECCIÓN 1: DATOS DEL PACIENTE, COBERTURA Y PRÁCTICA */}
          <div className="space-y-3">
            <h4 className="text-xs font-bold text-blue-600 uppercase tracking-wider flex items-center gap-1.5">
              <User size={15} />
              <span>1. Identificación del Paciente, Cobertura & Práctica Indicada</span>
            </h4>

            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3.5">
              <div className="sm:col-span-1">
                <label className="text-[11px] font-semibold text-[var(--secondary)]">Nombre del Paciente *</label>
                <input
                  type="text"
                  value={formData.paciente_nombre}
                  onChange={(e) => setFormData({ ...formData, paciente_nombre: e.target.value })}
                  placeholder="Ej: Pérez, Juan Carlos"
                  className="w-full mt-1 px-3 py-2 rounded-xl bg-[var(--card)] border border-[var(--border)] text-xs text-[var(--foreground)] font-bold outline-none focus:border-blue-500"
                  required
                />
              </div>

              <div>
                <label className="text-[11px] font-semibold text-[var(--secondary)]">DNI / Documento</label>
                <input
                  type="text"
                  value={formData.paciente_dni}
                  onChange={(e) => setFormData({ ...formData, paciente_dni: e.target.value })}
                  placeholder="Ej: 30123456"
                  className="w-full mt-1 px-3 py-2 rounded-xl bg-[var(--card)] border border-[var(--border)] text-xs text-[var(--foreground)] font-mono outline-none focus:border-blue-500"
                />
              </div>

              <div>
                <label className="text-[11px] font-semibold text-[var(--secondary)]">Teléfono WhatsApp</label>
                <input
                  type="text"
                  value={formData.paciente_telefono}
                  onChange={(e) => setFormData({ ...formData, paciente_telefono: e.target.value })}
                  placeholder="Ej: +5491123456789"
                  className="w-full mt-1 px-3 py-2 rounded-xl bg-[var(--card)] border border-[var(--border)] text-xs text-[var(--foreground)] font-mono outline-none focus:border-blue-500"
                />
              </div>

              <div>
                <label className="text-[11px] font-semibold text-[var(--secondary)]">Financiador / Obra Social</label>
                <input
                  type="text"
                  value={formData.obra_social}
                  onChange={(e) => setFormData({ ...formData, obra_social: e.target.value })}
                  placeholder="Ej: OSDE, Swiss Medical, Particular..."
                  className="w-full mt-1 px-3 py-2 rounded-xl bg-[var(--card)] border border-[var(--border)] text-xs text-[var(--foreground)] outline-none focus:border-blue-500 font-medium"
                />
              </div>

              <div>
                <label className="text-[11px] font-semibold text-[var(--secondary)]">Plan / Afiliado</label>
                <input
                  type="text"
                  value={formData.plan_obra_social}
                  onChange={(e) => setFormData({ ...formData, plan_obra_social: e.target.value })}
                  placeholder="Ej: 210, Premium"
                  className="w-full mt-1 px-3 py-2 rounded-xl bg-[var(--card)] border border-[var(--border)] text-xs text-[var(--foreground)] outline-none focus:border-blue-500"
                />
              </div>

              {/* CAMPO DESTACADO: PRÁCTICA CARGADA EN ASESORAMIENTO */}
              <div>
                <label className="text-[11px] font-semibold text-[var(--secondary)] flex items-center gap-1">
                  <FileText size={12} className="text-blue-500" /> Práctica en Asesoramiento Quirúrgico:
                </label>
                <input
                  type="text"
                  value={formData.practica_nombre}
                  onChange={(e) => setFormData({ ...formData, practica_nombre: e.target.value })}
                  placeholder="Ej: Catarata con Facoemulsificación..."
                  className="w-full mt-1 px-3 py-2 rounded-xl bg-blue-50/50 dark:bg-blue-950/30 border border-blue-300 dark:border-blue-800 text-xs font-bold text-blue-700 dark:text-blue-300 outline-none"
                />
              </div>
            </div>
          </div>

          {/* SECCIÓN 2: ASIGNACIÓN DE SALA, FECHA Y DURACIÓN */}
          <div className="space-y-3.5">
            <div className="flex items-center justify-between">
              <h4 className="text-xs font-bold text-blue-600 uppercase tracking-wider flex items-center gap-1.5">
                <Building2 size={15} />
                <span>2. Sala de Quirófano, Fecha & Horario Asignado</span>
              </h4>
              <div className="text-[11px] text-[var(--secondary)] font-medium">
                Días habilitados:{' '}
                <span className="text-blue-600 dark:text-blue-400 font-bold">
                  {(quirofanoActual?.dias_operativos || [1, 2, 3, 4, 5])
                    .map((d: number) => nombresDiasMap[d])
                    .join(', ')}
                </span>
              </div>
            </div>

            {/* Tarjeta de Resumen Dinámico de Asignación */}
            <div className="p-3 rounded-xl bg-blue-500/10 border border-blue-500/25 flex flex-wrap items-center justify-between gap-2.5 text-xs">
              <div className="flex items-center gap-2 text-blue-800 dark:text-blue-200 font-semibold">
                <CheckCircle2 size={16} className="text-blue-600 shrink-0" />
                <span>
                  Asignación activa: <b>{quirofanoActual?.nombre}</b> • <b>{diaSeleccionadoNombre} {formatDateArg(formData.fecha_cirugia)}</b> • <span className="font-mono text-blue-700 dark:text-blue-300 font-bold">{formData.hora_inicio} hs a {calcularHoraFin()} hs ({formData.duracion_minutos}m)</span>
                </span>
              </div>
              {slotSeleccionado && (
                <span className="text-[10px] font-bold px-2 py-0.5 rounded-full bg-blue-600 text-white shadow-sm flex items-center gap-1">
                  ⚡ Fijado desde el Turnero
                </span>
              )}
            </div>

            {turno?.estado === 'operado' && (
              <div className="p-3 rounded-xl border border-amber-500/40 bg-amber-500/10 text-xs text-amber-800 dark:text-amber-200 font-semibold flex items-center gap-2">
                <AlertTriangle size={15} className="text-amber-500 shrink-0" />
                <span>
                  Turno concluido (Operado). Fecha, horario, duración y sala están bloqueados para preservar la trazabilidad médico-legal. Para reprogramar o corregir, revertí el estado desde Pizarra en Vivo (si tu rol tiene permiso) o creá un nuevo turno.
                </span>
              </div>
            )}

            <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-4 gap-3.5">
              {/* 1. Quirófano / Sala */}
              <div>
                <label className="text-[11px] font-semibold text-[var(--secondary)]">Quirófano / Sala *</label>
                <select
                  disabled={turno?.estado === 'operado'}
                  value={formData.quirofano_id}
                  onChange={(e) => {
                    const nuevoQId = e.target.value
                    const nuevoQ = quirofanos.find((q) => q.id === nuevoQId)
                    const nuevosSlots = generarSlotsHorarios(nuevoQ)
                    setFormData({
                      ...formData,
                      quirofano_id: nuevoQId,
                      hora_inicio: nuevosSlots.includes(formData.hora_inicio) ? formData.hora_inicio : (nuevosSlots[0] || '08:00')
                    })
                  }}
                  className="w-full mt-1 px-3 py-2 rounded-xl bg-[var(--card)] border border-[var(--border)] text-xs text-[var(--foreground)] font-bold outline-none focus:border-blue-500"
                  required
                >
                  {quirofanos.map((q) => (
                    <option key={q.id} value={q.id}>
                      {q.nombre} ({q.codigo}) — {q.duracion_slot_minutos || 15}m
                    </option>
                  ))}
                </select>
              </div>

              {/* 2. Fecha de Cirugía con Validación de Días Operativos */}
              <div>
                <div className="flex items-center justify-between">
                  <label className="text-[11px] font-semibold text-[var(--secondary)]">Fecha de Cirugía *</label>
                  <span className={`text-[10px] font-bold ${fechaEsValida ? 'text-emerald-500' : 'text-red-500'}`}>
                    {diaSeleccionadoNombre}
                  </span>
                </div>
                <input
                  type="date"
                  disabled={turno?.estado === 'operado'}
                  value={formData.fecha_cirugia}
                  onChange={(e) => setFormData({ ...formData, fecha_cirugia: e.target.value })}
                  className={`w-full mt-1 px-3 py-2 rounded-xl bg-[var(--card)] border text-xs font-mono font-bold outline-none transition-all ${
                    fechaEsValida
                      ? 'border-[var(--border)] text-[var(--foreground)] focus:border-blue-500'
                      : 'border-red-500 text-red-500 ring-2 ring-red-500/20'
                  }`}
                  required
                />
              </div>

              {/* 3. Hora de Inicio: Menú Desplegable con Slots Configurados y Estado de Disponibilidad */}
              <div>
                <label className="text-[11px] font-semibold text-[var(--secondary)] flex items-center justify-between">
                  <span>Hora de Inicio *</span>
                  <span className="text-[10px] text-blue-600 dark:text-blue-400 font-mono">
                    (Paso {quirofanoActual?.duracion_slot_minutos || 15}m)
                  </span>
                </label>
                <select
                  disabled={turno?.estado === 'operado'}
                  value={formData.hora_inicio}
                  onChange={(e) => setFormData({ ...formData, hora_inicio: e.target.value })}
                  className="w-full mt-1 px-3 py-2 rounded-xl bg-[var(--card)] border border-[var(--border)] text-xs text-[var(--foreground)] font-mono font-bold outline-none focus:border-blue-500"
                  required
                >
                  {slotsDisponibles.map((slot) => {
                    const info = getSlotEstado(slot)
                    return (
                      <option key={slot} value={slot}>
                        {slot} hs — {info.label}
                      </option>
                    )
                  })}
                  {/* Si el turno actual tiene un horario previo que no coincide con un slot, se mantiene como opción */}
                  {formData.hora_inicio && !slotsDisponibles.includes(formData.hora_inicio) && (
                    <option value={formData.hora_inicio}>
                      {formData.hora_inicio} hs (Horario Asignado)
                    </option>
                  )}
                </select>
              </div>

              {/* 4. Duración en Minutos */}
              <div>
                <label className="text-[11px] font-semibold text-[var(--secondary)]">Duración en Minutos *</label>
                <input
                  type="number"
                  disabled={turno?.estado === 'operado'}
                  min={5}
                  step={5}
                  value={formData.duracion_minutos}
                  onChange={(e) => setFormData({ ...formData, duracion_minutos: parseInt(e.target.value) || 20 })}
                  className="w-full mt-1 px-3 py-2 rounded-xl bg-[var(--card)] border border-[var(--border)] text-xs text-blue-600 font-bold font-mono outline-none focus:border-blue-500"
                  required
                />
              </div>
            </div>

            {/* 4.1. Sistematización de H. PAC. (Hora de Citación) y Secuencia Bilateral (Número) */}
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 p-3.5 rounded-xl bg-blue-50/50 dark:bg-slate-800/60 border border-blue-200/60 dark:border-slate-700/60">
              <div>
                <div className="flex items-center justify-between">
                  <label className="text-[11px] font-semibold text-slate-700 dark:text-slate-300 flex items-center gap-1.5">
                    <Clock size={13} className="text-blue-500" />
                    <span>H. PAC. (Hora Citación Paciente)</span>
                  </label>
                  <button
                    type="button"
                    onClick={() => setFormData({ ...formData, hora_citacion_paciente: sugerirHoraCitacion(formData.hora_inicio) })}
                    className="text-[10px] font-bold text-blue-600 hover:text-blue-700 dark:text-blue-400 hover:underline flex items-center gap-0.5"
                    title="Calcular 50 minutos antes de la hora de cirugía"
                  >
                    <span>↻ Sugerir (T-50m)</span>
                  </button>
                </div>
                <input
                  type="time"
                  value={formData.hora_citacion_paciente}
                  onChange={(e) => setFormData({ ...formData, hora_citacion_paciente: e.target.value })}
                  placeholder={sugerirHoraCitacion(formData.hora_inicio) || '07:40'}
                  className="w-full mt-1 px-3 py-2 rounded-xl bg-[var(--card)] border border-[var(--border)] text-xs text-slate-800 dark:text-slate-100 font-mono font-bold outline-none focus:border-blue-500"
                />
                <span className="text-[10px] text-slate-400 mt-0.5 block">
                  Ingreso a prequirófano para dilatación y anestesia
                </span>
              </div>

              <div>
                <label className="text-[11px] font-semibold text-slate-700 dark:text-slate-300 flex items-center gap-1.5">
                  <Layers size={13} className="text-indigo-500" />
                  <span>Secuencia Bilateral (Número)</span>
                </label>
                <select
                  value={formData.secuencia_ojo}
                  onChange={(e) => setFormData({ ...formData, secuencia_ojo: e.target.value })}
                  className="w-full mt-1 px-3 py-2 rounded-xl bg-[var(--card)] border border-[var(--border)] text-xs text-[var(--foreground)] font-bold outline-none focus:border-indigo-500"
                >
                  <option value="">Automático (Infiere 1, 2 o U por historial)</option>
                  <option value="1">1 — Primer Ojo</option>
                  <option value="2">2 — Segundo Ojo (Contralateral)</option>
                  <option value="U">U — Unilateral / Ojo Único</option>
                </select>
                <span className="text-[10px] text-slate-400 mt-0.5 block">
                  Distintivo impreso en la columna N° de la Planilla Quirúrgica
                </span>
              </div>
            </div>

            {/* Alerta de Conflicto o Solapamiento de Horario en tiempo real */}
            {conflictoHorario && (
              <div className="p-3 rounded-xl bg-amber-500/10 border border-amber-500/30 text-amber-700 dark:text-amber-300 text-xs flex items-center gap-2.5 animate-fade-in">
                <AlertTriangle size={18} className="text-amber-600 shrink-0" />
                <span className="font-semibold">{conflictoHorario.mensaje}</span>
              </div>
            )}

            {/* Alerta de Conflicto Cross-Room de Cirujano Simultáneo con Confirmación Explícita */}
            {conflictoCirujanoCrossRoom && (
              <div className="p-3.5 rounded-xl bg-amber-500/15 border border-amber-500/40 text-amber-900 dark:text-amber-100 text-xs space-y-2 animate-fade-in shadow-xs">
                <div className="flex items-start gap-2.5">
                  <AlertTriangle size={18} className="text-amber-600 dark:text-amber-400 shrink-0 mt-0.5" />
                  <div className="space-y-0.5">
                    <p className="font-bold text-[12px] text-amber-900 dark:text-amber-200">
                      Superposición de Cirujano en Múltiples Salas
                    </p>
                    <p className="leading-relaxed opacity-95 text-[11px]">
                      {conflictoCirujanoCrossRoom.mensaje}
                    </p>
                  </div>
                </div>
                <label className="flex items-center gap-2 pt-2 border-t border-amber-500/20 cursor-pointer select-none">
                  <input
                    type="checkbox"
                    checked={confirmadoConflictoCirujano}
                    onChange={(e) => setConfirmadoConflictoCirujano(e.target.checked)}
                    className="rounded border-amber-400 text-amber-600 focus:ring-amber-500 w-4 h-4 cursor-pointer"
                  />
                  <span className="text-[11px] font-bold text-amber-900 dark:text-amber-200">
                    Confirmo explícitamente esta superposición (equipo médico compartido / autorización médica)
                  </span>
                </label>
              </div>
            )}

            {/* Banner de Advertencia si se selecciona un día NO operativo */}
            {!fechaEsValida && (
              <div className="p-3 rounded-xl bg-red-500/10 border border-red-500/30 text-red-600 dark:text-red-400 text-xs flex flex-col sm:flex-row sm:items-center justify-between gap-2 animate-fade-in">
                <div className="flex items-center gap-2">
                  <AlertCircle size={16} className="shrink-0" />
                  <span>
                    El <b>{quirofanoActual?.nombre}</b> no opera los <b>{diaSeleccionadoNombre}s</b>. Días habilitados:{' '}
                    {(quirofanoActual?.dias_operativos || [1, 2, 3, 4, 5])
                      .map((d: number) => nombresDiasMap[d])
                      .join(', ')}.
                  </span>
                </div>
                <button
                  type="button"
                  onClick={moverAProximoDiaOperativo}
                  className="px-3 py-1 bg-red-600 hover:bg-red-700 text-white rounded-lg text-[11px] font-bold shrink-0 shadow-sm transition-all"
                >
                  ➔ Mover a Próximo Día Hábil
                </button>
              </div>
            )}
          </div>

          {/* SECCIÓN 3: EQUIPO MÉDICO (CIRUJANO, DERIVADOR, INSTRUMENTADOR Y ANESTESISTA) */}
          <div className="space-y-3">
            <h4 className="text-xs font-bold text-blue-600 uppercase tracking-wider flex items-center gap-1.5">
              <Stethoscope size={15} />
              <span>3. Equipo Quirúrgico, Prestadores, Lateralidad & LIO</span>
            </h4>

            <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-4 gap-3.5">
              <div>
                <label className="text-[11px] font-semibold text-[var(--secondary)]">Cirujano Principal *</label>
                <select
                  value={formData.cirujano_nombre}
                  onChange={(e) => {
                    const nombreSel = e.target.value
                    const encontrado = cirujanosActivos.find((c) => c.nombre_apellido === nombreSel)
                    setFormData({
                      ...formData,
                      cirujano_nombre: nombreSel,
                      cirujano_id: encontrado ? (encontrado.geclisa_pre_id ?? null) : (nombreSel ? formData.cirujano_id : null),
                    })
                  }}
                  className="w-full mt-1 px-3 py-2 rounded-xl bg-[var(--card)] border border-[var(--border)] text-xs text-[var(--foreground)] font-bold outline-none focus:border-blue-500"
                  required
                >
                  <option value="">-- Seleccionar Cirujano --</option>
                  {cirujanosActivos.map((cir) => (
                    <option key={cir.id || cir.matricula} value={cir.nombre_apellido}>
                      {cir.nombre_apellido} {cir.matricula ? `(Mat. ${cir.matricula})` : ''}
                    </option>
                  ))}
                  {formData.cirujano_nombre && !cirujanosActivos.some((c) => c.nombre_apellido === formData.cirujano_nombre) && (
                    <option value={formData.cirujano_nombre}>{formData.cirujano_nombre} (Inactivo / Histórico)</option>
                  )}
                </select>
              </div>

              {/* MÉDICO DERIVADOR (TRAÍDO DE ASESORAMIENTO) */}
              <div>
                <label className="text-[11px] font-semibold text-[var(--secondary)]">Médico Derivador (Asesoramiento)</label>
                <select
                  value={formData.medico_derivador_nombre}
                  onChange={(e) => setFormData({ ...formData, medico_derivador_nombre: e.target.value })}
                  className="w-full mt-1 px-3 py-2 rounded-xl bg-[var(--card)] border border-[var(--border)] text-xs text-[var(--foreground)] outline-none focus:border-blue-500 font-medium"
                >
                  <option value="">-- Seleccionar Derivador --</option>
                  {cirujanosActivos.map((cir) => (
                    <option key={cir.id || cir.matricula} value={cir.nombre_apellido}>
                      {cir.nombre_apellido} {cir.matricula ? `(Mat. ${cir.matricula})` : ''}
                    </option>
                  ))}
                  {formData.medico_derivador_nombre && !cirujanosActivos.some((c) => c.nombre_apellido === formData.medico_derivador_nombre) && (
                    <option value={formData.medico_derivador_nombre}>{formData.medico_derivador_nombre} (Inactivo / Histórico)</option>
                  )}
                </select>
              </div>

              {/* INSTRUMENTADOR (DESPLEGABLE DE PRESTADORES) */}
              <div>
                <label className="text-[11px] font-semibold text-[var(--secondary)] flex items-center gap-1">
                  <Scissors size={12} className="text-purple-500" /> Instrumentador *
                </label>
                <select
                  value={formData.instrumentador_nombre}
                  onChange={(e) => setFormData({ ...formData, instrumentador_nombre: e.target.value })}
                  className="w-full mt-1 px-3 py-2 rounded-xl bg-[var(--card)] border border-[var(--border)] text-xs text-[var(--foreground)] font-bold outline-none focus:border-blue-500"
                >
                  <option value="">-- Seleccionar Instrumentador --</option>
                  {instrumentadores.map((inst) => (
                    <option key={inst.id || inst.matricula} value={inst.nombre_apellido}>
                      {inst.nombre_apellido} {inst.matricula ? `(Mat. ${inst.matricula})` : ''}
                    </option>
                  ))}
                  {formData.instrumentador_nombre && !instrumentadores.some((i) => i.nombre_apellido === formData.instrumentador_nombre) && (
                    <option value={formData.instrumentador_nombre}>{formData.instrumentador_nombre} (Inactivo / Histórico)</option>
                  )}
                </select>
              </div>

              {/* ANESTESISTA (DESPLEGABLE DE PRESTADORES) */}
              <div>
                <label className="text-[11px] font-semibold text-[var(--secondary)] flex items-center gap-1">
                  <Syringe size={12} className="text-teal-500" /> Médico Anestesiólogo *
                </label>
                <select
                  value={formData.anestesiologo_nombre}
                  onChange={(e) => setFormData({ ...formData, anestesiologo_nombre: e.target.value })}
                  className="w-full mt-1 px-3 py-2 rounded-xl bg-[var(--card)] border border-[var(--border)] text-xs text-[var(--foreground)] font-bold outline-none focus:border-blue-500"
                >
                  <option value="">-- Seleccionar Anestesista --</option>
                  {anestesistas.map((an) => (
                    <option key={an.id || an.matricula} value={an.nombre_apellido}>
                      {an.nombre_apellido} {an.matricula ? `(Mat. ${an.matricula})` : ''}
                    </option>
                  ))}
                  {formData.anestesiologo_nombre && !anestesistas.some((a) => a.nombre_apellido === formData.anestesiologo_nombre) && (
                    <option value={formData.anestesiologo_nombre}>{formData.anestesiologo_nombre} (Inactivo / Histórico)</option>
                  )}
                </select>
              </div>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3.5 pt-1">
              <div>
                <div className="flex items-center justify-between">
                  <label className="text-[11px] font-semibold text-[var(--secondary)]">Ojo a Intervenir *</label>
                  {casoSeleccionadoActual?.sub_ojo_etiqueta && (
                    <span className="text-[10px] font-bold text-blue-600 dark:text-blue-400 font-mono">
                      (Asignando {casoSeleccionadoActual.sub_ojo_etiqueta})
                    </span>
                  )}
                </div>
                <div className="grid grid-cols-3 gap-2 mt-1">
                  {[
                    { id: 'OD', label: 'Ojo Derecho' },
                    { id: 'OI', label: 'Ojo Izquierdo' },
                    { id: 'AO', label: 'Ambos Ojos' }
                  ].map((o) => (
                    <button
                      key={o.id}
                      type="button"
                      onClick={() => setFormData({ ...formData, ojo: o.id })}
                      className={`py-2 rounded-xl text-xs font-bold border transition-all ${
                        formData.ojo === o.id
                          ? 'bg-blue-600 text-white border-blue-600 shadow'
                          : 'bg-slate-100 dark:bg-slate-800 text-[var(--secondary)] border-transparent hover:bg-slate-200'
                      }`}
                    >
                      {o.id}
                    </button>
                  ))}
                </div>
              </div>

              <div>
                <label className="text-[11px] font-semibold text-[var(--secondary)]">Tipo de Anestesia</label>
                <select
                  value={formData.tipo_anestesia}
                  onChange={(e) => setFormData({ ...formData, tipo_anestesia: e.target.value })}
                  className="w-full mt-1 px-3 py-2 rounded-xl bg-[var(--card)] border border-[var(--border)] text-xs text-[var(--foreground)] font-medium"
                >
                  <option value="Tópica + Sedación">Tópica + Sedación (Catarata / Inyección)</option>
                  <option value="Peribulbar / Retrobulbar">Peribulbar / Retrobulbar (Retina / Compleja)</option>
                  <option value="General">General</option>
                  <option value="Local Pura">Local Pura</option>
                </select>
              </div>
            </div>

            {/* SECCIÓN DETALLADA: LENTE INTRAOCULAR (LIO), TORICIDAD & DIOPTRÍA */}
            <div className="p-4 rounded-2xl border bg-slate-50/50 dark:bg-slate-800/40 border-[var(--border)] space-y-3.5">
              {/* Checkbox Principal: ¿Lleva Lente? */}
              <div className="flex items-center justify-between">
                <label className="flex items-center gap-2 cursor-pointer select-none">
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

                {formData.lleva_lente && (
                  <div className="flex items-center gap-2">
                    <button
                      type="button"
                      onClick={() => setMostrarModalConfigLio(true)}
                      className="px-2.5 py-1 bg-blue-50 dark:bg-blue-950/50 hover:bg-blue-100 text-blue-600 dark:text-blue-400 border border-blue-200 dark:border-blue-800 rounded-lg text-[10px] font-bold flex items-center gap-1 shadow-sm transition-all"
                    >
                      <Plus size={11} />
                      <span>+ Crear / Gestionar LIO</span>
                    </button>
                    <a
                      href="/ajustes?tab=quirurgicos_turnos&sub=ficha_turno"
                      target="_blank"
                      rel="noopener noreferrer"
                      className="text-[10px] text-[var(--secondary)] hover:text-blue-600 font-semibold flex items-center gap-0.5 hover:underline"
                      title="Abrir panel completo de Ajustes de Quirófano en nueva pestaña"
                    >
                      <ExternalLink size={10} />
                      <span>Ajustes</span>
                    </a>
                  </div>
                )}
              </div>

              {formData.lleva_lente ? (
                <div className="space-y-3.5 pt-2 border-t border-[var(--border)] animate-fade-in">
                  {(() => {
                    const casoRel = casosConfirmados.find((c) => c.id === formData.asesoria_id)
                    const selLio =
                      turno?.asesorias_quirurgicas?.checklist_prequirurgico?._lio_seleccion ||
                      casoConfirmadoInicial?.checklist_prequirurgico?._lio_seleccion ||
                      casoRel?.checklist_prequirurgico?._lio_seleccion
                    if (!selLio || typeof selLio !== 'object') return null
                    const ojoTurnoNorm = (formData.ojo || 'OD').toUpperCase()
                    const esDif = selLio.modalidad_bilateral === 'diferenciado'
                    const lenteAsesoria = esDif
                      ? (ojoTurnoNorm === 'OI' ? selLio.lente_oi : selLio.lente_od)
                      : (selLio.lente_nombre || (ojoTurnoNorm === 'OI' ? selLio.lente_oi : selLio.lente_od))
                    if (!lenteAsesoria) return null
                    const esDefinitivo = selLio.estado === 'confirmado'
                    return (
                      <div className="px-3 py-2 rounded-xl bg-cyan-500/10 border border-cyan-500/30 flex items-center justify-between gap-2 flex-wrap text-xs">
                        <div className="flex items-center gap-2 flex-wrap">
                          <span className="font-bold text-cyan-700 dark:text-cyan-300">
                            💎 LIO Optado en Asesoramiento ({ojoTurnoNorm}):
                          </span>
                          <span className="font-black text-[var(--foreground)]">{lenteAsesoria}</span>
                        </div>
                        <span className={`px-2 py-0.5 rounded-md text-[10px] font-black uppercase ${
                          esDefinitivo
                            ? 'bg-emerald-500/20 text-emerald-700 dark:text-emerald-300 border border-emerald-500/30'
                            : 'bg-amber-500/20 text-amber-700 dark:text-amber-300 border border-amber-500/30'
                        }`}>
                          {esDefinitivo ? 'Definitivo' : 'Tentativo'}
                        </span>
                      </div>
                    )
                  })()}
                  {/* BANNERS DE TRAZABILIDAD G5 & AUDITORÍA MÉDICO ↔ QUIRÓFANO */}
                  {(() => {
                    const origMed =
                      turno?.override_quirofano?.calculo_medico_original ||
                      (formData.lio_calculado && turno?.origen_calculo !== 'quirofano' && formData.lio_calculo_opciones?.[0]
                        ? {
                            modelo: formData.lio_calculo_opciones[0].modelo,
                            dioptria: formData.lio_calculo_opciones[0].dioptria,
                            es_torico: Boolean(formData.lio_calculo_opciones[0].es_torico),
                            torico_valor: formData.lio_calculo_opciones[0].torico_valor ?? null,
                            torico_eje: formData.lio_calculo_opciones[0].torico_eje ?? null,
                            lente_incision_grados: formData.lio_calculo_opciones[0].lente_incision_grados ?? null
                          }
                        : null)
                    const seModificoRespectoAMedico = Boolean(
                      formData.lio_calculado &&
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
                    const propObj = casoLioPropuesto || turno?.lio_propuesto
                    const discServer = turno?.discrepancia_comercial_clinica
                    const hayDiscLive = (() => {
                      if (!propObj?.lente_nombre || !formData.lente_tipo) return false
                      const famNombres: string[] = Array.isArray(propObj.familias_lio_nombres) ? propObj.familias_lio_nombres : []
                      const famIds: string[] = Array.isArray(propObj.familias_lio_ids) ? propObj.familias_lio_ids : []
                      const cond = propObj.condicion_toricidad || 'ambos'
                      const modMatch = modelosLio.find(
                        (m) => `${m.modelo} (${m.marca})` === formData.lente_tipo || m.modelo === formData.lente_tipo
                      )
                      let famOk = true
                      if (famIds.length > 0 || famNombres.length > 0) {
                        famOk =
                          Boolean(modMatch?.id && famIds.includes(modMatch.id)) ||
                          famNombres.some((n) => formData.lente_tipo.toLowerCase().includes(n.toLowerCase()))
                      }
                      const torOk =
                        cond === 'torico' ? Boolean(formData.es_torico) : cond === 'esferico' ? !formData.es_torico : true
                      return !famOk || !torOk
                    })()

                    return (
                      <div className="space-y-2.5">
                        {!formData.lio_calculado && (
                          <div className="p-2.5 rounded-xl bg-cyan-500/10 border border-cyan-500/30 text-cyan-800 dark:text-cyan-200 text-xs flex items-start gap-2">
                            <Sparkles size={14} className="shrink-0 mt-0.5 text-cyan-500" />
                            <span>
                              Sin cálculo biométrico médico previo. Si ingresas <strong>Modelo + Dioptría</strong> aquí y guardas, el caso quedará marcado como calculado con trazabilidad{' '}
                              <strong>&quot;Cargado en Quirófano&quot;</strong>.
                            </span>
                          </div>
                        )}

                        {formData.lio_calculado && (
                          <div className="p-3.5 rounded-2xl bg-gradient-to-r from-emerald-500/15 via-teal-500/10 to-blue-500/10 border border-emerald-500/40 flex flex-col sm:flex-row sm:items-center justify-between gap-3 text-xs shadow-xs">
                            <div className="space-y-1">
                              <div className="flex items-center gap-2 flex-wrap">
                                <span className="px-2 py-0.5 rounded-md bg-emerald-600 text-white font-black text-[10px] uppercase flex items-center gap-1 shadow-xs">
                                  <CheckCircle2 size={12} />
                                  <span>LIO Calculado & Sellado</span>
                                </span>
                                {turno?.origen_calculo === 'quirofano' && (
                                  <span className="px-2 py-0.5 rounded-md bg-cyan-600 text-white font-black text-[10px] uppercase">
                                    🏥 Cargado en Quirófano
                                  </span>
                                )}
                                {formData.lio_calculado_por && (
                                  <span className="font-extrabold text-emerald-600 dark:text-emerald-400 text-xs">
                                    por {formData.lio_calculado_por}
                                  </span>
                                )}
                                {formData.lio_formula && (
                                  <span className="px-2 py-0.5 rounded-md bg-slate-900/80 text-cyan-300 text-[10px] font-mono border border-cyan-500/40">
                                    Fórmula: {formData.lio_formula}
                                  </span>
                                )}
                              </div>
                              <p className="text-xs text-[var(--foreground)] font-medium">
                                <strong className="text-[var(--foreground)]">Plan Vigente:</strong>{' '}
                                <span className="font-bold text-blue-600 dark:text-blue-400">{formData.lente_tipo || 'Sin modelo'}</span>{' '}
                                {formData.lente_dioptria && (
                                  <span className="font-mono font-black text-cyan-600 dark:text-cyan-400">{formatDioptriaDisplay(formData.lente_dioptria)}</span>
                                )}{' '}
                                {formData.es_torico && (
                                  <span className="px-1.5 py-0.5 rounded bg-purple-100 dark:bg-purple-900/50 text-purple-700 dark:text-purple-300 font-extrabold text-[10px] font-mono border border-purple-500/30">
                                    Tórico T{formData.lente_torico_valor} @ {formData.lente_torico_eje}°
                                  </span>
                                )}
                                {formData.lente_incision_grados !== undefined &&
                                  formData.lente_incision_grados !== null &&
                                  String(formData.lente_incision_grados).trim() !== '' && (
                                    <span className="text-[var(--secondary)] text-[11px] ml-1">
                                      • Incisión: {formData.lente_incision_grados}°
                                    </span>
                                  )}
                                {formData.lio_target_refractivo && (
                                  <span className="text-[var(--secondary)] text-[11px] ml-1">
                                    • Target: {formData.lio_target_refractivo}
                                  </span>
                                )}
                              </p>
                            </div>

                            <a
                              href={buildCalculoLioUrl({
                                busqueda: turno?.pacientes?.dni || formData.paciente_dni || turno?.pacientes?.nombre || '',
                                turno_id: turno?.id || '',
                                asesoria_id: turno?.asesoria_id || formData.asesoria_id || '',
                                ojo: formData.ojo || turno?.ojo || '',
                              })}
                              target="_blank"
                              rel="noopener noreferrer"
                              className="px-3 py-1.5 rounded-xl bg-cyan-600/10 hover:bg-cyan-600/20 text-cyan-700 dark:text-cyan-300 border border-cyan-500/40 text-[11px] font-bold flex items-center gap-1.5 shrink-0 transition"
                            >
                              <Eye size={13} />
                              <span>Ver Mesa Biométrica</span>
                            </a>
                          </div>
                        )}

                        {turno?.override_quirofano?.activo && (
                          <div className="p-3 rounded-xl bg-amber-500/10 border border-amber-500/40 text-xs space-y-1.5">
                            <div className="font-bold text-amber-800 dark:text-amber-200 flex items-center justify-between gap-2">
                              <span>⚠️ Cambio Auditado desde Quirófano</span>
                              {turno.override_quirofano.modificado_por && (
                                <span className="text-[10.5px] font-normal opacity-80">
                                  por {turno.override_quirofano.modificado_por}
                                </span>
                              )}
                            </div>
                            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 text-[11px]">
                              <div className="p-2 rounded-lg bg-[var(--card)] border border-[var(--border)]">
                                <span className="text-[10px] text-[var(--secondary)] block">Plan Médico Original (preservado):</span>
                                <b>
                                  {turno.override_quirofano.calculo_medico_original?.modelo || '—'}{' '}
                                  {turno.override_quirofano.calculo_medico_original?.dioptria
                                    ? `(${turno.override_quirofano.calculo_medico_original.dioptria} D)`
                                    : ''}
                                </b>
                              </div>
                              <div className="p-2 rounded-lg bg-amber-500/15 border border-amber-500/30">
                                <span className="text-[10px] text-amber-700 dark:text-amber-300 block">Aplicado en Quirófano:</span>
                                <b>
                                  {turno.override_quirofano.lente_aplicado_quirofano?.modelo || '—'}{' '}
                                  {turno.override_quirofano.lente_aplicado_quirofano?.dioptria
                                    ? `(${turno.override_quirofano.lente_aplicado_quirofano.dioptria} D)`
                                    : ''}
                                </b>
                              </div>
                            </div>
                          </div>
                        )}

                        {seModificoRespectoAMedico && (
                          <div className="p-3 rounded-xl bg-amber-500/15 border border-amber-500/50 text-amber-900 dark:text-amber-100 text-xs space-y-2">
                            <div className="flex items-start gap-2 font-bold">
                              <AlertTriangle size={15} className="text-amber-500 shrink-0 mt-0.5" />
                              <span>
                                Modificaste el lente respecto al cálculo original del médico ({origMed?.modelo}{' '}
                                {origMed?.dioptria ? `${origMed.dioptria} D` : ''}). El cálculo original permanecerá guardado y este cambio se auditará en el historial.
                              </span>
                            </div>
                            <input
                              type="text"
                              value={motivoOverrideQx}
                              onChange={(e) => setMotivoOverrideQx(e.target.value)}
                              placeholder="Motivo del cambio en Quirófano (opcional, ej: indicación telefónica del cirujano, falta stock...)"
                              className="w-full px-3 py-1.5 rounded-lg bg-[var(--card)] border border-amber-500/40 text-xs outline-none focus:border-amber-500"
                            />
                          </div>
                        )}

                        {(discServer?.hay_discrepancia || hayDiscLive) && (
                          <div className="p-2.5 rounded-xl bg-rose-500/10 border border-rose-500/40 text-rose-700 dark:text-rose-200 text-xs flex items-start gap-2">
                            <AlertCircle size={14} className="shrink-0 mt-0.5 text-rose-500" />
                            <span>
                              <strong>Discrepancia comercial vs. clínico:</strong>{' '}
                              {discServer?.detalle ||
                                `El lente seleccionado (${formData.lente_tipo}) no coincide en familia o toricidad con el LIO optado comercialmente (${propObj?.lente_nombre}).`}
                            </span>
                          </div>
                        )}
                      </div>
                    )
                  })()}

                  <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3.5">
                    {/* 1. Modelo de LIO */}
                    <div className="lg:col-span-2">
                    <label className="text-[11px] font-semibold text-[var(--secondary)]">Modelo de Lente Intraocular</label>
                    <select
                      value={formData.lente_tipo}
                      onChange={(e) => setFormData({ ...formData, lente_tipo: e.target.value })}
                      className="w-full mt-1 px-3 py-2 rounded-xl bg-[var(--card)] border border-[var(--border)] text-xs text-[var(--foreground)] font-bold outline-none focus:border-blue-500"
                    >
                      <option value="">-- Seleccionar Modelo de LIO --</option>
                      {modelosLio.map((m) => (
                        <option key={m.id || m.modelo} value={`${m.modelo} (${m.marca})`}>
                          {m.marca} - {m.modelo} ({m.tipo_optica})
                        </option>
                      ))}
                      {formData.lente_tipo && !modelosLio.some((m) => `${m.modelo} (${m.marca})` === formData.lente_tipo) && (
                        <option value={formData.lente_tipo}>{formData.lente_tipo}</option>
                      )}
                    </select>
                  </div>

                  {/* 2. Dioptría Esférica (Saltos de 0.25) */}
                  <div>
                    <label className="text-[11px] font-semibold text-[var(--secondary)] flex items-center justify-between">
                      <span>Dioptría (Esfera)</span>
                      <span className="text-[10px] font-mono text-blue-600 dark:text-blue-400">Paso 0.25 D</span>
                    </label>
                    <input
                      type="number"
                      step="0.25"
                      min="-15.00"
                      max="45.00"
                      value={normalizeDioptriaInput(formData.lente_dioptria)}
                      onChange={(e) => setFormData({ ...formData, lente_dioptria: e.target.value })}
                      placeholder="Ej: 21.50 (opcional sin cálculo)"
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
                      value={formData.lente_incision_grados}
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

                  {/* Banner de Sincronización con Geclisa (GTIN & Stock en Vivo) */}
                  {resolviendoSku ? (
                    <div className="col-span-full p-2.5 rounded-xl bg-slate-50 dark:bg-slate-800/40 border border-[var(--border)] flex items-center gap-2 text-xs text-blue-600">
                      <Loader2 size={14} className="animate-spin" />
                      <span>Verificando SKU y Stock en Geclisa...</span>
                    </div>
                  ) : skuResuelto?.mapeado ? (
                    <div className="col-span-full p-3.5 rounded-2xl bg-cyan-50/50 dark:bg-cyan-950/20 border border-cyan-200 dark:border-cyan-800/60 space-y-2.5">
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
                            <span
                              className={`px-2.5 py-1 rounded-xl text-[11px] font-extrabold flex items-center gap-1.5 ${
                                (skuResuelto.stock?.stock_quirofano ?? 0) === 0
                                  ? 'bg-blue-500/15 border border-blue-500/40 text-blue-700 dark:text-blue-300 animate-pulse'
                                  : 'bg-slate-100 dark:bg-slate-800 border border-[var(--border)] text-[var(--secondary)]'
                              }`}
                              title="Depósito Central / Farmacia"
                            >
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
                          {(skuResuelto.stock?.stock_total ?? 0) === 0 &&
                            (skuResuelto.stock?.stock_quirofano ?? 0) === 0 &&
                            (skuResuelto.stock?.stock_farmacia ?? 0) === 0 &&
                            (skuResuelto.stock?.stock_consignacion ?? 0) === 0 && (
                              <span className="px-2.5 py-1 rounded-xl text-[11px] font-black bg-rose-500/10 border border-rose-500/30 text-rose-600 dark:text-rose-400 flex items-center gap-1">
                                <AlertTriangle size={13} />
                                <span>Sin Stock en Clínica</span>
                              </span>
                            )}
                        </div>
                      </div>

                      {/* Lotes físicos disponibles clasificados por ubicación */}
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
                                title={`Ubicación: ${lot.origen} - Cant: ${lot.cantidad} - Serie: ${lot.nroSerie || 'S/D'}`}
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
                    <div className="col-span-full p-2.5 rounded-xl bg-slate-50 dark:bg-slate-800/40 border border-dashed border-[var(--border)] text-[11px] text-[var(--secondary)] flex items-center justify-between">
                      <span>ℹ Graduación ({formData.lente_tipo} {formData.lente_dioptria}D) sin GTIN Geclisa mapeado.</span>
                      <a
                        href="/ajustes?tab=lios"
                        target="_blank"
                        rel="noopener noreferrer"
                        className="text-blue-600 font-bold hover:underline flex items-center gap-1"
                      >
                        <span>Mapear en Ajustes</span>
                        <ExternalLink size={12} />
                      </a>
                    </div>
                  ) : null}

                  {/* 4. Trazabilidad LIO (Lote, Serie y Vencimiento) */}
                  <div className="col-span-full grid grid-cols-1 sm:grid-cols-3 gap-3 pt-2 border-t border-[var(--border)]">
                    <div>
                      <label className="text-[11px] font-semibold text-[var(--secondary)]">N° de Lote LIO</label>
                      <input
                        type="text"
                        value={formData.lente_lote}
                        onChange={(e) => setFormData({ ...formData, lente_lote: e.target.value })}
                        placeholder="Ej: LOT-98214"
                        className="w-full mt-1 px-3 py-2 rounded-xl bg-[var(--card)] border border-[var(--border)] text-xs font-mono outline-none focus:border-blue-500"
                      />
                    </div>
                    <div>
                      <label className="text-[11px] font-semibold text-[var(--secondary)]">N° de Serie LIO</label>
                      <input
                        type="text"
                        value={formData.lente_serie}
                        onChange={(e) => setFormData({ ...formData, lente_serie: e.target.value })}
                        placeholder="Ej: SN-44120"
                        className="w-full mt-1 px-3 py-2 rounded-xl bg-[var(--card)] border border-[var(--border)] text-xs font-mono outline-none focus:border-blue-500"
                      />
                    </div>
                    <div>
                      <label className="text-[11px] font-semibold text-[var(--secondary)]">Vencimiento LIO</label>
                      <input
                        type="date"
                        value={formData.lente_vencimiento ? formData.lente_vencimiento.split('T')[0] : ''}
                        onChange={(e) => setFormData({ ...formData, lente_vencimiento: e.target.value })}
                        className="w-full mt-1 px-3 py-2 rounded-xl bg-[var(--card)] border border-[var(--border)] text-xs font-mono outline-none focus:border-blue-500"
                      />
                    </div>
                  </div>

                  {/* 5. Observaciones Internas de Quirófano (Particularidades del Caso - No Protocolares) */}
                  <div className="col-span-full w-full p-3.5 rounded-2xl bg-amber-500/5 dark:bg-amber-950/20 border border-amber-500/30 space-y-2">
                    <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
                      <label className="text-xs font-bold text-amber-800 dark:text-amber-300 flex items-center gap-1.5">
                        <AlertCircle size={15} className="text-amber-600 shrink-0" />
                        <span>Observaciones y Particularidades de Quirófano (Uso Interno de Sala)</span>
                      </label>
                      <span className="text-[10px] uppercase font-bold px-2.5 py-0.5 rounded-md bg-amber-500/20 text-amber-800 dark:text-amber-300 border border-amber-500/30 self-start sm:self-auto">
                        🔒 No va al Protocolo Quirúrgico Oficial
                      </span>
                    </div>
                    <p className="text-[11px] text-[var(--secondary)]">
                      Campo de texto libre para el equipo de sala (circulante, instrumentadora, enfermería). Registre requerimientos asistenciales, postura o detalles especiales del paciente.
                    </p>
                    <textarea
                      rows={2}
                      value={formData.observaciones_quirofano}
                      onChange={(e) => setFormData({ ...formData, observaciones_quirofano: e.target.value })}
                      placeholder="Ej: Paciente con hipoacusia en oído izquierdo, requiere almohadilla cervical, lente en custodia del paciente, etc..."
                      className="w-full p-2.5 rounded-xl bg-[var(--card)] border border-amber-500/30 text-xs text-[var(--foreground)] outline-none focus:border-amber-500 focus:ring-1 focus:ring-amber-500 placeholder:text-slate-400 font-medium resize-y"
                    />
                  </div>
                  </div>
                </div>
              ) : (
                <div className="p-2.5 rounded-xl bg-slate-100 dark:bg-slate-800/60 text-slate-500 dark:text-slate-400 text-xs italic flex items-center gap-2">
                  <span>ℹ Cirugía sin implante de Lente Intraocular.</span>
                </div>
              )}
            </div>
          </div>

          {/* OBSERVACIONES PREQUIRÚRGICAS E INTRAOPERATORIAS */}
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3.5">
            <div>
              <label className="text-[11px] font-semibold text-[var(--secondary)]">Observaciones Prequirúrgicas</label>
              <textarea
                rows={2}
                value={formData.observaciones}
                onChange={(e) => setFormData({ ...formData, observaciones: e.target.value })}
                placeholder="Instrucciones previas, ayuno, dilatación, alergias..."
                className="w-full mt-1 px-3 py-2 rounded-xl bg-[var(--card)] border border-[var(--border)] text-xs text-[var(--foreground)]"
              />
            </div>
            <div>
              <div className="flex items-center justify-between gap-2">
                <label className="text-[11px] font-semibold text-sky-600 dark:text-sky-400">Descripción de la Cirugía (Técnica Estándar Editable)</label>
                <button
                  type="button"
                  onClick={async () => {
                    if ((formData.descripcion_cirugia || '').trim()) {
                      if (!window.confirm('Ya existe una descripción cargada. ¿Desea reemplazarla con la plantilla del nomenclador?')) return
                    }
                    try {
                      const params = new URLSearchParams()
                      if (formData.practica_codigo) params.set('practica_codigo', formData.practica_codigo)
                      if (formData.practica_nombre) params.set('practica_nombre', formData.practica_nombre)
                      const res = await fetch(`${BACKEND_URL}/api/nomenclador/descripcion-cirugia/resolver?${params.toString()}`)
                      const data = await res.json()
                      if (res.ok && data.encontrada && data.contenido) {
                        setFormData((prev: any) => ({ ...prev, descripcion_cirugia: data.contenido }))
                      } else {
                        alert('No hay una plantilla de descripción quirúrgica asociada a esta práctica en el nomenclador.')
                      }
                    } catch {
                      alert('No se pudo consultar la plantilla del nomenclador.')
                    }
                  }}
                  className="text-[11px] font-bold text-sky-600 dark:text-sky-400 hover:underline cursor-pointer"
                >
                  Cargar plantilla
                </button>
              </div>
              <textarea
                rows={4}
                value={formData.descripcion_cirugia}
                onChange={(e) => setFormData({ ...formData, descripcion_cirugia: e.target.value })}
                placeholder="Pasos estándar de la cirugía (se pre-carga automáticamente al crear el turno)..."
                className="w-full mt-1 px-3 py-2 rounded-xl bg-[var(--card)] border border-sky-300 dark:border-sky-800/50 text-xs text-[var(--foreground)]"
              />
            </div>
            <div>
              <label className="text-[11px] font-semibold text-purple-600 dark:text-purple-400">Hallazgos / Notas Intraoperatorias (Durante la Cirugía)</label>
              <textarea
                rows={2}
                value={formData.observaciones_intraoperatorias}
                onChange={(e) => setFormData({ ...formData, observaciones_intraoperatorias: e.target.value })}
                placeholder="Hallazgos particulares, incidentes, evolución en mesa quirúrgica..."
                className="w-full mt-1 px-3 py-2 rounded-xl bg-[var(--card)] border border-purple-300 dark:border-purple-800/50 text-xs text-[var(--foreground)]"
              />
            </div>
          </div>

          {esEdicion && turno?.id && (
            <ExclusionEncuestaToggle
              turnoId={turno.id}
              initialExcluded={Boolean(turno?.excluir_encuesta)}
              initialMotivo={turno?.excluir_encuesta_motivo}
              canEdit={isAdmin || can('programacion-quirurgica', 'editar') || can('encuestas', 'editar')}
            />
          )}

          {/* ESTADO DE PREPARACIÓN MÉDICA Y CONSENTIMIENTO INFORMADO (NOMENCLADOR) */}
          {esEdicion && (
            <div className="p-3.5 rounded-2xl bg-slate-50 dark:bg-slate-800/40 border border-[var(--border)] space-y-2.5">
              <div className="flex items-center justify-between">
                <span className="text-xs font-bold text-[var(--foreground)] flex items-center gap-1.5">
                  <ShieldCheck size={14} className="text-blue-600" />
                  <span>Protocolo Prequirúrgico & Consentimiento (Nomenclador)</span>
                </span>
                <span className="text-[11px] font-mono text-[var(--secondary)]">
                  Práctica: {formData.practica_codigo ? `[${formData.practica_codigo}]` : ''} {formData.practica_nombre}
                </span>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                {/* Tarjeta Consentimiento */}
                <div className="p-3 rounded-xl bg-[var(--card)] border border-[var(--border)] flex items-center justify-between">
                  <div className="space-y-0.5">
                    <p className="text-[10px] font-bold uppercase text-[var(--secondary)]">Consentimiento Informado</p>
                    <p className="text-xs font-bold flex items-center gap-1.5">
                      {turno?.consentimiento_estado === 'firmado_digital' ? (
                        <span className="text-emerald-600 flex items-center gap-1">
                          <CheckCircle2 size={13} /> Firmado Digitalmente
                        </span>
                      ) : turno?.consentimiento_estado === 'firmado_papel' ? (
                        <span className="text-blue-600 flex items-center gap-1">
                          <CheckCircle2 size={13} /> Firmado en Papel
                        </span>
                      ) : turno?.consentimiento_estado === 'enviado_whatsapp' ? (
                        <span className="text-amber-600 flex items-center gap-1">
                          <Clock size={13} /> Enviado por WhatsApp (Pendiente)
                        </span>
                      ) : turno?.consentimiento_estado === 'esperando_apertura' ? (
                        <span className="text-amber-600 flex items-center gap-1">
                          <Clock size={13} /> Esperando Apertura WhatsApp
                        </span>
                      ) : (
                        <span className="text-slate-400 flex items-center gap-1">
                          <AlertCircle size={13} /> Sin Enviar
                        </span>
                      )}
                    </p>
                  </div>
                  {turno?.consentimiento_token && (
                    <a
                      href={`/consentimiento/${turno.consentimiento_token}`}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="p-1.5 text-blue-600 hover:bg-blue-50 dark:hover:bg-blue-950/40 rounded-lg text-xs font-bold flex items-center gap-1"
                      title="Abrir portal público de firma"
                    >
                      <ExternalLink size={14} />
                      <span>Ver Portal</span>
                    </a>
                  )}
                </div>

                {/* Tarjeta Preparación Prequirúrgica */}
                <div className="p-3 rounded-xl bg-[var(--card)] border border-[var(--border)] flex items-center justify-between">
                  <div className="space-y-0.5">
                    <p className="text-[10px] font-bold uppercase text-[var(--secondary)]">Indicaciones & Ayuno</p>
                    <p className="text-xs font-bold flex items-center gap-1.5">
                      {turno?.checks_adicionales?.preparacion_enviada ? (
                        <span className="text-emerald-600 flex items-center gap-1">
                          <CheckCircle2 size={13} /> Enviada por WhatsApp
                        </span>
                      ) : (
                        <span className="text-amber-600 flex items-center gap-1">
                          <Timer size={13} /> Pendiente de Envío
                        </span>
                      )}
                    </p>
                    {turno?.checks_adicionales?.preparacion_ayuno_horas && (
                      <p className="text-[10px] text-slate-500 font-medium">
                        Ayuno configurado: {turno.checks_adicionales.preparacion_ayuno_horas} horas previas
                      </p>
                    )}
                  </div>
                  {turno?.checks_adicionales?.preparacion_enviada_at && (
                    <span className="text-[10px] text-slate-400 font-mono">
                      {new Date(turno.checks_adicionales.preparacion_enviada_at).toLocaleDateString('es-AR')}
                    </span>
                  )}
                </div>
              </div>
            </div>
          )}
        </form>

        {/* Pie del Modal con Acciones */}
        <div className="p-4 border-t border-[var(--border)] flex flex-wrap items-center justify-between gap-3 bg-slate-50 dark:bg-slate-800/60">
          <div className="flex flex-wrap items-center gap-2">
            {esEdicion && (
              <>
                {/* Botón Suspender / Reprogramar / Cancelar Turno */}
                {turno?.estado !== 'operado' && turno?.estado !== 'cancelado' && (
                  <button
                    type="button"
                    onClick={() => setMostrarModalSuspenderReprogramar(true)}
                    disabled={cancelando || guardando}
                    className="px-3.5 py-2 bg-red-500/10 hover:bg-red-500/20 text-red-600 dark:text-red-400 border border-red-500/30 rounded-xl text-xs font-bold flex items-center gap-1.5 transition-all disabled:opacity-50"
                    title="Suspender, reprogramar a otra fecha o devolver el caso a Asesoramiento Quirúrgico"
                  >
                    {cancelando ? <Loader2 size={14} className="animate-spin" /> : <CalendarX size={14} />}
                    <span>Suspender / Reprogramar</span>
                  </button>
                )}

                {/* Botón Enviar Consentimiento */}
                <button
                  type="button"
                  onClick={() => setModalConsentimientoWhatsAppOpen(true)}
                  disabled={!formData.paciente_telefono || cancelando}
                  className="px-3.5 py-2 bg-emerald-600 hover:bg-emerald-700 text-white rounded-xl text-xs font-bold flex items-center gap-1.5 shadow transition-all disabled:opacity-50 cursor-pointer"
                  title="Abrir asistente de envío y simulación del Consentimiento Informado por WhatsApp"
                >
                  <Send size={14} />
                  <span>
                    {turno?.consentimiento_estado === 'enviado_whatsapp'
                      ? 'Reenviar Consentimiento WA'
                      : 'Enviar Consentimiento WA'}
                  </span>
                </button>

                {/* Botón Cartel de Pecho */}
                {turno?.id && (
                  <button
                    type="button"
                    onClick={() => setMostrarCartelPecho(true)}
                    className="px-3.5 py-2 bg-purple-500/10 hover:bg-purple-500/20 text-purple-700 dark:text-purple-300 border border-purple-500/30 rounded-xl text-xs font-bold flex items-center gap-1.5 shadow transition-all"
                    title="Imprimir Cartel Distintivo Autoadhesivo de Pecho (A4 Láser B&W)"
                  >
                    <Printer size={14} />
                    <span>Cartel Pecho</span>
                  </button>
                )}

                {/* Botón Enviar Preparación Prequirúrgica */}
                <button
                  type="button"
                  onClick={handleEnviarPreparacionWA}
                  disabled={enviandoPrepWA || !formData.paciente_telefono || cancelando}
                  className="px-3.5 py-2 bg-indigo-600 hover:bg-indigo-700 text-white rounded-xl text-xs font-bold flex items-center gap-1.5 shadow transition-all disabled:opacity-50"
                  title="Enviar por WhatsApp las indicaciones prequirúrgicas y horas de ayuno configuradas en el Nomenclador"
                >
                  {enviandoPrepWA ? <Loader2 size={14} className="animate-spin" /> : <Timer size={14} />}
                  <span>
                    {turno?.checks_adicionales?.preparacion_enviada ? 'Reenviar Preparación WA' : 'Enviar Preparación WA'}
                  </span>
                </button>
              </>
            )}
          </div>

          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={onClose}
              disabled={guardando || cancelando}
              className="px-4 py-2 rounded-xl border border-[var(--border)] text-xs font-bold hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors"
            >
              Cerrar
            </button>
            <button
              type="button"
              onClick={handleSubmit}
              disabled={guardando || cancelando}
              className="px-5 py-2 bg-blue-600 hover:bg-blue-700 text-white rounded-xl text-xs font-bold flex items-center gap-2 shadow-md transition-all disabled:opacity-50"
            >
              {guardando ? (
                <Loader2 size={16} className="animate-spin" />
              ) : esEdicion ? (
                <CalendarClock size={16} />
              ) : (
                <CheckCircle2 size={16} />
              )}
              <span>
                {esEdicion
                  ? 'Reprogramar / Guardar Cambios'
                  : 'Guardar y Agendar Turno'}
              </span>
            </button>
          </div>
        </div>
                {/* MODAL IMPRIMIR PULSERA TÉRMICA TSC */}
        {mostrarModalPulsera && turno?.id && (
          <ModalImprimirPulsera
            isOpen={mostrarModalPulsera}
            onClose={() => setMostrarModalPulsera(false)}
            turnoId={turno.id}
          />
        )}

        {/* MODAL ENVIAR CONSENTIMIENTO INFORMADO WHATSAPP */}
        {modalConsentimientoWhatsAppOpen && turno?.id && (
          <ModalEnviarConsentimientoWhatsApp
            isOpen={modalConsentimientoWhatsAppOpen}
            onClose={() => setModalConsentimientoWhatsAppOpen(false)}
            turnoId={turno.id}
            casoId={turno.asesoria_id || undefined}
            pacienteId={formData.paciente_id}
            pacienteNombreDefault={formData.paciente_nombre}
            pacienteTelefonoDefault={formData.paciente_telefono}
            onConsentimientoEnviado={() => {
              setMensajeExito('✔ Consentimiento enviado al WhatsApp del paciente.')
              onSaved()
              setTimeout(() => setMensajeExito(null), 3500)
            }}
          />
        )}
        {/* MODAL RÁPIDO PARA REGISTRAR / ADMINISTRAR MODELOS DE LIO */}
        {mostrarModalConfigLio && (
          <div className="fixed inset-0 z-[60] flex items-center justify-center p-4 bg-slate-950/80 backdrop-blur-sm animate-fade-in">
            <div className="bg-[var(--card)] border border-[var(--border)] rounded-2xl w-full max-w-lg shadow-2xl overflow-hidden animate-scale-in">
              <div className="p-4 border-b border-[var(--border)] flex items-center justify-between bg-slate-50 dark:bg-slate-800/60">
                <div className="flex items-center gap-2">
                  <div className="p-2 bg-blue-600 text-white rounded-xl">
                    <Eye size={16} />
                  </div>
                  <div>
                    <h3 className="text-xs font-bold text-[var(--foreground)]">Administrar Modelos de LIO</h3>
                    <p className="text-[10px] text-[var(--secondary)]">Agregue marcas y modelos para usarlos de inmediato en el turno.</p>
                  </div>
                </div>
                <button
                  type="button"
                  onClick={() => setMostrarModalConfigLio(false)}
                  className="p-1 rounded-lg text-slate-400 hover:text-slate-600"
                >
                  <X size={16} />
                </button>
              </div>

              <form onSubmit={handleCrearModeloLioRapido} className="p-4 space-y-3.5">
                <div className="grid grid-cols-2 gap-3">
                  <div>
                    <label className="text-[10px] font-bold text-[var(--secondary)] uppercase">Laboratorio / Marca *</label>
                    <input
                      type="text"
                      value={nuevoModeloLio.marca}
                      onChange={(e) => setNuevoModeloLio({ ...nuevoModeloLio, marca: e.target.value })}
                      placeholder="Ej: Alcon, J&J, Rayner..."
                      className="w-full mt-1 px-3 py-2 rounded-xl bg-[var(--background)] border border-[var(--border)] text-xs font-bold outline-none focus:border-blue-500"
                      required
                    />
                  </div>
                  <div>
                    <label className="text-[10px] font-bold text-[var(--secondary)] uppercase">Nombre del Modelo *</label>
                    <input
                      type="text"
                      value={nuevoModeloLio.modelo}
                      onChange={(e) => setNuevoModeloLio({ ...nuevoModeloLio, modelo: e.target.value })}
                      placeholder="Ej: AcrySof IQ SN60WF..."
                      className="w-full mt-1 px-3 py-2 rounded-xl bg-[var(--background)] border border-[var(--border)] text-xs font-bold outline-none focus:border-blue-500"
                      required
                    />
                  </div>
                </div>

                <div>
                  <label className="text-[10px] font-bold text-[var(--secondary)] uppercase">Tipo de Óptica</label>
                  <select
                    value={nuevoModeloLio.tipo_optica}
                    onChange={(e) => setNuevoModeloLio({ ...nuevoModeloLio, tipo_optica: e.target.value })}
                    className="w-full mt-1 px-3 py-2 rounded-xl bg-[var(--background)] border border-[var(--border)] text-xs font-medium outline-none focus:border-blue-500"
                  >
                    <option value="Monofocal Asférico">Monofocal Asférico</option>
                    <option value="Monofocal Esférico">Monofocal Esférico</option>
                    <option value="Monofocal Plus">Monofocal Plus (Visión Intermedia)</option>
                    <option value="Trifocal">Trifocal</option>
                    <option value="EDOF (Rango Extendido)">EDOF (Rango Extendido)</option>
                    <option value="Tórico Monofocal">Tórico Monofocal</option>
                    <option value="Tórico Multifocal">Tórico Multifocal</option>
                    <option value="Fáquico ICL">Fáquico ICL</option>
                  </select>
                </div>

                <div>
                  <label className="text-[10px] font-bold text-[var(--secondary)] uppercase">Descripción / Detalles</label>
                  <input
                    type="text"
                    value={nuevoModeloLio.descripcion}
                    onChange={(e) => setNuevoModeloLio({ ...nuevoModeloLio, descripcion: e.target.value })}
                    placeholder="Material, filtro UV, constante biométrica..."
                    className="w-full mt-1 px-3 py-2 rounded-xl bg-[var(--background)] border border-[var(--border)] text-xs outline-none focus:border-blue-500"
                  />
                </div>

                <div className="pt-2 flex items-center justify-between border-t border-[var(--border)]">
                  <a
                    href="/ajustes?tab=quirurgicos_turnos&sub=ficha_turno"
                    target="_blank"
                    rel="noopener noreferrer"
                    className="text-[11px] text-blue-600 hover:underline font-bold flex items-center gap-1"
                  >
                    <ExternalLink size={12} />
                    <span>Ver Catálogo Completo en Ajustes</span>
                  </a>

                  <div className="flex gap-2">
                    <button
                      type="button"
                      onClick={() => setMostrarModalConfigLio(false)}
                      className="px-3 py-1.5 rounded-xl border border-[var(--border)] text-xs font-bold"
                    >
                      Cancelar
                    </button>
                    <button
                      type="submit"
                      disabled={guardandoNuevoLio}
                      className="px-4 py-1.5 bg-blue-600 hover:bg-blue-700 text-white rounded-xl text-xs font-bold shadow flex items-center gap-1.5"
                    >
                      {guardandoNuevoLio ? <Loader2 size={13} className="animate-spin" /> : <Save size={13} />}
                      <span>Guardar y Usar</span>
                    </button>
                  </div>
                </div>
              </form>
            </div>
          </div>
        )}
      
      {/* Modal Carteles de Pecho A4 */}
      {mostrarCartelPecho && (
        <ModalCartelesPechoA4
          isOpen={mostrarCartelPecho}
          onClose={() => setMostrarCartelPecho(false)}
          turnos={turno ? [turno] : []}
          initialTurnoId={turno?.id}
        />
      )}

      {/* Modal Suspender / Reprogramar Cirugía */}
      {mostrarModalSuspenderReprogramar && turno && (
        <ModalSuspenderReprogramarTurno
          isOpen={mostrarModalSuspenderReprogramar}
          onClose={() => setMostrarModalSuspenderReprogramar(false)}
          turno={turno}
          quirofanos={quirofanos}
          onSuccess={() => {
            setMostrarModalSuspenderReprogramar(false)
            onSaved()
            onClose()
          }}
        />
      )}
</div>
    </div>
  )
}
