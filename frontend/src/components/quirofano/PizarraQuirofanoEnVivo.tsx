'use client'

import React, { useState, useEffect, useMemo, useRef, useCallback } from 'react'
import {
  Pill,
  Activity,
  Clock,
  User,
  Scissors,
  CheckCircle2,
  AlertCircle,
  Play,
  Check,
  ChevronLeft,
  ChevronRight,
  Calendar,
  Building2,
  FileCheck2,
  Download,
  Eye,
  RefreshCw,
  Sparkles,
  Phone,
  Radio,
  Timer,
  Edit2,
  XCircle,
  Send,
  Loader2,
  FileText,
  AlertTriangle,
  UploadCloud,
  CheckCheck,
  Trash2,
  ShieldCheck,
  Search,
  X,
  ListFilter,
  Layers,
  ArrowRight,
  PackageCheck,
  Maximize2,
  Minimize2,
  Moon,
  Sun,
  ShieldAlert,
  Barcode,
  Undo2,
  Stethoscope,
  UserCheck,
  FilterX
} from 'lucide-react'
import { supabase } from '@/lib/supabase'
import { useAuth } from '@/context/AuthContext'
import { BACKEND_URL, apiFetch } from '@/lib/api'
import ModalImprimirPulsera from '@/components/quirofano/ModalImprimirPulsera'
import ModalEnviarConsentimientoWhatsApp from '@/components/ModalEnviarConsentimientoWhatsApp'
import ModalEnviarIndicacionesQuirofano from '@/components/quirofano/ModalEnviarIndicacionesQuirofano'
import dynamic from 'next/dynamic'
import ModalVerificacionQR from '@/components/quirofano/ModalVerificacionQR'
const ModalEscanearCamara = dynamic(() => import('@/components/quirofano/ModalEscanearCamara'), { ssr: false })
import ModalGuiaEscanerS224 from '@/components/quirofano/ModalGuiaEscanerS224'
import { useSmartScannerEngine } from '@/hooks/useSmartScannerEngine'
import { reproducirBeepExito, reproducirBeepScan, reproducirBeepAlerta } from '@/lib/audioFeedback'
import { Printer, QrCode, Camera, CalendarClock } from 'lucide-react'
import { formatearHoraDesdeIso, calcularMinutosTranscurridos, formatearHoraConFechaSiDifiere, formatearTiempoEsperaSeguro, getFechaHoyLocal, formatDateArg } from '@/lib/dateUtils'
import ModalDetalleCirugiaEnVivo from './ModalDetalleCirugiaEnVivo'
import ModalPausaQuirurgicaOms from './modal/ModalPausaQuirurgicaOms'
import ModalCartelesPechoA4 from './modal/ModalCartelesPechoA4'
import ModalEnvioAgendasPrestadores from './ModalEnvioAgendasPrestadores'
import ModalPlanillaQuirurgicaA4 from './modal/ModalPlanillaQuirurgicaA4'
import ModalSuspenderReprogramarTurno from './ModalSuspenderReprogramarTurno'
import ModalRevertirOperado from './ModalRevertirOperado'
import { usePermissions } from '@/hooks/usePermissions'

interface PizarraQuirofanoEnVivoProps {
  onEditarTurno?: (turno: any) => void
  quirofanosIniciales?: any[]
  refreshSignal?: number
}

const CronometroEnOperacion = React.memo(function CronometroEnOperacion({
  inicioIso,
  duracionEstimada = 20,
}: {
  inicioIso?: string
  duracionEstimada?: number
}) {
  const [nowMs, setNowMs] = useState<number>(() => Date.now())

  useEffect(() => {
    const timer = setInterval(() => setNowMs(Date.now()), 1000)
    return () => clearInterval(timer)
  }, [])

  const start = inicioIso ? new Date(inicioIso).getTime() : nowMs
  const diffSec = Math.max(0, Math.floor((nowMs - start) / 1000))
  const min = Math.floor(diffSec / 60)
  const sec = diffSec % 60
  const esExcedidoModerado = min > duracionEstimada && min <= duracionEstimada * 1.3
  const esExcedidoCritico = min > duracionEstimada * 1.3
  const minutosExcedidos = Math.max(0, min - duracionEstimada)
  const texto = `${min.toString().padStart(2, '0')}:${sec.toString().padStart(2, '0')}`

  return (
    <div className={`px-3 py-1.5 rounded-xl flex items-center gap-2 shadow-sm font-mono transition-all ${
      esExcedidoCritico
        ? 'bg-rose-600 text-white animate-pulse border border-rose-400'
        : esExcedidoModerado
        ? 'bg-amber-500 text-slate-950 font-bold border border-amber-300'
        : 'bg-purple-600 text-white'
    }`}>
      {esExcedidoCritico || esExcedidoModerado ? (
        <AlertTriangle size={15} />
      ) : (
        <Timer size={15} className="animate-spin" />
      )}
      <div className="text-right">
        <p className="text-[9px] uppercase tracking-wider font-extrabold opacity-90">
          {esExcedidoCritico ? 'Sobreduración' : esExcedidoModerado ? 'Tiempo Excedido' : 'En Quirófano'}
        </p>
        <p className="text-xs font-extrabold">
          {texto} <span className="text-[10px] opacity-80">/ {duracionEstimada}m</span>
          {minutosExcedidos > 0 && (
            <span className="ml-1 text-[10px] font-black underline">
              (+{minutosExcedidos}m)
            </span>
          )}
        </p>
      </div>
    </div>
  )
})

const ESTADOS_ORDEN = ['programado', 'en_espera', 'pre_quirofano', 'en_operacion', 'operado']

const NOMBRES_ESTADOS: Record<string, string> = {
  programado: 'Por Llegar',
  en_espera: 'En Espera',
  pre_quirofano: 'Pre-Quirófano',
  en_operacion: 'En Quirófano',
  operado: 'Operados',
  reprogramar: 'Reprogramar',
  todos: 'Todos'
}

