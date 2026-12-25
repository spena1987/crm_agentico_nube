'use client'

import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { AlertCircle, Droplets, KeyRound, Loader2, RefreshCw, Stethoscope, Users, X } from 'lucide-react'
import ModalHistoriaClinica from '@/components/ModalHistoriaClinica'
import ModalSesionGeclisa from '@/components/prescripciones/ModalSesionGeclisa'
import BandejaDilatacion from '@/components/mis-pacientes/BandejaDilatacion'
import ModalDetalleTurno from '@/components/mis-pacientes/ModalDetalleTurno'
import MisPacientesFiltros from '@/components/mis-pacientes/MisPacientesFiltros'
import MisPacientesHeader from '@/components/mis-pacientes/MisPacientesHeader'
import PacienteEnCursoBanner from '@/components/mis-pacientes/PacienteEnCursoBanner'
import TurnoMedicoRow from '@/components/mis-pacientes/TurnoMedicoRow'
import { buildDilatacionSlotKey } from '@/components/mis-pacientes/turnoVisualState'
import '@/components/mis-pacientes/mis-pacientes.css'
import { usePermissions } from '@/hooks/usePermissions'
import { apiFetch } from '@/lib/api'
import { supabase } from '@/lib/supabase'
import {
  AgendaOtrosCatalogoResponse,
  EstadoDilatacion,
  GeclisaDegradedError,
  GeclisaSessionError,
  misPacientesApi,
  ProfileUnlinkedError,
  TurnoDilatacionRecord,
  TurnoMisPacientes,
} from '@/lib/misPacientesApi'
import { prescripcionesApi, SesionGeclisaEstado } from '@/lib/prescripcionesApi'

function getTodayIso(): string {
  return new Intl.DateTimeFormat('en-CA', {
    timeZone: 'America/Argentina/Buenos_Aires',
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
  }).format(new Date())
}

function addDaysIso(iso: string, delta: number): string {
  const [y, m, d] = iso.split('-').map(Number)
  const dt = new Date(y, (m || 1) - 1, d || 1)
  dt.setDate(dt.getDate() + delta)
  return `${dt.getFullYear()}-${String(dt.getMonth() + 1).padStart(2, '0')}-${String(
    dt.getDate()
  ).padStart(2, '0')}`
}

function normalizeCatalogList(raw: any): { id: number; label: string }[] {
  const arr = Array.isArray(raw) ? raw : Array.isArray(raw?.items) ? raw.items : []
  return arr
    .map((item: any) => {
      const id = Number(
        item.id ?? item.npId ?? item.servId ?? item.consId ?? item.ubicId ?? item.nivelPrivacidadId ?? item.value ?? 0
      )
      const label = String(
        item.nombre ??
          item.consNombre ??
          item.npNombre ??
          item.descripcion ??
          item.label ??
          item.text ??
          item.titulo ??
          `#${id}`
      ).trim()
      return { id, label }
    })
    .filter((x: { id: number }) => x.id > 0)
}

function buildActionPayload(turno: TurnoMisPacientes, fecha?: string) {
  return {
    turno_id: turno.turnoId ?? turno.turId ?? turno.id,
    me_id: turno.meId ?? null,
    ficha_id: turno.fichaId ?? turno.ficId ?? null,
    fecha,
    payload: turno,
  }
}

type ActiveTab = 'mi_agenda' | 'dilatacion' | 'agenda_otros'

function mergeDilatacionRecord(
  prev: Map<string, TurnoDilatacionRecord>,
  incoming: TurnoDilatacionRecord
): Map<string, TurnoDilatacionRecord> {
  const key = incoming.slot_key
  if (!key) return prev
  const existing = prev.get(key)
  if (existing) {
    const incMs = Date.parse(incoming.updated_at || '')
    const exMs = Date.parse(existing.updated_at || '')
    if (!Number.isNaN(incMs) && !Number.isNaN(exMs) && incMs < exMs) {
      return prev
    }
  }
  const next = new Map(prev)
  if (incoming.estado) {
    next.set(key, incoming)
  } else {
    next.delete(key)
  }
  return next
}

function getTurnoKey(turno: TurnoMisPacientes, idx: number): string {
  return String(turno.turnoId ?? turno.turId ?? turno.meId ?? turno.id ?? idx)
}

const SESSION_FILTERS_KEY = 'filtrosGuardadosMisPacientes'
const AGENDA_OTROS_LOCAL_KEY = 'agendaOtrosFiltrosMisPacientes'

interface SavedAgendaOtrosFilters {
  consultorio?: string
  servicio?: string
  preId?: number | ''
  ocultarLibres?: boolean
}

function readAgendaOtrosFilters(): SavedAgendaOtrosFilters {
  if (typeof window === 'undefined') return {}
  try {
    const raw = window.localStorage.getItem(AGENDA_OTROS_LOCAL_KEY)
    return raw ? (JSON.parse(raw) as SavedAgendaOtrosFilters) : {}
  } catch {
    return {}
  }
}

interface SavedSessionFilters {
  fecha?: string
  ubicId?: number | ''
  consId?: number | ''
  servId?: number | ''
  ocultarLibres?: boolean
  ocultarAtendidosNoRecep?: boolean
  soloSinDiagnostico?: boolean
}

function readSessionFilters(): SavedSessionFilters | null {
  if (typeof window === 'undefined') return null
  try {
    const raw = window.sessionStorage.getItem(SESSION_FILTERS_KEY)
    return raw ? (JSON.parse(raw) as SavedSessionFilters) : null
  } catch {
    return null
  }
}

