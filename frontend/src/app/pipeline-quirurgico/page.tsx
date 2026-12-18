'use client'

import React, { useState, useEffect, useMemo, useRef } from 'react'
import {
  Stethoscope,
  TrendingUp,
  DollarSign,
  Clock,
  AlertCircle,
  CheckCircle2,
  Calendar,
  User,
  Search,
  Filter,
  ArrowRight,
  Sparkles,
  RefreshCw,
  ExternalLink,
  ChevronRight,
  Send,
  MessageSquare,
  ShieldAlert,
  Archive,
  Layers,
  XCircle,
  Check,
  Building2,
  Activity,
  Phone,
  RotateCcw,
  CalendarDays,
  CalendarClock,
  X
} from 'lucide-react'
import Link from 'next/link'
import { BACKEND_URL, apiFetch } from '@/lib/api'
import { supabase } from '@/lib/supabase'
import { usePermissions } from '@/hooks/usePermissions'
import { formatDateArg } from '@/lib/dateUtils'
import ModalPlantillasWhatsAppQuirurgicas from '@/components/ModalPlantillasWhatsAppQuirurgicas'
import ModalRecordatorioCirugiaWhatsApp from '@/components/ModalRecordatorioCirugiaWhatsApp'
import ModalEnviarConsentimientoWhatsApp from '@/components/ModalEnviarConsentimientoWhatsApp'
import ModalCerrarCasoQuirurgico from '@/components/ModalCerrarCasoQuirurgico'
import ModalIndicacionesMedicasCaso from '@/components/quirofano/ModalIndicacionesMedicasCaso'
import { ModalAnaliticaCausasQuirurgicas } from '@/components/pipeline/ModalAnaliticaCausasQuirurgicas'
import PipelineTurnosYBadges, { TurnoActivo } from '@/components/pipeline/PipelineTurnosYBadges'
import RecepcionPacientesDia from '@/components/pipeline/RecepcionPacientesDia'
import VistaVerticalPipeline from '@/components/pipeline/VistaVerticalPipeline'
import ModalQuickRecontacto from '@/components/asesoria/ModalQuickRecontacto'
import { usePipelineSessionState } from '@/hooks/usePipelineSessionState'
import { Columns3, AlignJustify, ChevronsUpDown, FoldVertical } from 'lucide-react'
import { Radio, Users, BellRing, FileCheck2, BarChart2, PauseCircle, Flame, Pill } from 'lucide-react'

export interface PacienteData {
  id: string
  nombre: string
  dni?: string | null
  telefono?: string | null
  obra_social?: string | null
  email?: string | null
  nro_afiliado?: string | null
  direccion?: string | null
}

export interface AsesoriaCasoPipeline {
  id: string
  codigo_caso?: string
  ojo?: string
  paciente_id: string
  pacientes?: PacienteData | null
  practica_codigo?: string | null
  practica_nombre: string
  medico_cirujano_nombre?: string | null
  medico_derivador_nombre?: string | null
  cobertura_obra_social?: string | null
  monto_extra?: number
  moneda_extra?: string
  fecha_probable_cirugia?: string | null
  fecha_definitiva_cirugia?: string | null
  estado: string
  situacion_paciente?: string | null
  motivo_cancelacion?: string | null
  proxima_accion_fecha?: string | null
  proxima_accion_texto?: string | null
  ultimo_contacto_at?: string | null
  dias_sin_contacto?: number
  es_alerta?: boolean
  turno_quirofano_info?: {
    id?: string
    fecha?: string
    hora?: string
    estado?: string
    quirofano_nombre?: string
    checks_adicionales?: any
  }
  turnos_activos?: TurnoActivo[]
  turnos_operados?: TurnoActivo[]
  programacion_bilateral_estado?: 'completo' | 'parcial' | 'sin_turnos'
  ojos_operados?: string[]
  presupuesto_aprobado?: boolean
  es_critico?: boolean
  checklist_prequirurgico?: any
  recordatorio_qx?: {
    estado: 'no_enviado' | 'enviado' | 'confirmado' | 'con_consulta'
    enviado_at?: string | null
    respondido_at?: string | null
    respuesta_tipo?: string | null
    respuesta_texto?: string | null
    template?: string | null
  }
  consentimiento_info?: {
    firmado: boolean
    estado: string
    enviado_at?: string | null
    firmado_at?: string | null
    modo_firma?: string | null
    pdf_url?: string | null
    token?: string | null
  }
  indicacion_geclisa_im_id?: number | null
  indicaciones_texto?: string | null
  indicaciones_emitidas_at?: string | null
  indicaciones_pdf_url?: string | null
  seguimiento_auto_activo?: boolean
  seguimiento_etapa?: number
  seguimiento_ultimo_toque_at?: string | null
  seguimiento_estado_actual?: string | null
  snooze_hasta?: string | null
  categoria_causa?: string | null
  motivo_demora?: string | null
  canal_resolucion?: string | null
  created_at: string
  updated_at?: string
}

interface MetricasPipeline {
  total_casos: number
  casos_activos: number
  casos_en_alerta: number
  casos_snooze?: number
  casos_reactivados_hoy?: number
  casos_operados?: number
  casos_cancelados?: number
  tasa_conversion?: number
  total_monto_ars: number
  total_monto_usd: number
  total_operado_ars?: number
  total_operado_usd?: number
  sla_dias_alerta: number
  sla_dias_critico: number
}

// 5 Columnas para casos ABIERTOS / EN GESTIÓN
const ETAPAS_COLUMNAS_ACTIVAS = [
  {
    id: 'derivado',
    titulo: '1. Derivados',
    subtitulo: 'Pacientes recién ingresados',
    colorHeader: 'bg-blue-600/10 text-blue-400 border-blue-500/30',
    colorDot: 'bg-blue-400'
  },
  {
    id: 'en_asesoramiento',
    titulo: '2. En Asesoramiento',
    subtitulo: 'En contacto inicial y cotización',
    colorHeader: 'bg-amber-600/10 text-amber-400 border-amber-500/30',
    colorDot: 'bg-amber-400'
  },
  {
    id: 'en_analisis',
    titulo: '3. En Análisis',
    subtitulo: 'Evaluando presupuesto / prepaga',
    colorHeader: 'bg-purple-600/10 text-purple-400 border-purple-500/30',
    colorDot: 'bg-purple-400'
  },
  {
    id: 'confirmado',
    titulo: '4. Confirmados',
    subtitulo: 'Listos para agendar / Fecha acordada (Pendiente Qx)',
    colorHeader: 'bg-emerald-600/10 text-emerald-300 border-emerald-500/30',
    colorDot: 'bg-emerald-400'
  },
  {
    id: 'programado',
    titulo: '5. Programados Qx',
    subtitulo: 'Turno real asignado en Quirófano (sala y horario)',
    colorHeader: 'bg-cyan-600/10 text-cyan-300 border-cyan-500/30',
    colorDot: 'bg-cyan-400'
  }
]

