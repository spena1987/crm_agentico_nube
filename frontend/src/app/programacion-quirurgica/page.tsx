'use client'

import React, { useState, useEffect, useMemo, Suspense } from 'react'
import { useSearchParams } from 'next/navigation'
import Link from 'next/link'
import {
  Calendar as CalendarIcon,
  ChevronLeft,
  ChevronRight,
  Plus,
  Filter,
  Lock,
  FileCheck2,
  Send,
  Loader2,
  Building2,
  CalendarDays,
  Clock,
  Sparkles,
  User,
  Scissors,
  CheckCircle2,
  X,
  Check,
  Radio,
  RefreshCw,
  Eye,
  EyeOff,
  Stethoscope
} from 'lucide-react'
import TurneroGrid from '@/components/quirofano/TurneroGrid'
import FichaTurnoModal from '@/components/quirofano/FichaTurnoModal'
import ModalCartelesPechoA4 from '@/components/quirofano/modal/ModalCartelesPechoA4'
import ModalEnvioAgendasPrestadores from '@/components/quirofano/ModalEnvioAgendasPrestadores'
import { AlertTriangle } from 'lucide-react'
import { Printer } from 'lucide-react'
import PizarraQuirofanoEnVivo from '@/components/quirofano/PizarraQuirofanoEnVivo'
import { BACKEND_URL, apiFetch } from '@/lib/api'
import { supabase } from '@/lib/supabase'
import { formatDateArg } from '@/lib/dateUtils'
import { usePermissions } from '@/hooks/usePermissions'