export default function PizarraQuirofanoEnVivo({
  onEditarTurno,
  quirofanosIniciales,
  refreshSignal = 0,
}: PizarraQuirofanoEnVivoProps) {
  const [fecha, setFecha] = useState<string>(() => getFechaHoyLocal())
  const { user } = useAuth()
  const { can } = usePermissions()
  const puedeRevertirOperado = can('quirofano-en-vivo', 'revertir_operado')
  const currentUserName = (user?.user_metadata?.nombre || user?.user_metadata?.full_name || '').trim()

  const [quirofanoFiltro, setQuirofanoFiltro] = useState<string>('todos')
  const [cirujanoFiltro, setCirujanoFiltro] = useState<string>('todos')

  // Estados de Pulsera Térmica y Escáner QR
  const [pulseraTurnoId, setPulseraTurnoId] = useState<string | null>(null)
  const [scanVerifTurnoId, setScanVerifTurnoId] = useState<string | null>(null)
  const [scanVerifRawQR, setScanVerifRawQR] = useState<string>('')
  const [mostrarModalCamara, setMostrarModalCamara] = useState<boolean>(false)

  const [quirofanos, setQuirofanos] = useState<any[]>([])
  const [turnos, setTurnos] = useState<any[]>([])
  const [cargando, setCargando] = useState(true)
  const [sincronizando, setSincronizando] = useState(false)
  const [errorCarga, setErrorCarga] = useState<string | null>(null)
  const [procesandoId, setProcesandoId] = useState<string | null>(null)
  const turnosRef = useRef<any[]>([])
  const debounceTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null)
  const [turnoModalDetalle, setTurnoModalDetalle] = useState<any | null>(null)
  const [turnoParaPausaOms, setTurnoParaPausaOms] = useState<any | null>(null)
  const [turnoParaRevertirOperado, setTurnoParaRevertirOperado] = useState<any | null>(null)
  const [subiendoGeclisaId, setSubiendoGeclisaId] = useState<string | null>(null)
  const [desvinculandoGeclisaId, setDesvinculandoGeclisaId] = useState<string | null>(null)
  const [subiendoConsentimientoId, setSubiendoConsentimientoId] = useState<string | null>(null)

  // Modo Quirófano Oscuro (Ultra-Low Brightness para salas de microcirugía)
  const [modoOscuroQuirofano, setModoOscuroQuirofano] = useState<boolean>(false)
  const [esPantallaCompleta, setEsPantallaCompleta] = useState<boolean>(false)

  // Salvaguarda de Consentimiento Informado
  const [alertaConsentimiento, setAlertaConsentimiento] = useState<{
    turno: any
    nuevoEstado: string
  } | null>(null)
  const [justificacionExcepcion, setJustificacionExcepcion] = useState<string>('')
  const [reenviandoConsentimientoId, setReenviandoConsentimientoId] = useState<string | null>(null)
  const [consentimientoModalTurno, setConsentimientoModalTurno] = useState<any | null>(null)
  const [indicacionesModalTurno, setIndicacionesModalTurno] = useState<any | null>(null)
  const [mostrarModalCartelesA4, setMostrarModalCartelesA4] = useState<boolean>(false)
  const [mostrarModalAgendasWA, setMostrarModalAgendasWA] = useState<boolean>(false)
  const [mostrarModalPlanillaA4, setMostrarModalPlanillaA4] = useState<boolean>(false)
  const [turnoParaCartel, setTurnoParaCartel] = useState<string | null>(null)
  const [turnoParaReprogramar, setTurnoParaReprogramar] = useState<any | null>(null)

  // Cargar preferencia de modo oscuro clínico y listener de fullscreen
  useEffect(() => {
    try {
      const savedDark = localStorage.getItem('quirofano_modo_oscuro_clinico')
      if (savedDark === 'true') setModoOscuroQuirofano(true)
    } catch {}

    const handleFsChange = () => setEsPantallaCompleta(!!document.fullscreenElement)
    document.addEventListener('fullscreenchange', handleFsChange)
    return () => document.removeEventListener('fullscreenchange', handleFsChange)
  }, [])

  const toggleModoOscuro = () => {
    setModoOscuroQuirofano((prev) => {
      const nuevo = !prev
      try {
        localStorage.setItem('quirofano_modo_oscuro_clinico', String(nuevo))
      } catch {}
      return nuevo
    })
  }

  const togglePantallaCompleta = () => {
    if (!document.fullscreenElement) {
      document.documentElement.requestFullscreen().then(() => setEsPantallaCompleta(true)).catch(() => {})
    } else {
      document.exitFullscreen().then(() => setEsPantallaCompleta(false)).catch(() => {})
    }
  }

  // Procesador inteligente de escaneos en Pizarra de Quirófano (Garantiza Time-Out OMS)
  const procesarEscaneoPizarra = async (raw: string, tId: string) => {
    let turnoTarget = turnos.find((t) => t.id === tId)
    
    if (!turnoTarget) {
      try {
        const res = await apiFetch(`/api/turnos-quirofano/${tId}/datos-pulsera`)
        const data = await res.json()
        if (res.ok && data.success) {
          turnoTarget = {
            id: tId,
            estado: data.estado,
            pacientes: data.paciente,
            ...data.cirugia,
            lleva_lente: data.cirugia?.lleva_lente
          }
        }
      } catch (e) {
        console.warn('Aviso buscando turno para escaneo en pizarra:', e)
      }
    }

    // 1. Si el paciente está en Pre-Quirófano: Abrir checklist de Pausa Quirúrgica OMS previo a incisión (pasa a en_operacion)
    if (turnoTarget && turnoTarget.estado === 'pre_quirofano') {
      setTurnoParaPausaOms(turnoTarget)
      return
    }

    // 2. Para el resto de etapas (programado -> en_espera, en_espera -> pre_quirofano, en_operacion -> operado, operado -> verificación):
    setScanVerifRawQR(raw)
    setScanVerifTurnoId(tId)
  }

  const [mostrarModalGuiaS224, setMostrarModalGuiaS224] = useState<boolean>(false)
  const [hudEscaneoLio, setHudEscaneoLio] = useState<{ texto: string; gtin?: string; lote?: string; vto?: string } | null>(null)

  // Suspender escáner de la pizarra si hay algún modal interactivo activo para ceder el control exclusivo
  const hayModalAbiertoEnPizarra = !!(
    turnoParaPausaOms ||
    scanVerifTurnoId ||
    turnoModalDetalle ||
    pulseraTurnoId ||
    mostrarModalCamara ||
    mostrarModalGuiaS224 ||
    alertaConsentimiento ||
    mostrarModalCartelesA4 ||
    consentimientoModalTurno ||
    indicacionesModalTurno ||
    mostrarModalAgendasWA ||
    mostrarModalPlanillaA4 ||
    turnoParaReprogramar ||
    turnoParaRevertirOperado
  )

  // Motor inteligente de escáner universal (ProSoft S224 / USB HID / Bluetooth)
  const { ultimoEscaneo, estaEscaneando } = useSmartScannerEngine({
    enabled: !hayModalAbiertoEnPizarra,
    onScanPaciente: (scannedTurnoId, rawCode) => {
      procesarEscaneoPizarra(rawCode, scannedTurnoId)
    },
    onScanLio: (gs1, rawCode) => {
      // Buscar si hay una cirugía en preparación o activa en la sala seleccionada
      const turnoActivo = turnos.find(
        (t) =>
          (t.estado === 'pre_quirofano' || t.estado === 'en_operacion') &&
          (quirofanoFiltro === 'todos' || t.quirofano_id === quirofanoFiltro)
      )

      if (turnoActivo && turnoActivo.estado === 'pre_quirofano') {
        setTurnoParaPausaOms(turnoActivo)
        reproducirBeepExito()
      } else {
        setHudEscaneoLio({
          texto: 'Lente Intraocular (DataMatrix GS1)',
          gtin: gs1.gtin14 || gs1.gtin || undefined,
          lote: gs1.lote || undefined,
          vto: gs1.vencimiento || undefined
        })
        reproducirBeepScan()
        setTimeout(() => setHudEscaneoLio(null), 5000)
      }
    }
  })

  // Filtros operativos múltiples y búsqueda en tiempo real
  const [filtrosEstado, setFiltrosEstado] = useState<string[]>(['todos'])
  const [ultimoEstadoClickeado, setUltimoEstadoClickeado] = useState<string>('programado')
  const [busqueda, setBusqueda] = useState<string>('')

  // Restaurar preferencias guardadas del usuario en localStorage al montar el componente
  useEffect(() => {
    try {
      const saved = localStorage.getItem('quirofano_filtros_estado')
      if (saved) {
        const parsed = JSON.parse(saved)
        if (Array.isArray(parsed) && parsed.length > 0) {
          setFiltrosEstado(parsed)
          if (parsed.length === 1 && parsed[0] !== 'todos') {
            setUltimoEstadoClickeado(parsed[0])
          }
        }
      } else {
        const legacy = localStorage.getItem('quirofano_filtro_estado')
        if (legacy && ['todos', 'programado', 'en_espera', 'pre_quirofano', 'en_operacion', 'operado'].includes(legacy)) {
          setFiltrosEstado([legacy])
        }
      }
      const savedSala = localStorage.getItem('quirofano_filtro_sala')
      if (savedSala) {
        setQuirofanoFiltro(savedSala)
      }
      const savedCir = localStorage.getItem('quirofano_filtro_cirujano')
      if (savedCir) {
        setCirujanoFiltro(savedCir)
      }
    } catch (e) {
      console.warn('Error cargando preferencias de quirofano en localStorage:', e)
    }
  }, [])

  // Guardar y persistir arreglo de filtros en localStorage
  const guardarFiltros = (nuevos: string[]) => {
    setFiltrosEstado(nuevos)
    try {
      localStorage.setItem('quirofano_filtros_estado', JSON.stringify(nuevos))
    } catch (e) {
      console.warn('Error guardando quirofano_filtros_estado en localStorage:', e)
    }
  }

  // Manejo de clic en KPI con soporte de Ctrl/Cmd + Clic y Shift + Clic
  const handleKpiClick = (estado: string, e: React.MouseEvent) => {
    if (estado === 'todos') {
      guardarFiltros(['todos'])
      setUltimoEstadoClickeado('todos')
      return
    }

    const esCtrl = e.ctrlKey || e.metaKey
    const esShift = e.shiftKey

    if (esCtrl) {
      if (filtrosEstado.includes('todos')) {
        guardarFiltros([estado])
        setUltimoEstadoClickeado(estado)
        return
      }

      let nuevos: string[] = []
      if (filtrosEstado.includes(estado)) {
        nuevos = filtrosEstado.filter((s) => s !== estado)
        if (nuevos.length === 0) {
          nuevos = ['todos']
        }
      } else {
        nuevos = [...filtrosEstado, estado]
        if (ESTADOS_ORDEN.every((st) => nuevos.includes(st))) {
          nuevos = ['todos']
        }
      }
      guardarFiltros(nuevos)
      setUltimoEstadoClickeado(estado)
    } else if (esShift) {
      const refEstado = ESTADOS_ORDEN.includes(ultimoEstadoClickeado) ? ultimoEstadoClickeado : 'programado'
      const idx1 = ESTADOS_ORDEN.indexOf(refEstado)
      const idx2 = ESTADOS_ORDEN.indexOf(estado)
      if (idx1 !== -1 && idx2 !== -1) {
        const minIdx = Math.min(idx1, idx2)
        const maxIdx = Math.max(idx1, idx2)
        const rango = ESTADOS_ORDEN.slice(minIdx, maxIdx + 1)
        if (rango.length === ESTADOS_ORDEN.length) {
          guardarFiltros(['todos'])
        } else {
          guardarFiltros(rango)
        }
      } else {
        guardarFiltros([estado])
      }
      setUltimoEstadoClickeado(estado)
    } else {
      // Clic simple regular: selección exclusiva
      guardarFiltros([estado])
      setUltimoEstadoClickeado(estado)
    }
  }

  // Helper para verificar si un KPI está activo
  const esKpiActivo = (estado: string) => {
    if (estado === 'todos') {
      return filtrosEstado.includes('todos')
    }
    if (filtrosEstado.includes('todos')) {
      return false
    }
    return filtrosEstado.includes(estado)
  }

  // Cambiar y persistir filtro de sala en localStorage
  const handleSeleccionarSala = (salaId: string) => {
    setQuirofanoFiltro(salaId)
    try {
      localStorage.setItem('quirofano_filtro_sala', salaId)
    } catch (e) {
      console.warn('Error guardando quirofano_filtro_sala en localStorage:', e)
    }
  }

  // Cambiar y persistir filtro de cirujano / personal en localStorage
  const handleSeleccionarCirujano = (cirujano: string) => {
    setCirujanoFiltro(cirujano)
    try {
      localStorage.setItem('quirofano_filtro_cirujano', cirujano)
    } catch (e) {
      console.warn('Error guardando quirofano_filtro_cirujano en localStorage:', e)
    }
  }

  // Limpiar todos los filtros operativos
  const handleLimpiarTodosLosFiltros = () => {
    handleSeleccionarSala('todos')
    handleSeleccionarCirujano('todos')
    guardarFiltros(['todos'])
    setBusqueda('')
  }

  useEffect(() => {
    turnosRef.current = turnos
  }, [turnos])

  // Usar salas provistas por la página padre si existen; si no, cargarlas una vez
  useEffect(() => {
    if (quirofanosIniciales !== undefined) {
      if (quirofanosIniciales.length > 0) {
        setQuirofanos(quirofanosIniciales)
      }
      return
    }
    const loadQuirofanos = async () => {
      try {
        const res = await apiFetch('/api/quirofanos?solo_activos=true&solo_pizarra=true')
        const data = await res.json()
        if (data.success && data.quirofanos) {
          setQuirofanos(data.quirofanos)
        }
      } catch (err) {
        console.error('Error cargando quirófanos:', err)
      }
    }
    loadQuirofanos()
  }, [quirofanosIniciales])

  // Cargar todos los turnos del día (el filtro de sala se aplica en memoria en 0 ms)
  const fetchTurnosDia = useCallback(async (silencioso = false) => {
    try {
      if (!silencioso && turnosRef.current.length === 0) {
        setCargando(true)
      } else {
        setSincronizando(true)
      }
      const url = `/api/turnos-quirofano-dia?fecha=${fecha}&solo_pizarra=true`
      const res = await apiFetch(url)
      const data = await res.json().catch(() => ({}))
      if (res.ok && data.success) {
        setTurnos(data.turnos || [])
        setErrorCarga(null)
      } else if (!silencioso) {
        setTurnos([])
        setErrorCarga(data?.detail || data?.error || `Error al cargar turnos (HTTP ${res.status})`)
      }
    } catch (err: any) {
      console.error('Error cargando turnos del día:', err)
      if (!silencioso) {
        setErrorCarga(err?.message || 'Error de conexión al cargar la pizarra quirúrgica.')
      }
    } finally {
      setCargando(false)
      setSincronizando(false)
    }
  }, [fecha])

  const scheduleSilentRefresh = useCallback(() => {
    if (debounceTimerRef.current) clearTimeout(debounceTimerRef.current)
    debounceTimerRef.current = setTimeout(() => {
      fetchTurnosDia(true)
    }, 450)
  }, [fetchTurnosDia])

  useEffect(() => {
    setCargando(true)
    fetchTurnosDia(false)
  }, [fetchTurnosDia])

  useEffect(() => {
    if (refreshSignal > 0) {
      fetchTurnosDia(true)
    }
  }, [refreshSignal, fetchTurnosDia])

  // Suscripción Realtime acotada a la fecha activa y con debounce para evitar ráfagas de red
  useEffect(() => {
    const channel = supabase
      .channel('realtime-pizarra-quirofano-' + fecha)
      .on(
        'postgres_changes',
        { event: '*', schema: 'public', table: 'turnos_quirofano', filter: `fecha_cirugia=eq.${fecha}` },
        (payload: any) => {
          if (payload.eventType === 'UPDATE' && payload.new?.id) {
            if (payload.new.estado === 'cancelado') {
              setTurnos((prev) => prev.filter((t) => t.id !== payload.new.id))
              return
            }
            setTurnos((prev) =>
              prev.map((t) => (t.id === payload.new.id ? {
                ...t,
                ...payload.new,
                pacientes: t.pacientes,
                quirofanos: t.quirofanos,
                asesorias_quirurgicas: t.asesorias_quirurgicas
              } : t))
            )
          } else {
            scheduleSilentRefresh()
          }
        }
      )
      .on(
        'postgres_changes',
        { event: '*', schema: 'public', table: 'asesorias_quirurgicas' },
        (payload: any) => {
          const changedId = payload.new?.id || payload.old?.id
          if (!changedId) return
          const perteneceAHoy = turnosRef.current.some((t) => t.asesoria_id === changedId)
          if (perteneceAHoy) {
            scheduleSilentRefresh()
          }
        }
      )
      .subscribe()

    return () => {
      if (debounceTimerRef.current) clearTimeout(debounceTimerRef.current)
      supabase.removeChannel(channel)
    }
  }, [fecha, scheduleSilentRefresh])

  // Cambiar estado del turno con Optimistic UI (0 ms de latencia en pantalla)
  const handleCambiarEstado = async (turnoId: string, nuevoEstado: string, extras?: any) => {
    const turnoPrevio = turnos.find((t) => t.id === turnoId)
    try {
      setProcesandoId(turnoId)

      const ahoraIso = new Date().toISOString()
      const timestampsOptimistas: Record<string, any> = {}
      if (nuevoEstado === 'programado') {
        timestampsOptimistas.llegada_at = null
        timestampsOptimistas.ingreso_pre_quirofano_at = null
        timestampsOptimistas.inicio_cirugia_at = null
        timestampsOptimistas.fin_cirugia_at = null
      } else if (nuevoEstado === 'en_espera') {
        if (!turnoPrevio?.llegada_at) timestampsOptimistas.llegada_at = ahoraIso
        timestampsOptimistas.ingreso_pre_quirofano_at = null
        timestampsOptimistas.inicio_cirugia_at = null
        timestampsOptimistas.fin_cirugia_at = null
      } else if (nuevoEstado === 'pre_quirofano') {
        if (!turnoPrevio?.llegada_at) timestampsOptimistas.llegada_at = ahoraIso
        if (!turnoPrevio?.ingreso_pre_quirofano_at) timestampsOptimistas.ingreso_pre_quirofano_at = ahoraIso
        timestampsOptimistas.inicio_cirugia_at = null
        timestampsOptimistas.fin_cirugia_at = null
      } else if (nuevoEstado === 'en_operacion') {
        if (!turnoPrevio?.llegada_at) timestampsOptimistas.llegada_at = ahoraIso
        if (!turnoPrevio?.ingreso_pre_quirofano_at) timestampsOptimistas.ingreso_pre_quirofano_at = ahoraIso
        if (!turnoPrevio?.inicio_cirugia_at) timestampsOptimistas.inicio_cirugia_at = ahoraIso
        timestampsOptimistas.fin_cirugia_at = null
      } else if (nuevoEstado === 'operado') {
        if (!turnoPrevio?.llegada_at) timestampsOptimistas.llegada_at = ahoraIso
        if (!turnoPrevio?.ingreso_pre_quirofano_at) timestampsOptimistas.ingreso_pre_quirofano_at = ahoraIso
        if (!turnoPrevio?.inicio_cirugia_at) timestampsOptimistas.inicio_cirugia_at = ahoraIso
        if (!turnoPrevio?.fin_cirugia_at) timestampsOptimistas.fin_cirugia_at = ahoraIso
      }

      // 1. Mutación optimista instantánea (0 ms): la tarjeta y los KPIs cambian en el acto
      setTurnos((prev) =>
        prev.map((t) =>
          t.id === turnoId
            ? { ...t, estado: nuevoEstado, ...timestampsOptimistas, ...(extras || {}) }
            : t
        )
      )

      // 2. Persistencia asíncrona en backend (sin reintento automático en mutación para evitar dobles efectos)
      const res = await apiFetch(`/api/turnos-quirofano/${turnoId}/cambiar-estado`, {
        method: 'PUT',
        timeoutMs: 25000,
        body: JSON.stringify({ estado: nuevoEstado, ...(extras || {}) })
      })
      const data = await res.json().catch(() => ({}))
      if (res.ok && data.success) {
        setTurnos((prev) =>
          prev.map((t) => (t.id === turnoId ? { ...t, ...data.turno, estado: nuevoEstado } : t))
        )
      } else {
        // Revertir al estado anterior si el backend rechazó el cambio
        if (turnoPrevio) {
          setTurnos((prev) => prev.map((t) => (t.id === turnoId ? turnoPrevio : t)))
        }
        alert(data?.detail || data?.error || `Error al cambiar estado (HTTP ${res.status})`)
      }
    } catch (err: any) {
      console.error('Error actualizando estado:', err)
      if (turnoPrevio) {
        setTurnos((prev) => prev.map((t) => (t.id === turnoId ? turnoPrevio : t)))
      }
      alert(err?.message || 'Error de conexión al actualizar el estado del turno.')
    } finally {
      setProcesandoId(null)
    }
  }

  // Interceptor con Salvaguarda de Consentimiento Informado
  const solicitarPasoAPreQuirofano = (t: any) => {
    if (t.consentimiento_estado !== 'firmado_digital' && t.consentimiento_estado !== 'firmado_papel') {
      setAlertaConsentimiento({ turno: t, nuevoEstado: 'pre_quirofano' })
      return
    }
    handleCambiarEstado(t.id, 'pre_quirofano')
  }

  const handleConfirmarExcepcionConsentimiento = () => {
    if (!alertaConsentimiento) return
    const justif = justificacionExcepcion.trim() || 'Urgencia o autorización médica documentada en sala'
    handleCambiarEstado(alertaConsentimiento.turno.id, alertaConsentimiento.nuevoEstado, {
      observaciones_intraoperatorias: `[Excepción Consentimiento]: ${justif}`
    })
    setAlertaConsentimiento(null)
    setJustificacionExcepcion('')
  }

  const handleReenviarConsentimientoDesdeAlerta = () => {
    if (!alertaConsentimiento) return
    setConsentimientoModalTurno(alertaConsentimiento.turno)
  }

  // Subir Protocolo Quirúrgico Oficial a Geclisa
  const handleSubirProtocoloGeclisa = async (turnoId: string, e: React.MouseEvent) => {
    e.stopPropagation()
    try {
      setSubiendoGeclisaId(turnoId)
      const res = await apiFetch(`/api/turnos-quirofano/${turnoId}/subir-parte-quirurgico-geclisa`, {
        method: 'POST',
        timeoutMs: 65000
      })
      const data = await res.json()
      if (res.ok && data.success) {
        setTurnos((prev) =>
          prev.map((t) =>
            t.id === turnoId
              ? {
                  ...t,
                  ...data.turno,
                  parte_quirurgico_geclisa_archivo_id: data.archivo_id,
                  parte_quirurgico_geclisa_sincronizado_at: data.sincronizado_at
                }
              : t
          )
        )
      } else {
        alert(data.detail || data.error || 'Error al subir protocolo a Geclisa')
      }
    } catch (err: any) {
      console.error('Error subiendo protocolo a Geclisa:', err)
      alert(err.message || 'Error de conexión con el servidor.')
    } finally {
      setSubiendoGeclisaId(null)
    }
  }

  // Eliminar Protocolo de Geclisa
  const handleEliminarProtocoloGeclisa = async (turnoId: string, e: React.MouseEvent) => {
    e.stopPropagation()
    if (!confirm('¿Desea eliminar el Protocolo Quirúrgico de la Historia Clínica en Geclisa? Podrá volver a subirlo tras realizar correcciones.')) {
      return
    }
    try {
      setDesvinculandoGeclisaId(turnoId)
      const res = await apiFetch(`/api/turnos-quirofano/${turnoId}/desvincular-documento-geclisa/parte_quirurgico`, {
        method: 'DELETE'
      })
      const data = await res.json()
      if (res.ok && data.success) {
        setTurnos((prev) =>
          prev.map((t) =>
            t.id === turnoId
              ? {
                  ...t,
                  ...data.turno,
                  parte_quirurgico_geclisa_archivo_id: null,
                  parte_quirurgico_geclisa_sincronizado_at: null
                }
              : t
          )
        )
      } else {
        alert(data.detail || data.error || 'Error al eliminar protocolo de Geclisa')
      }
    } catch (err: any) {
      console.error('Error eliminando protocolo de Geclisa:', err)
      alert(err.message || 'Error de conexión.')
    } finally {
      setDesvinculandoGeclisaId(null)
    }
  }

  // Subir Consentimiento Informado a Geclisa
  const handleSubirConsentimientoGeclisa = async (turnoId: string, e: React.MouseEvent) => {
    e.stopPropagation()
    try {
      setSubiendoConsentimientoId(turnoId)
      const res = await apiFetch(`/api/turnos-quirofano/${turnoId}/subir-consentimiento-geclisa`, {
        method: 'POST',
        timeoutMs: 65000
      })
      const data = await res.json()
      if (res.ok && data.success) {
        setTurnos((prev) =>
          prev.map((t) =>
            t.id === turnoId
              ? {
                  ...t,
                  ...data.turno,
                  consentimiento_geclisa_archivo_id: data.archivo_id,
                  consentimiento_geclisa_sincronizado_at: data.sincronizado_at
                }
              : t
          )
        )
      } else {
        alert(data.detail || data.error || 'Error al subir consentimiento a Geclisa')
      }
    } catch (err: any) {
      console.error('Error subiendo consentimiento a Geclisa:', err)
      alert(err.message || 'Error de conexión.')
    } finally {
      setSubiendoConsentimientoId(null)
    }
  }

  // Eliminar Consentimiento de Geclisa
  const handleEliminarConsentimientoGeclisa = async (turnoId: string, e: React.MouseEvent) => {
    e.stopPropagation()
    if (!confirm('¿Desea eliminar el Consentimiento Informado de la Historia Clínica en Geclisa? Podrá volver a subirlo tras realizar correcciones.')) {
      return
    }
    try {
      setDesvinculandoGeclisaId(turnoId)
      const res = await apiFetch(`/api/turnos-quirofano/${turnoId}/desvincular-documento-geclisa/consentimiento`, {
        method: 'DELETE'
      })
      const data = await res.json()
      if (res.ok && data.success) {
        setTurnos((prev) =>
          prev.map((t) =>
            t.id === turnoId
              ? {
                  ...t,
                  ...data.turno,
                  consentimiento_geclisa_archivo_id: null,
                  consentimiento_geclisa_sincronizado_at: null
                }
              : t
          )
        )
      } else {
        alert(data.detail || data.error || 'Error al eliminar consentimiento de Geclisa')
      }
    } catch (err: any) {
      console.error('Error eliminando consentimiento de Geclisa:', err)
      alert(err.message || 'Error de conexión.')
    } finally {
      setDesvinculandoGeclisaId(null)
    }
  }

  // Navegación de fechas en hora local (evita desfase UTC después de las 21:00 ART)
  const cambiarDia = (diasDelta: number) => {
    const d = new Date(fecha + 'T12:00:00')
    d.setDate(d.getDate() + diasDelta)
    const y = d.getFullYear()
    const m = String(d.getMonth() + 1).padStart(2, '0')
    const day = String(d.getDate()).padStart(2, '0')
    setFecha(`${y}-${m}-${day}`)
  }

  // Base por sala seleccionada (0 ms en memoria)
  const turnosPorSala = useMemo(() => {
    if (quirofanoFiltro === 'todos') return turnos
    return turnos.filter((t) => t.quirofano_id === quirofanoFiltro)
  }, [turnos, quirofanoFiltro])

  // Métricas del día (6 KPIs)
  const metricas = useMemo(() => {
    const total = turnosPorSala.length
    const programados = turnosPorSala.filter((t) => t.estado === 'programado').length
    const enEspera = turnosPorSala.filter((t) => t.estado === 'en_espera').length
    const preQuirofano = turnosPorSala.filter((t) => t.estado === 'pre_quirofano').length
    const enOperacion = turnosPorSala.filter((t) => t.estado === 'en_operacion').length
    const operados = turnosPorSala.filter((t) => t.estado === 'operado').length
    return { total, programados, enEspera, preQuirofano, enOperacion, operados }
  }, [turnosPorSala])

  // Lista dinámica de cirujanos activos en los turnos del día
  const cirujanosDisponibles = useMemo(() => {
    const map = new Map<string, string>()
    turnos.forEach((t) => {
      const cNom = (t.cirujano_nombre || '').trim()
      if (cNom && cNom.toLowerCase() !== 'a designar' && cNom.toLowerCase() !== 'sin asignar') {
        const key = cNom.toLowerCase()
        if (!map.has(key)) map.set(key, cNom)
      }
    })
    return Array.from(map.values()).sort((a, b) => a.localeCompare(b))
  }, [turnos])

  // Cirujano actual del usuario para botón rápido "Mis Cirugías"
  const miCirujanoCoincidente = useMemo(() => {
    if (!currentUserName) return null
    const cLow = currentUserName.toLowerCase()
    return cirujanosDisponibles.find((c) => {
      const cirLow = c.toLowerCase()
      return cirLow.includes(cLow) || cLow.includes(cirLow)
    }) || null
  }, [currentUserName, cirujanosDisponibles])

  // Filtrado reactivo por sala, cirujano, pestaña de estado múltiple y búsqueda en vivo
  const turnosFiltrados = useMemo(() => {
    return turnosPorSala.filter((t) => {
      const pac = t.pacientes || {}
      const q = busqueda.toLowerCase().trim()

      if (q) {
        const pacNom = (pac.nombre || '').toLowerCase()
        const pacDni = (pac.dni || '').toLowerCase()
        const cirNom = (t.cirujano_nombre || '').toLowerCase()
        const pracNom = (t.practica_nombre || '').toLowerCase()
        const matchText = pacNom.includes(q) || pacDni.includes(q) || cirNom.includes(q) || pracNom.includes(q)
        if (!matchText) return false
      }

      if (cirujanoFiltro !== 'todos') {
        const cirNom = (t.cirujano_nombre || '').toLowerCase()
        if (!cirNom.includes(cirujanoFiltro.toLowerCase())) return false
      }

      if (filtrosEstado.includes('todos')) return t.estado !== 'cancelado'
      return filtrosEstado.includes(t.estado)
    })
  }, [turnosPorSala, filtrosEstado, busqueda, cirujanoFiltro])

  const esMultiseleccionActiva = filtrosEstado.length > 1 && !filtrosEstado.includes('todos')

  return (
    <div className={`space-y-5 animate-fade-in ${
      modoOscuroQuirofano ? 'bg-[#070b14] text-slate-100 p-4 rounded-3xl border border-slate-800/80 shadow-2xl transition-all' : ''
    }`}>
      {/* 1. BARRA SUPERIOR DE CONTROL, FECHA, FILTRO Y BÚSQUEDA */}
      <div className={`border rounded-2xl p-4 shadow-sm flex flex-col lg:flex-row lg:items-center justify-between gap-4 transition-colors ${
        modoOscuroQuirofano
          ? 'bg-[#0e1626] border-slate-800 text-slate-100 shadow-none'
          : 'bg-[var(--card)] border-[var(--border)]'
      }`}>
        {/* Selector de Fecha */}
        <div className="flex flex-wrap items-center gap-2">
          <div className={`flex items-center rounded-xl p-1 border transition-colors ${
            modoOscuroQuirofano ? 'bg-[#090e1a] border-slate-800' : 'bg-slate-100 dark:bg-slate-800 border-[var(--border)]'
          }`}>
            <button
              onClick={() => cambiarDia(-1)}
              className="p-1.5 hover:bg-white dark:hover:bg-slate-700 rounded-lg text-[var(--secondary)] hover:text-[var(--foreground)] transition"
              title="Día anterior"
            >
              <ChevronLeft size={16} />
            </button>
            <button
              onClick={() => setFecha(getFechaHoyLocal())}
              className={`px-3 py-1 text-xs font-bold rounded-lg transition ${
                fecha === getFechaHoyLocal()
                  ? 'bg-blue-600 text-white shadow-sm'
                  : 'hover:bg-white dark:hover:bg-slate-700 text-[var(--secondary)]'
              }`}
            >
              Hoy
            </button>
            <button
              onClick={() => cambiarDia(1)}
              className="p-1.5 hover:bg-white dark:hover:bg-slate-700 rounded-lg text-[var(--secondary)] hover:text-[var(--foreground)] transition"
              title="Día siguiente"
            >
              <ChevronRight size={16} />
            </button>
          </div>

          <input
            type="date"
            value={fecha}
            onChange={(e) => setFecha(e.target.value)}
            className={`px-3 py-1.5 rounded-xl border text-xs font-mono font-bold outline-none focus:border-blue-500 transition-colors ${
              modoOscuroQuirofano
                ? 'bg-[#090e1a] border-slate-800 text-slate-200'
                : 'bg-slate-100 dark:bg-slate-800 border-[var(--border)] text-[var(--foreground)]'
            }`}
          />

          <div className="flex items-center gap-1 px-2.5 py-1 rounded-full bg-emerald-500/10 text-emerald-600 dark:text-emerald-400 border border-emerald-500/20 text-[10px] font-bold">
            <Radio size={12} className="animate-pulse text-emerald-500" />
            <span>En Vivo</span>
          </div>
        </div>

        {/* Buscador Rápido y Filtro por Quirófano */}
        <div className="flex flex-wrap items-center gap-2.5 flex-1 justify-end">
          {/* Input de Búsqueda Rápida */}
          <div className="relative w-full sm:w-64 md:w-72">
            <Search size={14} className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-400" />
            <input
              type="text"
              placeholder="Buscar por DNI, paciente, médico..."
              value={busqueda}
              onChange={(e) => setBusqueda(e.target.value)}
              className={`w-full pl-8 pr-7 py-2 rounded-xl border text-xs placeholder:text-slate-400 outline-none focus:border-blue-500 transition-colors ${
                modoOscuroQuirofano
                  ? 'bg-[#090e1a] border-slate-800 text-slate-100 focus:bg-[#070b14]'
                  : 'bg-slate-100 dark:bg-slate-800 border-[var(--border)] text-[var(--foreground)] focus:bg-white dark:focus:bg-slate-900'
              }`}
            />
            {busqueda && (
              <button
                type="button"
                onClick={() => setBusqueda('')}
                className="absolute right-2.5 top-1/2 -translate-y-1/2 text-slate-400 hover:text-[var(--foreground)]"
                title="Limpiar búsqueda"
              >
                <X size={14} />
              </button>
            )}
          </div>

          {/* Filtro por Quirófano (Sala) */}
          <select
            value={quirofanoFiltro}
            onChange={(e) => handleSeleccionarSala(e.target.value)}
            className={`px-3 py-2 rounded-xl border text-xs font-bold outline-none focus:border-blue-500 transition-colors ${
              modoOscuroQuirofano
                ? 'bg-[#090e1a] border-slate-800 text-slate-200'
                : 'bg-slate-100 dark:bg-slate-800 border-[var(--border)] text-[var(--foreground)]'
            }`}
            title="Filtrar por Sala de Quirófano"
          >
            <option value="todos">Todas las Salas</option>
            {quirofanos.map((q) => (
              <option key={q.id} value={q.id}>
                {q.nombre} ({q.codigo})
              </option>
            ))}
          </select>

          {/* Filtro por Personal / Cirujano con Persistencia en LocalStorage */}
          <div className="flex items-center gap-1.5">
            <select
              value={cirujanoFiltro}
              onChange={(e) => handleSeleccionarCirujano(e.target.value)}
              className={`px-3 py-2 rounded-xl border text-xs font-bold outline-none focus:border-blue-500 transition-colors max-w-[190px] truncate ${
                cirujanoFiltro !== 'todos'
                  ? 'bg-blue-500/15 border-blue-500 text-blue-600 dark:text-blue-300 ring-1 ring-blue-500/40'
                  : modoOscuroQuirofano
                  ? 'bg-[#090e1a] border-slate-800 text-slate-200'
                  : 'bg-slate-100 dark:bg-slate-800 border-[var(--border)] text-[var(--foreground)]'
              }`}
              title="Filtrar por Médico Cirujano"
            >
              <option value="todos">Todos los Cirujanos</option>
              {cirujanosDisponibles.map((c) => (
                <option key={c} value={c}>
                  {c}
                </option>
              ))}
            </select>

            {/* Botón Rápido 'Mis Cirugías' si coincide con el usuario logueado */}
            {miCirujanoCoincidente && (
              <button
                type="button"
                onClick={() => handleSeleccionarCirujano(cirujanoFiltro === miCirujanoCoincidente ? 'todos' : miCirujanoCoincidente)}
                className={`px-2.5 py-2 rounded-xl border text-xs font-extrabold flex items-center gap-1 transition-all shadow-xs ${
                  cirujanoFiltro === miCirujanoCoincidente
                    ? 'bg-blue-600 text-white border-blue-500 shadow-blue-500/30'
                    : 'bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-300 border-[var(--border)] hover:bg-blue-500/10 hover:text-blue-600'
                }`}
                title={`Ver exclusivamente mis cirugías de hoy (${miCirujanoCoincidente})`}
              >
                <Stethoscope size={13} />
                <span className="hidden xl:inline">Mis Cirugías</span>
              </button>
            )}
          </div>

          {/* Botón Modo Quirófano Oscuro */}
          <button
            type="button"
            onClick={toggleModoOscuro}
            className={`px-3 py-2 rounded-xl border text-xs font-bold flex items-center gap-1.5 transition shadow-sm ${
              modoOscuroQuirofano
                ? 'bg-amber-500/20 text-amber-300 border-amber-500/40 shadow-amber-500/10'
                : 'bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-300 border-[var(--border)] hover:bg-slate-200 dark:hover:bg-slate-700'
            }`}
            title="Alternar Modo Quirófano de Ultra-Bajo Brillo (óptimo para microcirugía ocular tenue)"
          >
            {modoOscuroQuirofano ? <Sun size={15} className="text-amber-400" /> : <Moon size={15} />}
            <span className="hidden md:inline">{modoOscuroQuirofano ? 'Modo Normal' : 'Modo Quirófano'}</span>
          </button>

          {/* Botón Pantalla Completa / Kiosco TV */}
          <button
            type="button"
            onClick={togglePantallaCompleta}
            className={`p-2 rounded-xl border text-xs font-bold flex items-center transition shadow-sm ${
              esPantallaCompleta
                ? 'bg-blue-600 text-white border-blue-500'
                : 'bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-300 border-[var(--border)] hover:bg-slate-200 dark:hover:bg-slate-700'
            }`}
            title={esPantallaCompleta ? 'Salir de pantalla completa' : 'Modo Kiosco / Pantalla Completa para Smart TV o monitor de pared'}
          >
            {esPantallaCompleta ? <Minimize2 size={15} /> : <Maximize2 size={15} />}
          </button>

          <button
            type="button"
            onClick={() => setMostrarModalGuiaS224(true)}
            className="px-3 py-2 bg-blue-500/10 hover:bg-blue-500/20 text-blue-600 dark:text-blue-400 rounded-xl border border-blue-500/30 text-xs font-bold flex items-center gap-1.5 transition shadow-sm"
            title="Guía de configuración y probador en vivo para escáner ProSoft S224 (2.4 GHz USB)"
          >
            <Barcode size={15} />
            <span className="hidden sm:inline">Escáner S224</span>
            <span
              className={`w-2 h-2 rounded-full ${estaEscaneando ? 'bg-emerald-400 scale-125' : 'bg-emerald-500 animate-pulse'}`}
              title="Escáner listo y escuchando ráfagas"
            />
          </button>

          <button
            type="button"
            onClick={() => setMostrarModalAgendasWA(true)}
            className="px-3 py-2 bg-sky-500/10 hover:bg-sky-500/20 text-sky-700 dark:text-sky-300 rounded-xl border border-sky-500/30 text-xs font-bold flex items-center gap-1.5 transition shadow-sm"
            title="Enviar agendas quirúrgicas en PDF por WhatsApp a los prestadores"
          >
            <Send size={15} />
            <span className="hidden sm:inline">Agendas WA</span>
          </button>

          <button
            type="button"
            onClick={() => {
              setTurnoParaCartel(null)
              setMostrarModalCartelesA4(true)
            }}
            className="px-3 py-2 bg-purple-500/10 hover:bg-purple-500/20 text-purple-700 dark:text-purple-300 rounded-xl border border-purple-500/30 text-xs font-bold flex items-center gap-1.5 transition shadow-sm"
            title="Imprimir carteles distintivos autoadhesivos de pecho para pre-quirófano en hoja A4 (Láser B&W)"
          >
            <Printer size={15} />
            <span className="hidden sm:inline">Carteles A4</span>
          </button>

          <button
            type="button"
            onClick={() => setMostrarModalPlanillaA4(true)}
            className="px-3 py-2 bg-indigo-500/10 hover:bg-indigo-500/20 text-indigo-700 dark:text-indigo-300 rounded-xl border border-indigo-500/30 text-xs font-bold flex items-center gap-1.5 transition shadow-sm"
            title="Emitir Planilla Quirúrgica Operativa Diaria de Control y LIO en formato A4 Landscape"
          >
            <FileText size={15} />
            <span className="hidden sm:inline">Planilla A4</span>
          </button>

          <button
            type="button"
            onClick={() => setMostrarModalCamara(true)}
            className="px-3 py-2 bg-slate-100 dark:bg-slate-800 hover:bg-slate-200 dark:hover:bg-slate-700 text-emerald-600 dark:text-emerald-400 rounded-xl border border-emerald-500/30 text-xs font-bold flex items-center gap-1.5 transition shadow-sm"
            title="Escanear pulsera QR con cámara integrada o móvil"
          >
            <Camera size={15} />
            <span className="hidden sm:inline">Cámara</span>
          </button>

          <button
            onClick={() => fetchTurnosDia(true)}
            disabled={cargando || sincronizando}
            className="p-2 bg-slate-100 dark:bg-slate-800 hover:bg-slate-200 dark:hover:bg-slate-700 text-slate-600 dark:text-slate-300 rounded-xl border border-[var(--border)] transition"
            title="Refrescar datos en vivo"
          >
            <RefreshCw size={15} className={(cargando || sincronizando) ? 'animate-spin text-blue-600' : ''} />
          </button>
        </div>
      </div>

      {/* BANNER HUD DE LECTURA DE ESCÁNER EN VIVO */}
      {hudEscaneoLio && (
        <div className="bg-blue-600 text-white px-4 py-3 rounded-2xl shadow-xl flex items-center justify-between gap-4 animate-scale-in border border-blue-400/40">
          <div className="flex items-center gap-3">
            <div className="w-8 h-8 rounded-xl bg-white/20 flex items-center justify-center shrink-0">
              <Barcode size={18} className="text-white" />
            </div>
            <div>
              <div className="text-xs font-bold flex items-center gap-2">
                <span>{hudEscaneoLio.texto} capturado por ProSoft S224</span>
                <span className="px-2 py-0.5 rounded-full bg-white/20 text-[10px] uppercase font-mono">
                  En Memoria
                </span>
              </div>
              <div className="text-[11px] text-blue-100 flex flex-wrap gap-3 mt-0.5">
                {hudEscaneoLio.gtin && <span>GTIN: <b className="font-mono text-white">{hudEscaneoLio.gtin}</b></span>}
                {hudEscaneoLio.lote && <span>Lote: <b className="font-mono text-white">{hudEscaneoLio.lote}</b></span>}
                {hudEscaneoLio.vto && <span>Vto: <b className="font-mono text-white">{hudEscaneoLio.vto}</b></span>}
              </div>
            </div>
          </div>
          <button
            onClick={() => setHudEscaneoLio(null)}
            className="p-1 text-white/80 hover:text-white rounded-lg hover:bg-white/10 transition"
          >
            <X size={16} />
          </button>
        </div>
      )}

      {/* 2. KPI COUNTERS INTERACTIVOS (6 KPIs: Por Llegar, Espera, Pre-Qx, Quirófano, Operados, Todos) */}
      <div className="space-y-2">
        <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3">
          {/* KPI 1: Por Llegar / Citados */}
          <button
            type="button"
            onClick={(e) => handleKpiClick('programado', e)}
            className={`p-3.5 rounded-2xl border text-left transition-all duration-200 flex items-center justify-between cursor-pointer select-none ${
              esKpiActivo('programado')
                ? 'bg-blue-500/15 border-blue-500 ring-2 ring-blue-500/30 shadow-md'
                : 'bg-slate-100/60 dark:bg-slate-800/40 border-[var(--border)] hover:border-blue-400/60 opacity-85 hover:opacity-100'
            }`}
            title="💡 Clic simple: Ver solo Por Llegar • Ctrl + Clic: Sumar a selección • Shift + Clic: Selección de rango"
          >
            <div>
              <div className="flex items-center gap-1.5">
                <span className="w-2 h-2 rounded-full bg-blue-500" />
                <p className="text-[10px] font-extrabold uppercase tracking-wide text-blue-600 dark:text-blue-400">
                  Por Llegar
                </p>
              </div>
              <p className="text-2xl font-extrabold text-[var(--foreground)] font-mono mt-1">
                {metricas.programados}
              </p>
            </div>
            <Clock size={22} className={esKpiActivo('programado') ? 'text-blue-600' : 'text-blue-400 opacity-60'} />
          </button>

          {/* KPI 2: En Sala de Espera */}
          <button
            type="button"
            onClick={(e) => handleKpiClick('en_espera', e)}
            className={`p-3.5 rounded-2xl border text-left transition-all duration-200 flex items-center justify-between cursor-pointer select-none ${
              esKpiActivo('en_espera')
                ? 'bg-amber-500/20 border-amber-500 ring-2 ring-amber-500/30 shadow-md'
                : 'bg-amber-500/5 border-amber-500/20 hover:border-amber-400 opacity-85 hover:opacity-100'
            }`}
            title="💡 Clic simple: Ver solo En Espera • Ctrl + Clic: Sumar a selección • Shift + Clic: Selección de rango"
          >
            <div>
              <div className="flex items-center gap-1.5">
                <span className="w-2 h-2 rounded-full bg-amber-500 animate-ping" />
                <p className="text-[10px] font-extrabold uppercase tracking-wide text-amber-600 dark:text-amber-400">
                  En Espera
                </p>
              </div>
              <p className="text-2xl font-extrabold text-amber-600 dark:text-amber-400 font-mono mt-1">
                {metricas.enEspera}
              </p>
            </div>
            <Activity size={22} className={esKpiActivo('en_espera') ? 'text-amber-600' : 'text-amber-500 opacity-60'} />
          </button>

          {/* KPI 3: Pre-Quirófano (NUEVO) */}
          <button
            type="button"
            onClick={(e) => handleKpiClick('pre_quirofano', e)}
            className={`p-3.5 rounded-2xl border text-left transition-all duration-200 flex items-center justify-between cursor-pointer select-none ${
              esKpiActivo('pre_quirofano')
                ? 'bg-cyan-500/20 border-cyan-500 ring-2 ring-cyan-500/30 shadow-md'
                : 'bg-cyan-500/5 border-cyan-500/20 hover:border-cyan-400 opacity-85 hover:opacity-100'
            }`}
            title="💡 Clic simple: Ver solo Pre-Quirófano • Ctrl + Clic: Sumar a selección • Shift + Clic: Selección de rango"
          >
            <div>
              <div className="flex items-center gap-1.5">
                <span className="w-2 h-2 rounded-full bg-cyan-500 animate-pulse" />
                <p className="text-[10px] font-extrabold uppercase tracking-wide text-cyan-600 dark:text-cyan-400">
                  Pre-Quirófano
                </p>
              </div>
              <p className="text-2xl font-extrabold text-cyan-600 dark:text-cyan-400 font-mono mt-1">
                {metricas.preQuirofano}
              </p>
            </div>
            <Sparkles size={22} className={esKpiActivo('pre_quirofano') ? 'text-cyan-600' : 'text-cyan-500 opacity-70'} />
          </button>

          {/* KPI 4: En Quirófano */}
          <button
            type="button"
            onClick={(e) => handleKpiClick('en_operacion', e)}
            className={`p-3.5 rounded-2xl border text-left transition-all duration-200 flex items-center justify-between cursor-pointer select-none ${
              esKpiActivo('en_operacion')
                ? 'bg-purple-500/20 border-purple-500 ring-2 ring-purple-500/30 shadow-md'
                : 'bg-purple-500/5 border-purple-500/20 hover:border-purple-400 opacity-85 hover:opacity-100'
            }`}
            title="💡 Clic simple: Ver solo En Quirófano • Ctrl + Clic: Sumar a selección • Shift + Clic: Selección de rango"
          >
            <div>
              <div className="flex items-center gap-1.5">
                <span className="w-2 h-2 rounded-full bg-purple-500 animate-pulse" />
                <p className="text-[10px] font-extrabold uppercase tracking-wide text-purple-600 dark:text-purple-400">
                  En Quirófano
                </p>
              </div>
              <p className="text-2xl font-extrabold text-purple-600 dark:text-purple-400 font-mono mt-1">
                {metricas.enOperacion}
              </p>
            </div>
            <Timer size={22} className={esKpiActivo('en_operacion') ? 'text-purple-600 animate-spin' : 'text-purple-500 opacity-70'} />
          </button>

          {/* KPI 5: Operados / Concluidos */}
          <button
            type="button"
            onClick={(e) => handleKpiClick('operado', e)}
            className={`p-3.5 rounded-2xl border text-left transition-all duration-200 flex items-center justify-between cursor-pointer select-none ${
              esKpiActivo('operado')
                ? 'bg-emerald-500/20 border-emerald-500 ring-2 ring-emerald-500/30 shadow-md'
                : 'bg-emerald-500/5 border-emerald-500/20 hover:border-emerald-400 opacity-85 hover:opacity-100'
            }`}
            title="💡 Clic simple: Ver solo Operados • Ctrl + Clic: Sumar a selección • Shift + Clic: Selección de rango"
          >
            <div>
              <div className="flex items-center gap-1.5">
                <span className="w-2 h-2 rounded-full bg-emerald-500" />
                <p className="text-[10px] font-extrabold uppercase tracking-wide text-emerald-600 dark:text-emerald-400">
                  Operados
                </p>
              </div>
              <p className="text-2xl font-extrabold text-emerald-600 dark:text-emerald-400 font-mono mt-1">
                {metricas.operados}
              </p>
            </div>
            <CheckCircle2 size={22} className={esKpiActivo('operado') ? 'text-emerald-600' : 'text-emerald-500 opacity-70'} />
          </button>

          {/* KPI 6: Todos / Total */}
          <button
            type="button"
            onClick={(e) => handleKpiClick('todos', e)}
            className={`p-3.5 rounded-2xl border text-left transition-all duration-200 flex items-center justify-between cursor-pointer select-none ${
              esKpiActivo('todos')
                ? 'bg-slate-200/80 dark:bg-slate-700/80 border-slate-400 dark:border-slate-500 ring-2 ring-slate-400/30 shadow-md'
                : 'bg-slate-100/40 dark:bg-slate-800/20 border-[var(--border)] hover:border-slate-400 opacity-80 hover:opacity-100'
            }`}
            title="Ver todos los turnos del día sin filtros"
          >
            <div>
              <div className="flex items-center gap-1.5">
                <ListFilter size={12} className="text-slate-500" />
                <p className="text-[10px] font-extrabold uppercase tracking-wide text-slate-500 dark:text-slate-400">
                  Todos
                </p>
              </div>
              <p className="text-2xl font-extrabold text-[var(--foreground)] font-mono mt-1">
                {metricas.total}
              </p>
            </div>
            <Calendar size={22} className={esKpiActivo('todos') ? 'text-slate-700 dark:text-slate-200' : 'text-slate-400 opacity-60'} />
          </button>
        </div>

        {/* Banner Informativo de Selección Múltiple Activa */}
        {esMultiseleccionActiva && (
          <div className="flex flex-wrap items-center justify-between gap-2 bg-gradient-to-r from-blue-500/10 to-indigo-500/10 dark:from-blue-950/40 dark:to-indigo-950/40 border border-blue-300 dark:border-blue-800 rounded-xl px-3.5 py-2 text-xs font-semibold text-blue-900 dark:text-blue-200 shadow-sm animate-fade-in">
            <div className="flex items-center gap-2">
              <Layers size={15} className="text-blue-600 dark:text-blue-400" />
              <span>
                Filtro múltiple activo (<b>{filtrosEstado.length} estados</b>):{' '}
                <span className="font-extrabold text-blue-700 dark:text-blue-300">
                  {filtrosEstado.map((e) => NOMBRES_ESTADOS[e] || e).join(' + ')}
                </span>{' '}
                • <b>{turnosFiltrados.length} cirugías</b>
              </span>
            </div>
            <div className="flex items-center gap-2">
              <span className="text-[10px] opacity-75 hidden sm:inline">Tip: Usa Ctrl + Clic para agregar/quitar filtros</span>
              <button
                type="button"
                onClick={() => guardarFiltros(['programado'])}
                className="px-2.5 py-1 rounded-lg bg-blue-600 hover:bg-blue-700 text-white text-[11px] font-bold transition flex items-center gap-1 shadow-sm"
              >
                <X size={12} />
                <span>Restablecer a Por Llegar</span>
              </button>
            </div>
          </div>
        )}
      </div>

      {/* BARRA INFORMATIVA DE FILTROS ACTIVOS */}
      {(quirofanoFiltro !== 'todos' || cirujanoFiltro !== 'todos' || !filtrosEstado.includes('todos') || busqueda) && (
        <div className="flex flex-wrap items-center justify-between gap-2 px-3.5 py-2 rounded-2xl bg-blue-500/10 border border-blue-500/20 text-xs text-blue-700 dark:text-blue-300 animate-fade-in shadow-xs">
          <div className="flex items-center gap-2 flex-wrap">
            <span className="font-extrabold flex items-center gap-1 text-[11px] uppercase tracking-wide">
              Filtros activos:
            </span>
            {quirofanoFiltro !== 'todos' && (
              <span className="font-bold bg-white dark:bg-slate-800 px-2 py-0.5 rounded-lg border border-blue-400/30 shadow-xs flex items-center gap-1">
                Sala: {quirofanos.find((q) => q.id === quirofanoFiltro)?.nombre || quirofanoFiltro}
                <button
                  onClick={() => handleSeleccionarSala('todos')}
                  className="hover:text-red-500 font-bold ml-0.5"
                  title="Quitar filtro de sala"
                >
                  ✕
                </button>
              </span>
            )}
            {cirujanoFiltro !== 'todos' && (
              <span className="font-bold bg-white dark:bg-slate-800 px-2 py-0.5 rounded-lg border border-blue-400/30 shadow-xs flex items-center gap-1">
                Cirujano: {cirujanoFiltro}
                <button
                  onClick={() => handleSeleccionarCirujano('todos')}
                  className="hover:text-red-500 font-bold ml-0.5"
                  title="Quitar filtro de cirujano"
                >
                  ✕
                </button>
              </span>
            )}
            {!filtrosEstado.includes('todos') && (
              <span className="font-bold bg-white dark:bg-slate-800 px-2 py-0.5 rounded-lg border border-blue-400/30 shadow-xs flex items-center gap-1">
                Estados: {filtrosEstado.map((st) => NOMBRES_ESTADOS[st] || st).join(', ')}
                <button
                  onClick={() => guardarFiltros(['todos'])}
                  className="hover:text-red-500 font-bold ml-0.5"
                  title="Ver todos los estados"
                >
                  ✕
                </button>
              </span>
            )}
            {busqueda && (
              <span className="font-bold bg-white dark:bg-slate-800 px-2 py-0.5 rounded-lg border border-blue-400/30 shadow-xs flex items-center gap-1">
                Texto: "{busqueda}"
                <button
                  onClick={() => setBusqueda('')}
                  className="hover:text-red-500 font-bold ml-0.5"
                  title="Limpiar búsqueda"
                >
                  ✕
                </button>
              </span>
            )}
          </div>
          <button
            type="button"
            onClick={handleLimpiarTodosLosFiltros}
            className="text-[11px] font-bold text-blue-700 dark:text-blue-300 hover:text-red-600 dark:hover:text-red-400 flex items-center gap-1 underline underline-offset-2 transition-colors cursor-pointer"
          >
            <FilterX size={13} />
            <span>Restablecer todo</span>
          </button>
        </div>
      )}

      {/* 3. LISTADO DE CIRUGÍAS FILTRADO EN TIEMPO REAL */}
      {cargando ? (
        <div className="space-y-3.5" aria-label="Cargando pizarra quirúrgica">
          {[1, 2, 3].map((idx) => (
            <div
              key={idx}
              className="p-4 rounded-2xl border border-[var(--border)] bg-[var(--card)] animate-pulse flex flex-col lg:flex-row lg:items-center justify-between gap-4"
            >
              <div className="space-y-2.5 flex-1">
                <div className="flex items-center gap-2">
                  <div className="h-5 w-16 rounded-lg bg-slate-200 dark:bg-slate-800" />
                  <div className="h-5 w-32 rounded-lg bg-slate-200 dark:bg-slate-800" />
                  <div className="h-5 w-24 rounded-full bg-slate-200 dark:bg-slate-800" />
                </div>
                <div className="h-5 w-64 rounded bg-slate-200 dark:bg-slate-800" />
                <div className="h-4 w-48 rounded bg-slate-200 dark:bg-slate-800" />
              </div>
              <div className="flex items-center gap-2">
                <div className="h-9 w-28 rounded-xl bg-slate-200 dark:bg-slate-800" />
                <div className="h-9 w-24 rounded-xl bg-slate-200 dark:bg-slate-800" />
              </div>
            </div>
          ))}
        </div>
      ) : errorCarga ? (
        <div className="p-8 text-center bg-rose-50 dark:bg-rose-950/20 border border-rose-300 dark:border-rose-800 rounded-2xl space-y-3">
          <p className="text-sm font-bold text-rose-700 dark:text-rose-300">
            No se pudieron cargar los turnos de la pizarra
          </p>
          <p className="text-xs text-rose-600/90 dark:text-rose-400 font-mono">
            {errorCarga}
          </p>
          <button
            type="button"
            onClick={() => fetchTurnosDia(false)}
            className="px-4 py-2 rounded-xl bg-rose-600 hover:bg-rose-700 text-white text-xs font-bold shadow-sm transition"
          >
            Reintentar carga
          </button>
        </div>
      ) : turnosPorSala.length === 0 ? (
        <div className="p-12 text-center text-xs text-[var(--secondary)] bg-[var(--card)] border border-dashed rounded-2xl">
          No hay turnos quirúrgicos programados para la fecha seleccionada ({formatDateArg(fecha)}).
        </div>
      ) : turnosFiltrados.length === 0 ? (
        <div className="p-10 text-center bg-[var(--card)] border border-dashed border-[var(--border)] rounded-2xl space-y-3">
          <p className="text-sm font-bold text-[var(--foreground)]">
            {busqueda
              ? `No se encontraron cirugías que coincidan con "${busqueda}".`
              : filtrosEstado.length === 1 && filtrosEstado[0] === 'programado'
              ? 'No hay pacientes pendientes por llegar en este momento.'
              : filtrosEstado.length === 1 && filtrosEstado[0] === 'en_espera'
              ? 'No hay pacientes en sala de espera actualmente.'
              : filtrosEstado.length === 1 && filtrosEstado[0] === 'pre_quirofano'
              ? 'No hay pacientes en pre-quirófano en este momento.'
              : filtrosEstado.length === 1 && filtrosEstado[0] === 'en_operacion'
              ? 'No hay cirugías en curso en este momento.'
              : 'No hay cirugías que coincidan con los filtros seleccionados.'}
          </p>
          <div className="flex items-center justify-center gap-2">
            {busqueda && (
              <button
                type="button"
                onClick={() => setBusqueda('')}
                className="px-3 py-1.5 rounded-xl bg-slate-100 dark:bg-slate-800 text-xs font-bold hover:bg-slate-200 dark:hover:bg-slate-700 transition"
              >
                Limpiar Búsqueda
              </button>
            )}
            {!filtrosEstado.includes('todos') && (
              <button
                type="button"
                onClick={() => guardarFiltros(['todos'])}
                className="px-3 py-1.5 rounded-xl bg-blue-600 text-white text-xs font-bold hover:bg-blue-700 shadow-sm transition"
              >
                Ver Todas las Cirugías ({metricas.total})
              </button>
            )}
          </div>
        </div>
      ) : (
        <div className="space-y-3.5">
          {turnosFiltrados.map((t) => {
            const pac = t.pacientes || {}
            const q = t.quirofanos || {}
            const duracionEstimada = t.duracion_minutos || 20
            const esProgramado = t.estado === 'programado'
            const esEnEspera = t.estado === 'en_espera'
            const esPreQuirofano = t.estado === 'pre_quirofano'
            const esEnOperacion = t.estado === 'en_operacion'
            const esOperado = t.estado === 'operado'
            const esReprogramar = t.estado === 'reprogramar'

            // Borde Lateral de Alto Contraste (5px) según Estado
            const borderCls = esReprogramar
              ? 'border-l-[5px] border-l-rose-500 border-y-rose-300/60 dark:border-y-rose-900/60 border-r-rose-300/60 dark:border-r-rose-900/60 bg-rose-50/30 dark:bg-rose-950/20 ring-2 ring-rose-500/30'
              : esEnOperacion
              ? 'border-l-[5px] border-l-purple-600 border-y-purple-200 dark:border-y-purple-900 border-r-purple-200 dark:border-r-purple-900 bg-purple-50/25 dark:bg-purple-950/15 ring-2 ring-purple-500/20'
              : esPreQuirofano
              ? 'border-l-[5px] border-l-cyan-500 border-y-cyan-200 dark:border-y-cyan-900 border-r-cyan-200 dark:border-r-cyan-900 bg-cyan-50/20 dark:bg-cyan-950/10'
              : esEnEspera
              ? 'border-l-[5px] border-l-amber-500 border-y-amber-200 dark:border-y-amber-900 border-r-amber-200 dark:border-r-amber-900 bg-amber-50/20 dark:bg-amber-950/10'
              : esOperado
              ? 'border-l-[5px] border-l-emerald-500 border-y-emerald-200/60 dark:border-y-emerald-900/60 border-r-emerald-200/60 dark:border-r-emerald-900/60 bg-emerald-50/10 dark:bg-emerald-950/5 opacity-95'
              : 'border-l-[5px] border-l-blue-500 border-y-[var(--border)] border-r-[var(--border)] bg-[var(--card)]'

            const minutosEsperando = esEnEspera ? calcularMinutosTranscurridos(t.llegada_at) : 0
                    const esperaInfo = esEnEspera ? formatearTiempoEsperaSeguro(t.llegada_at, fecha) : null
            const minutosPreQx = esPreQuirofano ? calcularMinutosTranscurridos(t.ingreso_pre_quirofano_at || t.llegada_at) : 0

            return (
              <div
                key={t.id}
                onClick={() => setTurnoModalDetalle(t)}
                className={`p-4 rounded-2xl border transition-all duration-200 shadow-sm flex flex-col lg:flex-row lg:items-center justify-between gap-4 cursor-pointer hover:shadow-md ${borderCls}`}
                title="💡 Clic para abrir Ficha de Programación, Historia Clínica e Indicaciones Médicas de Geclisa"
              >
                {/* Bloque Izquierdo: Horario, Sala, Paciente y Cirugía */}
                <div className="space-y-2.5 flex-1 min-w-0">
                  {/* Fila 1: Horario + Sala + Badges de Trazabilidad */}
                  <div className="flex flex-wrap items-center gap-2">
                    <div className="flex items-center gap-1.5 px-2.5 py-1 rounded-xl bg-blue-600 text-white text-xs font-mono font-extrabold shadow-sm">
                      <Clock size={13} />
                      <span>{String(t.hora_inicio).slice(0, 5)} hs</span>
                    </div>

                    <span className="text-xs font-bold text-[var(--foreground)] px-2.5 py-0.5 rounded-lg bg-slate-100 dark:bg-slate-800 border border-[var(--border)]">
                      {q.nombre || 'Quirófano'}
                    </span>

                    <span className="text-[11px] font-semibold text-[var(--secondary)]">
                      ⏱ {duracionEstimada} min estimados
                    </span>

                    {/* Badge Lateralidad Ocular */}
                    <span className="px-2 py-0.5 rounded-md bg-indigo-50 dark:bg-indigo-950/60 text-indigo-700 dark:text-indigo-300 border border-indigo-200 dark:border-indigo-800 text-[11px] font-extrabold">
                      {t.ojo === 'OD' ? 'Ojo Derecho (OD)' : t.ojo === 'OI' ? 'Ojo Izquierdo (OI)' : 'Ambos Ojos (AO)'}
                    </span>

                    {/* Badge de Llegada / Espera */}
                    {t.llegada_at && (
                      <span className="text-[11px] font-mono text-emerald-600 dark:text-emerald-400 font-semibold">
                        Llegó: {formatearHoraConFechaSiDifiere(t.llegada_at, fecha)}
                      </span>
                    )}

                    {/* Badge Dinámico de Alerta WhatsApp Reprogramación */}
                    {esReprogramar && (
                      <span className="px-2.5 py-0.5 rounded-lg text-xs font-extrabold flex items-center gap-1.5 bg-rose-500/20 text-rose-600 dark:text-rose-300 border border-rose-500/40 animate-pulse shadow-sm">
                        <Phone size={12} className="text-rose-500 shrink-0" />
                        <span>⚠️ Solicitó Reprogramar por WhatsApp</span>
                      </span>
                    )}

                    {/* Badge Dinámico de Tiempo en Espera */}
                    {esEnEspera && (
                      <span className={`px-2.5 py-0.5 rounded-lg text-xs font-bold flex items-center gap-1 border ${
                        esperaInfo?.esFechaAnterior
                          ? 'bg-amber-500/10 text-amber-600 dark:text-amber-400 border-amber-500/30'
                          : minutosEsperando > 40
                          ? 'bg-rose-100 dark:bg-rose-950 text-rose-700 dark:text-rose-300 border-rose-300 dark:border-rose-800 animate-pulse'
                          : 'bg-amber-100 dark:bg-amber-950 text-amber-800 dark:text-amber-300 border-amber-300 dark:border-amber-700'
                      }`}>
                        <Clock size={12} />
                        <span>{esperaInfo?.texto || `Esperando hace ${minutosEsperando} min`}</span>
                      </span>
                    )}

                    {/* Badge Dinámico de Tiempo en Pre-Quirófano */}
                    {esPreQuirofano && (
                      <span className={`px-2.5 py-0.5 rounded-lg text-xs font-bold flex items-center gap-1 border ${
                        minutosPreQx > 30
                          ? 'bg-rose-100 dark:bg-rose-950 text-rose-700 dark:text-rose-300 border-rose-300 dark:border-rose-800 animate-pulse'
                          : 'bg-cyan-100 dark:bg-cyan-950 text-cyan-800 dark:text-cyan-300 border-cyan-300 dark:border-cyan-700'
                      }`}>
                        <Sparkles size={12} />
                        <span>En Pre-Qx hace {minutosPreQx} min</span>
                      </span>
                    )}
                  </div>

                  {/* Fila 2: Paciente & Cirugía */}
                  <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
                    <h3 className="text-base font-extrabold text-[var(--foreground)] tracking-tight">
                      {pac.nombre || 'Paciente sin nombre'}
                    </h3>
                    <span className="text-xs text-[var(--secondary)] font-mono">DNI: {pac.dni || 'S/D'}</span>
                    {pac.telefono && (
                      <span className="text-xs text-[var(--secondary)] flex items-center gap-1">
                        <Phone size={11} /> {pac.telefono}
                      </span>
                    )}
                    <span className="text-xs px-2 py-0.5 rounded bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-300 font-medium">
                      {t.obra_social || pac.obra_social || 'Particular'}
                    </span>
                  </div>

                  <p className="text-xs font-semibold text-blue-700 dark:text-blue-300 flex items-center gap-1.5">
                    <Scissors size={13} />
                    <span>{t.practica_nombre || 'Cirugía Oftalmológica'}</span>
                  </p>

                  {/* Fila 3: Equipo Médico & Consentimiento */}
                  <div className="flex flex-wrap items-center gap-x-4 gap-y-1.5 text-xs text-[var(--secondary)] pt-1 border-t border-[var(--border)]">
                    <div>
                      👨‍⚕️ <b>Cirujano:</b> {t.cirujano_nombre || 'No asignado'}
                    </div>
                    {t.medico_derivador_nombre && (
                      <div>
                        📥 <b>Derivador:</b> {t.medico_derivador_nombre}
                      </div>
                    )}
                    {t.anestesiologo_nombre && (
                      <div>
                        💉 <b>Anestesista:</b> {t.anestesiologo_nombre}
                      </div>
                    )}
                    {t.instrumentador_nombre && (
                      <div>
                        ✂ <b>Instrumentador:</b> {t.instrumentador_nombre}
                      </div>
                    )}

                    {/* Información del Lente LIO */}
                    {t.lleva_lente && (
                      <div className="flex flex-wrap items-center gap-1.5 px-2 py-1 rounded-lg bg-blue-50/80 dark:bg-blue-950/40 text-blue-800 dark:text-blue-200 border border-blue-200 dark:border-blue-800/80 text-[11px] font-bold">
                        {t.estado === 'operado' ? (
                          <span className="inline-flex items-center gap-1 text-emerald-600 dark:text-emerald-400 font-extrabold">
                            <CheckCircle2 size={12} className="text-emerald-500" />
                            <span>LIO Implantado:</span>
                          </span>
                        ) : t.lio_calculado ? (
                          <span className="inline-flex items-center gap-1 text-cyan-600 dark:text-cyan-400 font-extrabold">
                            <CheckCircle2 size={12} className="text-cyan-500" />
                            <span>LIO Calculado:</span>
                          </span>
                        ) : (
                          <span className="inline-flex items-center gap-1 text-amber-600 dark:text-amber-400 font-extrabold">
                            <AlertCircle size={12} className="text-amber-500" />
                            <span>LIO Pendiente:</span>
                          </span>
                        )}
                        <span className="font-extrabold">{t.lente_tipo || 'Estándar'}</span>
                        {t.lente_dioptria && <span className="font-mono text-blue-600 dark:text-blue-400">({t.lente_dioptria} D)</span>}
                        {t.es_torico && (
                          <span className="text-indigo-600 dark:text-indigo-300 font-extrabold">
                            • T{t.lente_torico_valor || 0} ({t.lente_torico_eje || 90}°)
                          </span>
                        )}
                        {Array.isArray(t.lio_calculo_opciones) && t.lio_calculo_opciones.length > 1 && (
                          <span className="px-1.5 py-0.2 rounded bg-cyan-100 dark:bg-cyan-950 text-cyan-700 dark:text-cyan-300 text-[10px] font-extrabold">
                            {t.lio_calculo_opciones.length} opciones
                          </span>
                        )}
                        {t.lio_stock_reservado ? (
                          <span className="px-1.5 py-0.2 rounded bg-purple-100 dark:bg-purple-950 text-purple-700 dark:text-purple-300 text-[10px] font-extrabold flex items-center gap-0.5">
                            <PackageCheck size={10} /> Stock OK
                          </span>
                        ) : (
                          t.lio_calculado && (
                            <span className="text-amber-600 dark:text-amber-400 text-[10px] font-semibold">
                              (Stock s/reserva)
                            </span>
                          )
                        )}
                        {t.lente_lote && <span className="font-mono text-gray-500">• Lote: {t.lente_lote}</span>}
                      </div>
                    )}

                    {/* Estado del Consentimiento & Geclisa */}
                    {t.consentimiento_estado === 'firmado_digital' || t.consentimiento_estado === 'firmado_papel' ? (
                      <div className="flex items-center gap-1">
                        <span className="px-2 py-0.5 rounded-md bg-emerald-100 dark:bg-emerald-950 text-emerald-700 dark:text-emerald-300 border border-emerald-300 dark:border-emerald-800 text-[11px] font-bold flex items-center gap-1">
                          <ShieldCheck size={12} />
                          <span>{t.consentimiento_estado === 'firmado_papel' ? 'C.I. Firmado (Papel)' : 'Consentimiento Firmado'}</span>
                        </span>

                        {/* Botón o Badge de Subida de Consentimiento a Geclisa */}
                        {t.consentimiento_geclisa_archivo_id ? (
                          <div className="flex items-center gap-1">
                            <span
                              className="px-2 py-0.5 rounded-md bg-emerald-500/10 text-emerald-600 dark:text-emerald-400 border border-emerald-500/30 text-[10px] font-bold flex items-center gap-0.5"
                              title={`Consentimiento adjuntado a Geclisa (ID #${t.consentimiento_geclisa_archivo_id})`}
                            >
                              <CheckCheck size={11} />
                              <span>Geclisa: #{t.consentimiento_geclisa_archivo_id}</span>
                            </span>
                            <button
                              type="button"
                              disabled={desvinculandoGeclisaId === t.id}
                              onClick={(e) => handleEliminarConsentimientoGeclisa(t.id, e)}
                              className="p-0.5 text-slate-400 hover:text-rose-600 rounded transition"
                              title="Eliminar de Geclisa"
                            >
                              <Trash2 size={11} />
                            </button>
                          </div>
                        ) : (
                          <button
                            type="button"
                            disabled={subiendoConsentimientoId === t.id}
                            onClick={(e) => handleSubirConsentimientoGeclisa(t.id, e)}
                            className="px-2 py-0.5 rounded-md bg-indigo-50 dark:bg-indigo-950/60 text-indigo-700 dark:text-indigo-300 border border-indigo-200 dark:border-indigo-800 text-[10px] font-extrabold flex items-center gap-1 hover:bg-indigo-100 transition disabled:opacity-50"
                            title="Subir Consentimiento a Historia Clínica de Geclisa"
                          >
                            {subiendoConsentimientoId === t.id ? (
                              <Loader2 size={10} className="animate-spin" />
                            ) : (
                              <UploadCloud size={10} />
                            )}
                            <span>Subir a Geclisa</span>
                          </button>
                        )}
                      </div>
                    ) : (
                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation()
                          setConsentimientoModalTurno(t)
                        }}
                        className={`px-2 py-0.5 rounded-md text-[11px] font-bold flex items-center gap-1 border transition hover:opacity-85 ${
                          t.consentimiento_estado === 'enviado_wa' || t.consentimiento_estado === 'enviado_whatsapp'
                            ? 'bg-amber-100 dark:bg-amber-950/80 text-amber-800 dark:text-amber-300 border-amber-300 dark:border-amber-800'
                            : 'bg-rose-50 dark:bg-rose-950/60 text-rose-700 dark:text-rose-300 border-rose-300 dark:border-rose-800'
                        }`}
                        title="Clic para gestionar o enviar Consentimiento por WhatsApp"
                      >
                        {t.consentimiento_estado === 'enviado_wa' || t.consentimiento_estado === 'enviado_whatsapp' ? (
                          <>
                            <Clock size={11} className="text-amber-600 animate-pulse" />
                            <span>C.I. Enviado (Pendiente Firma)</span>
                          </>
                        ) : (
                          <>
                            <AlertCircle size={11} />
                            <span>C.I. Pendiente (Enviar WA)</span>
                          </>
                        )}
                      </button>
                    )}
                  </div>
                </div>

                {/* Bloque Derecho: Botones de Transición de 1 Clic y Cronómetros */}
                <div className="flex flex-col sm:flex-row lg:flex-col items-end justify-center gap-2.5 shrink-0">
                  {/* Cronómetro en Operación aislado */}
                  {esEnOperacion && (
                    <CronometroEnOperacion
                      inicioIso={t.inicio_cirugia_at}
                      duracionEstimada={duracionEstimada}
                    />
                  )}

                  {/* Botonera de Acción Directa */}
                  <div className="flex items-center gap-2">
                    {/* Botón 1: Recepcionar (pasa a en_espera) */}
                    {esProgramado && (
                      <button
                        type="button"
                        disabled={procesandoId === t.id}
                        onClick={(e) => {
                          e.stopPropagation()
                          if (fecha !== getFechaHoyLocal()) {
                            if (!window.confirm(`Atención: La fecha de la pizarra (${formatDateArg(fecha)}) no coincide con el día de hoy (${formatDateArg(getFechaHoyLocal())}). ¿Confirmar recepción anticipada para este paciente?`)) {
                              return
                            }
                          }
                          handleCambiarEstado(t.id, 'en_espera')
                        }}
                        className="px-3.5 py-1.5 bg-amber-500 hover:bg-amber-600 text-slate-950 rounded-xl text-xs font-extrabold flex items-center gap-1.5 shadow transition disabled:opacity-50"
                        title="Marcar llegada del paciente a la clínica (pasa a Sala de Espera)"
                      >
                        {procesandoId === t.id ? <Loader2 size={13} className="animate-spin" /> : <Clock size={14} />}
                        <span>Recepcionar</span>
                      </button>
                    )}

                    {/* Botón 2: Pasar a Pre-Quirófano (pasa a pre_quirofano) & Deshacer Recepción */}
                    {esEnEspera && (
                      <div className="flex items-center gap-1.5">
                        <button
                          type="button"
                          disabled={procesandoId === t.id}
                          onClick={(e) => {
                            e.stopPropagation()
                            solicitarPasoAPreQuirofano(t)
                          }}
                          className="px-3.5 py-1.5 bg-cyan-600 hover:bg-cyan-700 text-white rounded-xl text-xs font-extrabold flex items-center gap-1.5 shadow-md shadow-cyan-500/20 transition disabled:opacity-50"
                          title="Ingresar paciente al circuito de Pre-Quirófano (Dilatación y Chequeos con salvaguarda de consentimiento)"
                        >
                          {procesandoId === t.id ? <Loader2 size={13} className="animate-spin" /> : <Sparkles size={14} />}
                          <span>🩵 Pasar a Pre-Qx</span>
                        </button>
                        <button
                          type="button"
                          disabled={procesandoId === t.id}
                          onClick={(e) => {
                            e.stopPropagation()
                            if (window.confirm(`¿Revertir la recepción de ${pac.nombre || 'este paciente'} y devolver su turno a citado?`)) {
                              handleCambiarEstado(t.id, 'programado')
                            }
                          }}
                          className="px-2.5 py-1.5 bg-gray-100 hover:bg-gray-200 dark:bg-slate-800 dark:hover:bg-slate-700 text-gray-600 dark:text-gray-300 rounded-xl text-xs font-semibold flex items-center gap-1 border border-gray-300 dark:border-slate-700 transition"
                          title="Deshacer recepción accidental: Vuelve el turno a 'Citado' y limpia el horario de llegada"
                        >
                          <Undo2 size={13} />
                          <span>Deshacer</span>
                        </button>
                      </div>
                    )}

                    {/* Botón 3: Iniciar Cirugía (dispara Pausa Quirúrgica OMS y pasa a en_operacion) & Volver a Espera */}
                    {esPreQuirofano && (
                      <div className="flex items-center gap-1.5">
                        <button
                          type="button"
                          disabled={procesandoId === t.id}
                          onClick={(e) => {
                            e.stopPropagation()
                            setTurnoParaPausaOms(t)
                          }}
                          className="px-3.5 py-1.5 bg-gradient-to-r from-purple-600 to-indigo-600 hover:from-purple-700 hover:to-indigo-700 text-white rounded-xl text-xs font-extrabold flex items-center gap-1.5 shadow-md shadow-purple-500/20 transition disabled:opacity-50"
                          title="Iniciar Cirugía (Abre Checklist de Pausa Quirúrgica OMS y pasa a En Quirófano)"
                        >
                          {procesandoId === t.id ? <Loader2 size={13} className="animate-spin" /> : <Play size={14} />}
                          <span>🟣 Iniciar Cirugía</span>
                        </button>
                        <button
                          type="button"
                          disabled={procesandoId === t.id}
                          onClick={(e) => {
                            e.stopPropagation()
                            if (window.confirm(`¿Regresar a ${pac.nombre || 'este paciente'} a la etapa de "En Espera"?\n\nEl paciente volverá a figurar en sala de espera y se limpiará el tiempo transcurrido en pre-quirófano.`)) {
                              handleCambiarEstado(t.id, 'en_espera')
                            }
                          }}
                          className="px-2.5 py-1.5 bg-gray-100 hover:bg-gray-200 dark:bg-slate-800 dark:hover:bg-slate-700 text-gray-600 dark:text-gray-300 rounded-xl text-xs font-semibold flex items-center gap-1 border border-gray-300 dark:border-slate-700 transition"
                          title="Volver a En Espera: El paciente aún permanece en sala de espera común"
                        >
                          <Undo2 size={13} />
                          <span>Volver a Espera</span>
                        </button>
                      </div>
                    )}

                    {/* Botón 4: Finalizar Cirugía (marcar operado) & Volver a Pre-Qx */}
                    {esEnOperacion && (
                      <div className="flex items-center gap-1.5">
                        <button
                          type="button"
                          disabled={procesandoId === t.id}
                          onClick={(e) => {
                            e.stopPropagation()
                            handleCambiarEstado(t.id, 'operado')
                          }}
                          className="px-3.5 py-1.5 bg-emerald-500 hover:bg-emerald-600 text-slate-950 rounded-xl text-xs font-extrabold flex items-center gap-1.5 shadow-md shadow-emerald-500/20 transition disabled:opacity-50"
                          title="Finalizar y cerrar acto quirúrgico"
                        >
                          {procesandoId === t.id ? <Loader2 size={13} className="animate-spin" /> : <CheckCircle2 size={14} />}
                          <span>🟢 Finalizar (Operado)</span>
                        </button>
                        <button
                          type="button"
                          disabled={procesandoId === t.id}
                          onClick={(e) => {
                            e.stopPropagation()
                            if (window.confirm(`¿Regresar a ${pac.nombre || 'este paciente'} a la etapa de "Pre-Quirófano"?\n\nSe cancelará el estado de cirugía en curso para este paciente.`)) {
                              handleCambiarEstado(t.id, 'pre_quirofano')
                            }
                          }}
                          className="px-2.5 py-1.5 bg-gray-100 hover:bg-gray-200 dark:bg-slate-800 dark:hover:bg-slate-700 text-gray-600 dark:text-gray-300 rounded-xl text-xs font-semibold flex items-center gap-1 border border-gray-300 dark:border-slate-700 transition"
                          title="Volver a Pre-Quirófano: Se inició la cirugía por error"
                        >
                          <Undo2 size={13} />
                          <span>Volver a Pre-Qx</span>
                        </button>
                      </div>
                    )}

                    {/* Si ya está operado: Protocolo Quirúrgico, Indicaciones Post-Qx y Sincronización Geclisa */}
                    {esOperado && (
                      <div className="flex flex-wrap items-center gap-1.5 justify-end">
                        <span className="px-2.5 py-1 rounded-xl bg-emerald-100 dark:bg-emerald-950 text-emerald-700 dark:text-emerald-300 text-xs font-bold border border-emerald-300 dark:border-emerald-800 flex items-center gap-1">
                          <Check size={13} />
                          <span>Concluido</span>
                        </span>
                        {puedeRevertirOperado && (
                          <button
                            type="button"
                            onClick={(e) => {
                              e.stopPropagation()
                              setTurnoParaRevertirOperado(t)
                            }}
                            className="px-2.5 py-1 rounded-xl bg-amber-500/15 hover:bg-amber-500/25 text-amber-700 dark:text-amber-300 border border-amber-500/40 text-[11px] font-bold flex items-center gap-1 transition"
                            title="Revertir estado operado (requiere permiso de rol y motivo)"
                          >
                            <Undo2 size={12} />
                            <span>Revertir Operado</span>
                          </button>
                        )}

                        {/* Píldora de Indicaciones Médicas Postquirúrgicas por WhatsApp */}
                        {t.indicaciones_postqx_enviadas ? (
                          <div className="flex items-center gap-1">
                            <button
                              type="button"
                              onClick={(e) => {
                                e.stopPropagation()
                                setIndicacionesModalTurno(t)
                              }}
                              className="px-2.5 py-1 rounded-xl bg-emerald-950/70 text-emerald-300 border border-emerald-700 text-[11px] font-bold flex items-center gap-1 hover:bg-emerald-900/60 transition shadow-xs"
                              title="Indicaciones postoperatorias ya enviadas por WhatsApp (clic para reenviar o editar)"
                            >
                              <CheckCheck size={12} className="text-emerald-400" />
                              <span>✔ Ind. Enviadas</span>
                            </button>
                            {t.indicaciones_postqx_pdf_url && (
                              <button
                                type="button"
                                onClick={(e) => {
                                  e.stopPropagation()
                                  const url = t.indicaciones_postqx_pdf_url.startsWith('http')
                                    ? t.indicaciones_postqx_pdf_url
                                    : `${BACKEND_URL}${t.indicaciones_postqx_pdf_url}`
                                  window.open(url, '_blank')
                                }}
                                className="p-1 rounded-lg text-slate-400 hover:text-cyan-400 hover:bg-slate-800 transition"
                                title="Ver PDF oficial de Indicaciones Médicas Postquirúrgicas"
                              >
                                <Eye size={12} />
                              </button>
                            )}
                          </div>
                        ) : (
                          <button
                            type="button"
                            onClick={(e) => {
                              e.stopPropagation()
                              setIndicacionesModalTurno(t)
                            }}
                            className="px-2.5 py-1 rounded-xl bg-cyan-950/80 hover:bg-cyan-900 text-cyan-200 border border-cyan-600 text-[11px] font-extrabold flex items-center gap-1 transition shadow-xs animate-pulse"
                            title="Enviar Indicaciones Médicas Postquirúrgicas oficiales con firma del cirujano por WhatsApp"
                          >
                            <Pill size={12} className="text-cyan-400" />
                            <span>💊 Enviar Ind. Post-Qx</span>
                          </button>
                        )}

                        <button
                          type="button"
                          onClick={async (e) => {
                            e.stopPropagation()
                            try {
                              const res = await apiFetch(`/api/turnos-quirofano/${t.id}/parte-quirurgico`, {
                                timeoutMs: 25000
                              })
                              const data = await res.json().catch(() => ({}))
                              if (res.ok && data.pdf_url) {
                                window.open(`${BACKEND_URL}${data.pdf_url}`, '_blank')
                              } else {
                                alert(data?.detail || data?.error || 'No se pudo generar el Protocolo Quirúrgico.')
                              }
                            } catch (err: any) {
                              console.error('Error abriendo parte Qx:', err)
                              alert(err?.message || 'Error de conexión al generar el Protocolo Quirúrgico.')
                            }
                          }}
                          className="px-2.5 py-1 rounded-xl bg-blue-50 dark:bg-blue-950/60 text-blue-600 dark:text-blue-400 border border-blue-200 dark:border-blue-800 text-[11px] font-bold flex items-center gap-1 hover:bg-blue-100 dark:hover:bg-blue-900/40 transition"
                          title="Previsualizar / Descargar Protocolo Quirúrgico Oficial en PDF"
                        >
                          <FileText size={12} />
                          <span>📄 Ver Protocolo PDF</span>
                        </button>

                        {t.parte_quirurgico_geclisa_archivo_id ? (
                          <div className="flex items-center gap-1">
                            <span
                              className="px-2.5 py-1 rounded-xl bg-emerald-500/10 text-emerald-600 dark:text-emerald-400 border border-emerald-500/30 text-[11px] font-bold flex items-center gap-1 shadow-sm"
                              title={`Protocolo adjuntado en Geclisa (ID #${t.parte_quirurgico_geclisa_archivo_id})`}
                            >
                              <CheckCheck size={13} />
                              <span>✔ Subido a Geclisa (#{t.parte_quirurgico_geclisa_archivo_id})</span>
                            </span>
                            <button
                              type="button"
                              disabled={desvinculandoGeclisaId === t.id}
                              onClick={(e) => handleEliminarProtocoloGeclisa(t.id, e)}
                              className="p-1 text-slate-400 hover:text-rose-600 rounded-lg transition"
                              title="Eliminar Protocolo de Geclisa para volver a subirlo"
                            >
                              <Trash2 size={13} />
                            </button>
                          </div>
                        ) : (
                          <button
                            type="button"
                            disabled={subiendoGeclisaId === t.id}
                            onClick={(e) => handleSubirProtocoloGeclisa(t.id, e)}
                            className="px-2.5 py-1 rounded-xl bg-indigo-600 hover:bg-indigo-700 text-white text-[11px] font-extrabold flex items-center gap-1 shadow transition disabled:opacity-50"
                            title="Adjuntar y sincronizar Protocolo Quirúrgico en la Historia Clínica de Geclisa"
                          >
                            {subiendoGeclisaId === t.id ? (
                              <>
                                <Loader2 size={12} className="animate-spin" />
                                <span>Subiendo...</span>
                              </>
                            ) : (
                              <>
                                <UploadCloud size={12} />
                                <span>📤 Subir a Geclisa</span>
                              </>
                            )}
                          </button>
                        )}
                      </div>
                    )}

                    {/* Suspender / Reprogramar Cirugía en el Día */}
                    {t.estado !== 'operado' && t.estado !== 'cancelado' && (
                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation()
                          setTurnoParaReprogramar(t)
                        }}
                        className="p-1.5 rounded-xl border border-rose-500/30 bg-rose-500/10 hover:bg-rose-500/20 text-rose-400 hover:text-rose-300 transition"
                        title="Suspender o Reprogramar cirugía (mismo día o posterior)"
                      >
                        <CalendarClock size={14} />
                      </button>
                    )}

                    {/* Imprimir Cartel de Pecho Individual */}
                    <button
                      type="button"
                      onClick={(e) => {
                        e.stopPropagation()
                        setTurnoParaCartel(t.id)
                        setMostrarModalCartelesA4(true)
                      }}
                      className="p-1.5 rounded-xl border border-[var(--border)] hover:bg-purple-50 dark:hover:bg-purple-950/40 text-slate-500 hover:text-purple-600 transition"
                      title="Imprimir Cartel de Pecho A4 (Láser B&W)"
                    >
                      <Printer size={14} />
                    </button>

                    {/* Editar Ficha Completa */}
                    {onEditarTurno && (
                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation()
                          onEditarTurno(t)
                        }}
                        className="p-1.5 rounded-xl border border-[var(--border)] hover:bg-slate-100 dark:hover:bg-slate-800 text-slate-500 hover:text-[var(--foreground)] transition"
                        title="Editar / Ver ficha médica completa"
                      >
                        <Edit2 size={14} />
                      </button>
                    )}
                  </div>
                </div>
              </div>
            )
          })}
        </div>
      )}

      {/* 4. MODAL DETALLE DE CIRUGÍA EN VIVO (FICHA, LIO, GECLISA HC E INDICACIONES) */}
      {turnoModalDetalle && (
        <ModalDetalleCirugiaEnVivo
          isOpen={!!turnoModalDetalle}
          onClose={() => setTurnoModalDetalle(null)}
          turno={turnoModalDetalle}
          quirofanos={quirofanos}
          onTurnoGuardado={(tUpd) => {
            setTurnos((prev) =>
              prev.map((t) =>
                t.id === tUpd.id
                  ? {
                      ...t,
                      ...tUpd,
                      pacientes: tUpd.pacientes || t.pacientes,
                      quirofanos: tUpd.quirofanos || t.quirofanos,
                      asesorias_quirurgicas: tUpd.asesorias_quirurgicas || t.asesorias_quirurgicas
                    }
                  : t
              )
            )
            setTurnoModalDetalle((prev: any) => ({
              ...prev,
              ...tUpd,
              pacientes: tUpd.pacientes || prev?.pacientes,
              quirofanos: tUpd.quirofanos || prev?.quirofanos,
              asesorias_quirurgicas: tUpd.asesorias_quirurgicas || prev?.asesorias_quirurgicas
            }))
          }}
        />
      )}

      {/* Modal de Reversión de Turno Operado (con permiso por rol) */}
      <ModalRevertirOperado
        isOpen={!!turnoParaRevertirOperado}
        turno={turnoParaRevertirOperado}
        onClose={() => setTurnoParaRevertirOperado(null)}
        onRevertido={(turnoActualizado, advertencias) => {
          setTurnoParaRevertirOperado(null)
          if (turnoActualizado?.id) {
            setTurnos((prev) =>
              prev.map((item) => (item.id === turnoActualizado.id ? { ...item, ...turnoActualizado } : item))
            )
            if (turnoModalDetalle?.id === turnoActualizado.id) {
              setTurnoModalDetalle((prev: any) => (prev ? { ...prev, ...turnoActualizado } : turnoActualizado))
            }
          }
          if (advertencias && advertencias.length > 0) {
            alert(advertencias.join('\n'))
          }
          fetchTurnosDia(true)
        }}
      />

      {/* 5. MODAL DE PAUSA QUIRÚRGICA OMS (CHECKLIST DE SEGURIDAD PREVIO A INCISIÓN) */}
      {turnoParaPausaOms && (
        <ModalPausaQuirurgicaOms
          isOpen={!!turnoParaPausaOms}
          onClose={() => setTurnoParaPausaOms(null)}
          turno={turnoParaPausaOms}
          onConfirmarInicio={async (turnoActualizado?: any) => {
            const tId = turnoParaPausaOms.id
            setTurnoParaPausaOms(null)
            if (turnoActualizado) {
              setTurnos((prev) => prev.map((t) => (t.id === turnoActualizado.id ? { ...t, ...turnoActualizado } : t)))
              if (turnoModalDetalle?.id === turnoActualizado.id) {
                setTurnoModalDetalle((prev: any) => prev ? ({
                  ...prev,
                  ...turnoActualizado,
                  pacientes: turnoActualizado.pacientes || prev.pacientes,
                  quirofanos: turnoActualizado.quirofanos || prev.quirofanos,
                  asesorias_quirurgicas: turnoActualizado.asesorias_quirurgicas || prev.asesorias_quirurgicas,
                }) : turnoActualizado)
              }
            } else {
              await handleCambiarEstado(tId, 'en_operacion')
            }
            fetchTurnosDia(true)
          }}
          procesando={procesandoId === turnoParaPausaOms.id}
        />
      )}
      {/* Modales de Pulsera Térmica y Escáner QR */}
      {pulseraTurnoId && (
        <ModalImprimirPulsera
          isOpen={!!pulseraTurnoId}
          onClose={() => setPulseraTurnoId(null)}
          turnoId={pulseraTurnoId}
          onPulseraImpresa={() => fetchTurnosDia(true)}
        />
      )}

      {scanVerifTurnoId && (
        <ModalVerificacionQR
          isOpen={!!scanVerifTurnoId}
          onClose={() => {
            setScanVerifTurnoId(null)
            setScanVerifRawQR('')
          }}
          rawQR={scanVerifRawQR}
          turnoId={scanVerifTurnoId}
          estacion="Pizarra de Quirófano en Vivo"
          onEstadoActualizado={(turnoUpd?: any) => {
            if (turnoUpd) {
              setTurnos((prev) => prev.map((t) => (t.id === turnoUpd.id ? { ...t, ...turnoUpd } : t)))
            }
            fetchTurnosDia(true)
          }}
        />
      )}

      {mostrarModalCamara && (
        <ModalEscanearCamara
          isOpen={mostrarModalCamara}
          onClose={() => setMostrarModalCamara(false)}
          onScanExitoso={(raw, tId) => {
            setMostrarModalCamara(false)
            procesarEscaneoPizarra(raw, tId)
          }}
        />
      )}

      {mostrarModalGuiaS224 && (
        <ModalGuiaEscanerS224
          isOpen={mostrarModalGuiaS224}
          onClose={() => setMostrarModalGuiaS224(false)}
        />
      )}

      {/* 6. MODAL DE SALVAGUARDA: CONSENTIMIENTO INFORMADO PENDIENTE */}
      {alertaConsentimiento && (
        <div className="fixed inset-0 z-50 bg-black/70 backdrop-blur-xs flex items-center justify-center p-4 animate-fade-in">
          <div className="bg-[var(--card)] border border-amber-500/40 rounded-3xl max-w-lg w-full p-6 shadow-2xl space-y-4 animate-scale-in text-[var(--foreground)]">
            <div className="flex items-start gap-3">
              <div className="w-12 h-12 rounded-2xl bg-amber-500/20 text-amber-600 dark:text-amber-400 flex items-center justify-center shrink-0 border border-amber-500/30">
                <ShieldAlert size={26} />
              </div>
              <div>
                <h3 className="text-base font-bold text-amber-700 dark:text-amber-300">
                  Salvaguarda Médico-Legal: Consentimiento No Firmado
                </h3>
                <p className="text-xs text-[var(--secondary)] mt-0.5">
                  El paciente no cuenta con Consentimiento Informado digital firmado.
                </p>
              </div>
            </div>

            <div className="p-3.5 bg-slate-100 dark:bg-slate-800/60 rounded-2xl border border-[var(--border)] text-xs space-y-1.5 font-medium">
              <p><b>Paciente:</b> {alertaConsentimiento.turno.pacientes?.nombre || alertaConsentimiento.turno.paciente_nombre}</p>
              <p><b>DNI:</b> {alertaConsentimiento.turno.pacientes?.dni || alertaConsentimiento.turno.paciente_dni || 'Sin DNI'}</p>
              <p><b>Cirugía:</b> {alertaConsentimiento.turno.practica_nombre || 'Cirugía Oftalmológica'} ({alertaConsentimiento.turno.ojo || 'OD'})</p>
              <p><b>Estado del Consentimiento:</b> <span className="text-amber-600 dark:text-amber-400 font-bold uppercase">{alertaConsentimiento.turno.consentimiento_estado || 'Pendiente'}</span></p>
            </div>

            <div className="space-y-2">
              <label className="text-[11px] font-semibold text-[var(--secondary)]">
                Justificación clínica (obligatoria para autorizar ingreso por excepción/urgencia):
              </label>
              <input
                type="text"
                value={justificacionExcepcion}
                onChange={(e) => setJustificacionExcepcion(e.target.value)}
                placeholder="Ej: Urgencia quirúrgica médica / Firma física en papel en recepción"
                className="w-full px-3 py-2 bg-[var(--background)] border border-[var(--border)] rounded-xl text-xs outline-none focus:border-amber-500 text-[var(--foreground)]"
              />
            </div>

            <div className="flex flex-col sm:flex-row gap-2 pt-2">
              <button
                type="button"
                onClick={handleReenviarConsentimientoDesdeAlerta}
                className="flex-1 px-4 py-2.5 bg-emerald-600 hover:bg-emerald-700 text-white rounded-xl text-xs font-bold transition flex items-center justify-center gap-1.5 shadow-sm"
              >
                <Send size={14} />
                <span>Enviar / Gestionar por WhatsApp</span>
              </button>

              <button
                type="button"
                onClick={handleConfirmarExcepcionConsentimiento}
                className="flex-1 px-4 py-2.5 bg-amber-600 hover:bg-amber-700 text-white rounded-xl text-xs font-bold transition flex items-center justify-center gap-1.5 shadow-sm"
              >
                <AlertTriangle size={14} />
                <span>Autorizar Excepción</span>
              </button>

              <button
                type="button"
                onClick={() => {
                  setAlertaConsentimiento(null)
                  setJustificacionExcepcion('')
                }}
                className="px-4 py-2.5 bg-slate-200 hover:bg-slate-300 dark:bg-slate-800 dark:hover:bg-slate-700 text-[var(--foreground)] rounded-xl text-xs font-bold transition"
              >
                Volver
              </button>
            </div>
          </div>
        </div>
      )}

      {/* MODAL DE ENVÍO DE AGENDAS A PRESTADORES VÍA WHATSAPP */}
      {mostrarModalAgendasWA && (
        <ModalEnvioAgendasPrestadores
          isOpen={mostrarModalAgendasWA}
          onClose={() => setMostrarModalAgendasWA(false)}
          fechaInicial={fecha}
        />
      )}

      {/* 8. MODAL DE IMPRESIÓN DE CARTELES AUTOADHESIVOS DE PECHO A4 */}
      {mostrarModalCartelesA4 && (
        <ModalCartelesPechoA4
          isOpen={mostrarModalCartelesA4}
          onClose={() => {
            setMostrarModalCartelesA4(false)
            setTurnoParaCartel(null)
          }}
          turnos={turnos}
          quirofanos={quirofanos}
          initialTurnoId={turnoParaCartel}
        />
      )}

      {/* 8.1. MODAL DE PLANILLA QUIRÚRGICA OPERATIVA DIARIA (A4 LANDSCAPE) */}
      {mostrarModalPlanillaA4 && (
        <ModalPlanillaQuirurgicaA4
          isOpen={mostrarModalPlanillaA4}
          onClose={() => setMostrarModalPlanillaA4(false)}
          fecha={fecha}
          quirofanos={quirofanos}
          totalCirugias={turnos.length}
        />
      )}

      {/* 7. MODAL DE ENVÍO DE CONSENTIMIENTO INFORMADO POR WHATSAPP */}
      {consentimientoModalTurno && (
        <ModalEnviarConsentimientoWhatsApp
          isOpen={!!consentimientoModalTurno}
          onClose={() => setConsentimientoModalTurno(null)}
          turnoId={consentimientoModalTurno.id}
          casoId={consentimientoModalTurno.asesoria_id || undefined}
          pacienteId={consentimientoModalTurno.paciente_id}
          pacienteNombreDefault={consentimientoModalTurno.pacientes?.nombre || consentimientoModalTurno.paciente_nombre}
          pacienteTelefonoDefault={consentimientoModalTurno.pacientes?.telefono || consentimientoModalTurno.paciente_telefono}
          onConsentimientoEnviado={() => {
            fetchTurnosDia(true)
            setAlertaConsentimiento(null)
          }}
        />
      )}

      {/* 8. MODAL DE ENVÍO DE INDICACIONES MÉDICAS POSTQUIRÚRGICAS POR WHATSAPP */}
      {indicacionesModalTurno && (
        <ModalEnviarIndicacionesQuirofano
          isOpen={!!indicacionesModalTurno}
          onClose={() => setIndicacionesModalTurno(null)}
          turnoId={indicacionesModalTurno.id}
          onIndicacionesEnviadas={() => {
            fetchTurnosDia(true)
          }}
        />
      )}

      {/* 9. MODAL DE SUSPENSIÓN / REPROGRAMACIÓN EN EL DÍA */}
      {turnoParaReprogramar && (
        <ModalSuspenderReprogramarTurno
          isOpen={!!turnoParaReprogramar}
          onClose={() => setTurnoParaReprogramar(null)}
          turno={turnoParaReprogramar}
          quirofanos={quirofanos}
          onSuccess={() => {
            setTurnoParaReprogramar(null)
            fetchTurnosDia(true)
          }}
        />
      )}
    </div>
  )
}