export default function PipelineQuirurgicoPage() {
  const { can } = usePermissions()
  const canChangeStage = can('pipeline-quirurgico', 'cambiar_etapa')
  const [modoVistaPipeline, setModoVistaPipeline] = useState<'kanban' | 'recepcion_hoy'>('kanban')
  const [etapas, setEtapas] = useState<Record<string, AsesoriaCasoPipeline[]>>({})
  const [metricas, setMetricas] = useState<MetricasPipeline | null>(null)
  const [cargando, setCargando] = useState(true)
  const [error, setError] = useState<string | null>(null)

  // Hook de estado de sesión del Pipeline (persistencia inter-módulo y auto-reset diario/re-login)
  const {
    isLoaded: sessionLoaded,
    modoVisualizacion,
    setModoVisualizacion,
    vistaActual,
    setVistaActual,
    subfiltroCerrados,
    setSubfiltroCerrados,
    etapasColapsadas,
    toggleColapsoEtapa,
    colapsarTodasEtapas,
    expandirTodasEtapas,
    filtros,
    actualizarFiltro,
    limpiarFiltros
  } = usePipelineSessionState()

  // Desestructuración y atajos reactivos para filtros
  const filtroTexto = filtros.texto
  const filtroCirujano = filtros.cirujano
  const filtroObraSocial = filtros.obraSocial
  const filtroPractica = filtros.practica
  const filtroFechaTipo = filtros.fechaTipo
  const filtroRecordatorio = filtros.recordatorio
  const filtroSeguimiento = filtros.seguimiento
  const fechaDesde = filtros.fechaDesde
  const fechaHasta = filtros.fechaHasta
  const soloAlertas = filtros.soloAlertas

  const setFiltroTexto = (val: string) => actualizarFiltro('texto', val)
  const setFiltroCirujano = (val: string) => actualizarFiltro('cirujano', val)
  const setFiltroObraSocial = (val: string) => actualizarFiltro('obraSocial', val)
  const setFiltroPractica = (val: string) => actualizarFiltro('practica', val)
  const setFiltroFechaTipo = (val: any) => actualizarFiltro('fechaTipo', val)
  const setFiltroRecordatorio = (val: any) => actualizarFiltro('recordatorio', val)
  const setFiltroSeguimiento = (val: any) => actualizarFiltro('seguimiento', val)
  const setFechaDesde = (val: string) => actualizarFiltro('fechaDesde', val)
  const setFechaHasta = (val: string) => actualizarFiltro('fechaHasta', val)
  const setSoloAlertas = (val: boolean | ((prev: boolean) => boolean)) => {
    if (typeof val === 'function') {
      actualizarFiltro('soloAlertas', val(filtros.soloAlertas))
    } else {
      actualizarFiltro('soloAlertas', val)
    }
  }

  const handleCambiarModoVisualizacion = (modo: 'vertical' | 'kanban') => {
    setModoVisualizacion(modo)
  }

  // Estados de Drag & Drop
  const [draggedCaso, setDraggedCaso] = useState<AsesoriaCasoPipeline | null>(null)
  const [dragOverColumnaId, setDragOverColumnaId] = useState<string | null>(null)

  // Feedback y estados de acción
  const [actualizandoCasoId, setActualizandoCasoId] = useState<string | null>(null)
  const [notificacionExito, setNotificacionExito] = useState<string | null>(null)
  const [ejecutandoSeguimientoAuto, setEjecutandoSeguimientoAuto] = useState<boolean>(false)

  // Modales
  const [modalWhatsAppOpen, setModalWhatsAppOpen] = useState(false)
  const [casoParaWhatsApp, setCasoParaWhatsApp] = useState<AsesoriaCasoPipeline | null>(null)
  const [modalRecordatorioOpen, setModalRecordatorioOpen] = useState(false)
  const [casoParaRecordatorio, setCasoParaRecordatorio] = useState<AsesoriaCasoPipeline | null>(null)
  const [modalConsentimientoOpen, setModalConsentimientoOpen] = useState(false)
  const [casoParaConsentimiento, setCasoParaConsentimiento] = useState<AsesoriaCasoPipeline | null>(null)
  const [modalIndicacionesOpen, setModalIndicacionesOpen] = useState(false)
  const [casoParaIndicaciones, setCasoParaIndicaciones] = useState<AsesoriaCasoPipeline | null>(null)

  const [modalCierreOpen, setModalCierreOpen] = useState(false)
  const [casoParaCierre, setCasoParaCierre] = useState<AsesoriaCasoPipeline | null>(null)
  const [tipoCierreParaModal, setTipoCierreParaModal] = useState<'cancelado' | 'operado'>('operado')

  const [modalAnaliticaOpen, setModalAnaliticaOpen] = useState<boolean>(false)
  const [seguimientoAutoGlobal, setSeguimientoAutoGlobal] = useState<boolean>(true)

  // Modal de Recontacto Rápido y Filtro Asistido
  const [modalQuickRecontactoOpen, setModalQuickRecontactoOpen] = useState(false)
  const [casoParaQuickRecontacto, setCasoParaQuickRecontacto] = useState<AsesoriaCasoPipeline | null>(null)
  const [filtroSoloRecontactos, setFiltroSoloRecontactos] = useState<boolean>(false)
  const [metricasRecontactos, setMetricasRecontactos] = useState<{ hoy: number; vencidos: number; total_pendientes: number } | null>(null)

  // Referencia y altura reactiva del toolbar sticky para compensar los encabezados de etapas
  const filterBarRef = useRef<HTMLDivElement>(null)
  const [filterBarHeight, setFilterBarHeight] = useState<number>(58)

  useEffect(() => {
    if (!filterBarRef.current) return
    const updateHeight = () => {
      if (filterBarRef.current) {
        setFilterBarHeight(Math.round(filterBarRef.current.getBoundingClientRect().height))
      }
    }
    updateHeight()
    const observer = new ResizeObserver(() => {
      updateHeight()
    })
    observer.observe(filterBarRef.current)
    return () => observer.disconnect()
  }, [])

  // Cargar Pipeline (con apiFetch autenticado y fallback resiliente a Supabase)
  const fetchPipeline = async () => {
    try {
      setCargando(true)
      setError(null)

      // Consultar estado de automatismo global en Ajustes
      try {
        const resConf = await fetch(`${BACKEND_URL}/api/configuracion-quirurgica`)
        if (resConf.ok) {
          const dConf = await resConf.json()
          if (dConf?.configuracion?.seguimiento_automatizado_activo === false) {
            setSeguimientoAutoGlobal(false)
          } else {
            setSeguimientoAutoGlobal(true)
          }
        }
      } catch (_) {}

      // Consultar métricas de SLA de recontactos asistidos
      try {
        const resRec = await apiFetch('/api/pipeline-quirurgico/metricas-recontactos')
        if (resRec.ok) {
          const dRec = await resRec.json()
          if (dRec?.success) {
            setMetricasRecontactos(dRec)
          }
        }
      } catch (_) {}

      let datosCargados = false
      try {
        const res = await apiFetch('/api/pipeline-quirurgico')
        if (res.ok) {
          const data = await res.json()
          if (data.success && data.etapas) {
            setEtapas(data.etapas || {})
            setMetricas(data.metricas || null)
            datosCargados = true
          }
        }
      } catch (backendErr) {
        console.warn('Backend API pipeline no disponible, usando fallback Supabase directo:', backendErr)
      }

      // Fallback transparente a Supabase directo si el backend no respondió
      if (!datosCargados) {
        const PIPELINE_ASESORIAS_COLS = [
          'id', 'codigo_caso', 'ojo', 'modalidad_bilateral', 'paciente_id', 'presupuesto_id',
          'practica_codigo', 'practica_nombre', 'medico_cirujano_nombre', 'medico_derivador_nombre',
          'cobertura_obra_social', 'monto_extra', 'moneda_extra', 'monto_sena', 'estado_pago', 'medio_pago',
          'fecha_probable_cirugia', 'fecha_definitiva_cirugia', 'estado', 'situacion_paciente',
          'motivo_cancelacion', 'categoria_causa', 'motivo_demora', 'canal_resolucion',
          'proxima_accion_fecha', 'proxima_accion_texto', 'ultimo_contacto_at', 'snooze_hasta',
          'seguimiento_auto_activo', 'seguimiento_estado_actual', 'lio_calculado',
          'indicaciones_pdf_url', 'parte_quirurgico_pdf_url', 'checklist_prequirurgico',
          'created_at', 'updated_at',
        ].join(', ')

        const { data: casosData, error: sbErr } = await (supabase as any)
          .from('asesorias_quirurgicas')
          .select(`${PIPELINE_ASESORIAS_COLS}, pacientes(id, nombre, dni, telefono, obra_social, email, nro_afiliado, direccion)`)
          .order('created_at', { ascending: false })

        if (sbErr) throw sbErr

        const now = new Date()
        const etapasMap: Record<string, AsesoriaCasoPipeline[]> = {
          derivado: [],
          en_asesoramiento: [],
          en_analisis: [],
          confirmado: [],
          programado: [],
          operado: [],
          cancelado: []
        }

        let total_monto_ars = 0
        let total_monto_usd = 0
        let casos_activos_count = 0
        let casos_en_alerta_count = 0

        const listaCasos = ((casosData as any) || []) as AsesoriaCasoPipeline[]
        listaCasos.forEach((c) => {
          const est = c.estado || 'en_asesoramiento'
          let dest_etapa = est
          if (est === 'en_espera' || est === 'en_operacion') dest_etapa = 'programado'
          else if (est === 'presupuesto_enviado') dest_etapa = 'en_analisis'

          const ultimoC = c.ultimo_contacto_at || c.created_at
          let dias = 0
          if (ultimoC) {
            dias = Math.max(0, Math.floor((now.getTime() - new Date(ultimoC).getTime()) / (1000 * 60 * 60 * 24)))
          }
          c.dias_sin_contacto = dias
          c.es_critico = dias >= 6
          c.es_alerta = dias >= 3 && !c.es_critico

          const monto = Number(c.monto_extra || 0)
          const moneda = (c.moneda_extra || 'ARS').toUpperCase()

          if (['derivado', 'en_asesoramiento', 'en_analisis', 'confirmado', 'programado'].includes(dest_etapa)) {
            casos_activos_count++
            if (moneda === 'USD') total_monto_usd += monto
            else total_monto_ars += monto
            if (c.es_critico || c.es_alerta) casos_en_alerta_count++
          }

          if (!etapasMap[dest_etapa]) etapasMap[dest_etapa] = []
          etapasMap[dest_etapa].push(c)
        })

        setEtapas(etapasMap)
        setMetricas({
          total_casos: listaCasos.length,
          casos_activos: casos_activos_count,
          casos_en_alerta: casos_en_alerta_count,
          casos_operados: etapasMap['operado']?.length || 0,
          casos_cancelados: etapasMap['cancelado']?.length || 0,
          total_monto_ars,
          total_monto_usd,
          sla_dias_alerta: 3,
          sla_dias_critico: 6
        })
      }
    } catch (err: any) {
      console.error('Error cargando pipeline:', err)
      setError('No se pudo cargar el pipeline quirúrgico.')
    } finally {
      setCargando(false)
    }
  }

  useEffect(() => {
    fetchPipeline()

    // Suscripción Realtime a asesorias_quirurgicas y turnos_quirofano
    const channel = supabase
      .channel('pipeline-quirurgico-realtime')
      .on(
        'postgres_changes',
        { event: '*', schema: 'public', table: 'asesorias_quirurgicas' },
        () => {
          fetchPipeline()
        }
      )
      .on(
        'postgres_changes',
        { event: '*', schema: 'public', table: 'turnos_quirofano' },
        () => {
          fetchPipeline()
        }
      )
      .subscribe()

    return () => {
      supabase.removeChannel(channel)
    }
  }, [])

  // Mostrar mensaje de éxito temporal
  const mostrarToast = (mensaje: string) => {
    setNotificacionExito(mensaje)
    setTimeout(() => {
      setNotificacionExito(null)
    }, 3500)
  }

  // Mover etapa vía Drag & Drop con actualización optimista inmediata
  const handleMoverEtapaDrop = async (caso: AsesoriaCasoPipeline, nuevaEtapa: string) => {
    if (caso.estado === nuevaEtapa) return

    if (!canChangeStage) {
      mostrarToast('No tienes permiso para mover etapas de casos quirúrgicos.')
      return
    }

    // Guardar estado previo para posible rollback
    const etapasPrevias = { ...etapas }

    // Actualización optimista inmediata en UI
    setEtapas((prev) => {
      const origen = (prev[caso.estado] || []).filter((c) => c.id !== caso.id)
      const casoActualizado: AsesoriaCasoPipeline = {
        ...caso,
        estado: nuevaEtapa,
        updated_at: new Date().toISOString()
      }
      const destino = [casoActualizado, ...(prev[nuevaEtapa] || [])]
      return {
        ...prev,
        [caso.estado]: origen,
        [nuevaEtapa]: destino
      }
    })

    try {
      setActualizandoCasoId(caso.id)
      let ok = false
      try {
        const res = await apiFetch(`/api/asesorias-quirurgicas/${caso.id}`, {
          method: 'PUT',
          body: JSON.stringify({ estado: nuevaEtapa })
        })
        if (res.ok) ok = true
      } catch (backendErr) {
        console.warn('Backend API no disponible al mover etapa, usando Supabase directo:', backendErr)
      }

      if (!ok) {
        const { error: sbErr } = await supabase
          .from('asesorias_quirurgicas')
          .update({ estado: nuevaEtapa, updated_at: new Date().toISOString() })
          .eq('id', caso.id)
        if (sbErr) throw sbErr
      }
      
      const colDestino = ETAPAS_COLUMNAS_ACTIVAS.find((c) => c.id === nuevaEtapa)
      mostrarToast(`Caso movido a ${colDestino ? colDestino.titulo : nuevaEtapa}.`)
    } catch (err) {
      console.error('Error al mover de etapa por drag and drop:', err)
      setEtapas(etapasPrevias)
      setError('No se pudo actualizar la etapa del caso.')
    } finally {
      setActualizandoCasoId(null)
    }
  }

  // Lista única de cirujanos, obras sociales y prácticas vigentes para los filtros
  const { listaCirujanos, listaObrasSociales, listaPracticas } = useMemo(() => {
    const cirujanosSet = new Set<string>()
    const obrasSet = new Set<string>()
    const practicasMap = new Map<string, number>()

    Object.entries(etapas).forEach(([etapaKey, lista]) => {
      lista.forEach((c) => {
        if (c.medico_cirujano_nombre?.trim()) {
          cirujanosSet.add(c.medico_cirujano_nombre.trim())
        }
        const os = c.cobertura_obra_social || c.pacientes?.obra_social
        if (os?.trim()) {
          obrasSet.add(os.trim())
        }
        if (c.practica_nombre?.trim()) {
          const pr = c.practica_nombre.trim()
          practicasMap.set(pr, (practicasMap.get(pr) || 0) + 1)
        }
      })
    })

    return {
      listaCirujanos: Array.from(cirujanosSet).sort(),
      listaObrasSociales: Array.from(obrasSet).sort(),
      listaPracticas: Array.from(practicasMap.entries())
        .sort((a, b) => a[0].localeCompare(b[0]))
        .map(([nombre, count]) => ({ nombre, count }))
    }
  }, [etapas])

  // Indicador y conteo de filtros activos con restablecimiento
  const conteoFiltrosActivos = useMemo(() => {
    let c = 0
    if (filtroTexto !== '') c++
    if (filtroCirujano !== 'todos') c++
    if (filtroObraSocial !== 'todos') c++
    if (filtroPractica !== 'todas') c++
    if (filtroFechaTipo !== 'todas') c++
    if (filtroRecordatorio !== 'todos') c++
    if (filtroSeguimiento !== 'todos') c++
    if (soloAlertas) c++
    if (fechaDesde !== '' || fechaHasta !== '') c++
    return c
  }, [
    filtroTexto,
    filtroCirujano,
    filtroObraSocial,
    filtroPractica,
    filtroFechaTipo,
    filtroRecordatorio,
    filtroSeguimiento,
    soloAlertas,
    fechaDesde,
    fechaHasta
  ])

  const hayFiltrosActivos = conteoFiltrosActivos > 0

  const handleLimpiarFiltros = () => {
    limpiarFiltros()
  }

  // Cambiar etapa directamente desde el Kanban o abrir modal de cierre si es operado/cancelado
  const handleSeleccionarEtapa = async (caso: AsesoriaCasoPipeline, nuevaEtapa: string) => {
    if (nuevaEtapa === 'operado' || nuevaEtapa === 'cancelado') {
      setCasoParaCierre(caso)
      setTipoCierreParaModal(nuevaEtapa)
      setModalCierreOpen(true)
      return
    }

    try {
      setActualizandoCasoId(caso.id)
      let ok = false
      try {
        const res = await apiFetch(`/api/asesorias-quirurgicas/${caso.id}`, {
          method: 'PUT',
          body: JSON.stringify({ estado: nuevaEtapa })
        })
        if (res.ok) ok = true
      } catch (backendErr) {
        console.warn('Backend API no disponible al cambiar etapa, usando Supabase directo:', backendErr)
      }

      if (!ok) {
        const { error: sbErr } = await supabase
          .from('asesorias_quirurgicas')
          .update({ estado: nuevaEtapa, updated_at: new Date().toISOString() })
          .eq('id', caso.id)
        if (sbErr) throw sbErr
      }

      mostrarToast(`Etapa actualizada a ${nuevaEtapa.replace('_', ' ')}.`)
      await fetchPipeline()
    } catch (err) {
      console.error('Error al mover de etapa:', err)
      setError('No se pudo actualizar la etapa.')
    } finally {
      setActualizandoCasoId(null)
    }
  }

  // Acción rápida: Marcar como contactado hoy (resetea SLA)
  const handleMarcarContactadoHoy = async (caso: AsesoriaCasoPipeline) => {
    try {
      setActualizandoCasoId(caso.id)
      const nowIso = new Date().toISOString()
      let ok = false
      try {
        const res = await apiFetch(`/api/asesorias-quirurgicas/${caso.id}`, {
          method: 'PUT',
          body: JSON.stringify({ ultimo_contacto_at: nowIso })
        })
        if (res.ok) ok = true
      } catch (backendErr) {
        console.warn('Backend API no disponible al marcar contacto, usando Supabase directo:', backendErr)
      }

      if (!ok) {
        const { error: sbErr } = await supabase
          .from('asesorias_quirurgicas')
          .update({ ultimo_contacto_at: nowIso, updated_at: nowIso })
          .eq('id', caso.id)
        if (sbErr) throw sbErr
      }

      mostrarToast(`Contacto registrado hoy para ${caso.pacientes?.nombre || 'el paciente'}.`)
      await fetchPipeline()
    } catch (err) {
      console.error('Error al registrar contacto:', err)
    } finally {
      setActualizandoCasoId(null)
    }
  }

  // Acción rápida: Abrir modal WhatsApp
  const handleAbrirWhatsApp = (caso: AsesoriaCasoPipeline) => {
    setCasoParaWhatsApp(caso)
    setModalWhatsAppOpen(true)
  }

  // Acción rápida oficial: Recordatorio Prequirúrgico Meta UTILITY
  const handleAbrirRecordatorioQx = (caso: AsesoriaCasoPipeline) => {
    setCasoParaRecordatorio(caso)
    setModalRecordatorioOpen(true)
  }

  // Acción rápida: Consentimiento Informado (WhatsApp / Digital)
  const handleAbrirConsentimientoQx = (caso: AsesoriaCasoPipeline) => {
    setCasoParaConsentimiento(caso)
    setModalConsentimientoOpen(true)
  }

  // Acción rápida oficial: Indicaciones Médicas Quirúrgicas (Geclisa + WhatsApp)
  const handleAbrirIndicacionesQx = (caso: AsesoriaCasoPipeline) => {
    setCasoParaIndicaciones(caso)
    setModalIndicacionesOpen(true)
  }

  // Filtrado de casos por etapa
  const matchFiltrosGenerales = (caso: AsesoriaCasoPipeline, q: string) => {
    const pacNombre = (caso.pacientes?.nombre || '').toLowerCase()
    const pacDni = (caso.pacientes?.dni || '').toLowerCase()
    const cirugia = (caso.practica_nombre || '').toLowerCase()
    const cirujano = (caso.medico_cirujano_nombre || '').toLowerCase()
    const motivo = (caso.motivo_cancelacion || '').toLowerCase()
    const os = (caso.cobertura_obra_social || caso.pacientes?.obra_social || '').toLowerCase()
    const codigo = (caso.codigo_caso || '').toLowerCase()

    const matchTexto =
      !q ||
      codigo.includes(q) ||
      pacNombre.includes(q) ||
      pacDni.includes(q) ||
      cirugia.includes(q) ||
      cirujano.includes(q) ||
      motivo.includes(q)

    const matchCirujano =
      filtroCirujano === 'todos' ||
      (caso.medico_cirujano_nombre || '').trim() === filtroCirujano

    const matchObraSocial =
      filtroObraSocial === 'todos' ||
      os.trim().toLowerCase() === filtroObraSocial.toLowerCase()

    const matchPractica =
      filtroPractica === 'todas' ||
      (caso.practica_nombre || '').trim().toLowerCase() === filtroPractica.toLowerCase()

    // Lógica de fechas (fecha_definitiva_cirugia o fecha_probable_cirugia)
    let matchFecha = true
    const fechaCirugia = caso.fecha_definitiva_cirugia || caso.fecha_probable_cirugia

    if (filtroFechaTipo !== 'todas') {
      const hoy = new Date()
      const hoyStr = hoy.toISOString().slice(0, 10) // YYYY-MM-DD

      if (filtroFechaTipo === 'sin_fecha') {
        matchFecha = !fechaCirugia
      } else if (!fechaCirugia) {
        matchFecha = false
      } else {
        const fechaCasoStr = fechaCirugia.slice(0, 10)

        if (filtroFechaTipo === 'vencidas') {
          matchFecha = fechaCasoStr < hoyStr
        } else if (filtroFechaTipo === '7dias') {
          const d7 = new Date(hoy)
          d7.setDate(d7.getDate() + 7)
          const d7Str = d7.toISOString().slice(0, 10)
          matchFecha = fechaCasoStr >= hoyStr && fechaCasoStr <= d7Str
        } else if (filtroFechaTipo === '30dias') {
          const d30 = new Date(hoy)
          d30.setDate(d30.getDate() + 30)
          const d30Str = d30.toISOString().slice(0, 10)
          matchFecha = fechaCasoStr >= hoyStr && fechaCasoStr <= d30Str
        } else if (filtroFechaTipo === 'personalizado') {
          if (fechaDesde && fechaCasoStr < fechaDesde) {
            matchFecha = false
          }
          if (fechaHasta && fechaCasoStr > fechaHasta) {
            matchFecha = false
          }
        }
      }
    }

    // Filtro por Estado de Recordatorio Quirúrgico
    let matchRecordatorio = true
    if (filtroRecordatorio !== 'todos') {
      const recEstado = caso.recordatorio_qx?.estado || (
        caso.turno_quirofano_info?.checks_adicionales?.recordatorio_estado ||
        (caso.turno_quirofano_info?.checks_adicionales?.recordatorio_enviado ? 'enviado' : 'no_enviado')
      )
      if (filtroRecordatorio === 'confirmados') {
        matchRecordatorio = recEstado === 'confirmado'
      } else if (filtroRecordatorio === 'enviados') {
        matchRecordatorio = recEstado === 'enviado'
      } else if (filtroRecordatorio === 'con_consulta') {
        matchRecordatorio = recEstado === 'con_consulta'
      } else if (filtroRecordatorio === 'sin_enviar') {
        matchRecordatorio = recEstado === 'no_enviado' || !recEstado
      }
    }

    // Filtro por Seguimiento Automatizado y Snooze
    let matchSeguimiento = true
    if (filtroSeguimiento !== 'todos') {
      const hoyStr = new Date().toISOString().slice(0, 10)
      const esSnooze = Boolean(caso.snooze_hasta && caso.snooze_hasta > hoyStr)
      const esReactivado = caso.seguimiento_estado_actual === 'reactivado' || Boolean(caso.snooze_hasta && caso.snooze_hasta <= hoyStr)

      if (filtroSeguimiento === 'activos') {
        matchSeguimiento = !esSnooze
      } else if (filtroSeguimiento === 'snooze') {
        matchSeguimiento = esSnooze
      } else if (filtroSeguimiento === 'reactivados') {
        matchSeguimiento = esReactivado
      }
    }

    return matchTexto && matchCirujano && matchObraSocial && matchPractica && matchFecha && matchRecordatorio && matchSeguimiento
  }

  // Casos activos filtrados por columna
  const etapasActivasFiltradas = useMemo(() => {
    const q = filtroTexto.toLowerCase().trim()
    const res: Record<string, AsesoriaCasoPipeline[]> = {}

    const hoyStr = new Date().toISOString().slice(0, 10)

    ETAPAS_COLUMNAS_ACTIVAS.forEach((col) => {
      res[col.id] = (etapas[col.id] || []).filter((caso) => {
        const matchGen = matchFiltrosGenerales(caso, q)
        const matchAlerta = !soloAlertas || caso.es_critico || caso.es_alerta
        const tieneRecontactoPendiente = (
          (Boolean(caso.proxima_accion_fecha) && caso.proxima_accion_fecha! <= hoyStr) ||
          (caso.estado === 'en_analisis' && (!caso.proxima_accion_fecha || caso.proxima_accion_fecha <= hoyStr))
        )
        const matchRecontacto = !filtroSoloRecontactos || tieneRecontactoPendiente

        return matchGen && matchAlerta && matchRecontacto
      })
    })

    return res
  }, [
    etapas,
    filtroTexto,
    filtroCirujano,
    filtroObraSocial,
    filtroPractica,
    filtroFechaTipo,
    filtroRecordatorio,
    filtroSeguimiento,
    fechaDesde,
    fechaHasta,
    soloAlertas,
    filtroSoloRecontactos
  ])

  // Casos cerrados (Operados y Cancelados)
  const casosCerradosFiltrados = useMemo(() => {
    const q = filtroTexto.toLowerCase().trim()
    const operados = etapas['operado'] || []
    const cancelados = etapas['cancelado'] || []
    let lista: AsesoriaCasoPipeline[] = []

    if (subfiltroCerrados === 'todos') {
      lista = [...operados, ...cancelados]
    } else if (subfiltroCerrados === 'operado') {
      lista = operados
    } else {
      lista = cancelados
    }

    return lista.filter((caso) => matchFiltrosGenerales(caso, q))
  }, [
    etapas,
    filtroTexto,
    filtroCirujano,
    filtroObraSocial,
    filtroPractica,
    filtroFechaTipo,
    fechaDesde,
    fechaHasta,
    subfiltroCerrados
  ])

  // Totales de casos visibles en pantalla (para sincronizar indicadores y badges de forma dinámica)
  const totalCasosActivosVisibles = useMemo(() => {
    return Object.values(etapasActivasFiltradas).reduce((acc, list) => acc + list.length, 0)
  }, [etapasActivasFiltradas])

  const totalCasosCerradosVisibles = useMemo(() => {
    return casosCerradosFiltrados.length
  }, [casosCerradosFiltrados])

  return (
    <div className="w-full max-w-none px-4 md:px-6 py-3 space-y-3 min-w-0 pb-12 animate-fade-in">
      
      {/* Toast de Éxito */}
      {notificacionExito && (
        <div className="fixed bottom-6 right-6 z-50 flex items-center gap-2 px-4 py-2.5 rounded-xl bg-emerald-950 border border-emerald-500/50 text-emerald-300 text-xs font-semibold shadow-xl backdrop-blur animate-in fade-in slide-in-from-bottom-2">
          <CheckCircle2 size={16} className="text-emerald-400 shrink-0" />
          <span>{notificacionExito}</span>
        </div>
      )}

      {/* ==================================================================== */}
      {/* 1. BARRA SUPERIOR UNIFICADA (ZERO-SCROLL: HEADER + TABS + METRICAS) */}
      {/* ==================================================================== */}
      <div className="flex flex-col xl:flex-row xl:items-center justify-between gap-2.5 p-3 rounded-2xl bg-neutral-900/90 border border-[var(--border)] shadow-sm">
        
        {/* Lado Izquierdo: Título y Selector de Vistas Segmented */}
        <div className="flex items-center flex-wrap gap-3">
          <div className="flex items-center gap-2.5">
            <div className="w-8 h-8 rounded-xl bg-blue-600/10 text-blue-400 border border-blue-500/20 flex items-center justify-center shadow-inner">
              <TrendingUp size={16} />
            </div>
            <div>
              <h1 className="text-sm font-black text-white tracking-tight flex items-center gap-1.5 flex-wrap">
                Pipeline Quirúrgico
                <span className="text-[10px] font-mono font-bold px-1.5 py-0.2 rounded-full bg-blue-950 text-blue-300 border border-blue-800/40">
                  En Vivo
                </span>
                {!seguimientoAutoGlobal && (
                  <span className="text-[10px] font-bold px-2 py-0.5 rounded-full bg-amber-950/80 text-amber-300 border border-amber-600/50 flex items-center gap-1" title="El motor de seguimiento automático está pausado globalmente desde Ajustes">
                    <span className="w-1.5 h-1.5 rounded-full bg-amber-400 animate-pulse" />
                    <span>Automatismo Pausado en Ajustes</span>
                  </span>
                )}
              </h1>
            </div>
          </div>

          {/* Selector segmented de vista */}
          <div className="flex items-center bg-neutral-950 p-1 rounded-xl border border-[var(--border)]">
            <button
              type="button"
              onClick={() => setVistaActual('activos')}
              className={`px-3 py-1 rounded-lg text-xs font-bold transition-all flex items-center gap-1.5 ${
                vistaActual === 'activos'
                  ? 'bg-blue-600 text-white shadow-sm'
                  : 'text-gray-400 hover:text-gray-200'
              }`}
            >
              <Layers size={13} />
              <span>Tablero Activo</span>
              <span className={`text-[10px] font-mono font-bold px-1.5 py-0.2 rounded-full ${
                vistaActual === 'activos' ? 'bg-blue-900 text-blue-100' : 'bg-neutral-800 text-gray-400'
              }`}>
                {totalCasosActivosVisibles === (metricas?.casos_activos ?? 0)
                  ? (metricas?.casos_activos ?? 0)
                  : `${totalCasosActivosVisibles} / ${metricas?.casos_activos ?? 0}`}
              </span>
            </button>

            <button
              type="button"
              onClick={() => setVistaActual('cerrados')}
              className={`px-3 py-1 rounded-lg text-xs font-bold transition-all flex items-center gap-1.5 ${
                vistaActual === 'cerrados'
                  ? 'bg-neutral-800 text-white shadow-sm border border-[var(--border)]'
                  : 'text-gray-400 hover:text-gray-200'
              }`}
            >
              <Archive size={13} />
              <span>Historial Cerrados</span>
              <span className={`text-[10px] font-mono font-bold px-1.5 py-0.2 rounded-full ${
                vistaActual === 'cerrados' ? 'bg-neutral-700 text-gray-200' : 'bg-neutral-800 text-gray-400'
              }`}>
                {(() => {
                  const totalCerrados = (metricas?.casos_operados ?? 0) + (metricas?.casos_cancelados ?? 0)
                  return totalCasosCerradosVisibles === totalCerrados
                    ? totalCerrados
                    : `${totalCasosCerradosVisibles} / ${totalCerrados}`
                })()}
              </span>
            </button>
          </div>

          {/* Selector de Modo: Vista Vertical Asistida vs Tablero Kanban */}
          {vistaActual === 'activos' && (
            <div className="flex items-center bg-neutral-950 p-1 rounded-xl border border-[var(--border)]">
              <button
                type="button"
                onClick={() => handleCambiarModoVisualizacion('vertical')}
                className={`px-2.5 py-1 rounded-lg text-xs font-bold transition-all flex items-center gap-1.5 ${
                  modoVisualizacion === 'vertical'
                    ? 'bg-blue-600 text-white shadow-sm'
                    : 'text-gray-400 hover:text-gray-200'
                }`}
                title="Vista Vertical Asistida: flujo continuo con datos clínicos completos sin truncar"
              >
                <AlignJustify size={13} />
                <span>Vista Vertical</span>
              </button>
              <button
                type="button"
                onClick={() => handleCambiarModoVisualizacion('kanban')}
                className={`px-2.5 py-1 rounded-lg text-xs font-bold transition-all flex items-center gap-1.5 ${
                  modoVisualizacion === 'kanban'
                    ? 'bg-blue-600 text-white shadow-sm'
                    : 'text-gray-400 hover:text-gray-200'
                }`}
                title="Tablero Kanban Horizontal: columnas compactas para arrastrar y soltar"
              >
                <Columns3 size={13} />
                <span>Tablero Kanban</span>
              </button>
            </div>
          )}
        </div>

        {/* Centro: Métricas Clave en Pastillas Compactas */}
        {metricas && (
          <div className="flex items-center flex-wrap gap-2 text-xs">
            {vistaActual === 'activos' ? (
              <>
                <div className="flex items-center gap-1.5 px-2.5 py-1 rounded-xl bg-neutral-950 border border-[var(--border)] text-gray-300">
                  <Stethoscope size={13} className="text-blue-400" />
                  <span className="text-[11px] text-gray-400">Activos:</span>
                  <strong className="text-white font-mono font-black">
                    {totalCasosActivosVisibles === (metricas.casos_activos ?? 0)
                      ? metricas.casos_activos
                      : `${totalCasosActivosVisibles} / ${metricas.casos_activos}`}
                  </strong>
                  {totalCasosActivosVisibles !== metricas.casos_activos && (
                    <span className="text-[10px] text-blue-400 font-medium">
                      (filtrados)
                    </span>
                  )}
                </div>

                <div className={`flex items-center gap-1.5 px-2.5 py-1 rounded-xl border text-[11px] ${
                  metricas.casos_en_alerta > 0
                    ? 'bg-red-950/40 border-red-500/50 text-red-300'
                    : 'bg-neutral-950 border-[var(--border)] text-gray-400'
                }`}>
                  <ShieldAlert size={13} className={metricas.casos_en_alerta > 0 ? 'text-red-400' : 'text-emerald-400'} />
                  <span>Alertas SLA:</span>
                  <strong className={`font-mono font-black ${metricas.casos_en_alerta > 0 ? 'text-red-300' : 'text-emerald-400'}`}>
                    {metricas.casos_en_alerta}
                  </strong>
                </div>

                {Boolean(metricas.casos_snooze) && (
                  <div className="flex items-center gap-1.5 px-2.5 py-1 rounded-xl bg-purple-950/40 border border-purple-500/30 text-purple-300 text-[11px]">
                    <PauseCircle size={13} className="text-purple-400" />
                    <span>Postergados (Snooze):</span>
                    <strong className="font-mono font-black">{metricas.casos_snooze}</strong>
                  </div>
                )}

                {Boolean(metricas.casos_reactivados_hoy) && (
                  <div className="flex items-center gap-1.5 px-2.5 py-1 rounded-xl bg-amber-950/40 border border-amber-500/30 text-amber-300 text-[11px]">
                    <Flame size={13} className="text-amber-400" />
                    <span>Reactivados:</span>
                    <strong className="font-mono font-black">{metricas.casos_reactivados_hoy}</strong>
                  </div>
                )}
              </>
            ) : (
              <>
                <div className="flex items-center gap-1.5 px-2.5 py-1 rounded-xl bg-emerald-950/30 border border-emerald-500/30 text-emerald-300 text-[11px]">
                  <Activity size={13} className="text-emerald-400" />
                  <span>Efectividad:</span>
                  <strong className="font-mono font-black">{metricas.tasa_conversion ?? 0}%</strong>
                </div>
                <div className="flex items-center gap-1.5 px-2.5 py-1 rounded-xl bg-neutral-950 border border-[var(--border)] text-gray-300 text-[11px]">
                  <CheckCircle2 size={13} className="text-teal-400" />
                  <span>Operados:</span>
                  <strong className="font-mono font-black text-white">{metricas.casos_operados ?? 0}</strong>
                </div>
                <div className="flex items-center gap-1.5 px-2.5 py-1 rounded-xl bg-neutral-950 border border-[var(--border)] text-gray-300 text-[11px]">
                  <XCircle size={13} className="text-red-400" />
                  <span>Cancelados:</span>
                  <strong className="font-mono font-black text-white">{metricas.casos_cancelados ?? 0}</strong>
                </div>
              </>
            )}
          </div>
        )}

        {/* Lado Derecho: Analítica de Pareto, Escaneo y Refrescar */}
        <div className="flex items-center gap-2 self-end xl:self-auto">
          <button
            type="button"
            onClick={() => setModalAnaliticaOpen(true)}
            className="px-2.5 py-1 rounded-xl bg-indigo-950/60 border border-indigo-500/40 hover:bg-indigo-900/60 text-[11px] font-bold text-indigo-200 transition-all flex items-center gap-1.5 shadow-xs"
            title="Ver Análisis de Causas Raíz y Diagrama de Pareto (80/20)"
          >
            <BarChart2 size={13} className="text-indigo-400" />
            <span>Pareto de Causas</span>
          </button>

          <button
            type="button"
            onClick={async () => {
              try {
                setEjecutandoSeguimientoAuto(true)
                const res = await apiFetch('/api/pipeline-quirurgico/ejecutar-seguimiento-auto', { method: 'POST' })
                if (res.ok) {
                  const data = await res.json()
                  if (data.success) {
                    setNotificacionExito(`Cadencias evaluadas: ${data.resultado?.enviados || 0} recontactos enviados.`)
                    setTimeout(() => setNotificacionExito(null), 4000)
                    fetchPipeline()
                  }
                }
              } catch (e: any) {
                console.error('Error ejecutando seguimiento auto:', e)
              } finally {
                setEjecutandoSeguimientoAuto(false)
              }
            }}
            disabled={ejecutandoSeguimientoAuto}
            className="px-2.5 py-1 rounded-xl border border-[var(--border)] hover:bg-neutral-800 text-[11px] font-bold text-gray-300 transition-all flex items-center gap-1.5"
            title="Ejecutar escaneo de cadencias de recontacto asistido por WhatsApp"
          >
            <RefreshCw size={12} className={ejecutandoSeguimientoAuto ? 'animate-spin text-amber-400' : 'text-blue-400'} />
            <span>{ejecutandoSeguimientoAuto ? 'Escaneando...' : 'Recontactar'}</span>
          </button>

          <Link
            href="/ajustes"
            className="px-2.5 py-1 rounded-xl border border-[var(--border)] hover:bg-neutral-800 text-[11px] font-bold text-gray-300 transition-all flex items-center gap-1.5"
          >
            <Stethoscope size={12} className="text-blue-400" />
            <span>SLA</span>
          </Link>

          <button
            type="button"
            onClick={fetchPipeline}
            disabled={cargando}
            className="p-1.5 rounded-xl border border-[var(--border)] hover:bg-neutral-800 text-gray-300 hover:text-white transition-all"
            title="Refrescar datos"
          >
            <RefreshCw size={13} className={cargando ? 'animate-spin text-blue-400' : ''} />
          </button>
        </div>
      </div>

      {/* ==================================================================== */}
      {/* 2. BARRA DE HERRAMIENTAS Y FILTROS COMPACTA (STICKY TOP-0 NIVEL 1) */}
      {/* ==================================================================== */}
      <div
        ref={filterBarRef}
        className="sticky top-0 z-30 -mx-4 md:-mx-6 px-4 md:px-6 py-2 bg-neutral-950/95 backdrop-blur-md border-b border-[var(--border)] shadow-md shadow-black/40"
      >
        <div className="p-2.5 rounded-2xl bg-neutral-900/80 border border-[var(--border)] space-y-2">
        <div className="flex items-center justify-between flex-wrap gap-2">
          
          {/* Buscador de Texto */}
          <div className="relative flex-1 min-w-[220px]">
            <Search size={13} className="absolute left-3 top-1/2 -translate-y-1/2 text-gray-400" />
            <input
              type="text"
              value={filtroTexto}
              onChange={(e) => setFiltroTexto(e.target.value)}
              placeholder="Buscar por paciente, DNI, cirugía, cirujano..."
              className="w-full pl-8 pr-7 py-1 text-xs bg-neutral-950 border border-[var(--border)] focus:border-blue-500 rounded-xl text-white placeholder-gray-500 focus:outline-none"
            />
            {filtroTexto && (
              <button
                type="button"
                onClick={() => setFiltroTexto('')}
                className="absolute right-2.5 top-1/2 -translate-y-1/2 text-gray-400 hover:text-white"
              >
                <X size={12} />
              </button>
            )}
          </div>

          {/* Filtro por Práctica / Cirugía */}
          <div className="flex items-center gap-1 min-w-[150px] max-w-[200px]">
            <Stethoscope size={12} className="text-blue-400 shrink-0" />
            <select
              value={filtroPractica}
              onChange={(e) => setFiltroPractica(e.target.value)}
              className="w-full text-xs bg-neutral-950 border border-[var(--border)] text-gray-300 rounded-xl px-2 py-1 focus:outline-none focus:border-blue-500 cursor-pointer truncate"
              title="Filtrar por tipo de práctica quirúrgica"
            >
              <option value="todas">Todas las Prácticas ({listaPracticas.reduce((a, b) => a + b.count, 0)})</option>
              {listaPracticas.map((p) => (
                <option key={p.nombre} value={p.nombre}>
                  {p.nombre} ({p.count})
                </option>
              ))}
            </select>
          </div>

          {/* Filtro por Cirujano */}
          <div className="flex items-center gap-1 min-w-[140px] max-w-[180px]">
            <User size={12} className="text-emerald-400 shrink-0" />
            <select
              value={filtroCirujano}
              onChange={(e) => setFiltroCirujano(e.target.value)}
              className="w-full text-xs bg-neutral-950 border border-[var(--border)] text-gray-300 rounded-xl px-2 py-1 focus:outline-none focus:border-blue-500 cursor-pointer truncate"
            >
              <option value="todos">Todos los Cirujanos</option>
              {listaCirujanos.map((cir) => (
                <option key={cir} value={cir}>
                  Dr/a. {cir}
                </option>
              ))}
            </select>
          </div>

          {/* Filtro por Obra Social */}
          <div className="flex items-center gap-1 min-w-[140px] max-w-[180px]">
            <Building2 size={12} className="text-purple-400 shrink-0" />
            <select
              value={filtroObraSocial}
              onChange={(e) => setFiltroObraSocial(e.target.value)}
              className="w-full text-xs bg-neutral-950 border border-[var(--border)] text-gray-300 rounded-xl px-2 py-1 focus:outline-none focus:border-blue-500 cursor-pointer truncate"
            >
              <option value="todos">Todas las Obras Sociales</option>
              {listaObrasSociales.map((os) => (
                <option key={os} value={os}>
                  {os}
                </option>
              ))}
            </select>
          </div>

          {/* Filtro por Fecha de Cirugía (Presets) */}
          <div className="flex items-center gap-1 min-w-[140px]">
            <Calendar size={12} className="text-amber-400 shrink-0" />
            <select
              value={filtroFechaTipo}
              onChange={(e) => setFiltroFechaTipo(e.target.value as any)}
              className="w-full text-xs bg-neutral-950 border border-[var(--border)] text-gray-300 rounded-xl px-2 py-1 focus:outline-none focus:border-blue-500 cursor-pointer"
              title="Filtrar por fecha de cirugía"
            >
              <option value="todas">Todas las Fechas</option>
              <option value="vencidas">⚠️ Vencidas (&lt; Hoy)</option>
              <option value="7dias">⏱️ Próximos 7 días</option>
              <option value="30dias">📅 Próximos 30 días</option>
              <option value="sin_fecha">❓ Sin fecha asignada</option>
              <option value="personalizado">🎯 Rango Personalizado...</option>
            </select>
          </div>

          {/* Filtro por Recordatorio Quirúrgico de WhatsApp */}
          <div className="flex items-center gap-1 min-w-[155px] max-w-[210px]">
            <BellRing size={12} className="text-indigo-400 shrink-0" />
            <select
              value={filtroRecordatorio}
              onChange={(e) => setFiltroRecordatorio(e.target.value as any)}
              className="w-full text-xs bg-neutral-950 border border-[var(--border)] text-gray-300 rounded-xl px-2 py-1 focus:outline-none focus:border-blue-500 cursor-pointer truncate font-medium"
              title="Filtrar por estado del recordatorio oficial enviado al paciente"
            >
              <option value="todos">Recordatorios: Todos</option>
              <option value="confirmados">✅ Confirmados por paciente</option>
              <option value="enviados">⏳ Enviados (esperando)</option>
              <option value="con_consulta">⚠️ Con consulta / atención</option>
              <option value="sin_enviar">🔔 Pendientes de envío</option>
            </select>
          </div>

          {/* Filtro Específico de Seguimiento y Snooze (Cadencias Asistidas) */}
          {vistaActual === 'activos' && (
            <div className="flex items-center gap-1 min-w-[170px] max-w-[240px]">
              <PauseCircle size={12} className="text-purple-400 shrink-0" />
              <select
                value={filtroSeguimiento}
                onChange={(e) => setFiltroSeguimiento(e.target.value as any)}
                className="w-full text-xs bg-neutral-950 border border-purple-500/30 text-purple-200 rounded-xl px-2 py-1 focus:outline-none focus:border-purple-500 cursor-pointer truncate font-medium"
                title="Filtrar casos según estado de seguimiento asistido y postergaciones"
              >
                <option value="todos">Todos los Estados ({metricas?.casos_activos ?? 0})</option>
                <option value="activos">🎯 En Gestión Inmediata ({Math.max(0, (metricas?.casos_activos ?? 0) - (metricas?.casos_snooze ?? 0))})</option>
                <option value="snooze">⏸️ Postergados / Snooze ({metricas?.casos_snooze ?? 0})</option>
                <option value="reactivados">🔥 Reactivados / Atención ({metricas?.casos_reactivados_hoy ?? 0})</option>
              </select>
            </div>
          )}

          {/* En vista Activa: Toggle Alertas SLA */}
          {vistaActual === 'activos' && (
            <>
              <button
                type="button"
                onClick={() => setFiltroSoloRecontactos(!filtroSoloRecontactos)}
                className={`px-2.5 py-1 rounded-xl text-xs font-bold transition-all flex items-center gap-1.5 border shrink-0 ${
                  filtroSoloRecontactos
                    ? 'bg-amber-950 text-amber-300 border-amber-500/60 shadow-sm ring-1 ring-amber-500/30'
                    : 'bg-neutral-950 text-gray-400 border-[var(--border)] hover:text-white'
                }`}
                title="Filtrar casos con fecha de recontacto para hoy o vencidos en análisis"
              >
                <Flame size={12} className={filtroSoloRecontactos ? 'text-amber-400' : 'text-amber-400/80'} />
                <span>Recontactos Hoy</span>
                {metricasRecontactos && metricasRecontactos.total_pendientes > 0 && (
                  <span className={`text-[10px] font-mono font-black px-1.5 py-0.2 rounded-full ${
                    filtroSoloRecontactos ? 'bg-amber-900 text-amber-100' : 'bg-neutral-800 text-amber-400'
                  }`}>
                    {metricasRecontactos.total_pendientes}
                  </span>
                )}
              </button>

              <button
                type="button"
                onClick={() => setSoloAlertas(!soloAlertas)}
                className={`px-2.5 py-1 rounded-xl text-xs font-bold transition-all flex items-center gap-1 border shrink-0 ${
                  soloAlertas
                    ? 'bg-red-950 text-red-300 border-red-500/50 shadow-sm'
                    : 'bg-neutral-950 text-gray-400 border-[var(--border)] hover:text-white'
                }`}
              >
                <Clock size={12} className={soloAlertas ? 'text-red-400' : 'text-gray-400'} />
                <span>Solo Alertas SLA</span>
              </button>
            </>
          )}

          {/* En vista Cerrados: Sub-filtro Operado vs Cancelado */}
          {vistaActual === 'cerrados' && (
            <div className="flex items-center gap-1 bg-neutral-950 p-0.5 rounded-xl border border-[var(--border)] text-xs">
              <button
                type="button"
                onClick={() => setSubfiltroCerrados('todos')}
                className={`px-2 py-0.5 rounded-lg font-bold transition-all ${
                  subfiltroCerrados === 'todos' ? 'bg-neutral-800 text-white' : 'text-gray-400 hover:text-gray-200'
                }`}
              >
                Todos
              </button>
              <button
                type="button"
                onClick={() => setSubfiltroCerrados('operado')}
                className={`px-2 py-0.5 rounded-lg font-bold transition-all flex items-center gap-1 ${
                  subfiltroCerrados === 'operado' ? 'bg-teal-950 text-teal-300 border border-teal-500/30' : 'text-gray-400 hover:text-gray-200'
                }`}
              >
                <CheckCircle2 size={11} className="text-teal-400" />
                Operados
              </button>
              <button
                type="button"
                onClick={() => setSubfiltroCerrados('cancelado')}
                className={`px-2 py-0.5 rounded-lg font-bold transition-all flex items-center gap-1 ${
                  subfiltroCerrados === 'cancelado' ? 'bg-red-950 text-red-300 border border-red-500/30' : 'text-gray-400 hover:text-gray-200'
                }`}
              >
                <XCircle size={11} className="text-red-400" />
                Cancelados
              </button>
            </div>
          )}

          {/* Badge interactivo y Botón Limpiar Filtros */}
          {hayFiltrosActivos && (
            <div className="flex items-center gap-1.5 shrink-0 animate-in fade-in duration-200">
              <span className="text-[11px] px-2 py-0.5 rounded-full bg-blue-950/70 border border-blue-500/30 text-blue-300 font-medium">
                {conteoFiltrosActivos} filtro{conteoFiltrosActivos > 1 ? 's' : ''} activo{conteoFiltrosActivos > 1 ? 's' : ''}
              </span>
              <button
                type="button"
                onClick={handleLimpiarFiltros}
                className="px-2 py-1 rounded-xl bg-neutral-800 hover:bg-neutral-700 text-gray-300 hover:text-white border border-[var(--border)] text-xs font-semibold flex items-center gap-1 transition-all"
                title="Restablecer todos los filtros al estado predeterminado"
              >
                <RotateCcw size={11} className="text-blue-400" />
                <span>Limpiar</span>
              </button>
            </div>
          )}

          {/* Controles Rápidos de Acordeones (Sticky Opción A) */}
          {vistaActual === 'activos' && modoVisualizacion === 'vertical' && (
            <div className="flex items-center gap-1.5 pl-2 border-l border-[var(--border)]/70 shrink-0">
              <button
                type="button"
                onClick={() => expandirTodasEtapas(ETAPAS_COLUMNAS_ACTIVAS.map((c) => c.id))}
                className="px-2.5 py-1 rounded-xl bg-neutral-950 hover:bg-neutral-800 text-gray-300 hover:text-white border border-[var(--border)] text-xs font-semibold flex items-center gap-1.5 transition-all shadow-xs cursor-pointer"
                title="Desplegar todas las etapas del pipeline"
              >
                <ChevronsUpDown size={12} className="text-blue-400" />
                <span className="hidden sm:inline">Expandir todas</span>
              </button>
              <button
                type="button"
                onClick={colapsarTodasEtapas}
                className="px-2.5 py-1 rounded-xl bg-neutral-950 hover:bg-neutral-800 text-gray-300 hover:text-white border border-[var(--border)] text-xs font-semibold flex items-center gap-1.5 transition-all shadow-xs cursor-pointer"
                title="Contraer todas las etapas para vista compacta"
              >
                <FoldVertical size={12} className="text-gray-400" />
                <span className="hidden sm:inline">Colapsar todas</span>
              </button>
            </div>
          )}

        </div>

        {/* Fila 2: Selector de Rango de Fechas Personalizado (si está activo) */}
        {filtroFechaTipo === 'personalizado' && (
          <div className="pt-2 border-t border-[var(--border)]/60 flex items-center flex-wrap gap-3 text-xs animate-in fade-in slide-in-from-top-1">
            <span className="font-bold text-gray-400 flex items-center gap-1.5">
              <CalendarDays size={13} className="text-amber-400" />
              Rango de Fecha de Cirugía:
            </span>
            <div className="flex items-center gap-2">
              <label className="text-[11px] text-gray-400">Desde:</label>
              <input
                type="date"
                value={fechaDesde}
                onChange={(e) => setFechaDesde(e.target.value)}
                className="bg-neutral-950 border border-[var(--border)] rounded-lg px-2.5 py-0.5 text-white text-xs focus:outline-none focus:border-blue-500"
              />
            </div>
            <div className="flex items-center gap-2">
              <label className="text-[11px] text-gray-400">Hasta:</label>
              <input
                type="date"
                value={fechaHasta}
                onChange={(e) => setFechaHasta(e.target.value)}
                className="bg-neutral-950 border border-[var(--border)] rounded-lg px-2.5 py-0.5 text-white text-xs focus:outline-none focus:border-blue-500"
              />
            </div>
            {(fechaDesde || fechaHasta) && (
              <button
                type="button"
                onClick={() => {
                  setFechaDesde('')
                  setFechaHasta('')
                }}
                className="text-[11px] text-gray-400 hover:text-red-300 underline transition-colors"
              >
                Borrar fechas
              </button>
            )}
          </div>
        )}

        </div>
      </div>

      {/* Aviso informativo contextual cuando hay casos postergados ocultos por filtro 'activos' */}
      {vistaActual === 'activos' && filtroSeguimiento === 'activos' && (metricas?.casos_snooze ?? 0) > 0 && (
        <div className="flex items-center justify-between gap-3 px-3.5 py-2 rounded-xl bg-purple-950/30 border border-purple-500/30 text-purple-200 text-xs animate-in fade-in">
          <div className="flex items-center gap-2">
            <PauseCircle size={14} className="text-purple-400 shrink-0" />
            <span>
              Mostrando <strong>{totalCasosActivosVisibles} cirugías en gestión inmediata</strong>. Hay <strong>{metricas?.casos_snooze} pacientes postergados (snooze)</strong> temporalmente fuera del tablero.
            </span>
          </div>
          <button
            type="button"
            onClick={() => setFiltroSeguimiento('todos')}
            className="text-[11px] font-bold text-purple-300 hover:text-white underline underline-offset-2 shrink-0 transition-colors"
          >
            Ver todos los {metricas?.casos_activos} activos
          </button>
        </div>
      )}

      {/* ==================================================================== */}
      {/* 5A. TABLERO KANBAN DE ETAPAS ABIERTAS / ACTIVAS (5 COLUMNAS FULL-WIDTH) */}
      {/* ==================================================================== */}
      {vistaActual === 'activos' && modoVisualizacion === 'vertical' && (
        <VistaVerticalPipeline
          columnasEtapas={ETAPAS_COLUMNAS_ACTIVAS}
          etapasActivasFiltradas={etapasActivasFiltradas}
          stickyOffset={filterBarHeight}
          onCambiarEtapa={handleSeleccionarEtapa}
          onAbrirWhatsApp={handleAbrirWhatsApp}
          onAbrirRecordatorioQx={handleAbrirRecordatorioQx}
          onAbrirConsentimientoQx={handleAbrirConsentimientoQx}
          onAbrirIndicacionesQx={handleAbrirIndicacionesQx}
          onAbrirQuickRecontacto={(caso) => {
            setCasoParaQuickRecontacto(caso)
            setModalQuickRecontactoOpen(true)
          }}
          onMarcarContactadoHoy={handleMarcarContactadoHoy}
          actualizandoCasoId={actualizandoCasoId}
          canChangeStage={canChangeStage}
          etapasColapsadas={etapasColapsadas}
          onToggleColapso={toggleColapsoEtapa}
          onExpandirTodas={() => expandirTodasEtapas(ETAPAS_COLUMNAS_ACTIVAS.map((c) => c.id))}
          onColapsarTodas={colapsarTodasEtapas}
        />
      )}

      {vistaActual === 'activos' && modoVisualizacion === 'kanban' && (
        <div className="w-full overflow-x-auto pb-4">
          <div className="grid grid-cols-5 gap-3.5 min-w-[1300px] 2xl:min-w-0 items-start">
            {ETAPAS_COLUMNAS_ACTIVAS.map((col) => {
              const casosColumna = etapasActivasFiltradas[col.id] || []

              return (
                <div
                  key={col.id}
                  onDragOver={(e) => {
                    e.preventDefault()
                    e.dataTransfer.dropEffect = 'move'
                  }}
                  onDragEnter={() => {
                    if (draggedCaso && draggedCaso.estado !== col.id) {
                      setDragOverColumnaId(col.id)
                    }
                  }}
                  onDragLeave={(e) => {
                    if (!e.currentTarget.contains(e.relatedTarget as Node)) {
                      setDragOverColumnaId(null)
                    }
                  }}
                  onDrop={(e) => {
                    e.preventDefault()
                    setDragOverColumnaId(null)
                    if (draggedCaso) {
                      handleMoverEtapaDrop(draggedCaso, col.id)
                    }
                  }}
                  className={`flex flex-col rounded-2xl p-3 min-h-[520px] space-y-3 transition-all duration-200 ${
                    dragOverColumnaId === col.id
                      ? 'ring-2 ring-blue-500/80 bg-blue-950/25 border-blue-500/60 shadow-lg shadow-blue-950/40'
                      : 'bg-neutral-900/60 border border-[var(--border)]'
                  }`}
                >
                  {/* Header de la Columna */}
                  <div className={`p-2.5 rounded-xl border ${col.colorHeader} space-y-1`}>
                    <div className="flex items-center justify-between">
                      <div className="flex items-center gap-1.5">
                        <span className={`w-2 h-2 rounded-full ${col.colorDot}`} />
                        <h3 className="text-xs font-bold">{col.titulo}</h3>
                      </div>
                      <span className="text-xs font-mono font-black px-2 py-0.5 rounded-full bg-black/40">
                        {casosColumna.length}
                      </span>
                    </div>
                    <div className="flex items-center justify-between text-[10px] opacity-80 pt-0.5">
                      <span className="truncate">{col.subtitulo}</span>
                    </div>
                  </div>

                  {/* Lista de Tarjetas */}
                  <div className="space-y-2.5 flex-1 overflow-y-auto pr-0.5">
                    {casosColumna.length === 0 ? (
                      <div className={`p-6 text-center text-xs border border-dashed rounded-xl transition-all ${
                        dragOverColumnaId === col.id
                          ? 'border-blue-400/60 text-blue-300 bg-blue-950/30'
                          : 'border-[var(--border)] text-gray-500'
                      }`}>
                        {dragOverColumnaId === col.id ? 'Soltar aquí para mover' : 'Sin cirugías en esta etapa'}
                      </div>
                    ) : (
                      casosColumna.map((caso) => {
                        const pac = caso.pacientes
                        const isCritico = caso.es_critico
                        const isAlerta = caso.es_alerta
                        const os = caso.cobertura_obra_social || pac?.obra_social

                        return (
                          <div
                            key={caso.id}
                            draggable={canChangeStage}
                            onDragStart={(e) => {
                              if (!canChangeStage) {
                                e.preventDefault()
                                return
                              }
                              setDraggedCaso(caso)
                              e.dataTransfer.setData('text/plain', caso.id)
                              e.dataTransfer.effectAllowed = 'move'
                            }}
                            onDragEnd={() => {
                              setDraggedCaso(null)
                              setDragOverColumnaId(null)
                            }}
                            className={`p-3.5 rounded-xl border transition-all space-y-2 bg-neutral-950/80 hover:bg-neutral-950 group relative cursor-grab active:cursor-grabbing select-none ${
                              draggedCaso?.id === caso.id
                                ? 'opacity-40 scale-95 ring-2 ring-blue-500/80 border-blue-500'
                                : isCritico
                                ? 'border-red-500/50 shadow-sm shadow-red-950/20 hover:border-red-400'
                                : isAlerta
                                ? 'border-amber-500/40 hover:border-amber-400'
                                : 'border-[var(--border)] hover:border-blue-500/50 hover:shadow-md'
                            }`}
                          >
                            {/* Cabecera de la Tarjeta */}
                            <div className="flex items-center justify-between gap-1">
                              <div className="flex items-center gap-1.5">
                                <span className="text-[10px] font-mono font-black px-1.5 py-0.5 rounded bg-blue-950/90 text-blue-300 border border-blue-500/40">
                                  {caso.codigo_caso || 'QX-26-0001'}
                                </span>
                                {caso.ojo && (
                                  <span className="text-[9px] font-mono font-bold px-1.5 py-0.5 rounded bg-neutral-800 text-gray-300 border border-[var(--border)]">
                                    {caso.ojo === 'AO' ? 'AO (Bilateral)' : caso.ojo}
                                  </span>
                                )}
                              </div>

                              {/* Chip SLA */}
                              {caso.dias_sin_contacto !== undefined && (
                                <span
                                  className={`text-[9px] font-mono font-bold px-1.5 py-0.5 rounded border shrink-0 flex items-center gap-1 ${
                                    isCritico
                                      ? 'bg-red-950 text-red-300 border-red-500/60'
                                      : isAlerta
                                      ? 'bg-amber-950 text-amber-300 border-amber-500/50'
                                      : 'bg-neutral-900 text-gray-400 border-[var(--border)]'
                                  }`}
                                  title={`Último contacto: hace ${caso.dias_sin_contacto} días`}
                                >
                                  <Clock size={10} />
                                  {caso.dias_sin_contacto === 0 ? 'Hoy' : `${caso.dias_sin_contacto}d`}
                                </span>
                              )}
                            </div>

                            {/* Chip de Progreso Bilateral si aplica */}
                            {caso.checklist_prequirurgico?._progreso_bilateral?.es_bilateral && !caso.checklist_prequirurgico?._progreso_bilateral?.ambos_operados && (
                              <div className="pt-0.5">
                                {caso.checklist_prequirurgico._progreso_bilateral.od_operado && !caso.checklist_prequirurgico._progreso_bilateral.oi_operado && (
                                  <span className="text-[9px] font-bold px-2 py-0.5 rounded-md bg-amber-500/20 text-amber-300 border border-amber-500/40 flex items-center justify-center gap-1 w-full">
                                    <span>👁️ OD Operado • OI Programado</span>
                                  </span>
                                )}
                                {!caso.checklist_prequirurgico._progreso_bilateral.od_operado && caso.checklist_prequirurgico._progreso_bilateral.oi_operado && (
                                  <span className="text-[9px] font-bold px-2 py-0.5 rounded-md bg-amber-500/20 text-amber-300 border border-amber-500/40 flex items-center justify-center gap-1 w-full">
                                    <span>👁️ OI Operado • OD Programado</span>
                                  </span>
                                )}
                              </div>
                            )}

                            {/* Nombre del Paciente */}
                            <div className="flex items-center justify-between gap-1.5 pt-0.5">
                              <Link
                                href={`/pacientes?id=${caso.paciente_id}`}
                                className="text-xs font-bold text-white group-hover:text-blue-400 transition-colors flex items-center gap-1 truncate"
                                title="Ver expediente completo"
                              >
                                <span className="truncate">{pac?.nombre || 'Paciente'}</span>
                                <ExternalLink size={11} className="opacity-0 group-hover:opacity-100 shrink-0 text-blue-400" />
                              </Link>
                              {pac?.telefono && (
                                <span className="text-[10px] text-gray-500 font-mono shrink-0">
                                  {pac.telefono}
                                </span>
                              )}
                            </div>

                            {/* Detalle Quirúrgico y Médico */}
                            <div className="text-[11px] space-y-1">
                              <div className="flex items-center gap-1 text-gray-300 font-medium">
                                <Stethoscope size={12} className="text-blue-400 shrink-0" />
                                <span className="truncate font-medium">{caso.practica_nombre}</span>
                              </div>

                              <div className="flex items-center justify-between gap-2 text-gray-400 text-[10px]">
                                {caso.medico_cirujano_nombre ? (
                                  <span className="truncate flex items-center gap-1">
                                    <User size={11} className="text-emerald-400 shrink-0" />
                                    Dr/a. {caso.medico_cirujano_nombre}
                                  </span>
                                ) : <span />}
                                {os && (
                                  <span className="truncate flex items-center gap-1 shrink-0 max-w-[130px]" title={os}>
                                    <Building2 size={11} className="text-purple-400 shrink-0" />
                                    {os}
                                  </span>
                                )}
                              </div>

                              {(!caso.turnos_activos || caso.turnos_activos.length === 0) && (caso.fecha_definitiva_cirugia || caso.fecha_probable_cirugia) && (
                                <div className="flex items-center gap-1 text-gray-400 text-[10px] font-mono">
                                  <Calendar size={11} className="text-amber-400 shrink-0" />
                                  <span className="truncate">
                                    {caso.fecha_definitiva_cirugia
                                      ? `Definitiva: ${formatDateArg(caso.fecha_definitiva_cirugia)}`
                                      : `Probable: ${formatDateArg(caso.fecha_probable_cirugia)}`}
                                  </span>
                                </div>
                              )}
                              <PipelineTurnosYBadges
                                casoId={caso.id}
                                pacienteId={caso.paciente_id}
                                estado={caso.estado}
                                turnosActivos={caso.turnos_activos}
                                programacionBilateralEstado={caso.programacion_bilateral_estado}
                                ojosOperados={caso.ojos_operados}
                                presupuestoAprobado={caso.presupuesto_aprobado}
                                compact
                              />
                            </div>

                            {/* Próxima Acción Programada con Fecha y Semáforo */}
                            {Boolean(caso.proxima_accion_fecha || caso.proxima_accion_texto) && (() => {
                              let labelFecha = ''
                              let diasDiferencia: number | null = null
                              let esHoy = false
                              let esVencida = false

                              if (caso.proxima_accion_fecha) {
                                const partes = caso.proxima_accion_fecha.split('-')
                                if (partes.length === 3) {
                                  labelFecha = `${partes[2]}/${partes[1]}`
                                } else {
                                  labelFecha = caso.proxima_accion_fecha
                                }

                                const hoy = new Date()
                                hoy.setHours(0, 0, 0, 0)
                                const fechaObj = new Date(`${caso.proxima_accion_fecha}T00:00:00`)
                                if (!isNaN(fechaObj.getTime())) {
                                  const diffMs = fechaObj.getTime() - hoy.getTime()
                                  diasDiferencia = Math.round(diffMs / (1000 * 60 * 60 * 24))
                                  if (diasDiferencia === 0) esHoy = true
                                  else if (diasDiferencia < 0) esVencida = true
                                }
                              }

                              const colorClases = esVencida
                                ? 'bg-red-950/40 border-red-500/40 text-red-200'
                                : esHoy
                                ? 'bg-amber-950/50 border-amber-500/50 text-amber-200 ring-1 ring-amber-500/30'
                                : 'bg-blue-950/40 border-blue-500/30 text-blue-200'

                              const iconoColor = esVencida ? 'text-red-400' : esHoy ? 'text-amber-400' : 'text-blue-400'

                              return (
                                <div
                                  onClick={() => {
                                    setCasoParaQuickRecontacto(caso)
                                    setModalQuickRecontactoOpen(true)
                                  }}
                                  className={`p-1.5 rounded-lg border text-[10px] flex items-start gap-1.5 cursor-pointer hover:opacity-90 active:scale-[0.99] transition-all ${colorClases}`}
                                  title="Clic para gestionar seguimiento y registrar recontacto"
                                >
                                  <Clock size={12} className={`shrink-0 mt-0.5 ${iconoColor}`} />
                                  <div className="min-w-0 flex-1">
                                    <div className="flex items-center gap-1.5 flex-wrap">
                                      {caso.proxima_accion_fecha && (
                                        <span
                                          className={`font-mono font-bold px-1.5 py-0.2 rounded text-[9.5px] ${
                                            esVencida
                                              ? 'bg-red-500/20 text-red-300'
                                              : esHoy
                                              ? 'bg-amber-500/30 text-amber-300'
                                              : 'bg-blue-500/20 text-blue-300'
                                          }`}
                                        >
                                          {esHoy
                                            ? 'HOY'
                                            : esVencida
                                            ? `Vencida (${labelFecha})`
                                            : `${labelFecha} (en ${diasDiferencia}d)`}
                                        </span>
                                      )}
                                      {caso.proxima_accion_texto && (
                                        <span className="truncate font-medium">{caso.proxima_accion_texto}</span>
                                      )}
                                    </div>
                                  </div>
                                </div>
                              )
                            })()}

                            {/* Botones de Acción Rápida (WhatsApp + Contacto Hoy) */}
                            <div className="pt-2 border-t border-[var(--border)] flex items-center justify-between gap-1.5">
                              
                              {/* Monto de la Cirugía */}
                              <span className="text-[11px] font-mono font-bold truncate">
                                {Number(caso.monto_extra || 0) > 0 ? (
                                  (caso.moneda_extra === 'USD' && Number(caso.monto_extra) <= 15000) ? (
                                    <span className="text-amber-400">USD {Number(caso.monto_extra).toLocaleString('es-AR')}</span>
                                  ) : (
                                    <span className="text-emerald-400">${Number(caso.monto_extra).toLocaleString('es-AR')} ARS</span>
                                  )
                                ) : (
                                  <span className="text-gray-500 font-normal">Sin cotizar</span>
                                )}
                              </span>

                              <div className="flex items-center gap-1 shrink-0">
                                {/* Botón Agendar en Quirófano si está Confirmado */}
                                {caso.estado === 'confirmado' && (
                                  <Link
                                    href={`/programacion-quirurgica?asesoria_id=${caso.id}&paciente_id=${caso.paciente_id}`}
                                    className="px-2 py-1 rounded-lg bg-blue-600 hover:bg-blue-500 text-white font-bold text-[10px] flex items-center gap-1 shadow transition-colors"
                                    title="Asignar fecha y sala en el Turnero de Quirófano"
                                  >
                                    <CalendarClock size={12} />
                                    <span>Agendar</span>
                                  </Link>
                                )}

                                {/* Badges de Estado Quirúrgico en Vivo */}
                                {caso.estado === 'en_espera' && (
                                  <Link
                                    href="/quirofano-en-vivo"
                                    className="px-2 py-0.5 rounded-lg bg-amber-500/20 text-amber-300 border border-amber-500/30 text-[10px] font-bold flex items-center gap-1 hover:bg-amber-500/30 transition-colors"
                                    title="Paciente en sala de espera prequirúrgica. Clic para ver Pizarra en Vivo."
                                  >
                                    <span className="w-1.5 h-1.5 rounded-full bg-amber-400 animate-ping" />
                                    <span>En Espera</span>
                                  </Link>
                                )}

                                {caso.estado === 'pre_quirofano' && (
                                  <Link
                                    href="/quirofano-en-vivo"
                                    className="px-2 py-0.5 rounded-lg bg-cyan-500/20 text-cyan-300 border border-cyan-500/30 text-[10px] font-bold flex items-center gap-1 hover:bg-cyan-500/30 transition-colors"
                                    title="Paciente en Pre-Quirófano (Área Limpia / Dilatación). Clic para ver Pizarra en Vivo."
                                  >
                                    <span className="w-1.5 h-1.5 rounded-full bg-cyan-400 animate-pulse" />
                                    <span>Pre-Qx</span>
                                  </Link>
                                )}

                                {caso.estado === 'en_operacion' && (
                                  <Link
                                    href="/quirofano-en-vivo"
                                    className="px-2 py-0.5 rounded-lg bg-purple-500/20 text-purple-300 border border-purple-500/30 text-[10px] font-bold flex items-center gap-1 hover:bg-purple-500/30 transition-colors"
                                    title="Paciente en quirófano / mesa quirúrgica. Clic para ver Pizarra en Vivo."
                                  >
                                    <span className="w-1.5 h-1.5 rounded-full bg-purple-400 animate-pulse" />
                                    <span>En Quirófano</span>
                                  </Link>
                                )}

                                {caso.estado === 'programado' && (
                                  <Link
                                    href="/quirofano-en-vivo"
                                    className="px-2 py-0.5 rounded-lg bg-blue-500/20 text-blue-300 border border-blue-500/30 text-[10px] font-bold flex items-center gap-1 hover:bg-blue-500/30 transition-colors"
                                    title="Turno agendado en Quirófano"
                                  >
                                    <span>Programado</span>
                                  </Link>
                                )}

                                {/* Botón Consentimiento Informado (Firma Digital / WhatsApp) - Solo Programados */}
                                {(['programado', 'en_espera', 'pre_quirofano', 'en_operacion'].includes(caso.estado)) && (
                                  <button
                                    type="button"
                                    onClick={() => handleAbrirConsentimientoQx(caso)}
                                    className={`p-1 rounded-lg border transition-colors cursor-pointer ${
                                      caso.checklist_prequirurgico?.consentimiento_firmado || caso.consentimiento_info?.firmado
                                        ? 'bg-emerald-950/70 hover:bg-emerald-900 border-emerald-500/50 text-emerald-300 hover:text-white'
                                        : caso.consentimiento_info?.estado === 'enviado_whatsapp' || caso.checklist_prequirurgico?._consentimiento_qx?.estado === 'enviado_whatsapp'
                                        ? 'bg-amber-950/70 hover:bg-amber-900 border-amber-500/50 text-amber-300 hover:text-white'
                                        : 'bg-teal-950/70 hover:bg-teal-900 border-teal-500/40 text-teal-300 hover:text-white'
                                    }`}
                                    title={
                                      caso.checklist_prequirurgico?.consentimiento_firmado || caso.consentimiento_info?.firmado
                                        ? 'Consentimiento firmado. Clic para ver o gestionar'
                                        : caso.consentimiento_info?.estado === 'enviado_whatsapp'
                                        ? 'Consentimiento enviado por WhatsApp (esperando firma)'
                                        : 'Enviar Consentimiento Informado por WhatsApp con firma digital'
                                    }
                                  >
                                    <FileCheck2 size={12} />
                                  </button>
                                )}

                                {/* Botón Indicaciones Médicas Quirúrgicas (Geclisa + WhatsApp) */}
                                <button
                                  type="button"
                                  onClick={() => handleAbrirIndicacionesQx(caso)}
                                  className={`p-1 rounded-lg border transition-colors cursor-pointer ${
                                    caso.indicacion_geclisa_im_id
                                      ? 'bg-emerald-950/70 hover:bg-emerald-900 border-emerald-500/50 text-emerald-300 hover:text-white'
                                      : 'bg-blue-950/70 hover:bg-blue-900 border-blue-500/40 text-blue-300 hover:text-white'
                                  }`}
                                  title={
                                    caso.indicacion_geclisa_im_id
                                      ? `Indicación médica emitida en Geclisa #${caso.indicacion_geclisa_im_id}. Clic para ver o reenviar.`
                                      : 'Emitir Indicaciones Médicas Quirúrgicas a Geclisa y enviar WhatsApp'
                                  }
                                >
                                  <Pill size={12} />
                                </button>

                                {/* Botón WhatsApp Recordatorio Qx (Solo Confirmados y Programados) */}
                                {(caso.estado === 'confirmado' || caso.estado === 'programado') && (
                                  <button
                                    type="button"
                                    onClick={() => handleAbrirRecordatorioQx(caso)}
                                    className="p-1 rounded-lg bg-indigo-950/70 hover:bg-indigo-900 border border-indigo-500/40 text-indigo-300 hover:text-white transition-colors cursor-pointer"
                                    title="Enviar recordatorio oficial de fecha y preparación por WhatsApp (Meta UTILITY)"
                                  >
                                    <BellRing size={12} />
                                  </button>
                                )}

                                {/* Botón Recontacto Rápido Asistido */}
                                {(caso.estado === 'en_analisis' || Boolean(caso.proxima_accion_fecha)) && (
                                  <button
                                    type="button"
                                    onClick={() => {
                                      setCasoParaQuickRecontacto(caso)
                                      setModalQuickRecontactoOpen(true)
                                    }}
                                    className="p-1 rounded-lg bg-amber-950/70 hover:bg-amber-900 border border-amber-500/40 text-amber-300 hover:text-white transition-colors cursor-pointer"
                                    title="Abrir seguimiento y recontacto asistido (WhatsApp + registro rápido de resolución)"
                                  >
                                    <Phone size={12} />
                                  </button>
                                )}

                                <button
                                  type="button"
                                  onClick={() => handleAbrirWhatsApp(caso)}
                                  className="p-1 rounded-lg bg-emerald-950/60 hover:bg-emerald-900 border border-emerald-500/30 text-emerald-400 hover:text-emerald-300 transition-colors"
                                  title="Enviar mensaje de WhatsApp con plantillas"
                                >
                                  <MessageSquare size={12} />
                                </button>

                                {/* Botón Contactado Hoy */}
                                <button
                                  type="button"
                                  onClick={() => handleMarcarContactadoHoy(caso)}
                                  disabled={actualizandoCasoId === caso.id}
                                  className="p-1 rounded-lg bg-neutral-900 hover:bg-neutral-800 border border-[var(--border)] text-gray-400 hover:text-blue-400 transition-colors"
                                  title="Registrar contacto hoy (reinicia SLA)"
                                >
                                  <Check size={12} />
                                </button>

                                {/* Selector para mover de etapa */}
                                <select
                                  value={
                                    ['en_espera', 'pre_quirofano', 'en_operacion'].includes(caso.estado)
                                      ? 'programado'
                                      : caso.estado
                                  }
                                  disabled={actualizandoCasoId === caso.id}
                                  onChange={(e) => handleSeleccionarEtapa(caso, e.target.value)}
                                  className="text-[10px] font-semibold bg-neutral-900 border border-[var(--border)] text-gray-300 rounded-lg px-1.5 py-0.5 focus:outline-none focus:border-blue-500 cursor-pointer max-w-[105px]"
                                >
                                  <option value="derivado">1. Derivado</option>
                                  <option value="en_asesoramiento">2. Asesoramiento</option>
                                  <option value="en_analisis">3. Análisis</option>
                                  <option value="confirmado">4. Confirmado</option>
                                  <option value="programado">5. Programado</option>
                                  <option disabled>──────────</option>
                                  <option value="operado">✔ Operado (Cerrar)</option>
                                  <option value="cancelado">✖ Cancelar (Cerrar)</option>
                                </select>
                              </div>

                            </div>

                          </div>
                        )
                      })
                    )}
                  </div>

                </div>
              )
            })}
          </div>
        </div>
      )}

      {/* ==================================================================== */}
      {/* 5B. VISTA DE HISTORIAL DE CASOS CERRADOS (OPERADOS Y CANCELADOS) */}
      {/* ==================================================================== */}
      {vistaActual === 'cerrados' && (
        <div className="space-y-4">
          <div className="flex items-center justify-between text-xs text-gray-400 px-1">
            <span>
              Mostrando <strong>{casosCerradosFiltrados.length}</strong> casos cerrados históricos
            </span>
          </div>

          {casosCerradosFiltrados.length === 0 ? (
            <div className="p-12 text-center rounded-2xl bg-neutral-900/40 border border-dashed border-[var(--border)] space-y-2">
              <Archive size={32} className="mx-auto text-gray-500 opacity-60" />
              <p className="text-sm font-semibold text-gray-300">No se encontraron casos cerrados con los filtros seleccionados</p>
              <p className="text-xs text-gray-500">Prueba ajustando el texto de búsqueda o los filtros superiores.</p>
            </div>
          ) : (
            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3.5">
              {casosCerradosFiltrados.map((caso) => {
                const pac = caso.pacientes
                const esOperado = caso.estado === 'operado'

                return (
                  <div
                    key={caso.id}
                    className={`p-4 rounded-2xl border transition-all space-y-3 bg-neutral-900/80 ${
                      esOperado
                        ? 'border-teal-500/30 hover:border-teal-500/60'
                        : 'border-red-500/20 hover:border-red-500/40'
                    }`}
                  >
                    {/* Header Tarjeta Cerrada */}
                    <div className="flex items-center justify-between gap-2">
                      <div className="flex items-center gap-2 truncate">
                        <span className="text-[10px] font-mono font-black px-1.5 py-0.5 rounded bg-neutral-800 text-gray-300 border border-[var(--border)] shrink-0">
                          {caso.codigo_caso || 'QX-26-0001'}
                        </span>
                        <Link
                          href={`/pacientes?id=${caso.paciente_id}`}
                          className="text-sm font-bold text-white hover:text-blue-400 transition-colors flex items-center gap-1.5 truncate"
                        >
                          <span className="truncate">{pac?.nombre || 'Paciente'}</span>
                          <ExternalLink size={12} className="text-blue-400 shrink-0" />
                        </Link>
                      </div>

                      <span
                        className={`text-[10px] font-mono font-bold px-2 py-0.5 rounded-full border flex items-center gap-1 shrink-0 ${
                          esOperado
                            ? 'bg-teal-950 text-teal-300 border-teal-500/50'
                            : 'bg-red-950 text-red-300 border-red-500/50'
                        }`}
                      >
                        {esOperado ? (
                          <>
                            <CheckCircle2 size={11} className="text-teal-400" />
                            OPERADO
                          </>
                        ) : (
                          <>
                            <XCircle size={11} className="text-red-400" />
                            CANCELADO
                          </>
                        )}
                      </span>
                    </div>

                    {/* Práctica & Cirujano */}
                    <div className="text-xs space-y-1">
                      <div className="flex items-center gap-1.5 text-gray-200 font-medium">
                        <Stethoscope size={13} className="text-blue-400 shrink-0" />
                        <span className="truncate">{caso.practica_nombre}</span>
                      </div>

                      {caso.medico_cirujano_nombre && (
                        <div className="flex items-center gap-1.5 text-gray-400 text-[11px]">
                          <User size={12} className="text-emerald-400 shrink-0" />
                          <span className="truncate">Dr/a. {caso.medico_cirujano_nombre}</span>
                        </div>
                      )}

                      {(caso.cobertura_obra_social || pac?.obra_social) && (
                        <div className="flex items-center gap-1.5 text-gray-400 text-[11px]">
                          <Building2 size={12} className="text-blue-400 shrink-0" />
                          <span className="truncate">{caso.cobertura_obra_social || pac?.obra_social}</span>
                        </div>
                      )}
                    </div>

                    {/* Motivo de Cancelación / Cierre */}
                    {caso.motivo_cancelacion && (
                      <div className={`p-2 rounded-xl border text-[11px] space-y-0.5 ${
                        esOperado
                          ? 'bg-teal-950/20 border-teal-500/20 text-teal-200'
                          : 'bg-red-950/20 border-red-500/20 text-red-300'
                      }`}>
                        <span className="font-bold block text-[10px] opacity-75">
                          {esOperado ? 'Resolución de Cirugía:' : 'Motivo de Desistimiento:'}
                        </span>
                        <p className="line-clamp-2">{caso.motivo_cancelacion}</p>
                      </div>
                    )}

                    {/* Footer con Monto y Fechas */}
                    <div className="pt-2 border-t border-[var(--border)] flex items-center justify-between text-xs">
                      <span className="font-mono font-bold text-amber-300">
                        {Number(caso.monto_extra || 0) > 0
                          ? `$ ${Number(caso.monto_extra).toLocaleString()} ${caso.moneda_extra || 'ARS'}`
                          : 'Sin monto cotizado'}
                      </span>

                      {/* Selector para reabrir si fue un error */}
                      <select
                        value={caso.estado}
                        disabled={actualizandoCasoId === caso.id}
                        onChange={(e) => handleSeleccionarEtapa(caso, e.target.value)}
                        className="text-[10px] font-semibold bg-neutral-950 border border-[var(--border)] text-gray-400 hover:text-white rounded-lg px-2 py-0.5 focus:outline-none focus:border-blue-500 cursor-pointer"
                        title="Reabrir caso a una etapa activa"
                      >
                        <option value="operado" disabled={esOperado}>Operado</option>
                        <option value="cancelado" disabled={!esOperado}>Cancelado</option>
                        <option disabled>── Reabrir a: ──</option>
                        <option value="derivado">1. Derivado</option>
                        <option value="en_asesoramiento">2. Asesoramiento</option>
                        <option value="en_analisis">3. Análisis</option>
                        <option value="confirmado">4. Confirmado</option>
                      </select>
                    </div>

                  </div>
                )
              })}
            </div>
          )}
        </div>
      )}

      {/* ==================================================================== */}
      {/* 6. MODALES: WHATSAPP Y CIERRE DE CASO */}
      {/* ==================================================================== */}
      {modalWhatsAppOpen && casoParaWhatsApp && (
        <ModalPlantillasWhatsAppQuirurgicas
          isOpen={modalWhatsAppOpen}
          onClose={() => {
            setModalWhatsAppOpen(false)
            setCasoParaWhatsApp(null)
          }}
          casoId={casoParaWhatsApp.id}
          pacienteId={casoParaWhatsApp.paciente_id}
          pacienteNombre={casoParaWhatsApp.pacientes?.nombre || 'Paciente'}
          pacienteTelefono={casoParaWhatsApp.pacientes?.telefono || null}
          practicaNombre={casoParaWhatsApp.practica_nombre}
          medicoCirujanoNombre={casoParaWhatsApp.medico_cirujano_nombre || null}
          montoExtra={casoParaWhatsApp.monto_extra}
          monedaExtra={casoParaWhatsApp.moneda_extra || 'ARS'}
          fechaProbable={casoParaWhatsApp.fecha_probable_cirugia}
          fechaDefinitiva={casoParaWhatsApp.fecha_definitiva_cirugia}
          onMensajeEnviado={() => {
            mostrarToast('Mensaje de WhatsApp enviado y contacto registrado.')
            fetchPipeline()
          }}
        />
      )}

      {modalRecordatorioOpen && casoParaRecordatorio && (
        <ModalRecordatorioCirugiaWhatsApp
          isOpen={modalRecordatorioOpen}
          onClose={() => {
            setModalRecordatorioOpen(false)
            setCasoParaRecordatorio(null)
          }}
          casoId={casoParaRecordatorio.id}
          pacienteId={casoParaRecordatorio.paciente_id}
          pacienteNombreDefault={casoParaRecordatorio.pacientes?.nombre}
          pacienteTelefonoDefault={casoParaRecordatorio.pacientes?.telefono || undefined}
          onMensajeEnviado={() => {
            mostrarToast('Recordatorio prequirúrgico enviado por WhatsApp con éxito.')
            fetchPipeline()
          }}
        />
      )}

      {modalConsentimientoOpen && casoParaConsentimiento && (
        <ModalEnviarConsentimientoWhatsApp
          isOpen={modalConsentimientoOpen}
          onClose={() => {
            setModalConsentimientoOpen(false)
            setCasoParaConsentimiento(null)
          }}
          casoId={casoParaConsentimiento.id}
          pacienteId={casoParaConsentimiento.paciente_id}
          pacienteNombreDefault={casoParaConsentimiento.pacientes?.nombre}
          pacienteTelefonoDefault={casoParaConsentimiento.pacientes?.telefono || undefined}
          onConsentimientoEnviado={() => {
            mostrarToast('Consentimiento Informado enviado por WhatsApp con éxito.')
            fetchPipeline()
          }}
        />
      )}

      {modalIndicacionesOpen && casoParaIndicaciones && (
        <ModalIndicacionesMedicasCaso
          isOpen={modalIndicacionesOpen}
          onClose={() => {
            setModalIndicacionesOpen(false)
            setCasoParaIndicaciones(null)
          }}
          caso={casoParaIndicaciones}
          onIndicacionEmitida={() => {
            mostrarToast('Indicaciones Médicas emitidas en Geclisa y enviadas con éxito.')
            fetchPipeline()
          }}
        />
      )}

      {modalCierreOpen && casoParaCierre && (
        <ModalCerrarCasoQuirurgico
          isOpen={modalCierreOpen}
          onClose={() => {
            setModalCierreOpen(false)
            setCasoParaCierre(null)
          }}
          casoId={casoParaCierre.id}
          pacienteId={casoParaCierre.paciente_id}
          pacienteNombre={casoParaCierre.pacientes?.nombre || 'Paciente'}
          practicaNombre={casoParaCierre.practica_nombre}
          numeroCirugia={1}
          tipoInicial={tipoCierreParaModal}
          onCasoCerrado={(casoAct) => {
            mostrarToast(`El caso fue cerrado como ${casoAct.estado === 'operado' ? 'Operado con Éxito' : 'Cancelado'}.`)
            fetchPipeline()
          }}
        />
      )}

      {modalAnaliticaOpen && (
        <ModalAnaliticaCausasQuirurgicas
          isOpen={modalAnaliticaOpen}
          onClose={() => setModalAnaliticaOpen(false)}
        />
      )}

      {modalQuickRecontactoOpen && casoParaQuickRecontacto && (
        <ModalQuickRecontacto
          isOpen={modalQuickRecontactoOpen}
          onClose={() => {
            setModalQuickRecontactoOpen(false)
            setCasoParaQuickRecontacto(null)
          }}
          caso={casoParaQuickRecontacto}
          onRecontactoGuardado={() => {
            mostrarToast('Seguimiento y recontacto guardado exitosamente.')
            fetchPipeline()
          }}
        />
      )}

    </div>
  )
}