export default function MisPacientesPage() {
  const initialSaved = useMemo(() => readSessionFilters(), [])
  const { profile, can, loading: permsLoading } = usePermissions()
  const hasPreId = Boolean(profile?.geclisa_pre_id && Number(profile.geclisa_pre_id) > 0)
  const canDilatacion = can('mis-pacientes', 'gestionar_dilatacion')
  const canVerAgendaOtros = can('mis-pacientes', 'ver_agenda_otros')
  const [activeTab, setActiveTab] = useState<ActiveTab>('mi_agenda')
  const tabInitializedRef = useRef(false)

  useEffect(() => {
    if (permsLoading || tabInitializedRef.current) return
    tabInitializedRef.current = true
    if (hasPreId) {
      setActiveTab('mi_agenda')
    } else if (canDilatacion) {
      setActiveTab('dilatacion')
    } else if (canVerAgendaOtros) {
      setActiveTab('agenda_otros')
    } else {
      setActiveTab('dilatacion')
    }
  }, [permsLoading, hasPreId, canDilatacion, canVerAgendaOtros])

  const [fecha, setFecha] = useState<string>(() => initialSaved?.fecha || getTodayIso())
  const [sesionEstado, setSesionEstado] = useState<SesionGeclisaEstado | null>(null)
  const [modalSesionOpen, setModalSesionOpen] = useState(false)
  const [profileUnlinkedMsg, setProfileUnlinkedMsg] = useState<string | null>(null)

  const [dilatacionMap, setDilatacionMap] = useState<Map<string, TurnoDilatacionRecord>>(() => new Map())
  const [loadingDilatacion, setLoadingDilatacion] = useState(false)

  const initialAgendaOtros = useMemo(() => readAgendaOtrosFilters(), [])
  const agendaOtrosCacheRef = useRef<Record<string, AgendaOtrosCatalogoResponse>>({})
  const [agendaOtrosCatalogo, setAgendaOtrosCatalogo] = useState<AgendaOtrosCatalogoResponse | null>(null)
  const [loadingAgendaOtrosCat, setLoadingAgendaOtrosCat] = useState(false)
  const [filtroOtrosConsultorio, setFiltroOtrosConsultorio] = useState<string>(
    () => initialAgendaOtros.consultorio ?? ''
  )
  const [filtroOtrosServicio, setFiltroOtrosServicio] = useState<string>(
    () => initialAgendaOtros.servicio ?? ''
  )
  const [selectedPreId, setSelectedPreId] = useState<number | ''>(
    () => initialAgendaOtros.preId ?? ''
  )
  const [ocultarLibresOtros, setOcultarLibresOtros] = useState<boolean>(
    () => initialAgendaOtros.ocultarLibres ?? true
  )
  const [turnosOtros, setTurnosOtros] = useState<TurnoMisPacientes[]>([])
  const [loadingOtros, setLoadingOtros] = useState(false)
  const otrosAbortRef = useRef<AbortController | null>(null)
  const dilatacionAbortRef = useRef<AbortController | null>(null)
  const markingAtendidoRef = useRef(false)

  useEffect(() => {
    if (typeof window === 'undefined') return
    try {
      window.localStorage.setItem(
        AGENDA_OTROS_LOCAL_KEY,
        JSON.stringify({
          consultorio: filtroOtrosConsultorio,
          servicio: filtroOtrosServicio,
          preId: selectedPreId,
          ocultarLibres: ocultarLibresOtros,
        })
      )
    } catch {
      // Ignorar errores de cuota
    }
  }, [filtroOtrosConsultorio, filtroOtrosServicio, selectedPreId, ocultarLibresOtros])

  const [catalogosLoaded, setCatalogosLoaded] = useState(false)
  const [ubicaciones, setUbicaciones] = useState<{ id: number; label: string }[]>([])
  const [consultorios, setConsultorios] = useState<{ id: number; label: string }[]>([])
  const [servicios, setServicios] = useState<{ id: number; label: string }[]>([])
  const [nivelesPrivacidad, setNivelesPrivacidad] = useState<{ id: number; label: string }[]>([])
  const [nivelPrivacidadId, setNivelPrivacidadId] = useState<number | ''>('')

  const [ubicId, setUbicId] = useState<number | ''>(() => initialSaved?.ubicId ?? '')
  const [consId, setConsId] = useState<number | ''>(() => initialSaved?.consId ?? '')
  const [servId, setServId] = useState<number | ''>(() => initialSaved?.servId ?? '')
  const [ocultarLibres, setOcultarLibres] = useState<boolean>(
    () => initialSaved?.ocultarLibres ?? true
  )
  const [ocultarAtendidosNoRecep, setOcultarAtendidosNoRecep] = useState<boolean>(
    () => initialSaved?.ocultarAtendidosNoRecep ?? false
  )
  const [soloSinDiagnostico, setSoloSinDiagnostico] = useState<boolean>(
    () => initialSaved?.soloSinDiagnostico ?? false
  )
  const [searchText, setSearchText] = useState('')

  const turnosAbortRef = useRef<AbortController | null>(null)

  const [turnos, setTurnos] = useState<TurnoMisPacientes[]>([])
  const [pacienteEnCurso, setPacienteEnCurso] = useState<any>(null)

  const [loading, setLoading] = useState(false)
  const [actionBusy, setActionBusy] = useState(false)
  const [savingFiltros, setSavingFiltros] = useState(false)
  const [savingPrivacidad, setSavingPrivacidad] = useState(false)
  const [errorMsg, setErrorMsg] = useState<string | null>(null)
  const [infoMsg, setInfoMsg] = useState<string | null>(null)

  const [pendingRetryAction, setPendingRetryAction] = useState<{
    label: string
    run: () => Promise<void>
  } | null>(null)

  const [hcPaciente, setHcPaciente] = useState<any>(null)
  const [hcOpen, setHcOpen] = useState(false)
  const [selectedLibreKey, setSelectedLibreKey] = useState<string | null>(null)
  const [detalleTurno, setDetalleTurno] = useState<TurnoMisPacientes | null>(null)
  const [nowMs, setNowMs] = useState<number>(() => Date.now())
  const [openingHcLabel, setOpeningHcLabel] = useState<string | null>(null)
  const openingHcRef = useRef(false)
  const pacientesCacheRef = useRef<Record<number, any>>({})

  useEffect(() => {
    const id = window.setInterval(() => setNowMs(Date.now()), 30000)
    return () => window.clearInterval(id)
  }, [])

  const loadDilataciones = useCallback(async (silent = false) => {
    dilatacionAbortRef.current?.abort()
    const controller = new AbortController()
    dilatacionAbortRef.current = controller
    if (!silent) setLoadingDilatacion(true)
    try {
      const items = await misPacientesApi.getDilataciones(fecha, controller.signal)
      if (controller.signal.aborted) return
      setDilatacionMap((prev) => {
        const next = new Map<string, TurnoDilatacionRecord>()
        for (const it of items) {
          if (it.estado && it.slot_key) {
            const existing = prev.get(it.slot_key)
            if (existing) {
              const incMs = Date.parse(it.updated_at || '')
              const exMs = Date.parse(existing.updated_at || '')
              if (!Number.isNaN(incMs) && !Number.isNaN(exMs) && exMs > incMs && existing.fecha === fecha) {
                if (existing.estado) next.set(it.slot_key, existing)
                continue
              }
            }
            next.set(it.slot_key, it)
          }
        }
        return next
      })
    } catch (err: any) {
      if (err?.name === 'AbortError' || controller.signal.aborted) return
      if (!silent) {
        setErrorMsg(err?.message || 'No se pudieron cargar los estados de dilatación.')
      }
    } finally {
      if (!silent && !controller.signal.aborted) setLoadingDilatacion(false)
    }
  }, [fecha])

  // Canal unico Supabase Realtime filtrado por fecha (sin REPLICA IDENTITY FULL ni re-fetch a Geclisa)
  useEffect(() => {
    loadDilataciones(false)
    let hasSubscribedOnce = false
    const channel = supabase
      .channel(`dilatacion:${fecha}`)
      .on(
        'postgres_changes',
        {
          event: '*',
          schema: 'public',
          table: 'turnos_dilatacion',
          filter: `fecha=eq.${fecha}`,
        },
        (payload: any) => {
          const row = payload?.new as TurnoDilatacionRecord | undefined
          if (!row || !row.slot_key) return
          setDilatacionMap((prev) => mergeDilatacionRecord(prev, row))
        }
      )
      .subscribe((status) => {
        if (status === 'SUBSCRIBED') {
          if (hasSubscribedOnce) {
            loadDilataciones(true)
          }
          hasSubscribedOnce = true
        }
      })

    const onVisibility = () => {
      if (document.visibilityState === 'visible') {
        loadDilataciones(true)
      }
    }
    document.addEventListener('visibilitychange', onVisibility)
    return () => {
      document.removeEventListener('visibilitychange', onVisibility)
      supabase.removeChannel(channel)
    }
  }, [fecha, loadDilataciones])

  // Cargar catalogo de prestadores con agenda vigente para la fecha seleccionada (cacheado en RAM + Redis L2)
  const loadAgendaOtrosCatalogo = useCallback(
    async (forceRefresh = false) => {
      if (!canVerAgendaOtros) return
      const cached = !forceRefresh ? agendaOtrosCacheRef.current[fecha] : undefined
      if (cached) {
        setAgendaOtrosCatalogo(cached)
        return
      }
      setLoadingAgendaOtrosCat(true)
      try {
        const res = await misPacientesApi.getAgendaOtrosPrestadores(fecha)
        agendaOtrosCacheRef.current[fecha] = res
        setAgendaOtrosCatalogo(res)
      } catch (err: any) {
        setErrorMsg(err?.message || 'No se pudieron cargar los prestadores con agenda.')
      } finally {
        setLoadingAgendaOtrosCat(false)
      }
    },
    [canVerAgendaOtros, fecha]
  )

  useEffect(() => {
    if (!canVerAgendaOtros || activeTab !== 'agenda_otros') return
    loadAgendaOtrosCatalogo(false)
  }, [canVerAgendaOtros, activeTab, fecha, loadAgendaOtrosCatalogo])

  const loadTurnosOtros = useCallback(async () => {
    otrosAbortRef.current?.abort()
    if (!canVerAgendaOtros || !selectedPreId) {
      setTurnosOtros([])
      setLoadingOtros(false)
      return
    }
    const controller = new AbortController()
    otrosAbortRef.current = controller
    setTurnosOtros([])
    setLoadingOtros(true)
    setErrorMsg(null)
    try {
      const res = await misPacientesApi.getTurnosPorDiaResult(
        {
          fecha,
          pre_id: Number(selectedPreId),
          ocultar_turnos_libres: ocultarLibresOtros,
        },
        controller.signal
      )
      if (controller.signal.aborted) return
      const sorted = [...res.items].sort((a, b) =>
        String(a.hsIni || a.hora || a.horaTurno || '99:99').localeCompare(
          String(b.hsIni || b.hora || b.horaTurno || '99:99')
        )
      )
      setTurnosOtros(sorted)
    } catch (err: any) {
      if (err?.name === 'AbortError' || controller.signal.aborted) return
      setErrorMsg(err?.message || 'No se pudo cargar la agenda del prestador.')
    } finally {
      if (!controller.signal.aborted) {
        setLoadingOtros(false)
      }
    }
  }, [canVerAgendaOtros, selectedPreId, fecha, ocultarLibresOtros])

  const selectedPreIdVisible = useMemo(() => {
    if (!selectedPreId || !agendaOtrosCatalogo || agendaOtrosCatalogo.fecha !== fecha) return false
    return agendaOtrosCatalogo.items.some((p) => {
      if (p.geclisa_pre_id !== Number(selectedPreId)) return false
      if (filtroOtrosConsultorio && !p.consultorios.includes(filtroOtrosConsultorio)) return false
      if (filtroOtrosServicio && !p.servicios.includes(filtroOtrosServicio)) return false
      return true
    })
  }, [selectedPreId, agendaOtrosCatalogo, fecha, filtroOtrosConsultorio, filtroOtrosServicio])

  useEffect(() => {
    if (activeTab === 'agenda_otros' && selectedPreIdVisible) {
      loadTurnosOtros()
    } else if (activeTab === 'agenda_otros') {
      otrosAbortRef.current?.abort()
      setTurnosOtros([])
    }
    return () => {
      otrosAbortRef.current?.abort()
    }
  }, [activeTab, selectedPreIdVisible, loadTurnosOtros])

  const handleChangeDilatacionFromTurno = async (
    turno: TurnoMisPacientes,
    estado: EstadoDilatacion | null,
    overridePreId?: number,
    overridePreNombre?: string
  ) => {
    const preId = Number(
      overridePreId ?? turno.preId ?? profile?.geclisa_pre_id ?? 0
    )
    if (!preId) {
      setErrorMsg('No se pudo determinar el prestador (geclisa_pre_id) para este turno.')
      return
    }
    const nombreRaw =
      turno.pacienteNombre ||
      turno.nombreCompleto ||
      turno.apellidoNombre ||
      turno.paciente ||
      'Sin nombre'
    const nombre = String(nombreRaw).replace(/\s+/g, ' ').replace(/\s*,\s*/g, ', ').trim()
    const ubicMatch = ubicaciones.find((u) => u.id === Number(turno.ubicId ?? ubicId ?? 0))
    const consMatch = consultorios.find((c) => c.id === Number(turno.consId ?? consId ?? 0))

    try {
      const updated = await misPacientesApi.setDilatacion({
        fecha,
        geclisa_pre_id: preId,
        turno_id: turno.turnoId ?? turno.turId ?? turno.id ?? null,
        me_id: turno.meId ?? null,
        ficha_id: turno.fichaId ?? turno.ficId ?? null,
        estado,
        paciente_nombre: nombre,
        hora_turno: String(turno.hsIni || turno.hora || turno.horaTurno || '').trim() || null,
        prestador_nombre:
          overridePreNombre || profile?.geclisa_prestador_nombre || profile?.nombre_completo || null,
        ubic_id: Number(turno.ubicId ?? ubicId ?? 0) || null,
        ubicacion_nombre: String(turno.ubicacion || ubicMatch?.label || '').trim() || null,
        cons_id: Number(turno.consId ?? consId ?? 0) || null,
        consultorio_nombre: String(turno.consultorio || consMatch?.label || '').trim() || null,
      })
      setDilatacionMap((prev) => mergeDilatacionRecord(prev, updated))
    } catch (err: any) {
      setErrorMsg(err?.message || 'No se pudo actualizar el estado de dilatación.')
    }
  }

  const handleChangeDilatacionFromBandeja = async (
    record: TurnoDilatacionRecord,
    estado: EstadoDilatacion | null
  ) => {
    try {
      const updated = await misPacientesApi.setDilatacion({
        fecha: record.fecha,
        geclisa_pre_id: record.geclisa_pre_id,
        turno_id: record.turno_id,
        me_id: record.me_id,
        ficha_id: record.ficha_id,
        estado,
      })
      setDilatacionMap((prev) => mergeDilatacionRecord(prev, updated))
    } catch (err: any) {
      setErrorMsg(err?.message || 'No se pudo actualizar el estado de dilatación.')
    }
  }

  const markSesionInactive = useCallback(() => {
    setSesionEstado((prev) => ({
      geclisa_username: prev?.geclisa_username ?? null,
      expires_at: prev?.expires_at ?? null,
      activa: false,
    }))
  }, [])

  const checkSesionEstado = useCallback(async () => {
    try {
      const est = await prescripcionesApi.getSesionEstado()
      setSesionEstado(est)
      if (!est.activa) {
        setModalSesionOpen(true)
      }
      return est
    } catch (err: any) {
      const msg = err?.message || ''
      if (msg.includes('geclisa_pre_id') || msg.includes('prestadores')) {
        setProfileUnlinkedMsg(msg)
      } else {
        setErrorMsg(msg || 'No se pudo verificar el estado de sesión Geclisa.')
      }
      return null
    }
  }, [])

  useEffect(() => {
    if (typeof window === 'undefined') return
    try {
      window.sessionStorage.setItem(
        SESSION_FILTERS_KEY,
        JSON.stringify({
          fecha,
          ubicId,
          consId,
          servId,
          ocultarLibres,
          ocultarAtendidosNoRecep,
          soloSinDiagnostico,
        })
      )
    } catch {
      // Ignorar errores de cuota en sessionStorage
    }
  }, [fecha, ubicId, consId, servId, ocultarLibres, ocultarAtendidosNoRecep, soloSinDiagnostico])

  const loadCatalogos = useCallback(async () => {
    if (catalogosLoaded) return
    try {
      const cats = await misPacientesApi.getCatalogos()
      setUbicaciones(normalizeCatalogList(cats.ubicaciones))
      setConsultorios(normalizeCatalogList(cats.consultorios))
      setServicios(normalizeCatalogList(cats.servicios))
      setNivelesPrivacidad(normalizeCatalogList(cats.niveles_privacidad))

      const cronList = Array.isArray(cats.cronogramas) ? cats.cronogramas : []
      const myCron = cronList.find((c: any) => Number(c?.preId) === Number(cats.pre_id))
      if (myCron) {
        if (!initialSaved && typeof myCron.ocultarTurnosLibres === 'boolean') {
          setOcultarLibres(myCron.ocultarTurnosLibres)
        }
        if (!initialSaved && typeof myCron.ocultarTurnosAtendidosyNoRecep === 'boolean') {
          setOcultarAtendidosNoRecep(myCron.ocultarTurnosAtendidosyNoRecep)
        }
        if (myCron.npId) {
          setNivelPrivacidadId(Number(myCron.npId))
        }
      }
      setCatalogosLoaded(true)
    } catch (err: any) {
      if (err instanceof ProfileUnlinkedError) {
        setProfileUnlinkedMsg(err.message)
      } else if (err instanceof GeclisaSessionError) {
        markSesionInactive()
        setModalSesionOpen(true)
      }
    }
  }, [catalogosLoaded, initialSaved, markSesionInactive])

  const loadTurnos = useCallback(
    async (silent = false) => {
      turnosAbortRef.current?.abort()
      const controller = new AbortController()
      turnosAbortRef.current = controller

      if (!silent) {
        setLoading(true)
        setErrorMsg(null)
      }
      try {
        const [listaTurnos, enCurso] = await Promise.all([
          misPacientesApi.getTurnosPorDia(
            {
              fecha,
              ubic_id: ubicId || undefined,
              cons_id: consId || undefined,
              serv_id: servId || undefined,
              ocultar_turnos_libres: ocultarLibres,
            },
            controller.signal
          ),
          misPacientesApi.getPacienteEnCurso().catch(() => null),
        ])
        if (controller.signal.aborted) return
        setTurnos(listaTurnos)
        setPacienteEnCurso(enCurso)

        // Pre-resolver en segundo plano pacientes ya existentes en Supabase para abrir HCE al instante
        const fichaIds = Array.from(
          new Set(
            listaTurnos
              .map((t) => Number(t.fichaId ?? t.ficId ?? 0))
              .filter((fid) => fid > 0 && !pacientesCacheRef.current[fid])
          )
        )
        if (fichaIds.length > 0) {
          supabase
            .from('pacientes')
            .select('id, nombre, dni, geclisa_ficha_id, nro_hc, telefono, fecha_nacimiento')
            .in('geclisa_ficha_id', fichaIds)
            .then(({ data }) => {
              if (Array.isArray(data)) {
                for (const p of data) {
                  if (p?.geclisa_ficha_id) {
                    pacientesCacheRef.current[Number(p.geclisa_ficha_id)] = p
                  }
                }
              }
            })
        }
      } catch (err: any) {
        if (err?.name === 'AbortError' || controller.signal.aborted) return
        if (err instanceof ProfileUnlinkedError) {
          setProfileUnlinkedMsg(err.message)
        } else if (err instanceof GeclisaSessionError) {
          markSesionInactive()
          setModalSesionOpen(true)
        } else if (err instanceof GeclisaDegradedError) {
          setInfoMsg(err.message)
        } else if (!silent) {
          setErrorMsg(err?.message || 'Error cargando turnos de Geclisa.')
        }
      } finally {
        if (!silent && !controller.signal.aborted) {
          setLoading(false)
        }
      }
    },
    [fecha, ubicId, consId, servId, ocultarLibres, markSesionInactive]
  )

  const loadDatosYTurnos = useCallback(async () => {
    await Promise.all([loadCatalogos(), loadTurnos(false)])
  }, [loadCatalogos, loadTurnos])

  useEffect(() => {
    if (permsLoading || !hasPreId || activeTab !== 'mi_agenda') return
    checkSesionEstado()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [permsLoading, hasPreId, activeTab])

  useEffect(() => {
    if (sesionEstado?.activa && !profileUnlinkedMsg) {
      loadCatalogos()
    }
  }, [sesionEstado?.activa, profileUnlinkedMsg, loadCatalogos])

  useEffect(() => {
    if (sesionEstado?.activa && !profileUnlinkedMsg) {
      loadTurnos(false)
    }
    return () => {
      turnosAbortRef.current?.abort()
    }
  }, [sesionEstado?.activa, profileUnlinkedMsg, loadTurnos])

  useEffect(() => {
    if (!sesionEstado?.activa || profileUnlinkedMsg) return
    const intervalId = window.setInterval(() => {
      if (typeof document !== 'undefined' && document.hidden) return
      loadTurnos(true)
    }, 60000)
    const onVisibility = () => {
      if (document.visibilityState === 'visible') {
        loadTurnos(true)
      }
    }
    document.addEventListener('visibilitychange', onVisibility)
    return () => {
      window.clearInterval(intervalId)
      document.removeEventListener('visibilitychange', onVisibility)
    }
  }, [sesionEstado?.activa, profileUnlinkedMsg, loadTurnos])

  const runProtectedMutation = useCallback(
    async (label: string, fn: () => Promise<void>) => {
      setActionBusy(true)
      setErrorMsg(null)
      setInfoMsg(null)
      try {
        await fn()
        setPendingRetryAction(null)
        await loadDatosYTurnos()
      } catch (err: any) {
        if (err instanceof GeclisaSessionError) {
          markSesionInactive()
          setPendingRetryAction({ label, run: fn })
          setModalSesionOpen(true)
        } else {
          setErrorMsg(err?.message || `No se pudo completar: ${label}`)
        }
      } finally {
        setActionBusy(false)
      }
    },
    [loadDatosYTurnos]
  )

  const handleMarcarEnCurso = (turno: TurnoMisPacientes) => {
    const hasActive = Boolean(
      pacienteEnCurso &&
        (pacienteEnCurso.turnoId ||
          pacienteEnCurso.meId ||
          pacienteEnCurso.fichaId ||
          pacienteEnCurso.pacienteNombre)
    )
    if (hasActive) {
      const ok = window.confirm(
        'Ya existe un paciente en curso. ¿Deseás cerrar la atención actual y pasar a este paciente?'
      )
      if (!ok) return
    }

    runProtectedMutation('Marcar paciente en curso', async () => {
      if (hasActive) {
        await misPacientesApi.cerrarEnCurso()
      }
      await misPacientesApi.marcarEnCurso(buildActionPayload(turno, fecha))
      setInfoMsg('Paciente marcado en curso.')
    })
  }

  const handleCerrarEnCurso = () => {
    runProtectedMutation('Cerrar paciente en curso', async () => {
      await misPacientesApi.cerrarEnCurso()
      setInfoMsg('Atención en curso cerrada.')
    })
  }

  const handleMarcarAtendido = (turno: TurnoMisPacientes) => {
    runProtectedMutation('Marcar atendido', async () => {
      await misPacientesApi.marcarAtendido(buildActionPayload(turno, fecha))
      setInfoMsg('Turno marcado como atendido.')
      loadDilataciones(true)
    })
  }

  const handleMarcarNoAtendido = (turno: TurnoMisPacientes) => {
    runProtectedMutation('Marcar no atendido', async () => {
      await misPacientesApi.marcarNoAtendido(buildActionPayload(turno, fecha))
      setInfoMsg('Turno marcado como no atendido.')
    })
  }

  const handleGuardarFiltros = async () => {
    setSavingFiltros(true)
    setErrorMsg(null)
    setInfoMsg(null)
    try {
      await misPacientesApi.guardarFiltros(ocultarLibres, ocultarAtendidosNoRecep)
      setInfoMsg('Filtros guardados en Geclisa.')
    } catch (err: any) {
      if (err instanceof GeclisaSessionError) {
        markSesionInactive()
        setModalSesionOpen(true)
      } else {
        setErrorMsg(err?.message || 'No se pudieron guardar los filtros.')
      }
    } finally {
      setSavingFiltros(false)
    }
  }

  const handleCambiarPrivacidad = async (nivelId: number) => {
    setSavingPrivacidad(true)
    setErrorMsg(null)
    setInfoMsg(null)
    try {
      await misPacientesApi.actualizarPrivacidad(nivelId)
      setNivelPrivacidadId(nivelId)
      setInfoMsg('Nivel de privacidad actualizado.')
    } catch (err: any) {
      if (err instanceof GeclisaSessionError) {
        markSesionInactive()
        setModalSesionOpen(true)
      } else {
        setErrorMsg(err?.message || 'No se pudo actualizar el nivel de privacidad.')
      }
    } finally {
      setSavingPrivacidad(false)
    }
  }

  const handleAbrirHistoriaClinica = async (turno: TurnoMisPacientes): Promise<boolean> => {
    if (openingHcRef.current) return false
    const fichaId = turno.fichaId ?? turno.ficId
    if (!fichaId) {
      setErrorMsg('El turno seleccionado no tiene fichaId de Geclisa.')
      return false
    }

    const nombre = String(
      turno.pacienteNombre ||
        turno.nombreCompleto ||
        turno.apellidoNombre ||
        turno.paciente ||
        `Paciente #${fichaId}`
    )
      .replace(/\s+/g, ' ')
      .replace(/\s*,\s*/g, ', ')
      .trim()

    openingHcRef.current = true
    setOpeningHcLabel(`Abriendo Historia Clínica de ${nombre}...`)
    setActionBusy(true)
    setErrorMsg(null)
    try {
      const fichaNum = Number(fichaId)
      const meIdNum = turno.meId ? Number(turno.meId) : 0
      const turnoIdNum = turno.turnoId ?? turno.turId ?? turno.id

      const validarPromise =
        meIdNum > 0
          ? misPacientesApi.validarAperturaHc(
              meIdNum,
              turnoIdNum ? Number(turnoIdNum) : undefined
            )
          : Promise.resolve({ permitido: true as const })

      const cachedPaciente = pacientesCacheRef.current[fichaNum]
      const resolvePacientePromise = cachedPaciente
        ? Promise.resolve(cachedPaciente)
        : (async () => {
            const dni = turno.dni || turno.documento || turno.nroDoc || null
            const res = await apiFetch('/api/geclisa/pacientes/importar', {
              method: 'POST',
              headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
              body: JSON.stringify({
                ficha_id: fichaNum,
                nombre,
                dni,
                telefono: String(turno.celular || turno.telefonoFijo || '').trim() || undefined,
                obra_social:
                  String(turno.financiador || turno.obraSocial || turno.cobertura || '').trim() ||
                  null,
                plan_cobertura: String(turno.plan || '').trim() || null,
              }),
            })
            const data = await res.json()
            if (!res.ok || !data?.paciente?.id) {
              throw new Error(data?.detail || 'No se pudo vincular o crear el paciente en el CRM.')
            }
            pacientesCacheRef.current[fichaNum] = data.paciente
            return data.paciente
          })()

      const [validacion, pacienteResuelto] = await Promise.all([
        validarPromise,
        resolvePacientePromise,
      ])

      if (!validacion.permitido) {
        setErrorMsg(validacion.mensaje || 'Geclisa bloqueó la apertura de la Historia Clínica.')
        return false
      }

      setHcPaciente(pacienteResuelto)
      setHcOpen(true)
      return true
    } catch (err: any) {
      setErrorMsg(err?.message || 'No se pudo abrir la Historia Clínica del paciente.')
      return false
    } finally {
      openingHcRef.current = false
      setOpeningHcLabel(null)
      setActionBusy(false)
    }
  }

  const handleDobleClicTurno = async (turno: TurnoMisPacientes) => {
    const opened = await handleAbrirHistoriaClinica(turno)
    if (!opened) return

    const meIdNum = turno.meId ? Number(turno.meId) : 0
    if (meIdNum <= 0) {
      setInfoMsg(
        'Historia Clínica abierta. El turno no se marcó como atendido porque aún no fue recepcionado (sin meId).'
      )
      return
    }
    if (turno.atendido === true) {
      return
    }

    if (markingAtendidoRef.current) return
    markingAtendidoRef.current = true
    setActionBusy(true)
    try {
      await misPacientesApi.marcarAtendido(buildActionPayload(turno, fecha))
      setInfoMsg('Historia Clínica abierta y turno marcado como atendido en Geclisa.')
      loadTurnos(true)
      loadDilataciones(true)
    } catch (err: any) {
      if (err instanceof GeclisaSessionError) {
        markSesionInactive()
        setModalSesionOpen(true)
      } else {
        setErrorMsg(
          err?.message || 'Se abrió la Historia Clínica, pero Geclisa rechazó marcar atendido.'
        )
      }
    } finally {
      markingAtendidoRef.current = false
      setActionBusy(false)
    }
  }

  const turnosFiltrados = useMemo(() => {
    const q = searchText.trim().toLowerCase()
    return turnos.filter((t) => {
      if (ocultarAtendidosNoRecep) {
        const isAtendido = t.atendido === true
        const hasMeId = Boolean(t.meId && Number(t.meId) > 0)
        const statusStr = String(t.status || '').trim()
        const isNonPatient = statusStr === 'free' || statusStr === 'exception' || statusStr === 'feriado'
        if (isAtendido || (!isNonPatient && !hasMeId)) {
          return false
        }
      }
      if (soloSinDiagnostico) {
        const diag = String(t.diagnostico || '').trim()
        if (diag.length > 0) {
          return false
        }
      }
      if (!q) return true
      const nombre = String(
        t.pacienteNombre || t.nombreCompleto || t.apellidoNombre || t.paciente || ''
      ).toLowerCase()
      const dni = String(t.dni || t.documento || t.nroDoc || '').toLowerCase()
      const ficha = String(t.fichaId ?? t.ficId ?? '').toLowerCase()
      return nombre.includes(q) || dni.includes(q) || ficha.includes(q)
    })
  }, [turnos, searchText, ocultarAtendidosNoRecep, soloSinDiagnostico])

  const dilatacionRecords = useMemo(() => Array.from(dilatacionMap.values()), [dilatacionMap])
  const prestadoresOtrosFiltrados = useMemo(() => {
    const items = agendaOtrosCatalogo?.items || []
    return items.filter((p) => {
      if (filtroOtrosConsultorio && !p.consultorios.includes(filtroOtrosConsultorio)) return false
      if (filtroOtrosServicio && !p.servicios.includes(filtroOtrosServicio)) return false
      return true
    })
  }, [agendaOtrosCatalogo, filtroOtrosConsultorio, filtroOtrosServicio])
  const selectedPrestadorNombre = useMemo(
    () =>
      (agendaOtrosCatalogo?.items || []).find(
        (p) => p.geclisa_pre_id === Number(selectedPreId)
      )?.nombre,
    [agendaOtrosCatalogo, selectedPreId]
  )

  if (profileUnlinkedMsg && !canDilatacion && !canVerAgendaOtros) {
    return (
      <div className="mx-auto w-full max-w-2xl p-6">
        <div className="rounded-2xl border border-amber-200 bg-amber-50 p-6 space-y-3">
          <div className="flex items-center gap-2 text-amber-900 font-bold text-base">
            <AlertCircle className="h-5 w-5" />
            Perfil médico pendiente de vinculación con Geclisa
          </div>
          <p className="text-sm text-amber-800 leading-relaxed">{profileUnlinkedMsg}</p>
          <p className="text-xs text-amber-700">
            Solicitá a administración vincular tu usuario en el catálogo de prestadores (`geclisa_pre_id` y `geclisa_username`) para habilitar Mis Pacientes.
          </p>
        </div>
      </div>
    )
  }

  const handleRefreshActiveTab = () => {
    loadDilataciones(false)
    if (activeTab === 'mi_agenda' && hasPreId && !profileUnlinkedMsg) {
      loadDatosYTurnos()
    } else if (activeTab === 'agenda_otros') {
      loadAgendaOtrosCatalogo(true)
      if (selectedPreId) loadTurnosOtros()
    }
  }

  return (
    <div className="mx-auto w-full max-w-7xl space-y-4 p-4 sm:p-6">
      <MisPacientesHeader
        fecha={fecha}
        onFechaChange={setFecha}
        onHoy={() => setFecha(getTodayIso())}
        onStepDia={(delta) => setFecha((prev) => addDaysIso(prev, delta))}
        onRefresh={handleRefreshActiveTab}
        loading={activeTab === 'mi_agenda' ? loading : activeTab === 'dilatacion' ? loadingDilatacion : loadingOtros}
        sesionEstado={sesionEstado}
        onAbrirModalSesion={() => setModalSesionOpen(true)}
        nivelesPrivacidad={nivelesPrivacidad}
        nivelPrivacidadId={nivelPrivacidadId}
        onCambiarPrivacidad={handleCambiarPrivacidad}
        savingPrivacidad={savingPrivacidad}
        showGeclisaControls={hasPreId && activeTab === 'mi_agenda'}
        subtitle={
          activeTab === 'dilatacion'
            ? canDilatacion || hasPreId
              ? 'Bandeja compartida en tiempo real (Supabase)'
              : 'Vista solo lectura de pacientes en dilatación'
            : activeTab === 'agenda_otros'
              ? 'Consulta multi-médico en modo solo lectura (acciones clínicas deshabilitadas)'
              : 'Agenda ambulatoria Geclisa y acceso directo a Historia Clínica'
        }
      />

      <div className="flex min-h-[46px] w-full flex-wrap items-center gap-2 rounded-2xl border border-slate-200 bg-white p-1.5 shadow-xs">
        {hasPreId && !profileUnlinkedMsg && (
          <button
            type="button"
            onClick={() => {
              setErrorMsg(null)
              setInfoMsg(null)
              setActiveTab('mi_agenda')
            }}
            className={`inline-flex items-center gap-1.5 rounded-xl px-3.5 py-2 text-xs font-semibold transition ${
              activeTab === 'mi_agenda'
                ? 'bg-teal-700 text-white'
                : 'text-slate-600 hover:bg-slate-100'
            }`}
          >
            <Stethoscope className="h-3.5 w-3.5" />
            Mi agenda
          </button>
        )}
        <button
          type="button"
          onClick={() => {
            setErrorMsg(null)
            setInfoMsg(null)
            setActiveTab('dilatacion')
          }}
          className={`inline-flex items-center gap-1.5 rounded-xl px-3.5 py-2 text-xs font-semibold transition ${
            activeTab === 'dilatacion'
              ? 'bg-teal-700 text-white'
              : 'text-slate-600 hover:bg-slate-100'
          }`}
        >
          <Droplets className="h-3.5 w-3.5" />
          En dilatación
          {dilatacionRecords.length > 0 && (
            <span
              className={`rounded-full px-1.5 py-0.5 text-[10px] font-bold ${
                activeTab === 'dilatacion'
                  ? 'bg-white/20 text-white'
                  : 'bg-emerald-100 text-emerald-800'
              }`}
            >
              {dilatacionRecords.length}
            </span>
          )}
        </button>
        {canVerAgendaOtros && (
          <button
            type="button"
            onClick={() => {
              setErrorMsg(null)
              setInfoMsg(null)
              setActiveTab('agenda_otros')
            }}
            className={`inline-flex items-center gap-1.5 rounded-xl px-3.5 py-2 text-xs font-semibold transition ${
              activeTab === 'agenda_otros'
                ? 'bg-teal-700 text-white'
                : 'text-slate-600 hover:bg-slate-100'
            }`}
          >
            <Users className="h-3.5 w-3.5" />
            Agenda por médico
          </button>
        )}
      </div>

      {activeTab === 'mi_agenda' && hasPreId && !sesionEstado?.activa && (
        <div className="flex flex-col gap-3 rounded-2xl border border-amber-200 bg-amber-50 p-4 sm:flex-row sm:items-center sm:justify-between">
          <div className="flex items-center gap-2.5 text-sm text-amber-900">
            <KeyRound className="h-4 w-4 shrink-0" />
            <span>Iniciá sesión con tu usuario de Geclisa para ver tus pacientes del día.</span>
          </div>
          <button
            type="button"
            onClick={() => setModalSesionOpen(true)}
            className="rounded-xl bg-amber-600 px-4 py-2 text-xs font-semibold text-white hover:bg-amber-700"
          >
            Autenticar Geclisa
          </button>
        </div>
      )}

      {pendingRetryAction && sesionEstado?.activa && (
        <div className="flex flex-col gap-3 rounded-2xl border border-teal-200 bg-teal-50 p-4 sm:flex-row sm:items-center sm:justify-between">
          <span className="text-xs font-medium text-teal-900">
            Sesión Geclisa renovada. ¿Querés reintentar la acción pendiente: &quot;{pendingRetryAction.label}&quot;?
          </span>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => runProtectedMutation(pendingRetryAction.label, pendingRetryAction.run)}
              className="inline-flex items-center gap-1.5 rounded-xl bg-teal-700 px-3 py-1.5 text-xs font-semibold text-white hover:bg-teal-800"
            >
              <RefreshCw className="h-3.5 w-3.5" />
              Reintentar ahora
            </button>
            <button
              type="button"
              onClick={() => setPendingRetryAction(null)}
              className="rounded-xl border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-slate-600 hover:bg-slate-50"
            >
              Descartar
            </button>
          </div>
        </div>
      )}

      {errorMsg && (
        <div className="flex items-start justify-between gap-2 rounded-xl border border-red-200 bg-red-50 p-3 text-xs text-red-800">
          <div className="flex items-start gap-2">
            <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
            <span>{errorMsg}</span>
          </div>
          <button
            type="button"
            onClick={() => setErrorMsg(null)}
            aria-label="Cerrar mensaje de error"
            className="rounded p-0.5 text-red-600 hover:bg-red-100"
          >
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      )}

      {infoMsg && (
        <div className="flex items-center justify-between gap-2 rounded-xl border border-emerald-200 bg-emerald-50 p-3 text-xs font-medium text-emerald-800">
          <span>{infoMsg}</span>
          <button
            type="button"
            onClick={() => setInfoMsg(null)}
            aria-label="Cerrar aviso"
            className="rounded p-0.5 text-emerald-700 hover:bg-emerald-100"
          >
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      )}

      {activeTab === 'dilatacion' && (
        <BandejaDilatacion
          records={dilatacionRecords}
          loading={loadingDilatacion}
          nowMs={nowMs}
          canMutateRecord={(rec) =>
            canDilatacion || (hasPreId && rec.geclisa_pre_id === Number(profile?.geclisa_pre_id))
          }
          onChangeEstado={handleChangeDilatacionFromBandeja}
        />
      )}

      {activeTab === 'agenda_otros' && canVerAgendaOtros && (
        <div className="space-y-3">
          <div className="flex flex-wrap items-center gap-2.5 rounded-2xl border border-slate-200 bg-white p-3">
            <select
              value={filtroOtrosConsultorio}
              onChange={(e) => setFiltroOtrosConsultorio(e.target.value)}
              aria-label="Filtrar por sede o consultorio"
              className="rounded-xl border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 focus:border-teal-500 focus:outline-none"
            >
              <option value="">Todas las sedes / consultorios</option>
              {(agendaOtrosCatalogo?.consultorios || []).map((c) => (
                <option key={c} value={c}>
                  {c}
                </option>
              ))}
            </select>

            <select
              value={filtroOtrosServicio}
              onChange={(e) => setFiltroOtrosServicio(e.target.value)}
              aria-label="Filtrar por servicio"
              className="rounded-xl border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 focus:border-teal-500 focus:outline-none"
            >
              <option value="">Todos los servicios</option>
              {(agendaOtrosCatalogo?.servicios || []).map((s) => (
                <option key={s} value={s}>
                  {s}
                </option>
              ))}
            </select>

            <select
              value={selectedPreId}
              disabled={loadingAgendaOtrosCat}
              onChange={(e) => setSelectedPreId(e.target.value ? Number(e.target.value) : '')}
              aria-label="Seleccionar médico con agenda"
              className="min-w-[240px] flex-1 rounded-xl border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-slate-800 focus:border-teal-500 focus:outline-none disabled:opacity-60"
            >
              <option value="">
                {loadingAgendaOtrosCat
                  ? 'Cargando médicos con agenda...'
                  : `Seleccionar médico (${prestadoresOtrosFiltrados.length})...`}
              </option>
              {prestadoresOtrosFiltrados.map((p) => (
                <option key={p.geclisa_pre_id} value={p.geclisa_pre_id}>
                  {p.nombre}
                  {p.horarios.length > 0 ? ` (${p.horarios.join(', ')})` : ''}
                </option>
              ))}
            </select>

            <label className="inline-flex cursor-pointer items-center gap-1.5 text-xs font-medium text-slate-700">
              <input
                type="checkbox"
                checked={ocultarLibresOtros}
                onChange={(e) => setOcultarLibresOtros(e.target.checked)}
                className="h-3.5 w-3.5 rounded border-slate-300 text-teal-600 focus:ring-teal-500"
              />
              Ocultar libres
            </label>

            {(filtroOtrosConsultorio || filtroOtrosServicio) && (
              <button
                type="button"
                onClick={() => {
                  setFiltroOtrosConsultorio('')
                  setFiltroOtrosServicio('')
                }}
                className="rounded-xl border border-slate-200 bg-slate-50 px-2.5 py-1.5 text-xs font-medium text-slate-600 hover:bg-slate-100"
              >
                Limpiar filtros
              </button>
            )}

            <span className="rounded-lg bg-slate-100 px-2.5 py-1 text-[11px] font-medium text-slate-600">
              Solo lectura {agendaOtrosCatalogo?.dia ? `• ${agendaOtrosCatalogo.dia}` : ''}
            </span>
          </div>

          {!loadingAgendaOtrosCat &&
          agendaOtrosCatalogo &&
          prestadoresOtrosFiltrados.length === 0 ? (
            <div
              key="otros-no-prestadores"
              className="space-y-2 rounded-2xl border border-slate-200 bg-white py-12 text-center text-sm text-slate-500"
            >
              <p>No hay prestadores con agenda vigente para la fecha y filtros seleccionados.</p>
              <label className="inline-flex cursor-pointer items-center gap-1.5 text-xs font-medium text-slate-700">
              <input
                type="checkbox"
                checked={ocultarLibresOtros}
                onChange={(e) => setOcultarLibresOtros(e.target.checked)}
                className="h-3.5 w-3.5 rounded border-slate-300 text-teal-600 focus:ring-teal-500"
              />
              Ocultar libres
            </label>

            {(filtroOtrosConsultorio || filtroOtrosServicio) && (
                <button
                  type="button"
                  onClick={() => {
                    setFiltroOtrosConsultorio('')
                    setFiltroOtrosServicio('')
                  }}
                  className="rounded-xl border border-slate-200 bg-slate-50 px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-100"
                >
                  Limpiar filtros
                </button>
              )}
            </div>
          ) : !selectedPreId || !selectedPreIdVisible ? (
            <div
              key="otros-select-prompt"
              className="rounded-2xl border border-slate-200 bg-white py-12 text-center text-sm text-slate-500"
            >
              Seleccioná un médico para consultar su agenda del día.
            </div>
          ) : loadingOtros ? (
            <div
              key="otros-loading"
              className="flex items-center justify-center rounded-2xl border border-slate-200 bg-white py-12 text-sm text-slate-500"
            >
              <Loader2 className="mr-2 h-4 w-4 animate-spin text-teal-600" />
              Cargando agenda...
            </div>
          ) : turnosOtros.length === 0 ? (
            <div
              key="otros-empty"
              className="rounded-2xl border border-slate-200 bg-white py-12 text-center text-sm text-slate-500"
            >
              No hay turnos para este médico en la fecha seleccionada.
            </div>
          ) : (
            <div key="otros-list" className="flex w-full flex-col gap-1.5">
              {turnosOtros.map((turno, idx) => {
                const key = getTurnoKey(turno, idx)
                const dKey = buildDilatacionSlotKey(turno)
                return (
                  <TurnoMedicoRow
                    key={key}
                    turno={turno}
                    nowMs={nowMs}
                    busy={actionBusy}
                    readOnly={true}
                    dilatacion={dKey ? dilatacionMap.get(dKey) ?? null : null}
                    canMutateDilatacion={canDilatacion}
                    onChangeDilatacion={(t, estado) =>
                      handleChangeDilatacionFromTurno(
                        t,
                        estado,
                        Number(selectedPreId),
                        selectedPrestadorNombre
                      )
                    }
                    onMarcarEnCurso={() => {}}
                    onMarcarAtendido={() => {}}
                    onAbrirHistoriaClinica={() => {}}
                    onDoubleClickAbrir={() => {}}
                    onVerDetalle={setDetalleTurno}
                  />
                )
              })}
            </div>
          )}
        </div>
      )}

      {activeTab === 'mi_agenda' && hasPreId && (
        <>
          <MisPacientesFiltros
            ubicaciones={ubicaciones}
            consultorios={consultorios}
            servicios={servicios}
            ubicId={ubicId}
            consId={consId}
            servId={servId}
            onUbicChange={setUbicId}
            onConsChange={setConsId}
            onServChange={setServId}
            ocultarLibres={ocultarLibres}
            ocultarAtendidosNoRecep={ocultarAtendidosNoRecep}
            soloSinDiagnostico={soloSinDiagnostico}
            onOcultarLibresChange={setOcultarLibres}
            onOcultarAtendidosChange={setOcultarAtendidosNoRecep}
            onSoloSinDiagnosticoChange={setSoloSinDiagnostico}
            searchText={searchText}
            onSearchTextChange={setSearchText}
            onGuardarFiltros={handleGuardarFiltros}
            savingFiltros={savingFiltros}
          />

          <PacienteEnCursoBanner
            pacienteEnCurso={pacienteEnCurso}
            onCerrarEnCurso={handleCerrarEnCurso}
            onAbrirHistoriaClinica={handleAbrirHistoriaClinica}
            busy={actionBusy}
          />

          <div className="flex w-full flex-col gap-1.5">
            {loading ? (
              <div
                key="mi-agenda-loading"
                className="flex items-center justify-center rounded-2xl border border-slate-200 bg-white py-12 text-sm text-slate-500"
              >
                <Loader2 className="mr-2 h-4 w-4 animate-spin text-teal-600" />
                Cargando turnos desde Geclisa...
              </div>
            ) : turnosFiltrados.length === 0 ? (
              <div
                key="mi-agenda-empty"
                className="rounded-2xl border border-slate-200 bg-white py-12 text-center text-sm text-slate-500"
              >
                No hay turnos para la fecha y filtros seleccionados.
              </div>
            ) : (
              turnosFiltrados.map((turno, idx) => {
                const key = getTurnoKey(turno, idx)
                const dKey = buildDilatacionSlotKey(turno)
                return (
                  <TurnoMedicoRow
                    key={key}
                    turno={turno}
                    nowMs={nowMs}
                    selectedLibreKey={selectedLibreKey}
                    onSelectLibre={setSelectedLibreKey}
                    busy={actionBusy}
                    dilatacion={dKey ? dilatacionMap.get(dKey) ?? null : null}
                    canMutateDilatacion={canDilatacion || hasPreId}
                    onChangeDilatacion={(t, estado) => handleChangeDilatacionFromTurno(t, estado)}
                    onMarcarEnCurso={handleMarcarEnCurso}
                    onMarcarAtendido={handleMarcarAtendido}
                    onAbrirHistoriaClinica={handleAbrirHistoriaClinica}
                    onDoubleClickAbrir={handleDobleClicTurno}
                    onVerDetalle={setDetalleTurno}
                  />
                )
              })
            )}
          </div>
        </>
      )}

      <ModalSesionGeclisa
        isOpen={modalSesionOpen}
        onClose={() => setModalSesionOpen(false)}
        sesionEstado={sesionEstado}
        onSesionActualizada={(nuevoEstado) => {
          setSesionEstado(nuevoEstado)
          if (nuevoEstado.activa) {
            setErrorMsg(null)
          }
        }}
      />

      <ModalDetalleTurno
        turno={detalleTurno}
        onClose={() => setDetalleTurno(null)}
        onAbrirHistoriaClinica={handleAbrirHistoriaClinica}
        onMarcarNoAtendido={handleMarcarNoAtendido}
        readOnly={activeTab !== 'mi_agenda' || !hasPreId}
        canRevertNoAtendido={
          activeTab === 'mi_agenda' &&
          hasPreId &&
          Boolean(sesionEstado?.activa) &&
          Boolean(detalleTurno?.meId && Number(detalleTurno.meId) > 0) &&
          detalleTurno?.atendido === true
        }
        busy={actionBusy}
      />

      {openingHcLabel && (
        <div className="fixed inset-0 z-[80] flex items-center justify-center bg-slate-900/50 p-4 backdrop-blur-xs">
          <div className="flex w-full max-w-sm items-center gap-3 rounded-2xl border border-slate-200 bg-white p-5 shadow-xl">
            <Loader2 className="h-5 w-5 shrink-0 animate-spin text-teal-600" />
            <div>
              <p className="text-sm font-bold text-slate-900">{openingHcLabel}</p>
              <p className="text-xs text-slate-500">Validando turno y cargando expediente...</p>
            </div>
          </div>
        </div>
      )}

      {hcPaciente && (
        <ModalHistoriaClinica
          isOpen={hcOpen}
          onClose={() => {
            setHcOpen(false)
            setHcPaciente(null)
          }}
          paciente={hcPaciente}
        />
      )}
    </div>
  )
}