function ProgramacionQuirurgicaContent() {
  const { can } = usePermissions()
  const canCreate = can('programacion-quirurgica', 'crear')
  const searchParams = useSearchParams()
  const paramAsesoriaId = searchParams.get('asesoria_id') || ''
  const paramPacienteId = searchParams.get('paciente_id') || ''

  const [vistaPrincipal, setVistaPrincipal] = useState<'agenda' | 'en_vivo'>('agenda')
  const [modoVista, setModoVista] = useState<'dia' | 'semana'>('semana')
  const [preferenciasListas, setPreferenciasListas] = useState(false)
  const [fechaSeleccionada, setFechaSeleccionada] = useState(new Date().toISOString().slice(0, 10))
  const [quirofanoSeleccionadoId, setQuirofanoSeleccionadoId] = useState<string>('')
  const [cirujanoFiltro, setCirujanoFiltro] = useState<string>('todos')

  // Restaurar preferencias del usuario en localStorage
  useEffect(() => {
    try {
      const sModo = localStorage.getItem('agenda_modo_vista') as 'dia' | 'semana'
      if (sModo && ['dia', 'semana'].includes(sModo)) setModoVista(sModo)
      const sQ = localStorage.getItem('agenda_quirofano_activo')
      if (sQ) setQuirofanoSeleccionadoId(sQ)
      const sCir = localStorage.getItem('agenda_filtro_cirujano')
      if (sCir) setCirujanoFiltro(sCir)
    } catch (e) {
      console.warn('Error cargando preferencias de agenda:', e)
    } finally {
      setPreferenciasListas(true)
    }
  }, [])

  const handleCambiarModoVista = (modo: 'dia' | 'semana') => {
    setModoVista(modo)
    try {
      localStorage.setItem('agenda_modo_vista', modo)
    } catch (e) {}
  }

  const handleSeleccionarQuirofano = (qId: string) => {
    setQuirofanoSeleccionadoId(qId)
    try {
      localStorage.setItem('agenda_quirofano_activo', qId)
    } catch (e) {}
  }

  const handleSeleccionarCirujano = (cirujano: string) => {
    setCirujanoFiltro(cirujano)
    try {
      localStorage.setItem('agenda_filtro_cirujano', cirujano)
    } catch (e) {}
  }

  const [quirofanos, setQuirofanos] = useState<any[]>([])
  const [turnos, setTurnos] = useState<any[]>([])
  const [bloqueos, setBloqueos] = useState<any[]>([])
  const [bloquesMedicos, setBloquesMedicos] = useState<any[]>([])
  const [casosConfirmados, setCasosConfirmados] = useState<any[]>([])

  const [cargandoInicial, setCargandoInicial] = useState(true)
  const [actualizandoTurnos, setActualizandoTurnos] = useState(false)
  const [cargandoCasos, setCargandoCasos] = useState(false)
  const [modalAbierto, setModalAbierto] = useState(false)
  const [turnoSeleccionado, setTurnoSeleccionado] = useState<any | null>(null)
  const [casoConfirmadoSeleccionado, setCasoConfirmadoSeleccionado] = useState<any | null>(null)
  const [slotClickData, setSlotClickData] = useState<{ quirofanoId: string; hora: string; fecha?: string } | null>(null)

  // Panel lateral de casos confirmados pendientes
  const [drawerCasosAbierto, setDrawerCasosAbierto] = useState(false)
  const [mostrarDiasInhabiles, setMostrarDiasInhabiles] = useState(false)
  const [mostrarModalCartelesA4, setMostrarModalCartelesA4] = useState(false)
  const [mostrarModalAgendasWA, setMostrarModalAgendasWA] = useState(false)
  const [destinatariosWarning, setDestinatariosWarning] = useState<{ sinTelefono: number; derivadoresNoResolubles: number } | null>(null)


  // Verificación de destinatarios para alerta visual preventiva
  useEffect(() => {
    let isMounted = true
    async function checkDestinatarios() {
      try {
        const res = await apiFetch(`/api/turnos-quirofano/notificaciones-prestadores/destinatarios-status?fecha=${fechaSeleccionada}`)
        if (isMounted && res.ok) {
          const data = await res.json()
          if (data && (data.sin_telefono > 0 || data.derivadores_no_resolubles > 0)) {
            setDestinatariosWarning({
              sinTelefono: data.sin_telefono,
              derivadoresNoResolubles: data.derivadores_no_resolubles
            })
          } else {
            setDestinatariosWarning(null)
          }
        }
      } catch (e) {
        // Silencioso si falla
      }
    }
    checkDestinatarios()
    return () => { isMounted = false }
  }, [fechaSeleccionada, actualizandoTurnos])

  // Quirófano actualmente activo y sus días operativos
  const quirofanoActual = quirofanos.find((q) => q.id === quirofanoSeleccionadoId) || quirofanos[0]
  const diasOp: number[] = quirofanoActual?.dias_operativos || [1, 2, 3, 4, 5]

  // Cálculo de fechas de la semana (Lunes a Domingo)
  const calcularDiasSemana = (fechaBaseStr: string) => {
    const base = new Date(fechaBaseStr + 'T12:00:00')
    const day = base.getDay()
    const diffToMonday = day === 0 ? -6 : 1 - day

    const monday = new Date(base)
    monday.setDate(base.getDate() + diffToMonday)

    const nombresDias = ['Lun', 'Mar', 'Mié', 'Jue', 'Vie', 'Sáb', 'Dom']
    const hoyStr = new Date().toISOString().slice(0, 10)

    const dias = []
    for (let i = 0; i < 7; i++) {
      const d = new Date(monday)
      d.setDate(monday.getDate() + i)
      const fechaIso = d.toISOString().slice(0, 10)
      dias.push({
        fecha: fechaIso,
        nombreDia: nombresDias[i],
        numeroDia: i + 1,
        esHoy: fechaIso === hoyStr
      })
    }
    return dias
  }

  const diasSemana = useMemo(() => calcularDiasSemana(fechaSeleccionada), [fechaSeleccionada])
  const fechaDesdeSemana = diasSemana[0]?.fecha || fechaSeleccionada
  const fechaHastaSemana = diasSemana[6]?.fecha || fechaSeleccionada

  // Derivación de días visibles en la grilla semanal
  const diasVisibles = useMemo(() => {
    if (mostrarDiasInhabiles) return diasSemana

    return diasSemana.filter((d) => {
      // 1. Si la sala está configurada para operar este día
      if (diasOp.includes(d.numeroDia)) return true

      // 2. REGLA DE SALVAGUARDA POR CONTENIDO (QA):
      // Si el día no es operativo pero contiene turnos o bloqueos agendados para esta sala,
      // se debe mostrar obligatoriamente para evitar "turnos ciegos"
      const tieneTurnos = turnos.some(
        (t) => t.quirofano_id === quirofanoActual?.id && t.fecha_cirugia === d.fecha
      )
      const tieneBloqueos = bloqueos.some(
        (b) => b.quirofano_id === quirofanoActual?.id && b.fecha === d.fecha
      )

      return tieneTurnos || tieneBloqueos
    })
  }, [diasSemana, diasOp, mostrarDiasInhabiles, turnos, bloqueos, quirofanoActual?.id])

  const fechaInicioVisible = diasVisibles[0]?.fecha || fechaDesdeSemana
  const fechaFinVisible = diasVisibles[diasVisibles.length - 1]?.fecha || fechaHastaSemana

  // Texto dinámico para el toggle semanal
  const textoVistaSemanal = useMemo(() => {
    if (mostrarDiasInhabiles || diasOp.length === 7) return 'Vista Semanal (L-D)'
    if (diasOp.length === 5 && diasOp.includes(1) && diasOp.includes(5)) return 'Vista Semanal (L-V)'
    if (diasOp.length === 6 && diasOp.includes(1) && diasOp.includes(6)) return 'Vista Semanal (L-S)'
    return `Vista Semanal (${diasOp.length} días)`
  }, [diasOp, mostrarDiasInhabiles])

  // Lista dinámica de cirujanos con turnos en el período cargado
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

  // Conteo de turnos programados activos por quirófano para las fechas cargadas
  const conteoTurnosPorQuirofano = useMemo(() => {
    const mapa: Record<string, number> = {}
    turnos.forEach((t) => {
      if (t.quirofano_id && t.estado !== 'cancelado') {
        mapa[t.quirofano_id] = (mapa[t.quirofano_id] || 0) + 1
      }
    })
    return mapa
  }, [turnos])

  const getRegimenDiasTxt = (q: any) => {
    const d: number[] = q?.dias_operativos || [1, 2, 3, 4, 5]
    if (d.length === 5 && d.includes(1) && d.includes(5)) return 'L-V'
    if (d.length === 6 && d.includes(1) && d.includes(6)) return 'L-S'
    if (d.length === 7) return 'L-D'
    return `${d.length}d`
  }

  // 1. Carga única de Quirófanos y Bloques Médicos al montar la vista
  const cargarQuirofanosYBloques = async () => {
    try {
      const [resQ, resBM] = await Promise.all([
        apiFetch('/api/quirofanos?solo_activos=true&solo_agenda=true'),
        apiFetch('/api/quirofanos/bloques-medicos')
      ])
      const dataQ = await resQ.json()
      const dataBM = await resBM.json()

      if (dataQ.success && Array.isArray(dataQ.quirofanos)) {
        setQuirofanos(dataQ.quirofanos)
        setQuirofanoSeleccionadoId((prev) => {
          const existe = dataQ.quirofanos.some((q: any) => q.id === prev)
          return existe ? prev : (dataQ.quirofanos[0]?.id || '')
        })
      }
      if (dataBM.success) setBloquesMedicos(dataBM.bloques || [])
    } catch (e) {
      console.error('Error cargando quirofanos y bloques:', e)
    }
  }

  // 2. Carga ágil de Turnos y Bloqueos de la fecha/semana seleccionada
  const cargarTurnosYBloqueos = async (primerMontaje = false) => {
    try {
      if (primerMontaje) setCargandoInicial(true)
      else setActualizandoTurnos(true)

      const fDesde = modoVista === 'dia' ? fechaSeleccionada : fechaDesdeSemana
      const fHasta = modoVista === 'dia' ? fechaSeleccionada : fechaHastaSemana

      const [resT, resB] = await Promise.all([
        apiFetch(`/api/turnos-quirofano?fecha_desde=${fDesde}&fecha_hasta=${fHasta}`),
        apiFetch(`/api/quirofano-bloqueos?fecha_desde=${fDesde}&fecha_hasta=${fHasta}`)
      ])

      const dataT = await resT.json()
      const dataB = await resB.json()

      if (dataT.success) setTurnos(dataT.turnos || [])
      if (dataB.success) setBloqueos(dataB.bloqueos || [])
    } catch (err) {
      console.error('Error cargando turnos quirúrgicos:', err)
    } finally {
      setCargandoInicial(false)
      setActualizandoTurnos(false)
    }
  }

  // 3. Carga en segundo plano de la bandeja de casos confirmados (no bloqueante)
  const cargarCasosConfirmados = async () => {
    try {
      setCargandoCasos(true)
      const resCasos = await apiFetch('/api/asesorias-quirurgicas/pendientes-quirofano')
      const dataCasos = await resCasos.json()

      let listaConfirmados: any[] = (dataCasos.success && Array.isArray(dataCasos.casos)) ? dataCasos.casos : []

      if (!dataCasos.success) {
        try {
          const resPipe = await apiFetch('/api/pipeline-quirurgico')
          const dataPipe = await resPipe.json()
          if (dataPipe.success && dataPipe.etapas?.confirmado) {
            listaConfirmados = dataPipe.etapas.confirmado
          }
        } catch (e) {}
      }

      setCasosConfirmados(listaConfirmados)

      if (paramAsesoriaId && !modalAbierto) {
        const caso = listaConfirmados.find((c) => c.id === paramAsesoriaId)
        if (caso) {
          const fSug = caso.fecha_sugerida_pendiente || caso.fecha_sugerida || caso.fecha_definitiva_cirugia
          if (fSug && /^\d{4}-\d{2}-\d{2}/.test(String(fSug))) {
            setFechaSeleccionada(String(fSug).slice(0, 10))
          }
          setCasoConfirmadoSeleccionado(caso)
          setModalAbierto(true)
        } else {
          setModalAbierto(true)
        }
      }
    } catch (e) {
      console.error('Error cargando casos confirmados:', e)
    } finally {
      setCargandoCasos(false)
    }
  }

  // Refresco manual integral
  const refrescarTodo = async () => {
    await Promise.all([cargarTurnosYBloqueos(false), cargarCasosConfirmados()])
  }

  // Montaje inicial: salas fijas y confirmados en background
  useEffect(() => {
    cargarQuirofanosYBloques()
    cargarCasosConfirmados()
  }, [])

  // Carga de turnos según navegación de fecha o modo (sin re-ejecutar por cambio de sala ni doble disparo inicial)
  useEffect(() => {
    if (!preferenciasListas) return
    cargarTurnosYBloqueos(cargandoInicial)
  }, [fechaSeleccionada, modoVista, preferenciasListas])

  // Suscripción Realtime a Supabase desacoplada con debounce para evitar ráfagas de recarga
  useEffect(() => {
    let timerCasos: ReturnType<typeof setTimeout> | null = null
    let timerTurnos: ReturnType<typeof setTimeout> | null = null

    const scheduleCasos = () => {
      if (timerCasos) clearTimeout(timerCasos)
      timerCasos = setTimeout(() => {
        cargarCasosConfirmados()
      }, 500)
    }

    const scheduleTurnos = () => {
      if (timerTurnos) clearTimeout(timerTurnos)
      timerTurnos = setTimeout(() => {
        cargarTurnosYBloqueos(false)
        cargarCasosConfirmados()
      }, 500)
    }

    const channel = supabase
      .channel('programacion-quirurgica-realtime')
      .on(
        'postgres_changes',
        { event: '*', schema: 'public', table: 'asesorias_quirurgicas' },
        scheduleCasos
      )
      .on(
        'postgres_changes',
        { event: '*', schema: 'public', table: 'turnos_quirofano' },
        scheduleTurnos
      )
      .subscribe()

    return () => {
      if (timerCasos) clearTimeout(timerCasos)
      if (timerTurnos) clearTimeout(timerTurnos)
      supabase.removeChannel(channel)
    }
  }, [fechaSeleccionada, modoVista])

  const cambiarSemana = (delta: number) => {
    const base = new Date(fechaSeleccionada + 'T12:00:00')
    base.setDate(base.getDate() + delta * 7)
    setFechaSeleccionada(base.toISOString().slice(0, 10))
  }

  const cambiarDia = (delta: number) => {
    let base = new Date(fechaSeleccionada + 'T12:00:00')
    if (mostrarDiasInhabiles || diasOp.length === 7) {
      base.setDate(base.getDate() + delta)
      setFechaSeleccionada(base.toISOString().slice(0, 10))
      return
    }

    // Saltar días no operativos
    for (let i = 0; i < 7; i++) {
      base.setDate(base.getDate() + delta)
      const numDia = base.getDay() === 0 ? 7 : base.getDay()
      if (diasOp.includes(numDia)) {
        break
      }
    }
    setFechaSeleccionada(base.toISOString().slice(0, 10))
  }

  const handleSlotClick = (quirofanoId: string, hora: string, fecha?: string) => {
    setSlotClickData({ quirofanoId, hora, fecha: fecha || fechaSeleccionada })
    setTurnoSeleccionado(null)
    setCasoConfirmadoSeleccionado(null)
    setModalAbierto(true)
  }

  const handleTurnoClick = (turno: any) => {
    setTurnoSeleccionado(turno)
    setCasoConfirmadoSeleccionado(null)
    setSlotClickData(null)
    setModalAbierto(true)
  }

  const handleAgendarCasoConfirmado = (caso: any) => {
    const fSug = caso?.fecha_sugerida_pendiente || caso?.fecha_sugerida || caso?.fecha_definitiva_cirugia
    if (fSug && /^\d{4}-\d{2}-\d{2}/.test(String(fSug))) {
      setFechaSeleccionada(String(fSug).slice(0, 10))
    }
    setCasoConfirmadoSeleccionado(caso)
    setTurnoSeleccionado(null)
    setSlotClickData(null)
    setDrawerCasosAbierto(false)
    setModalAbierto(true)
  }

  const handleEliminarBloqueo = async (bloqueoId: string) => {
    if (!confirm('¿Desea desbloquear este horario de quirófano?')) return
    try {
      const res = await fetch(`${BACKEND_URL}/api/quirofano-bloqueos/${bloqueoId}`, { method: 'DELETE' })
      if (res.ok) cargarTurnosYBloqueos(false)
    } catch (err) {
      console.error('Error al eliminar bloqueo:', err)
    }
  }

  return (
    <div className="space-y-6 animate-fade-in p-4 md:p-8 max-w-[1600px] mx-auto">
      {/* Cabecera Principal */}
      <div className="flex flex-col md:flex-row md:items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-[var(--foreground)] tracking-tight flex items-center gap-2.5">
            <Building2 className="text-blue-600" size={28} />
            <span>Programación y Planificación de Quirófano</span>
          </h1>
          <p className="text-xs md:text-sm text-[var(--secondary)] mt-1">
            Coordinación eficiente de cirugías confirmadas, ocupación dinámica de salas y sincronización continua.
          </p>
        </div>

        {/* Selector de Modo Principal: Agenda vs Control en Vivo */}
        <div className="flex flex-wrap items-center gap-2.5">
          <div className="flex items-center bg-slate-100 dark:bg-slate-800 p-1 rounded-2xl border border-[var(--border)] shadow-sm">
            <button
              onClick={() => setVistaPrincipal('agenda')}
              className={`px-3.5 py-2 rounded-xl text-xs font-bold transition-all flex items-center gap-1.5 ${
                vistaPrincipal === 'agenda'
                  ? 'bg-white dark:bg-slate-700 text-blue-600 dark:text-blue-400 shadow-sm'
                  : 'text-[var(--secondary)] hover:text-[var(--foreground)]'
              }`}
            >
              <CalendarDays size={15} />
              <span>Agenda & Slots</span>
            </button>
            <button
              onClick={() => setVistaPrincipal('en_vivo')}
              className={`px-3.5 py-2 rounded-xl text-xs font-bold transition-all flex items-center gap-1.5 ${
                vistaPrincipal === 'en_vivo'
                  ? 'bg-gradient-to-r from-blue-600 to-indigo-600 text-white shadow-sm'
                  : 'text-[var(--secondary)] hover:text-[var(--foreground)]'
              }`}
            >
              <Radio size={15} className={vistaPrincipal === 'en_vivo' ? 'animate-pulse text-emerald-300' : 'text-slate-400'} />
              <span>⚡ Pizarra en Vivo (Hoy)</span>
            </button>
          </div>

          {/* Botón Bandeja de Casos Confirmados */}
          {vistaPrincipal === 'agenda' && (
            <div className="flex items-center gap-2">
              <button
                onClick={() => setDrawerCasosAbierto(true)}
                className="px-4 py-2 rounded-xl text-xs font-bold flex items-center gap-2 bg-blue-50 dark:bg-blue-950/60 text-blue-700 dark:text-blue-300 border border-blue-300 dark:border-blue-800 shadow-sm hover:bg-blue-100 transition-all"
              >
                <Sparkles size={15} className="text-blue-600" />
                <span>Confirmados</span>
                <span className="px-1.5 py-0.5 rounded-full bg-blue-600 text-white font-mono text-[10px]">
                  {casosConfirmados.length}
                </span>
              </button>

              <button
                onClick={() => setMostrarModalAgendasWA(true)}
                className="px-3 py-2 rounded-xl text-xs font-bold flex items-center gap-1.5 bg-sky-50 dark:bg-sky-950/60 text-sky-700 dark:text-sky-300 border border-sky-300 dark:border-sky-800 shadow-sm hover:bg-sky-100 transition-all"
                title="Enviar agendas quirúrgicas en PDF por WhatsApp a los prestadores"
              >
                <Send size={14} className="text-sky-600 dark:text-sky-400" />
                <span className="hidden sm:inline">Agendas WA</span>
                {destinatariosWarning && (
                  <span className="w-2 h-2 rounded-full bg-amber-500 animate-pulse" />
                )}
              </button>

              <button
                onClick={refrescarTodo}
                disabled={actualizandoTurnos || cargandoInicial || cargandoCasos}
                className="p-2 rounded-xl border border-[var(--border)] hover:bg-slate-100 dark:hover:bg-slate-800 text-slate-500 hover:text-[var(--foreground)] transition-all"
                title="Refrescar agenda y casos confirmados"
              >
                <RefreshCw size={15} className={actualizandoTurnos || cargandoInicial || cargandoCasos ? 'animate-spin text-blue-600' : ''} />
              </button>
            </div>
          )}

          {/* Toggle Vista Día / Semana */}
          <div className="flex items-center bg-slate-100 dark:bg-slate-800/80 p-1 rounded-xl border border-[var(--border)]">
            <button
              onClick={() => handleCambiarModoVista('dia')}
              className={`px-3 py-1.5 rounded-lg text-xs font-bold transition-all flex items-center gap-1.5 ${
                modoVista === 'dia'
                  ? 'bg-white dark:bg-slate-700 text-blue-600 shadow-sm'
                  : 'text-[var(--secondary)] hover:text-[var(--foreground)]'
              }`}
            >
              <CalendarIcon size={14} />
              <span>Vista Día</span>
            </button>
            <button
              onClick={() => handleCambiarModoVista('semana')}
              className={`px-3 py-1.5 rounded-lg text-xs font-bold transition-all flex items-center gap-1.5 ${
                modoVista === 'semana'
                  ? 'bg-white dark:bg-slate-700 text-blue-600 shadow-sm'
                  : 'text-[var(--secondary)] hover:text-[var(--foreground)]'
              }`}
            >
              <CalendarDays size={14} />
              <span>{textoVistaSemanal}</span>
            </button>
          </div>

          {canCreate && (
            <button
              onClick={() => {
                setTurnoSeleccionado(null)
                setCasoConfirmadoSeleccionado(null)
                setSlotClickData(null)
                setModalAbierto(true)
              }}
              className="px-4 py-2.5 bg-blue-600 hover:bg-blue-700 text-white rounded-xl text-xs font-bold flex items-center gap-2 shadow-md transition-all"
            >
              <Plus size={16} />
              <span>Nuevo Turno</span>
            </button>
          )}
        </div>
      </div>

      {/* Alerta Preventiva de Notificaciones a Prestadores */}
      {destinatariosWarning && vistaPrincipal === 'agenda' && (
        <div className="p-3.5 rounded-xl bg-amber-500/10 border border-amber-500/30 flex flex-wrap items-center justify-between gap-3 text-amber-200 text-xs animate-in fade-in">
          <div className="flex items-center gap-2.5">
            <AlertTriangle className="w-4 h-4 text-amber-400 shrink-0" />
            <span>
              <b>Atención Quirófano:</b> Para el día {formatDateArg(fechaSeleccionada)}, hay{' '}
              {destinatariosWarning.sinTelefono > 0 && <b>{destinatariosWarning.sinTelefono} prestador(es) sin WhatsApp</b>}
              {destinatariosWarning.sinTelefono > 0 && destinatariosWarning.derivadoresNoResolubles > 0 && ' y '}
              {destinatariosWarning.derivadoresNoResolubles > 0 && <b>{destinatariosWarning.derivadoresNoResolubles} derivador(es) no asociados</b>}.
              No recibirán su cronograma automático.
            </span>
          </div>
          <button
            onClick={() => setMostrarModalAgendasWA(true)}
            className="px-3 py-1.5 rounded-lg bg-amber-500/20 hover:bg-amber-500/30 text-amber-300 font-bold text-xs border border-amber-500/40 transition shrink-0"
          >
            Revisar y Enviar
          </button>
        </div>
      )}

      {/* Selector de Quirófano (Pestañas cuando está en Vista Semanal) */}
      {modoVista === 'semana' && (
        <div className="flex items-center gap-2 overflow-x-auto pb-1">
          <span className="text-xs font-bold text-[var(--secondary)] shrink-0 mr-1 flex items-center gap-1">
            <Building2 size={14} /> Quirófano Activo:
          </span>
          {quirofanos.map((q) => {
            const isSelected = q.id === quirofanoActual?.id
            const cant = conteoTurnosPorQuirofano[q.id] || 0
            return (
              <button
                key={q.id}
                onClick={() => handleSeleccionarQuirofano(q.id)}
                className={`px-3.5 py-2 rounded-xl text-xs font-bold transition-all flex items-center gap-2 shrink-0 border ${
                  isSelected
                    ? 'bg-white dark:bg-slate-800 text-blue-600 dark:text-blue-400 border-blue-500 shadow-sm'
                    : 'bg-slate-100/60 dark:bg-slate-900/40 text-[var(--secondary)] border-transparent hover:bg-slate-200 dark:hover:bg-slate-800'
                }`}
              >
                <div className="w-2.5 h-2.5 rounded-full shrink-0" style={{ backgroundColor: q.color }} />
                <span>{q.nombre}</span>
                <span className="text-[10px] font-mono opacity-80 font-normal">({q.duracion_slot_minutos || 15}m)</span>
                <span className="text-[9.5px] font-mono opacity-75 font-normal">
                  {(q.hora_inicio || '08:00').slice(0, 5)}-{(q.hora_fin || '19:00').slice(0, 5)}
                </span>
                
                {/* Badge con conteo de cirugías en esta semana */}
                <span
                  className={`text-[10px] font-mono font-bold px-1.5 py-0.5 rounded-full transition-all ${
                    cant > 0
                      ? isSelected
                        ? 'bg-blue-600 text-white shadow-xs'
                        : 'bg-blue-100 dark:bg-blue-950/80 text-blue-700 dark:text-blue-300 border border-blue-300 dark:border-blue-700'
                      : 'opacity-40 bg-slate-200 dark:bg-slate-700 text-slate-600 dark:text-slate-300'
                  }`}
                  title={`${cant} cirugía(s) programada(s) en esta sala para esta semana`}
                >
                  {cant} {cant === 1 ? 'turno' : 'turnos'}
                </span>

                <span className="text-[9px] font-mono px-1.5 py-0.5 rounded bg-slate-200/80 dark:bg-slate-700 text-slate-700 dark:text-slate-300 font-bold ml-0.5">
                  {getRegimenDiasTxt(q)}
                </span>
              </button>
            )
          })}
        </div>
      )}

      {/* Barra de Navegación de Fecha / Semana */}
      <div className="p-3.5 bg-[var(--card)] rounded-2xl border border-[var(--border)] flex flex-wrap items-center justify-between gap-4 shadow-sm">
        <div className="flex items-center gap-2">
          <button
            onClick={() => (modoVista === 'dia' ? cambiarDia(-1) : cambiarSemana(-1))}
            className="p-2 rounded-xl border border-[var(--border)] hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors"
            title={modoVista === 'dia' ? 'Día anterior' : 'Semana anterior'}
          >
            <ChevronLeft size={16} />
          </button>

          <button
            onClick={() => setFechaSeleccionada(new Date().toISOString().slice(0, 10))}
            className="px-3 py-1.5 rounded-xl border border-[var(--border)] text-xs font-bold hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors"
          >
            Hoy
          </button>

          <button
            onClick={() => (modoVista === 'dia' ? cambiarDia(1) : cambiarSemana(1))}
            className="p-2 rounded-xl border border-[var(--border)] hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors"
            title={modoVista === 'dia' ? 'Día siguiente' : 'Semana siguiente'}
          >
            <ChevronRight size={16} />
          </button>

          <div className="ml-2 flex items-center gap-2">
            <CalendarIcon size={16} className="text-blue-600" />
            <span className="text-xs font-bold text-[var(--foreground)]">
              {modoVista === 'dia'
                ? `Día: ${formatDateArg(fechaSeleccionada)}`
                : `Semana: ${formatDateArg(fechaInicioVisible)} al ${formatDateArg(fechaFinVisible)}${!mostrarDiasInhabiles && diasVisibles.length < 7 ? ` (${diasVisibles.length} días hábiles)` : ''}`}
            </span>
          </div>
        </div>

        {/* Input Selector de Fecha y Toggle de Días Inhábiles */}
        <div className="flex items-center gap-3">
          {modoVista === 'semana' && (
            <button
              type="button"
              onClick={() => setMostrarDiasInhabiles(!mostrarDiasInhabiles)}
              className={`px-3 py-1.5 rounded-xl text-xs font-bold transition-all flex items-center gap-1.5 border shadow-sm ${
                mostrarDiasInhabiles
                  ? 'bg-amber-500/10 text-amber-600 dark:text-amber-400 border-amber-500/30'
                  : 'bg-[var(--card)] text-[var(--secondary)] border-[var(--border)] hover:text-[var(--foreground)] hover:bg-slate-50 dark:hover:bg-slate-800'
              }`}
              title="Alternar visualización de días no operativos (Sábados y Domingos)"
            >
              {mostrarDiasInhabiles ? <Eye size={14} className="text-amber-500" /> : <EyeOff size={14} />}
              <span>{mostrarDiasInhabiles ? '7 Días (Con Cerrados)' : 'Solo Días Operativos'}</span>
            </button>
          )}

          {/* Filtro por Cirujano en Agenda */}
          <div className="flex items-center gap-1.5">
            <Stethoscope size={14} className="text-blue-600 shrink-0" />
            <select
              value={cirujanoFiltro}
              onChange={(e) => handleSeleccionarCirujano(e.target.value)}
              className={`px-3 py-1.5 rounded-xl border text-xs font-bold outline-none focus:border-blue-500 transition-colors max-w-[190px] truncate ${
                cirujanoFiltro !== 'todos'
                  ? 'bg-blue-500/15 border-blue-500 text-blue-600 dark:text-blue-300 ring-1 ring-blue-500/40'
                  : 'bg-[var(--card)] border-[var(--border)] text-[var(--foreground)]'
              }`}
              title="Filtrar turnos de la agenda por Médico Cirujano"
            >
              <option value="todos">Todos los Cirujanos</option>
              {cirujanosDisponibles.map((c) => (
                <option key={c} value={c}>
                  {c}
                </option>
              ))}
            </select>
          </div>

          <div className="flex items-center gap-2">
            <label className="text-[11px] font-semibold text-[var(--secondary)]">Ir a Fecha:</label>
            <input
              type="date"
              value={fechaSeleccionada}
              onChange={(e) => setFechaSeleccionada(e.target.value)}
              className="px-3 py-1.5 rounded-xl bg-[var(--card)] border border-[var(--border)] text-xs font-mono font-bold text-[var(--foreground)] outline-none focus:border-blue-500"
            />
          </div>
        </div>
      </div>

      {/* GRILLA DEL TURNERO (Stale-While-Revalidate: nunca desmonta el calendario en revalidaciones) */}
      {cargandoInicial ? (
        <div className="p-16 rounded-2xl border border-[var(--border)] bg-[var(--card)] flex flex-col items-center justify-center gap-3 min-h-[400px]">
          <Loader2 className="animate-spin text-blue-600" size={36} />
          <p className="text-xs font-medium text-[var(--secondary)]">Cargando grilla quirúrgica y ocupación de salas...</p>
        </div>
      ) : (
        <div className="relative">
          {actualizandoTurnos && (
            <div className="absolute top-0 left-0 right-0 h-1 bg-blue-500/20 overflow-hidden z-20 rounded-t-xl">
              <div className="h-full bg-blue-600 animate-pulse w-full" />
            </div>
          )}
          <TurneroGrid
            modo={modoVista}
            quirofanos={quirofanos}
            quirofanoSeleccionadoId={quirofanoSeleccionadoId}
            turnos={turnos}
            bloqueos={bloqueos}
            bloquesMedicos={bloquesMedicos}
            fechaSeleccionada={fechaSeleccionada}
            diasSemana={diasVisibles}
            cirujanoFiltro={cirujanoFiltro}
            onSlotClick={handleSlotClick}
            onTurnoClick={handleTurnoClick}
            onEliminarBloqueo={handleEliminarBloqueo}
            onSeleccionarQuirofano={handleSeleccionarQuirofano}
          />
        </div>
      )}

      {/* DRAWER / SLIDE-OVER: BANDEJA DE CASOS CONFIRMADOS DESDE ASESORAMIENTO */}
      {drawerCasosAbierto && (
        <div className="fixed inset-0 z-50 flex justify-end bg-slate-950/60 backdrop-blur-sm animate-fade-in">
          <div className="bg-[var(--card)] border-l border-[var(--border)] w-full max-w-md h-full flex flex-col shadow-2xl p-5 space-y-4">
            <div className="flex items-center justify-between border-b border-[var(--border)] pb-3">
              <div className="flex items-center gap-2">
                <Sparkles size={18} className="text-blue-600" />
                <h3 className="text-sm font-bold text-[var(--foreground)]">
                  Casos Confirmados en Asesoramiento ({casosConfirmados.length})
                </h3>
              </div>
              <button
                onClick={() => setDrawerCasosAbierto(false)}
                className="p-1.5 text-slate-400 hover:text-slate-600 rounded-lg"
              >
                <X size={18} />
              </button>
            </div>

            <p className="text-xs text-[var(--secondary)]">
              Pacientes que ya confirmaron su cirugía y están listos para ser agendados en el turnero de quirófano.
            </p>

            <div className="flex-1 overflow-y-auto space-y-2.5 pr-1">
              {cargandoCasos && casosConfirmados.length === 0 ? (
                <div className="flex flex-col items-center justify-center py-12 gap-2 text-[var(--secondary)]">
                  <Loader2 className="animate-spin text-blue-600" size={24} />
                  <p className="text-xs font-medium">Cargando casos confirmados en segundo plano...</p>
                </div>
              ) : casosConfirmados.length === 0 ? (
                <p className="text-xs text-[var(--secondary)] italic py-8 text-center">
                  No hay cirugías confirmadas pendientes por el momento.
                </p>
              ) : (
                casosConfirmados.map((c, idx) => {
                  const pac = c.pacientes || {}
                  const cardKey = c.id_compuesto || (c.sub_ojo ? `${c.id}_${c.sub_ojo}` : `${c.id}_${idx}`)
                  const esSubTurno = Boolean(c.sub_ojo)
                  const fechaPactada = c.fecha_sugerida || c.fecha_probable_cirugia || c.fecha_definitiva_cirugia

                  return (
                    <div
                      key={cardKey}
                      className={`p-3.5 rounded-xl border space-y-2.5 transition-all shadow-sm ${
                        c.sub_ojo === 'OD'
                          ? 'border-blue-500/40 bg-blue-50/20 dark:bg-blue-950/20 hover:border-blue-500'
                          : c.sub_ojo === 'OI'
                          ? 'border-emerald-500/40 bg-emerald-50/20 dark:bg-emerald-950/20 hover:border-emerald-500'
                          : 'border-[var(--border)] bg-slate-50/50 dark:bg-slate-800/40 hover:border-blue-500/50'
                      }`}
                    >
                      <div className="flex items-start justify-between gap-2">
                        <div>
                          <div className="flex items-center gap-1.5 mb-1">
                            <span className="text-[10px] font-mono font-black px-1.5 py-0.5 rounded bg-blue-950 text-blue-300 border border-blue-500/40">
                              {c.codigo_turno || (c.codigo_caso ? (c.sub_ojo ? `${c.codigo_caso}-${c.sub_ojo}` : `${c.codigo_caso}-${c.ojo || 'OD'}`) : 'QX-26-0012')}
                            </span>
                          </div>
                          <p className="text-xs font-bold text-[var(--foreground)]">{pac.nombre || 'Paciente'}</p>
                          <p className="text-[11px] text-[var(--secondary)] font-mono">DNI: {pac.dni || 'S/D'}</p>
                        </div>
                        <div className="flex flex-col items-end gap-1">
                          <span className="text-[10px] px-2 py-0.5 rounded bg-emerald-100 dark:bg-emerald-950 text-emerald-700 dark:text-emerald-300 font-bold uppercase">
                            Confirmado
                          </span>
                          {esSubTurno ? (
                            <span className={`text-[10px] px-2 py-0.5 rounded-full font-black border font-mono ${
                              c.sub_ojo === 'OD'
                                ? 'bg-blue-100 text-blue-800 border-blue-300 dark:bg-blue-900/60 dark:text-blue-200'
                                : 'bg-emerald-100 text-emerald-800 border-emerald-300 dark:bg-emerald-900/60 dark:text-emerald-200'
                            }`}>
                              👁️ {c.sub_ojo_etiqueta || c.sub_ojo}
                            </span>
                          ) : (
                            <span className="text-[10px] px-2 py-0.5 rounded-full bg-purple-100 text-purple-800 border border-purple-300 dark:bg-purple-900/60 dark:text-purple-200 font-bold font-mono">
                              {c.ojo === 'AO' ? '👁️👁️ AO Simultáneo' : `👁️ ${c.ojo || 'OD'}`}
                            </span>
                          )}
                        </div>
                      </div>

                      <div className="text-[11px] space-y-0.5 text-[var(--secondary)]">
                        <p className="font-medium text-[var(--foreground)] truncate">🔪 {c.practica_nombre}</p>
                        <p>👨‍⚕️ Cirujano: <span className="font-semibold">{c.medico_cirujano_nombre || 'A designar'}</span></p>
                        {c.cobertura_obra_social && (
                          <p>🛡 Obra Social: {c.cobertura_obra_social}</p>
                        )}
                        {fechaPactada && (
                          <p className="font-mono text-blue-600 font-bold">🗓 Fecha pactada: {formatDateArg(fechaPactada)}</p>
                        )}
                      </div>

                      <button
                        type="button"
                        onClick={() => handleAgendarCasoConfirmado(c)}
                        className={`w-full py-2 text-white rounded-lg text-xs font-bold flex items-center justify-center gap-1.5 shadow transition-all ${
                          c.sub_ojo === 'OD'
                            ? 'bg-blue-600 hover:bg-blue-700'
                            : c.sub_ojo === 'OI'
                            ? 'bg-emerald-600 hover:bg-emerald-700'
                            : 'bg-blue-600 hover:bg-blue-700'
                        }`}
                      >
                        <Plus size={14} />
                        <span>{esSubTurno ? `Agendar ${c.sub_ojo_etiqueta || c.sub_ojo}` : 'Agendar en Quirófano'}</span>
                      </button>
                    </div>
                  )
                })
              )}
            </div>
          </div>
        </div>
      )}

      {/* MODAL DE FICHA DE TURNO / AGENDAMIENTO */}
      {modalAbierto && (
        <FichaTurnoModal
          turno={turnoSeleccionado}
          asesoriaIdInicial={paramAsesoriaId}
          pacienteIdInicial={paramPacienteId}
          casoConfirmadoInicial={casoConfirmadoSeleccionado}
          casosConfirmadosIniciales={casosConfirmados}
          quirofanos={quirofanos}
          quirofanoDefectoId={slotClickData?.quirofanoId || quirofanoSeleccionadoId}
          fechaDefecto={slotClickData?.fecha || fechaSeleccionada}
          horaDefecto={slotClickData?.hora || '08:30'}
          slotSeleccionado={slotClickData}
          turnosExistentes={turnos}
          bloqueosExistentes={bloqueos}
          onClose={() => {
            setModalAbierto(false)
            setTurnoSeleccionado(null)
            setCasoConfirmadoSeleccionado(null)
            setSlotClickData(null)
          }}
          onSaved={refrescarTodo}
        />
      )}

            {/* Modal Enviar Agendas Prestadores */}
      {mostrarModalAgendasWA && (
        <ModalEnvioAgendasPrestadores
          isOpen={mostrarModalAgendasWA}
          onClose={() => setMostrarModalAgendasWA(false)}
          fechaInicial={fechaSeleccionada}
        />
      )}

{/* Modal Carteles de Pecho A4 */}
      {mostrarModalCartelesA4 && (
        <ModalCartelesPechoA4
          isOpen={mostrarModalCartelesA4}
          onClose={() => setMostrarModalCartelesA4(false)}
          turnos={turnos}
          quirofanos={quirofanos}
        />
      )}
    </div>
  )
}

export default function ProgramacionQuirurgicaPage() {
  return (
    <Suspense fallback={
      <div className="p-16 flex items-center justify-center min-h-[400px]">
        <Loader2 className="animate-spin text-blue-600" size={36} />
      

</div>
    }>
      <ProgramacionQuirurgicaContent />
    </Suspense>
  )
}
