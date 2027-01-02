'use client'

import React, { useState, useEffect, useRef, useCallback } from 'react'
import { 
  X, 
  Activity, 
  FileText, 
  Pill, 
  Glasses, 
  BookOpen, 
  ClipboardList, 
  FolderDown, 
  Loader2,
  MessageSquare,
  Lock,
  AlertTriangle,
  PenTool,
  Scissors
} from 'lucide-react'
import { BACKEND_URL, getAuthHeaders } from '@/lib/api'
import { supabase } from '@/lib/supabase'
import { useAuth } from '@/context/AuthContext'
import { usePermissions } from '@/context/PermissionsContext'


import HeaderPacienteFijo from './historia-clinica/HeaderPacienteFijo'
import TabEvolucion from './historia-clinica/tabs/TabEvolucion'
import TabEstudios from './historia-clinica/tabs/TabEstudios'
import TabRecetasAnteojos from './historia-clinica/tabs/TabRecetasAnteojos'
import TabRecetasMedicamentos from './historia-clinica/tabs/TabRecetasMedicamentos'
import TabIndicaciones from './historia-clinica/tabs/TabIndicaciones'
import TabPedidosEstudios from './historia-clinica/tabs/TabPedidosEstudios'
import TabConversacionHCE from './historia-clinica/tabs/TabConversacionHCE'
import TabQuirofanoHCE from './historia-clinica/tabs/TabQuirofanoHCE'
import TabGeclisaLegado from './historia-clinica/tabs/TabGeclisaLegado'
import ModalVisorPdfGeclisa, { type VisorArchivoTarget } from './historia-clinica/ModalVisorPdfGeclisa'
import { type ArchivoGeclisa, getUniqueGeclisaFiles } from './historia-clinica/studyMergeUtils'
import { listPatientStudyAnalyses } from '@/lib/clinicalStudyAnalysesApi'
import type { ClinicalStudyAnalysisSummary } from '@/types/clinicalAi'
import { buildFallbackHceConfig, cuadrosConDatosNoVacios, DEFAULT_HCE_AJUSTES_GLOBALES } from './historia-clinica/catalogos'
import { resolveCuadrosForMotivos } from './historia-clinica/hceResolver'
import ModalTicketOCR from './historia-clinica/ocr/ModalTicketOCR'
import ModalResumenWhatsApp from './historia-clinica/whatsapp/ModalResumenWhatsApp'
import ModalVideosWhatsApp from './historia-clinica/whatsapp/ModalVideosWhatsApp'
import ModalImpresionEditable from './historia-clinica/print/ModalImpresionEditable'
import { printPdfBlob } from '@/lib/printPdfBlob'
import type {
  ApplyVoiceDraftPayload,
  ApplyVoiceDraftResult,
} from './historia-clinica/AmbientVoiceReviewPanel'
import DrawerAccionesRapidas, { DrawerTab } from './historia-clinica/DrawerAccionesRapidas'
import ModalSesionGeclisa from './prescripciones/ModalSesionGeclisa'
import { prescripcionesApi, PrescripcionElectronica, SesionGeclisaEstado } from '@/lib/prescripcionesApi'
import { 
  PacienteData, 
  HistoriaClinicaOftalmo, 
  ConsultaOftalmo, 
  EstudioOftalmo, 
  RecetaAnteojos, 
  RecetaFarmacos, 
  PedidoEstudios,
  HceConfigMap,
  HceAjustesGlobales,
  CuadroKey,
  EstudiosConfigEfectiva,
  CirugiaCompletadaHce
} from './historia-clinica/types'

const generateUUID = (): string => {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return crypto.randomUUID()
  }
  return 'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g, (c) => {
    const r = (Math.random() * 16) | 0
    const v = c === 'x' ? r : (r & 0x3) | 0x8
    return v.toString(16)
  })
}

type TabTipo = 
  | 'evolucion' 
  | 'estudios' 
  | 'recetas_anteojos' 
  | 'recetas_farmacos' 
  | 'indicaciones' 
  | 'pedidos_estudios' 
  | 'quirofano'
  | 'conversacion'
  | 'geclisa'

interface ModalHistoriaClinicaProps {
  isOpen: boolean
  onClose: () => void
  initialTab?: TabTipo
  initialSubTab?: 'evoluciones' | 'indicaciones' | 'archivos'
  initialConsultaId?: string
  paciente: {
    id: string
    nombre: string
    dni?: string | null
    geclisa_ficha_id?: number | null
    nro_hc?: string | null
    telefono?: string
    email?: string | null
    fecha_nacimiento?: string | null
    sexo?: string | null
    obra_social?: string | null
    plan_cobertura?: string | null
    nro_afiliado?: string | null
    direccion?: string | null
  } | null
}

export default function ModalHistoriaClinica({
  isOpen,
  onClose,
  initialTab,
  initialSubTab,
  initialConsultaId,
  paciente
}: ModalHistoriaClinicaProps) {
  const { user } = useAuth()
  const { can, profile, loading: permissionsLoading } = usePermissions()
  const canEditFiliacion = !permissionsLoading && can('pacientes', 'editar')
  const pacienteDirtyRef = useRef<boolean>(false)
  const currentUserId = profile?.id || user?.id || null
  const currentUserPreId = profile?.geclisa_pre_id ?? null
  const currentUserName = user?.user_metadata?.nombre_completo || user?.user_metadata?.full_name || user?.email?.split('@')[0] || 'Médico en Sesión'
  const [activeTab, setActiveTab] = useState<TabTipo>(initialTab || 'evolucion')

  const [pacienteData, setPacienteData] = useState<PacienteData | null>(null)
  const [historiaData, setHistoriaData] = useState<HistoriaClinicaOftalmo | null>(null)
  const [consultas, setConsultas] = useState<ConsultaOftalmo[]>([])
  const [consultaActivaId, setConsultaActivaId] = useState<string | null>(initialConsultaId || null)

  useEffect(() => {
    if (isOpen && initialTab) {
      setActiveTab(initialTab)
    }
  }, [isOpen, initialTab, paciente?.id])

  useEffect(() => {
    if (isOpen && initialConsultaId) {
      setConsultaActivaId(initialConsultaId)
    }
  }, [isOpen, initialConsultaId])
  const [estudios, setEstudios] = useState<EstudioOftalmo[]>([])
  const [recetasAnteojos, setRecetasAnteojos] = useState<RecetaAnteojos[]>([])
  const [recetasFarmacos, setRecetasFarmacos] = useState<RecetaFarmacos[]>([])
  const [pedidosEstudios, setPedidosEstudios] = useState<PedidoEstudios[]>([])
  const [prescripciones, setPrescripciones] = useState<PrescripcionElectronica[]>([])
  const [legacyIndicaciones, setLegacyIndicaciones] = useState<any[]>([])
  const [sesionGeclisa, setSesionGeclisa] = useState<SesionGeclisaEstado | null>(null)
  const [modalSesionGeclisaOpen, setModalSesionGeclisaOpen] = useState(false)
  const [hceConfig, setHceConfig] = useState<HceConfigMap>(() => buildFallbackHceConfig())
  const [ajustesHce, setAjustesHce] = useState<HceAjustesGlobales>(DEFAULT_HCE_AJUSTES_GLOBALES)
  const [estudiosConfig, setEstudiosConfig] = useState<EstudiosConfigEfectiva | null>(null)
  const [cirugiasCompletadas, setCirugiasCompletadas] = useState<CirugiaCompletadaHce[]>([])

  const [cargando, setCargando] = useState<boolean>(true)
  const [guardando, setGuardando] = useState<boolean>(false)
  const [ultimoGuardado, setUltimoGuardado] = useState<string | null>(null)
  const [saveErrorMsg, setSaveErrorMsg] = useState<string | null>(null)
  const [geclisaWarning, setGeclisaWarning] = useState<string | null>(null)
  const updatedAtByIdRef = useRef<Record<string, string>>({})
  const [sincronizandoGeclisa, setSincronizandoGeclisa] = useState<boolean>(false)
  const [firmandoConsulta, setFirmandoConsulta] = useState<boolean>(false)
  const [actualizandoGracia, setActualizandoGracia] = useState<boolean>(false)
  const [creandoConsulta, setCreandoConsulta] = useState<boolean>(false)
  const [closeGuardOpen, setCloseGuardOpen] = useState<boolean>(false)

  const [modalOcrOpen, setModalOcrOpen] = useState(false)
  const [modalWaResumenOpen, setModalWaResumenOpen] = useState(false)
  const [modalWaVideosOpen, setModalWaVideosOpen] = useState(false)
  const [videosEspeciales, setVideosEspeciales] = useState(false)
  const [drawerOpen, setDrawerOpen] = useState(false)
  const [drawerTab, setDrawerTab] = useState<DrawerTab>('farmacos')
  const [modalImpresionOpen, setModalImpresionOpen] = useState(false)

  const [archivosGeclisa, setArchivosGeclisa] = useState<ArchivoGeclisa[]>([])
  const [cargandoArchivosGeclisa, setCargandoArchivosGeclisa] = useState(false)
  const [errorArchivosGeclisa, setErrorArchivosGeclisa] = useState('')
  const [analysesByAsId, setAnalysesByAsId] = useState<Record<number, ClinicalStudyAnalysisSummary>>({})
  const [visorArchivo, setVisorArchivo] = useState<VisorArchivoTarget | null>(null)
  const geclisaAbortRef = useRef<AbortController | null>(null)
  const analysesAbortRef = useRef<AbortController | null>(null)
  const geclisaSeqRef = useRef(0)
  const analysesSeqRef = useRef(0)

  const cargarArchivosGeclisa = useCallback(async (targetQueryId: string | number | null | undefined) => {
    geclisaAbortRef.current?.abort()
    if (!targetQueryId) {
      setArchivosGeclisa([])
      setErrorArchivosGeclisa('')
      setCargandoArchivosGeclisa(false)
      return
    }
    const seq = ++geclisaSeqRef.current
    const controller = new AbortController()
    geclisaAbortRef.current = controller
    setCargandoArchivosGeclisa(true)
    setErrorArchivosGeclisa('')
    try {
      const headers = await getAuthHeaders()
      const res = await fetch(
        `${BACKEND_URL}/api/geclisa/pacientes/${encodeURIComponent(targetQueryId)}/archivos`,
        { headers, signal: controller.signal }
      )
      if (!res.ok) {
        const errData = await res.json().catch(() => null)
        throw new Error(errData?.detail || `Error ${res.status}`)
      }
      const json = await res.json()
      if (geclisaSeqRef.current !== seq) return
      setArchivosGeclisa(Array.isArray(json?.archivos) ? json.archivos : [])
    } catch (err: any) {
      if (err?.name === 'AbortError' || geclisaSeqRef.current !== seq) return
      setErrorArchivosGeclisa(err?.message || 'No se pudo conectar con Geclisa.')
    } finally {
      if (geclisaSeqRef.current === seq) {
        setCargandoArchivosGeclisa(false)
      }
    }
  }, [])

  const cargarAnalisisPaciente = useCallback(async (targetPacienteId: string | null | undefined) => {
    analysesAbortRef.current?.abort()
    if (!targetPacienteId) {
      setAnalysesByAsId({})
      return
    }
    const seq = ++analysesSeqRef.current
    const controller = new AbortController()
    analysesAbortRef.current = controller
    try {
      const list = await listPatientStudyAnalyses(targetPacienteId, controller.signal)
      if (analysesSeqRef.current !== seq) return
      const map: Record<number, ClinicalStudyAnalysisSummary> = {}
      for (const item of list) {
        map[Number(item.geclisa_as_id)] = item
      }
      setAnalysesByAsId(map)
    } catch (err: any) {
      if (err?.name === 'AbortError') return
      // Silencioso para no bloquear la vista si falla lectura de análisis
    }
  }, [])

  const handleOpenDrawer = (tab: DrawerTab) => {
    setDrawerTab(tab)
    setDrawerOpen(true)
  }

  const saveTimeoutRef = useRef<NodeJS.Timeout | null>(null)
  const isInitialLoad = useRef<boolean>(true)

  useEffect(() => {
    if (isOpen && paciente?.id) {
      isInitialLoad.current = true
      cargarHistoriaCompleta(paciente.id)
      const qId = paciente.geclisa_ficha_id || paciente.id || paciente.dni
      void cargarArchivosGeclisa(qId)
      if (process.env.NEXT_PUBLIC_CLINICAL_AI_ENABLED === 'true') {
        void cargarAnalisisPaciente(paciente.id)
      }
    } else {
      geclisaAbortRef.current?.abort()
      analysesAbortRef.current?.abort()
      setPacienteData(null)
      setHistoriaData(null)
      setConsultas([])
      setConsultaActivaId(null)
      setEstudios([])
      setArchivosGeclisa([])
      setErrorArchivosGeclisa('')
      setCargandoArchivosGeclisa(false)
      setAnalysesByAsId({})
      setVisorArchivo(null)
      setRecetasAnteojos([])
      setRecetasFarmacos([])
      setPedidosEstudios([])
      setCirugiasCompletadas([])
      setActiveTab('evolucion')
      setUltimoGuardado(null)
    }
    return () => {
      geclisaAbortRef.current?.abort()
      analysesAbortRef.current?.abort()
    }
  }, [isOpen, paciente?.id, paciente?.geclisa_ficha_id, paciente?.dni, cargarArchivosGeclisa, cargarAnalisisPaciente])

  const cargarHistoriaCompleta = async (pacienteId: string) => {
    setCargando(true)
    try {
      let data: any = null
      try {
        const res = await fetch(`${BACKEND_URL}/api/oftalmo/historia/${pacienteId}`, {
          headers: await getAuthHeaders()
        })
        if (res.ok) {
          data = await res.json()
        }
      } catch (backendErr) {
        console.warn('Backend API no disponible temporalmente, consultando Supabase:', backendErr)
      }

      try {
        const authH = await getAuthHeaders()
        const [cfgRes, estCfgRes] = await Promise.all([
          fetch(`${BACKEND_URL}/api/oftalmo/config`, { headers: authH }),
          fetch(`${BACKEND_URL}/api/oftalmo/estudios-config/efectivos`, { headers: authH })
        ])
        if (cfgRes.ok) {
          const cfgData = await cfgRes.json()
          if (cfgData?.catalogos) {
            setHceConfig({ ...buildFallbackHceConfig(), ...cfgData.catalogos })
          }
          if (cfgData?.ajustes_hce) {
            setAjustesHce({
              hce_cuadros_base: cfgData.ajustes_hce.hce_cuadros_base || DEFAULT_HCE_AJUSTES_GLOBALES.hce_cuadros_base,
              hce_motivo_categorias: cfgData.ajustes_hce.hce_motivo_categorias || DEFAULT_HCE_AJUSTES_GLOBALES.hce_motivo_categorias,
              hce_cascada_clinica: cfgData.ajustes_hce.hce_cascada_clinica || DEFAULT_HCE_AJUSTES_GLOBALES.hce_cascada_clinica
            })
          }
        }
        if (estCfgRes.ok) {
          const estCfgData = await estCfgRes.json()
          if (estCfgData?.success) {
            setEstudiosConfig({
              estudios_maestro: estCfgData.estudios_maestro || [],
              packs_efectivos: estCfgData.packs_efectivos || [],
              origen_packs: estCfgData.origen_packs
            })
          }
        }
      } catch {
        // fallback silencioso a buildFallbackHceConfig()
      }

      if (!data) {
        // Fallback directo a Supabase
        const [pRes, hRes, cRes, enmRes, eRes, raRes, rfRes, peRes] = await Promise.all([
          supabase.from('pacientes').select('*').eq('id', pacienteId).maybeSingle(),
          (supabase as any).from('historias_clinicas_oftalmo').select('*').eq('paciente_id', pacienteId).maybeSingle(),
          (supabase as any).from('consultas_oftalmo').select('*').eq('paciente_id', pacienteId).order('fecha', { ascending: false }),
          (supabase as any).from('consultas_oftalmo_enmiendas').select('*').eq('paciente_id', pacienteId).order('created_at', { ascending: true }),
          (supabase as any).from('estudios_oftalmo').select('*').eq('paciente_id', pacienteId).order('fecha', { ascending: false }),
          (supabase as any).from('recetas_anteojos_oftalmo').select('*').eq('paciente_id', pacienteId).order('fecha', { ascending: false }),
          (supabase as any).from('recetas_farmacos_oftalmo').select('*').eq('paciente_id', pacienteId).order('fecha', { ascending: false }),
          (supabase as any).from('pedidos_estudios_oftalmo').select('*').eq('paciente_id', pacienteId).order('fecha', { ascending: false }).order('created_at', { ascending: false })
        ])

        const enmiendasPorConsulta: Record<string, any[]> = {}
        for (const enm of (enmRes?.data || [])) {
          if (!enmiendasPorConsulta[enm.consulta_id]) {
            enmiendasPorConsulta[enm.consulta_id] = []
          }
          enmiendasPorConsulta[enm.consulta_id].push(enm)
        }

        const consultasConEnmiendas = (cRes.data || []).map((c: any) => ({
          ...c,
          enmiendas: enmiendasPorConsulta[c.id] || c.enmiendas || []
        }))

        data = {
          paciente: pRes.data || null,
          historia: hRes.data || null,
          consultas: consultasConEnmiendas,
          estudios: eRes.data || [],
          recetas_anteojos: raRes.data || [],
          recetas_farmacos: rfRes.data || [],
          pedidos_estudios: peRes.data || []
        }
      }

      const p: PacienteData = {
        id: data.paciente?.id || pacienteId,

        nombre: data.paciente?.nombre || paciente?.nombre || '',
        dni: data.paciente?.dni || paciente?.dni || '',
        geclisa_ficha_id: data.paciente?.geclisa_ficha_id || paciente?.geclisa_ficha_id,
        nro_hc: data.paciente?.nro_hc || paciente?.nro_hc || '',
        telefono: data.paciente?.telefono || paciente?.telefono || '',
        email: data.paciente ? (data.paciente.email ?? '') : (paciente?.email ?? ''),
        fecha_nacimiento: data.paciente?.fecha_nacimiento || paciente?.fecha_nacimiento || '',
        sexo: data.paciente?.sexo || paciente?.sexo || '',
        obra_social: data.paciente?.obra_social || paciente?.obra_social || '',
        plan_cobertura: data.paciente?.plan_cobertura || paciente?.plan_cobertura || '',
        nro_afiliado: data.paciente?.nro_afiliado || (paciente as any)?.nro_afiliado || '',
        direccion: data.paciente?.direccion || paciente?.direccion || ''
      }
      pacienteDirtyRef.current = false
      setPacienteData(p)

      const h: HistoriaClinicaOftalmo = data.historia || {
        paciente_id: pacienteId,
        antecedentes_oculares: [],
        antecedentes_generales: [],
        medicacion_habitual: [],
        medicacion_otra: '',
        alergias: ''
      }
      setHistoriaData(h)

      const consList: ConsultaOftalmo[] = data.consultas || []
      setConsultas(consList)
      if (initialConsultaId && consList.some(c => c.id === initialConsultaId)) {
        setConsultaActivaId(initialConsultaId)
      } else if (consList.length > 0) {
        setConsultaActivaId(consList[0].id)
      } else {
        setConsultaActivaId(null)
      }

      setEstudios(data.estudios || [])
      setRecetasAnteojos(data.recetas_anteojos || [])
      setRecetasFarmacos(data.recetas_farmacos || [])
      setPedidosEstudios(data.pedidos_estudios || [])
      setPrescripciones(data.prescripciones_electronicas || [])
      try {
        const pRes = await prescripcionesApi.listar({ paciente_id: pacienteId, include_legacy: true })
        setPrescripciones(pRes.prescripciones || [])
        setLegacyIndicaciones(pRes.legacy_indicaciones || [])
      } catch {
        // fallback silencioso si rol no tiene prescripciones:ver
      }
      try {
        const sEst = await prescripcionesApi.getSesionEstado()
        setSesionGeclisa(sEst)
      } catch {
        setSesionGeclisa(null)
      }
      try {
        const qRes = await fetch(`${BACKEND_URL}/api/oftalmo/pacientes/${pacienteId}/quirofano`, {
          headers: await getAuthHeaders()
        })
        if (qRes.ok) {
          const qData = await qRes.json()
          setCirugiasCompletadas(qData?.cirugias_completadas || [])
        } else {
          setCirugiasCompletadas([])
        }
      } catch {
        setCirugiasCompletadas([])
      }

      setUltimoGuardado(new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }))
    } catch (err: any) {
      console.error('Error cargando historia oftalmologica:', err)
    } finally {
      setCargando(false)
      setTimeout(() => {
        isInitialLoad.current = false
      }, 500)
    }
  }

  const isConsultaBloqueadaDefinitiva = (c?: ConsultaOftalmo): boolean => {
    if (!c) return false
    if (c.estado_legal === 'AMENDED') return true
    if (c.estado_legal === 'SIGNED') {
      if (c.grace_until && new Date() < new Date(c.grace_until)) return false
      return true
    }
    return false
  }

  const triggerAutoSave = useCallback((
    newPaciente: PacienteData,
    newHistoria: HistoriaClinicaOftalmo,
    currentConsulta?: ConsultaOftalmo
  ) => {
    if (isInitialLoad.current || !paciente?.id) return

    if (saveTimeoutRef.current) {
      clearTimeout(saveTimeoutRef.current)
    }

    setGuardando(true)
    saveTimeoutRef.current = setTimeout(async () => {
      try {
        let guardadoBackend = false
        let blockedByGrace = false
        const isConsultaInmutable = isConsultaBloqueadaDefinitiva(currentConsulta)
        try {
          const authHeaders = await getAuthHeaders()
          const sentPaciente = Boolean(canEditFiliacion && pacienteDirtyRef.current && newPaciente)
          const bodyAntecedentes: Record<string, any> = {
            ...newHistoria,
            historia: newHistoria,
            ...(sentPaciente ? { paciente: newPaciente } : {}),
          }
          const resAntecedentes = await fetch(`${BACKEND_URL}/api/oftalmo/${paciente.id}/antecedentes`, {
            method: 'PUT',
            headers: authHeaders,
            body: JSON.stringify(bodyAntecedentes)
          })

          let consOk = true
          let saveErrDetail: string | null = null
          if (!resAntecedentes.ok) {
            const errAnt = await resAntecedentes.json().catch(() => ({}))
            saveErrDetail = errAnt?.detail || errAnt?.error || `Error guardando antecedentes (HTTP ${resAntecedentes.status})`
          } else if (sentPaciente) {
            pacienteDirtyRef.current = false
          }
          if (currentConsulta && !isConsultaInmutable) {
            const knownUpdatedAt = updatedAtByIdRef.current[currentConsulta.id] || currentConsulta.updated_at
            const payloadConsulta = knownUpdatedAt
              ? { ...currentConsulta, expected_updated_at: knownUpdatedAt }
              : currentConsulta
            const resCons = await fetch(`${BACKEND_URL}/api/oftalmo/${paciente.id}/consultas`, {
              method: 'POST',
              headers: authHeaders,
              body: JSON.stringify(payloadConsulta)
            })
            consOk = resCons.ok
            if (resCons.status === 403) {
              blockedByGrace = true
              consOk = true
            }
            if (resCons.ok) {
              const raw = await resCons.json()
              const saved = raw?.consulta || raw
              if (saved?.id) {
                if (saved.updated_at) {
                  updatedAtByIdRef.current[saved.id] = saved.updated_at
                }
                setConsultas(prev => prev.map(c =>
                  c.id === currentConsulta.id
                    ? { ...c, id: saved.id, ...(saved.updated_at ? { updated_at: saved.updated_at } : {}) }
                    : c
                ))
                if (saved.id !== currentConsulta.id) {
                  setConsultaActivaId(prev => prev === currentConsulta.id ? saved.id : prev)
                }
              }
            } else if (resCons.status !== 403) {
              const errCons = await resCons.json().catch(() => ({}))
              saveErrDetail = errCons?.detail || errCons?.error || `Error guardando evolución (HTTP ${resCons.status})`
            }
          }
          if (resAntecedentes.ok && consOk) {
            guardadoBackend = true
            setSaveErrorMsg(null)
            setUltimoGuardado(new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }))
          } else {
            setSaveErrorMsg(saveErrDetail || 'No se pudieron guardar los cambios en el servidor.')
          }
        } catch (backendSaveErr: any) {
          console.error('Error en auto-guardado contra backend:', backendSaveErr)
          setSaveErrorMsg(backendSaveErr?.message || 'Error de conexión al guardar la evolución.')
        }
      } catch (err: any) {
        console.error('Error en auto-guardado:', err)
        setSaveErrorMsg(err?.message || 'Error inesperado al guardar la evolución.')
      } finally {
        setGuardando(false)
      }
    }, 450)
  }, [paciente?.id, canEditFiliacion])


  const handleUpdatePaciente = (fields: Partial<PacienteData>) => {
    if (!canEditFiliacion || !pacienteData) return
    pacienteDirtyRef.current = true
    const updated = { ...pacienteData, ...fields }
    setPacienteData(updated)
    if (historiaData) {
      const activeCons = consultas.find(c => c.id === consultaActivaId)
      triggerAutoSave(updated, historiaData, activeCons)
    }
  }

  const handleUpdateHistoria = (fields: Partial<HistoriaClinicaOftalmo>) => {
    if (!historiaData || !pacienteData) return
    const updated = { ...historiaData, ...fields }
    setHistoriaData(updated)
    const activeCons = consultas.find(c => c.id === consultaActivaId)
    triggerAutoSave(pacienteData, updated, activeCons)
  }

  const handleUpdateConsultaActiva = (
    fieldsOrUpdater: Partial<ConsultaOftalmo> | ((prev: ConsultaOftalmo) => Partial<ConsultaOftalmo>)
  ) => {
    if (!consultaActivaId) return
    const currentActive = consultas.find(c => c.id === consultaActivaId)
    if (isConsultaBloqueadaDefinitiva(currentActive)) {
      return
    }
    setConsultas(prev => prev.map(c => {
      if (c.id === consultaActivaId) {
        if (isConsultaBloqueadaDefinitiva(c)) {
          return c
        }
        const patch = typeof fieldsOrUpdater === 'function' ? fieldsOrUpdater(c) : fieldsOrUpdater
        const updated = { ...c, ...patch }
        if (pacienteData && historiaData) {
          triggerAutoSave(pacienteData, historiaData, updated)
        }
        return updated
      }
      return c
    }))
  }

  const borradorActivo = consultas.find(
    c => c.estado_legal !== 'SIGNED' && c.estado_legal !== 'AMENDED'
  ) || null

  const isBorradorVacio = (c: ConsultaOftalmo) => {
    const tieneMotivo = (c.motivos_consulta?.length || 0) > 0 || !!(c.motivo_consulta || '').trim()
    const tieneObs = !!(c.observaciones_consulta || '').trim()
    const conDatos = cuadrosConDatosNoVacios(c).filter(k => k !== 'motivo_observaciones')
    return !tieneMotivo && !tieneObs && conDatos.length === 0
  }

  const handleAttemptClose = async () => {
    if (!borradorActivo) {
      onClose()
      return
    }
    if (isBorradorVacio(borradorActivo)) {
      if (saveTimeoutRef.current) {
        clearTimeout(saveTimeoutRef.current)
        saveTimeoutRef.current = null
      }
      await handleEliminarConsulta(borradorActivo.id)
      onClose()
      return
    }
    setCloseGuardOpen(true)
  }

  const handleNuevaConsulta = async (tipo: 'consulta' | 'postop') => {
    if (!paciente?.id || creandoConsulta) return
    const existingDraft = consultas.find(
      c => c.estado_legal !== 'SIGNED' && c.estado_legal !== 'AMENDED'
    )
    if (existingDraft) {
      setConsultaActivaId(existingDraft.id)
      alert('Ya existe una evolución en borrador pendiente de firma. Completala y firmala antes de crear otra.')
      return
    }
    setCreandoConsulta(true)
    const hoy = new Date().toISOString().slice(0, 10)
    const isPostop = tipo === 'postop'
    const motivoDefault = isPostop ? 'Control postoperatorio' : ''
    const resolvedInit = resolveCuadrosForMotivos(
      isPostop ? [motivoDefault] : [],
      hceConfig,
      ajustesHce
    )
    const cuadrosInit: CuadroKey[] = isPostop
      ? (resolvedInit.cuadros.length > 1
          ? resolvedInit.cuadros
          : [
              'motivo_observaciones', 'datos_cirugia_postop', 'agudeza_visual', 'refraccion',
              'queratometria', 'presion_intraocular', 'biomicroscopia', 'fondo_ojo',
              'complicaciones_postop', 'satisfaccion_postop'
            ])
      : ['motivo_observaciones']
    const baseConsulta: Partial<ConsultaOftalmo> = {
      tipo,
      fecha: hoy,
      motivo_consulta: motivoDefault,
      motivos_consulta: isPostop ? [motivoDefault] : [],
      cuadros_activos: cuadrosInit,
      agudeza_visual: { od: {}, oi: {}, ao: {} },
      refraccion: { od: {}, oi: {} },
      queratometria: { od: {}, oi: {} },
      presion_intraocular: { od: {}, oi: {} },
      superficie_ocular: { modo: 'ao', od: {}, oi: {} },
      biomicroscopia: { modo: 'ao', od: '', oi: '' },
      fondo_ojo: { modo: 'ao', od: '', oi: '' },
      conducta: { modo_plan: 'ao', explico: [], valores_pasar: [] },
      datos_postop: tipo === 'postop' ? (
        cirugiasCompletadas.length > 0
          ? {
              fecha_cx: cirugiasCompletadas[0].fecha_cx || '',
              ojo: (cirugiasCompletadas[0].ojo as 'OD' | 'OI' | 'AO') || 'OD',
              cx_realizada: cirugiasCompletadas[0].cx_realizada || '',
              complicaciones: []
            }
          : {
              fecha_cx: hoy,
              ojo: 'OD',
              cx_realizada: 'Facoemulsificacion + LIO',
              complicaciones: []
            }
      ) : undefined
    }

    try {
      const res = await fetch(`${BACKEND_URL}/api/oftalmo/${paciente.id}/consultas`, {
        method: 'POST',
        headers: await getAuthHeaders(),
        body: JSON.stringify(baseConsulta)
      })
      const raw = await res.json().catch(() => ({}))
      if (res.ok) {
        const saved = raw?.consulta || raw
        if (saved?.id) {
          setConsultas(prev => [saved, ...prev])
          setConsultaActivaId(saved.id)
        }
      } else {
        alert(raw?.detail || raw?.error || 'No se pudo iniciar la nueva evolución.')
      }
    } catch (err) {
      console.error('Error creando consulta:', err)
    } finally {
      setCreandoConsulta(false)
    }
  }

  const handleEliminarConsulta = async (consultaId: string) => {
    try {
      const res = await fetch(`${BACKEND_URL}/api/oftalmo/consultas/${consultaId}`, {
        method: 'DELETE',
        headers: await getAuthHeaders()
      })
      if (!res.ok) {
        const errData = await res.json().catch(() => ({}))
        alert(errData?.detail || 'No se pudo eliminar el borrador de consulta.')
        return
      }
      const filtered = consultas.filter(c => c.id !== consultaId)
      setConsultas(filtered)
      if (consultaActivaId === consultaId) {
        setConsultaActivaId(filtered.length > 0 ? filtered[0].id : null)
      }
    } catch (err) {
      console.error('Error eliminando consulta:', err)
      alert('Error de red al intentar eliminar el borrador de consulta.')
    }
  }

  const ensureConsultaSaved = async (
    activeCons: ConsultaOftalmo,
    authHeaders: HeadersInit
  ): Promise<{ ok: boolean; id: string; error?: string }> => {
    if (!paciente?.id) {
      return { ok: false, id: activeCons.id, error: 'Paciente no identificado.' }
    }
    try {
      const saveRes = await fetch(`${BACKEND_URL}/api/oftalmo/${paciente.id}/consultas`, {
        method: 'POST',
        headers: authHeaders,
        body: JSON.stringify(activeCons)
      })
      const raw = await saveRes.json().catch(() => ({}))
      if (!saveRes.ok) {
        const errDetail = raw?.detail || raw?.error || `HTTP ${saveRes.status}`
        return { ok: false, id: activeCons.id, error: errDetail }
      }
      const saved = raw?.consulta || raw
      const resolvedId = saved?.id || activeCons.id
      if (saved?.id) {
        setConsultas(prev => prev.map(c => c.id === activeCons.id ? { ...c, ...saved, id: resolvedId } : c))
        if (resolvedId !== activeCons.id) {
          setConsultaActivaId(resolvedId)
        }
      }
      return { ok: true, id: resolvedId }
    } catch (e: any) {
      return { ok: false, id: activeCons.id, error: e?.message || 'Error de red al guardar la evolución.' }
    }
  }

  const handleSincronizarGeclisa = async (consultaId: string) => {
    if (saveTimeoutRef.current) {
      clearTimeout(saveTimeoutRef.current)
      saveTimeoutRef.current = null
    }
    setSincronizandoGeclisa(true)
    try {
      const authHeaders = await getAuthHeaders()
      // 1. Asegurar que la consulta activa esté guardada en el backend antes de sincronizar (solo si no está firmada/enmendada)
      const activeCons = consultas.find(c => c.id === consultaId)
      let targetId = consultaId
      const isSignedOrAmended = activeCons?.estado_legal === 'SIGNED' || activeCons?.estado_legal === 'AMENDED'
      if (activeCons && paciente?.id && !isSignedOrAmended) {
        const saveCheck = await ensureConsultaSaved(activeCons, authHeaders)
        if (!saveCheck.ok) {
          alert(`No se pudo guardar la evolución antes de sincronizar: ${saveCheck.error}`)
          return
        }
        targetId = saveCheck.id
      }

      // 2. Ejecutar la sincronización con Geclisa
      const res = await fetch(`${BACKEND_URL}/api/oftalmo/consultas/${targetId}/sincronizar-geclisa`, {
        method: 'POST',
        headers: authHeaders
      })
      const data = await res.json()

      if (res.ok && data.success) {
        const assignedHcId = data.geclisa_hc_id || data.hc_id
        setConsultas(prev => prev.map(c => {
          if (c.id === targetId || c.id === consultaId) {
            return {
              ...c,
              geclisa_sincronizado_en: new Date().toISOString(),
              sincronizado_geclisa_at: new Date().toISOString(),
              geclisa_hc_id: assignedHcId
            }
          }
          return c
        }))
        if (data.duplicado_en_geclisa || data.warning) {
          const warnText = data.warning || `Evolución creada (#${assignedHcId}), revise posible duplicado (#${data.old_geclisa_hc_id || 'previo'}) en Geclisa.`
          setGeclisaWarning(warnText)
          alert(`Atención: ${warnText}`)
        } else {
          setGeclisaWarning(null)
          alert(data.mensaje || `Evolución inyectada en la Historia Clínica nativa de Geclisa con éxito (hcId: ${assignedHcId}).`)
        }
      } else {
        const errMsg = data.detail || data.error || data.motivo || 'Fallo desconocido al sincronizar con Geclisa'
        alert(`Error al sincronizar con Geclisa: ${errMsg}`)
      }
    } catch (err: any) {
      alert(`Error al conectar con el servidor: ${err.message}`)
    } finally {
      setSincronizandoGeclisa(false)
    }
  }

  const handleFirmarConsulta = async (consultaId: string): Promise<boolean> => {
    const preCheck = consultas.find(c => c.id === consultaId)
    const tieneMotivo = (preCheck?.motivos_consulta?.length || 0) > 0 || !!(preCheck?.motivo_consulta || '').trim()
    if (!tieneMotivo) {
      alert('Seleccioná al menos un motivo de consulta antes de firmar la evolución.')
      return false
    }
    if (saveTimeoutRef.current) {
      clearTimeout(saveTimeoutRef.current)
      saveTimeoutRef.current = null
    }
    setFirmandoConsulta(true)
    try {
      const authHeaders = await getAuthHeaders()
      // 1. Guardar primero si es borrador y validar que se haya persistido en la BD
      const activeCons = consultas.find(c => c.id === consultaId)
      let targetId = consultaId
      if (activeCons && paciente?.id && activeCons.estado_legal !== 'SIGNED' && activeCons.estado_legal !== 'AMENDED') {
        const saveCheck = await ensureConsultaSaved(activeCons, authHeaders)
        if (!saveCheck.ok) {
          alert(`No se pudo guardar el borrador antes de firmar: ${saveCheck.error}`)
          return false
        }
        targetId = saveCheck.id
      }

      // 2. Ejecutar firmado electrónico e inyección unificada en Geclisa
      const signRes = await fetch(`${BACKEND_URL}/api/oftalmo/consultas/${targetId}/firmar`, {
        method: 'POST',
        headers: authHeaders,
        body: JSON.stringify({
          profesional: {
            nombre: activeCons?.profesional_nombre,
            matricula: activeCons?.profesional_matricula
          }
        })
      })
      const signData = await signRes.json()
      if (signRes.ok && signData.success) {
        const signedCons = signData.consulta
        const geclisaSync = signData.geclisa_sync
        setConsultas(prev => prev.map(c => (c.id === targetId || c.id === consultaId) ? { ...c, ...signedCons, estado_legal: 'SIGNED' } : c))
        const syncSuffix = geclisaSync?.success
          ? `\nInyectada en Geclisa (hcId #${geclisaSync.geclisa_hc_id || 'OK'}).`
          : (geclisaSync?.error || geclisaSync?.motivo)
          ? `\nGeclisa pendiente: ${geclisaSync.error || geclisaSync.motivo} (podés reintentar con "Reintentar Geclisa").`
          : ''
        alert(`Consulta médica firmada y cerrada exitosamente.${syncSuffix}`)
        return true
      } else {
        const errDetail = signData.detail || signData.error || 'No se pudo firmar la consulta.'
        alert(`Error al firmar consulta: ${errDetail}`)
        return false
      }
    } catch (err: any) {
      console.error('Error al firmar consulta:', err)
      alert(`Error al conectar con el servidor: ${err.message}`)
      return false
    } finally {
      setFirmandoConsulta(false)
    }
  }

  const handleActualizarGracia = async (consultaId: string) => {
    if (saveTimeoutRef.current) {
      clearTimeout(saveTimeoutRef.current)
      saveTimeoutRef.current = null
    }
    const activeCons = consultas.find(c => c.id === consultaId)
    if (!activeCons || !paciente?.id) return
    if (isConsultaBloqueadaDefinitiva(activeCons)) {
      alert('La ventana de edición expiró. Usá "+ Adenda / Salvado" para registrar una modificación legal.')
      return
    }
    setActualizandoGracia(true)
    try {
      const authHeaders = await getAuthHeaders()
      const saveCheck = await ensureConsultaSaved(activeCons, authHeaders)
      if (!saveCheck.ok) {
        alert(`No se pudo actualizar la evolución: ${saveCheck.error}`)
        return
      }
      const targetId = saveCheck.id
      const res = await fetch(`${BACKEND_URL}/api/oftalmo/consultas/${targetId}/sincronizar-geclisa`, {
        method: 'POST',
        headers: authHeaders
      })
      const data = await res.json().catch(() => ({}))
      if (res.ok && data.success) {
        const assignedHcId = data.geclisa_hc_id || data.hc_id
        setConsultas(prev => prev.map(c =>
          (c.id === targetId || c.id === consultaId)
            ? {
                ...c,
                geclisa_sincronizado_en: new Date().toISOString(),
                sincronizado_geclisa_at: new Date().toISOString(),
                geclisa_hc_id: assignedHcId || c.geclisa_hc_id
              }
            : c
        ))
        if (data.duplicado_en_geclisa || data.warning) {
          const warnText = data.warning || `Evolución creada (#${assignedHcId}), revise posible duplicado (#${data.old_geclisa_hc_id || 'previo'}) en Geclisa.`
          setGeclisaWarning(warnText)
          alert(`Atención: ${warnText}`)
        } else {
          setGeclisaWarning(null)
          alert(data.mensaje || 'Evolución actualizada y sincronizada en Geclisa con éxito.')
        }
      } else {
        const errMsg = data.detail || data.error || data.motivo || 'Error al sincronizar con Geclisa'
        alert(`Evolución guardada en el CRM, pero falló la inyección en Geclisa: ${errMsg}`)
      }
    } catch (err: any) {
      alert(`Error al actualizar evolución: ${err.message}`)
    } finally {
      setActualizandoGracia(false)
    }
  }

  const handleAgregarEnmienda = async (consultaId: string, motivo: string, texto: string): Promise<boolean> => {
    try {
      const authHeaders = await getAuthHeaders()
      const res = await fetch(`${BACKEND_URL}/api/oftalmo/consultas/${consultaId}/enmiendas`, {
        method: 'POST',
        headers: authHeaders,
        body: JSON.stringify({ motivo_enmienda: motivo, texto_adenda: texto })
      })
      const data = await res.json()
      if (res.ok && data.success) {
        const newEnm = data.enmienda
        setConsultas(prev => prev.map(c => {
          if (c.id === consultaId) {
            const currentEnms = c.enmiendas || []
            return {
              ...c,
              estado_legal: 'AMENDED',
              enmiendas: [...currentEnms, newEnm]
            }
          }
          return c
        }))
        alert('Adenda legal registrada con éxito según Ley 26.529 Art. 15.')
        return true
      } else {
        alert(data.detail || data.error || 'No se pudo registrar la adenda.')
        return false
      }
    } catch (err: any) {
      console.error('Error al agregar enmienda:', err)
      alert(err.message || 'Error al agregar enmienda')
      return false
    }
  }

  const handleAddEstudio = async (estudioData: Omit<EstudioOftalmo, 'id' | 'paciente_id'>) => {
    if (!paciente?.id) return
    let saved: EstudioOftalmo | null = null
    try {
      const res = await fetch(`${BACKEND_URL}/api/oftalmo/${paciente.id}/estudios`, {
        method: 'POST',
        headers: await getAuthHeaders(),
        body: JSON.stringify(estudioData)
      })
      if (res.ok) {
        const raw = await res.json()
        saved = raw?.estudio || raw
      }
    } catch (e) {
      console.warn('Backend no disponible para estudio, guardando en Supabase')
    }

    if (!saved) {
      const { data, error } = await (supabase as any)
        .from('estudios_oftalmo')
        .insert({ ...estudioData, paciente_id: paciente.id })
        .select()
        .single()
      if (!error && data) saved = data as EstudioOftalmo
    }

    if (saved) {
      setEstudios(prev => [saved!, ...prev])
    }
  }

  const handleDeleteEstudio = async (id: string) => {
    try {
      await fetch(`${BACKEND_URL}/api/oftalmo/estudios/${id}`, {
        method: 'DELETE',
        headers: await getAuthHeaders()
      })
    } catch (e) {
      // ignore
    }
    await (supabase as any).from('estudios_oftalmo').delete().eq('id', id)
    setEstudios(prev => prev.filter(e => e.id !== id))
  }

  const handleAddRecetaAnteojos = async (recetaData: Omit<RecetaAnteojos, 'id' | 'paciente_id'>) => {
    if (!paciente?.id) return
    let saved: RecetaAnteojos | null = null
    const payload = {
      ...recetaData,
      paciente_id: paciente.id,
      fecha: recetaData.fecha || new Date().toISOString().slice(0, 10),
    }

    try {
      const authHeaders = await getAuthHeaders({ 'Content-Type': 'application/json' })
      const res = await fetch(`${BACKEND_URL}/api/oftalmo/${paciente.id}/recetas-anteojos`, {
        method: 'POST',
        headers: authHeaders,
        body: JSON.stringify(payload)
      })
      if (res.ok) {
        const data = await res.json()
        saved = data.receta || data
      }
    } catch (e) {
      console.warn('Backend no disponible para receta anteojos, guardando en Supabase:', e)
    }

    if (!saved || !saved.id) {
      const od = recetaData.lejos?.od || {}
      const oi = recetaData.lejos?.oi || {}
      const cercaOd = recetaData.cerca?.od || {}
      const cercaOi = recetaData.cerca?.oi || {}
      const dbPayload = {
        paciente_id: paciente.id,
        fecha: payload.fecha,
        tipo_lente: recetaData.tipo_cristal || (recetaData as any).tipo_lente || '',
        tipo_cristal: recetaData.tipo_cristal || '',
        od_esfera: od.esf || '',
        od_cilindro: od.cil || '',
        od_eje: od.eje || '',
        od_adicion: cercaOd.esf || '',
        oi_esfera: oi.esf || '',
        oi_cilindro: oi.cil || '',
        oi_eje: oi.eje || '',
        oi_adicion: cercaOi.esf || '',
        dnp: od.dnp || '',
        indicaciones_optico: recetaData.observaciones || (recetaData as any).indicaciones_optico || '',
        observaciones: recetaData.observaciones || '',
        lejos: recetaData.lejos,
        cerca: recetaData.cerca
      }
      const { data, error } = await (supabase as any)
        .from('recetas_anteojos_oftalmo')
        .insert(dbPayload)
        .select()
        .single()
      if (!error && data) {
        saved = { ...data, ...recetaData } as RecetaAnteojos
      } else if (error) {
        console.error('Error insertando receta anteojos en Supabase:', error)
      }
    }

    if (saved) {
      const recetaCompleta: RecetaAnteojos = {
        ...saved,
        lejos: saved.lejos || recetaData.lejos,
        cerca: saved.cerca || recetaData.cerca,
        tipo_cristal: saved.tipo_cristal || recetaData.tipo_cristal,
        observaciones: saved.observaciones || recetaData.observaciones
      }
      setRecetasAnteojos(prev => [recetaCompleta, ...prev])
      if ((recetaCompleta as any).prescripcion_id) {
        void prescripcionesApi.abrirPdf((recetaCompleta as any).prescripcion_id).catch(() => {})
      }
    } else {
      alert('No se pudo guardar la receta de anteojos. Verifique la conexión.')
    }
  }

  const handleDeleteRecetaAnteojos = async (id: string) => {
    try {
      await fetch(`${BACKEND_URL}/api/oftalmo/recetas-anteojos/${id}`, {
        method: 'DELETE',
        headers: await getAuthHeaders()
      })
    } catch (e) {
      // ignore
    }
    await (supabase as any).from('recetas_anteojos_oftalmo').delete().eq('id', id)
    setRecetasAnteojos(prev => prev.filter(r => r.id !== id))
  }

  const handleAddRecetaFarmacos = async (recetaData: Omit<RecetaFarmacos, 'id' | 'paciente_id'>) => {
    if (!paciente?.id) return
    let saved: RecetaFarmacos | null = null
    const payload = {
      ...recetaData,
      paciente_id: paciente.id,
      fecha: recetaData.fecha || new Date().toISOString().slice(0, 10),
      items: recetaData.items || [],
      diagnostico: recetaData.diagnostico || '',
      indicaciones_generales: recetaData.indicaciones_generales || ''
    }

    try {
      const authHeaders = await getAuthHeaders({ 'Content-Type': 'application/json' })
      const res = await fetch(`${BACKEND_URL}/api/oftalmo/${paciente.id}/recetas-farmacos`, {
        method: 'POST',
        headers: authHeaders,
        body: JSON.stringify(payload)
      })
      if (res.ok) {
        const data = await res.json()
        saved = data.receta || data
      }
    } catch (e) {
      console.warn('Backend no disponible para receta farmacos, guardando en Supabase:', e)
    }

    if (!saved || !saved.id) {
      const { data, error } = await (supabase as any)
        .from('recetas_farmacos_oftalmo')
        .insert(payload)
        .select()
        .single()
      if (!error && data) {
        saved = data as RecetaFarmacos
      } else if (error) {
        console.error('Error insertando receta_farmacos en Supabase:', error)
      }
    }

    if (saved) {
      const recetaCompleta: RecetaFarmacos = {
        ...saved,
        diagnostico: saved.diagnostico || recetaData.diagnostico,
        items: saved.items && saved.items.length > 0 ? saved.items : recetaData.items,
        indicaciones_generales: saved.indicaciones_generales || recetaData.indicaciones_generales
      }
      setRecetasFarmacos(prev => [recetaCompleta, ...prev])
      if ((recetaCompleta as any).prescripcion_id) {
        void prescripcionesApi.abrirPdf((recetaCompleta as any).prescripcion_id).catch(() => {})
      }
    } else {
      alert('No se pudo guardar la receta médica. Verifique la conexión.')
    }
  }

  const handleDeleteRecetaFarmacos = async (id: string) => {
    try {
      await fetch(`${BACKEND_URL}/api/oftalmo/recetas-farmacos/${id}`, {
        method: 'DELETE',
        headers: await getAuthHeaders()
      })
    } catch (e) {
      // ignore
    }
    await (supabase as any).from('recetas_farmacos_oftalmo').delete().eq('id', id)
    setRecetasFarmacos(prev => prev.filter(r => r.id !== id))
  }

  const handleAddPedidoEstudios = async (pedidoData: any) => {
    if (!paciente?.id) return
    let saved: PedidoEstudios | null = null
    const listaEstudios = pedidoData.estudios || pedidoData.items || []
    const payload = {
      paciente_id: paciente.id,
      fecha: pedidoData.fecha || new Date().toISOString().slice(0, 10),
      grupo_preset: pedidoData.grupo_preset || '',
      titulo: pedidoData.titulo || (listaEstudios[0] ? `Estudios: ${listaEstudios[0]}` : 'Pedido de estudios'),
      items: listaEstudios,
      estudios: listaEstudios,
      ojo: pedidoData.ojo || 'AO',
      diagnostico: pedidoData.diagnostico || '',
      observaciones: pedidoData.observaciones || ''
    }

    try {
      const authHeaders = await getAuthHeaders({ 'Content-Type': 'application/json' })
      const res = await fetch(`${BACKEND_URL}/api/oftalmo/${paciente.id}/pedidos-estudios`, {
        method: 'POST',
        headers: authHeaders,
        body: JSON.stringify(payload)
      })
      if (res.ok) {
        const data = await res.json()
        saved = (data.pedidos && data.pedidos[0]) || data.pedido || data
      }
    } catch (e) {
      console.warn('Backend no disponible para pedido estudios, guardando en Supabase:', e)
    }

    if (!saved || !saved.id) {
      const { data, error } = await (supabase as any)
        .from('pedidos_estudios_oftalmo')
        .insert(payload)
        .select()
        .single()
      if (!error && data) {
        saved = data as PedidoEstudios
      } else if (error) {
        console.error('Error insertando pedido_estudios en Supabase:', error)
      }
    }

    if (saved) {
      const pedidoCompleto: PedidoEstudios = {
        ...saved,
        estudios: saved.estudios || listaEstudios,
        items: saved.items || listaEstudios,
        ojo: saved.ojo || pedidoData.ojo || 'AO',
        diagnostico: saved.diagnostico || pedidoData.diagnostico,
        observaciones: saved.observaciones || pedidoData.observaciones
      }
      setPedidosEstudios(prev => [pedidoCompleto, ...prev])
      void handleImprimirLotePdf(pedidoCompleto.lote_id || pedidoCompleto.id)
    } else {
      alert('No se pudo guardar la orden de estudios. Verifique la conexión.')
    }
  }

  const handleAddPedidosEstudios = async (
    pedidosData: Omit<PedidoEstudios, 'id' | 'paciente_id'>[],
    opts?: { enviarWhatsapp: boolean; telefonoConfirmado: string }
  ) => {
    if (!paciente?.id || pedidosData.length === 0) return
    const payloads = pedidosData.map(p => {
      const lista = p.estudios || p.items || []
      return {
        paciente_id: paciente.id,
        consulta_id: consultaActiva?.id || null,
        fecha: p.fecha || new Date().toISOString().slice(0, 10),
        grupo_preset: p.grupo_preset || '',
        titulo: p.titulo || lista[0] || 'Pedido de estudios',
        estudio_nombre: p.estudio_nombre || p.titulo || lista[0] || 'Pedido de estudios',
        texto_estudio: p.texto_estudio || '',
        items: lista,
        estudios: lista,
        ojo: p.ojo || 'AO',
        diagnostico: p.diagnostico || '',
        observaciones: p.observaciones || ''
      }
    })
    try {
      const authHeaders = await getAuthHeaders({ 'Content-Type': 'application/json' })
      const res = await fetch(`${BACKEND_URL}/api/oftalmo/${paciente.id}/pedidos-estudios`, {
        method: 'POST',
        headers: authHeaders,
        body: JSON.stringify({
          pedidos: payloads,
          enviar_whatsapp: Boolean(opts?.enviarWhatsapp),
          telefono_confirmado: opts?.telefonoConfirmado || null
        })
      })
      const data = await res.json().catch(() => ({}))
      if (!res.ok) {
        alert(data?.detail || 'No se pudieron emitir las órdenes de estudios.')
        return
      }
      const savedList: PedidoEstudios[] = Array.isArray(data.pedidos) ? data.pedidos : (data.pedido ? [data.pedido] : [])
      if (savedList.length > 0) {
        setPedidosEstudios(prev => [...savedList, ...prev])
      }
      if (opts?.enviarWhatsapp && data.whatsapp) {
        const geclisaNota = data.geclisa && !data.geclisa.success
          ? `\nGeclisa pendiente: ${data.geclisa.error || 'Error al registrar en Indicaciones Médicas'}`
          : ''
        if (data.whatsapp.success) {
          alert(`Órdenes emitidas (${savedList.length}) y enviadas en PDF por WhatsApp.${geclisaNota}`)
        } else {
          alert(`Órdenes guardadas (${savedList.length}), pero falló el envío por WhatsApp: ${data.whatsapp.error || 'Error desconocido'}${geclisaNota}`)
        }
      } else if (data.geclisa && !data.geclisa.success) {
        alert(`Órdenes guardadas (${savedList.length}), pero falló el registro en Geclisa: ${data.geclisa.error || 'Error desconocido'}`)
      }
    } catch (e: any) {
      alert(`Error de red al emitir órdenes de estudios: ${e?.message || e}`)
    }
  }

  const handleImprimirLotePdf = async (loteId: string) => {
    try {
      const res = await fetch(`${BACKEND_URL}/api/oftalmo/pedidos-estudios/lote/${loteId}/pdf`, {
        headers: await getAuthHeaders()
      })
      if (!res.ok) {
        const err = await res.json().catch(() => ({}))
        alert(err?.detail || 'No se pudo generar el PDF multipágina.')
        return
      }
      const blob = await res.blob()
      printPdfBlob(blob)
    } catch (e: any) {
      alert(`Error generando PDF: ${e?.message || e}`)
    }
  }

  const handleReenviarLoteWhatsapp = async (loteId: string, telefono: string) => {
    try {
      const res = await fetch(`${BACKEND_URL}/api/oftalmo/pedidos-estudios/lote/${loteId}/reenviar-whatsapp`, {
        method: 'POST',
        headers: await getAuthHeaders({ 'Content-Type': 'application/json' }),
        body: JSON.stringify({ telefono_confirmado: telefono })
      })
      const data = await res.json().catch(() => ({}))
      if (res.ok && data.success) {
        setPedidosEstudios(prev =>
          prev.map(p =>
            (p.lote_id === loteId || p.id === loteId)
              ? { ...p, whatsapp_status: 'enviado', whatsapp_telefono: data.telefono, whatsapp_error: null }
              : p
          )
        )
        alert('PDF multipágina A5 enviado por WhatsApp con éxito.')
      } else {
        const errMsg = data?.error || data?.detail || 'No se pudo enviar por WhatsApp.'
        setPedidosEstudios(prev =>
          prev.map(p =>
            (p.lote_id === loteId || p.id === loteId)
              ? { ...p, whatsapp_status: 'error', whatsapp_error: errMsg }
              : p
          )
        )
        alert(`Error al enviar por WhatsApp: ${errMsg}`)
      }
    } catch (e: any) {
      alert(`Error de red al enviar por WhatsApp: ${e?.message || e}`)
    }
  }

  const handleSincronizarLoteGeclisa = async (loteId: string) => {
    try {
      const res = await fetch(`${BACKEND_URL}/api/oftalmo/pedidos-estudios/lote/${loteId}/sincronizar-geclisa`, {
        method: 'POST',
        headers: await getAuthHeaders()
      })
      const data = await res.json().catch(() => ({}))
      const updatedRows: PedidoEstudios[] = Array.isArray(data.rows) ? data.rows : []
      if (updatedRows.length > 0) {
        const byId = new Map(updatedRows.map(r => [r.id, r]))
        setPedidosEstudios(prev => prev.map(p => byId.get(p.id) || p))
      }
      if (res.ok && data.success) {
        alert('Órdenes sincronizadas en Indicaciones Médicas de Geclisa con éxito.')
      } else {
        alert(`No se pudo sincronizar con Geclisa: ${data?.error || data?.detail || 'Error desconocido'}`)
      }
    } catch (e: any) {
      alert(`Error de red al sincronizar con Geclisa: ${e?.message || e}`)
    }
  }

  const handleRefreshPedidosYPrescripciones = async () => {
    if (!paciente?.id) return
    try {
      const authHeaders = await getAuthHeaders()
      const [histRes, rxRes] = await Promise.all([
        fetch(`${BACKEND_URL}/api/oftalmo/historia/${paciente.id}`, { headers: authHeaders }),
        prescripcionesApi.listar({ paciente_id: paciente.id, include_legacy: true }).catch(() => null),
      ])
      if (histRes.ok) {
        const histData = await histRes.json()
        if (Array.isArray(histData?.pedidos_estudios)) {
          setPedidosEstudios(histData.pedidos_estudios as PedidoEstudios[])
        }
        if (!rxRes && Array.isArray(histData?.prescripciones_electronicas)) {
          setPrescripciones(histData.prescripciones_electronicas)
        }
      }
      if (rxRes) {
        setPrescripciones(rxRes.prescripciones || [])
        setLegacyIndicaciones(rxRes.legacy_indicaciones || [])
      }
    } catch (e) {
      console.warn('Error refrescando pedidos/prescripciones:', e)
    }
  }

  const handleDeletePedidoEstudios = async (id: string) => {
    try {
      await fetch(`${BACKEND_URL}/api/oftalmo/pedidos-estudios/${id}`, {
        method: 'DELETE',
        headers: await getAuthHeaders()
      })
    } catch (e) {
      // ignore
    }
    await (supabase as any).from('pedidos_estudios_oftalmo').delete().eq('id', id)
    setPedidosEstudios(prev => prev.filter(p => p.id !== id && p.lote_id !== id))
  }

  const handleImprimirEvolucionPdf = async (consultaId?: string) => {
    if (!paciente?.id || !consultaId) {
      alert('Seleccioná una evolución guardada para imprimir.')
      return
    }
    try {
      const res = await fetch(`${BACKEND_URL}/api/oftalmo/${paciente.id}/pdf-evolucion/${consultaId}`, {
        method: 'POST',
        headers: await getAuthHeaders()
      })
      if (!res.ok) {
        const err = await res.json().catch(() => ({}))
        alert(err?.detail || 'No se pudo generar el PDF de la evolución.')
        return
      }
      const blob = await res.blob()
      printPdfBlob(blob)
    } catch (e: any) {
      alert(`Error generando PDF de evolución: ${e?.message || e}`)
    }
  }

  const handleImprimirResumenHcPdf = async (seccionesResumen: string[]) => {
    if (!paciente?.id) return
    try {
      const res = await fetch(`${BACKEND_URL}/api/oftalmo/${paciente.id}/pdf-resumen-hc`, {
        method: 'POST',
        headers: await getAuthHeaders({ 'Content-Type': 'application/json' }),
        body: JSON.stringify({ secciones_resumen: seccionesResumen })
      })
      if (!res.ok) {
        const err = await res.json().catch(() => ({}))
        alert(err?.detail || 'No se pudo generar el PDF del resumen de HC.')
        return
      }
      const blob = await res.blob()
      printPdfBlob(blob)
    } catch (e: any) {
      alert(`Error generando PDF de resumen HC: ${e?.message || e}`)
    }
  }

  const handleImprimirTextoIndicacionPdf = async (titulo: string, contenido: string) => {
    try {
      const res = await fetch(`${BACKEND_URL}/api/indicaciones/preview-pdf`, {
        method: 'POST',
        headers: await getAuthHeaders({ 'Content-Type': 'application/json' }),
        body: JSON.stringify({
          es_borrador: true,
          datos_emision: {
            paciente_id: paciente?.id,
            paciente_nombre: pacienteData?.nombre || paciente?.nombre,
            paciente_dni: pacienteData?.dni || paciente?.dni,
            paciente_obra_social: pacienteData?.obra_social,
            practica_nombre: titulo,
            modulos: [{ titulo, cuerpo_indicaciones: contenido }]
          }
        })
      })
      if (!res.ok) {
        alert('No se pudo generar la vista previa PDF.')
        return
      }
      const blob = await res.blob()
      printPdfBlob(blob)
    } catch (e: any) {
      alert(`Error generando PDF: ${e?.message || e}`)
    }
  }

  const handleApplyVoiceDraft = useCallback(
    async (payload: ApplyVoiceDraftPayload): Promise<ApplyVoiceDraftResult> => {
      if (!paciente?.id) return { ok: false, error: 'Paciente no disponible.' }
      const target = consultas.find((c) => c.id === payload.consultaId)
      if (!target) return { ok: false, error: 'Consulta no encontrada.' }

      const authHeaders = await getAuthHeaders()

      const buildUpdatedConsulta = (base: ConsultaOftalmo): ConsultaOftalmo => {
        const nextObs =
          payload.mode === 'append'
            ? base.observaciones_consulta && base.observaciones_consulta.trim()
              ? `${base.observaciones_consulta.trim()}\n\n${payload.evolution}`
              : payload.evolution
            : payload.evolution
        const nextConducta =
          payload.dxPresuntivo && payload.dxPresuntivo.trim()
            ? { ...(base.conducta || {}), dx_presuntivo: payload.dxPresuntivo.trim() }
            : base.conducta
        return {
          ...base,
          observaciones_consulta: nextObs,
          conducta: nextConducta,
        }
      }

      const sendSave = async (base: ConsultaOftalmo, expectedUpdatedAt?: string) => {
        const nextConsulta = buildUpdatedConsulta(base)
        const body = expectedUpdatedAt
          ? { ...nextConsulta, expected_updated_at: expectedUpdatedAt }
          : nextConsulta
        const res = await fetch(`${BACKEND_URL}/api/oftalmo/${paciente.id}/consultas`, {
          method: 'POST',
          headers: authHeaders,
          body: JSON.stringify(body),
        })
        return { res, nextConsulta }
      }

      try {
        const knownUpdatedAt = updatedAtByIdRef.current[target.id] || target.updated_at
        const first = await sendSave(target, knownUpdatedAt)

        if (first.res.ok) {
          const raw = await first.res.json()
          const saved = raw?.consulta || raw
          if (saved?.updated_at) updatedAtByIdRef.current[saved.id || target.id] = saved.updated_at
          setConsultas((prev) =>
            prev.map((c) =>
              c.id === target.id
                ? {
                    ...first.nextConsulta,
                    id: saved?.id || target.id,
                    ...(saved?.updated_at ? { updated_at: saved.updated_at } : {}),
                  }
                : c
            )
          )
          return { ok: true }
        }

        if (first.res.status === 409) {
          // Recargar la última versión de la historia desde backend
          const histRes = await fetch(`${BACKEND_URL}/api/oftalmo/historia/${paciente.id}`, {
            method: 'GET',
            headers: authHeaders,
          })
          if (!histRes.ok) {
            return { ok: false, error: 'Conflicto de versión (409) y no se pudo recargar la historia.' }
          }
          const histData = await histRes.json()
          const latestList: ConsultaOftalmo[] = histData?.consultas || []
          const latest = latestList.find((c) => c.id === payload.consultaId)
          if (!latest) {
            return { ok: false, error: 'La consulta ya no existe en el servidor.' }
          }
          if (latest.updated_at) {
            updatedAtByIdRef.current[latest.id] = latest.updated_at
          }
          setConsultas(latestList)

          if (payload.mode === 'replace') {
            return {
              ok: false,
              needsReconfirm: true,
              latestObservaciones: latest.observaciones_consulta || '',
            }
          }

          // Modo append: concatenar sobre la última versión sin pisar AV/PIO y reintentar una vez
          const retry = await sendSave(latest, latest.updated_at)
          if (retry.res.ok) {
            const raw = await retry.res.json()
            const saved = raw?.consulta || raw
            if (saved?.updated_at) updatedAtByIdRef.current[saved.id || latest.id] = saved.updated_at
            setConsultas((prev) =>
              prev.map((c) =>
                c.id === latest.id
                  ? {
                      ...retry.nextConsulta,
                      id: saved?.id || latest.id,
                      ...(saved?.updated_at ? { updated_at: saved.updated_at } : {}),
                    }
                  : c
              )
            )
            return { ok: true }
          }
          const errJson = await retry.res.json().catch(() => ({}))
          return {
            ok: false,
            error: errJson?.detail || `No se pudo aplicar tras recargar (HTTP ${retry.res.status}).`,
          }
        }

        const errJson = await first.res.json().catch(() => ({}))
        return {
          ok: false,
          error: errJson?.detail || `Error guardando borrador (HTTP ${first.res.status}).`,
        }
      } catch (err: any) {
        return { ok: false, error: err?.message || 'Error de red al aplicar el borrador.' }
      }
    },
    [consultas, paciente?.id]
  )

  const handleImprimirRecetaPdf = (receta: any) => {
    if (receta?.prescripcion_id) {
      void prescripcionesApi.abrirPdf(receta.prescripcion_id).catch(() => {
        alert('No se pudo abrir el PDF firmado de la prescripción.')
      })
    } else {
      alert('Esta receta histórica no tiene PDF electrónico asociado en prescripciones_electronicas.')
    }
  }


  if (!isOpen || !paciente) return null

  const consultaActiva = consultas.find(c => c.id === consultaActivaId)

  return (
    <div className="fixed inset-0 z-50 bg-black/70 backdrop-blur-sm flex items-center justify-center p-0 sm:p-1.5 lg:p-2 overflow-hidden">
      <div className="bg-[#f0f4f7] rounded-none sm:rounded-2xl shadow-2xl border-0 sm:border border-[#dde6ec] w-full max-w-full sm:max-w-[99vw] 2xl:max-w-[1900px] h-full sm:h-[98vh] flex flex-col overflow-hidden text-[#16323f]">
        
        {pacienteData && historiaData && (
          <HeaderPacienteFijo
            paciente={pacienteData}
            historia={historiaData}
            hceConfig={hceConfig}
            onUpdatePaciente={handleUpdatePaciente}
            onUpdateHistoria={handleUpdateHistoria}
            guardando={guardando}
            ultimoGuardado={ultimoGuardado}
            canEditFiliacion={canEditFiliacion}
          />
        )}

        {/* Cinta de pestañas destacada con relieve físico de archivador clínico (Sin barras de scroll) */}
        {saveErrorMsg && (
          <div className="bg-red-50 border-b border-red-200 px-4 py-1.5 flex items-center justify-between text-xs font-semibold text-red-700 flex-shrink-0">
            <span>Error al guardar evolución: {saveErrorMsg}</span>
            <button type="button" onClick={() => setSaveErrorMsg(null)} className="underline ml-3">Cerrar</button>
          </div>
        )}
        {geclisaWarning && (
          <div className="bg-amber-50 border-b border-amber-300 px-4 py-2 flex items-center justify-between text-xs font-semibold text-amber-900 flex-shrink-0">
            <span>Advertencia Geclisa: {geclisaWarning}</span>
            <button type="button" onClick={() => setGeclisaWarning(null)} className="underline ml-3">Entendido</button>
          </div>
        )}
        <div className="bg-[#dbe7ed] border-b-2 border-[#b8cdd6] px-2.5 pt-1.5 pb-0 flex items-end justify-between flex-shrink-0 z-20 overflow-hidden">
          <div className="flex items-end gap-1 text-xs font-bold flex-wrap sm:flex-nowrap">
            <button
              type="button"
              onClick={() => setActiveTab('evolucion')}
              className={`transition-all flex items-center gap-1.5 whitespace-nowrap rounded-t-lg text-xs ${
                activeTab === 'evolucion'
                  ? 'bg-white text-[#0e7c86] border-t-[3px] border-l border-r border-t-[#0e7c86] border-l-[#b8cdd6] border-r-[#b8cdd6] font-black px-3 py-1.5 -mb-[2px] shadow-xs z-10'
                  : 'bg-[#cad9e2] hover:bg-white/70 text-[#4d6675] hover:text-[#16323f] border-t border-l border-r border-transparent hover:border-[#b8cdd6] px-2.5 py-1.5 font-bold mb-0'
              }`}
            >
              <Activity className="w-3.5 h-3.5" />
              Evolución
            </button>

            <button
              type="button"
              onClick={() => setActiveTab('estudios')}
              className={`transition-all flex items-center gap-1.5 whitespace-nowrap rounded-t-lg text-xs ${
                activeTab === 'estudios'
                  ? 'bg-white text-[#0e7c86] border-t-[3px] border-l border-r border-t-[#0e7c86] border-l-[#b8cdd6] border-r-[#b8cdd6] font-black px-3 py-1.5 -mb-[2px] shadow-xs z-10'
                  : 'bg-[#cad9e2] hover:bg-white/70 text-[#4d6675] hover:text-[#16323f] border-t border-l border-r border-transparent hover:border-[#b8cdd6] px-2.5 py-1.5 font-bold mb-0'
              }`}
            >
              <FileText className="w-3.5 h-3.5" />
              <span>Estudios</span>
              <span className={`text-[10px] px-1.5 py-0.2 rounded-full font-extrabold ${
                activeTab === 'estudios' ? 'bg-[#e4f3f4] text-[#0e7c86]' : 'bg-[#b6c7d2] text-[#2c4453]'
              }`}>
                {estudios.length + getUniqueGeclisaFiles(estudios, archivosGeclisa).length}
                {cargandoArchivosGeclisa ? '…' : ''}
              </span>
            </button>

            <button
              type="button"
              onClick={() => setActiveTab('recetas_anteojos')}
              className={`transition-all flex items-center gap-1.5 whitespace-nowrap rounded-t-lg text-xs ${
                activeTab === 'recetas_anteojos'
                  ? 'bg-white text-[#0e7c86] border-t-[3px] border-l border-r border-t-[#0e7c86] border-l-[#b8cdd6] border-r-[#b8cdd6] font-black px-3 py-1.5 -mb-[2px] shadow-xs z-10'
                  : 'bg-[#cad9e2] hover:bg-white/70 text-[#4d6675] hover:text-[#16323f] border-t border-l border-r border-transparent hover:border-[#b8cdd6] px-2.5 py-1.5 font-bold mb-0'
              }`}
            >
              <Glasses className="w-3.5 h-3.5" />
              Recetas Anteojos
            </button>

            <button
              type="button"
              onClick={() => setActiveTab('recetas_farmacos')}
              className={`transition-all flex items-center gap-1.5 whitespace-nowrap rounded-t-lg text-xs ${
                activeTab === 'recetas_farmacos'
                  ? 'bg-white text-[#0e7c86] border-t-[3px] border-l border-r border-t-[#0e7c86] border-l-[#b8cdd6] border-r-[#b8cdd6] font-black px-3 py-1.5 -mb-[2px] shadow-xs z-10'
                  : 'bg-[#cad9e2] hover:bg-white/70 text-[#4d6675] hover:text-[#16323f] border-t border-l border-r border-transparent hover:border-[#b8cdd6] px-2.5 py-1.5 font-bold mb-0'
              }`}
            >
              <Pill className="w-3.5 h-3.5" />
              Fármacos (Rp)
            </button>

            <button
              type="button"
              onClick={() => setActiveTab('indicaciones')}
              className={`transition-all flex items-center gap-1.5 whitespace-nowrap rounded-t-lg text-xs ${
                activeTab === 'indicaciones'
                  ? 'bg-white text-[#0e7c86] border-t-[3px] border-l border-r border-t-[#0e7c86] border-l-[#b8cdd6] border-r-[#b8cdd6] font-black px-3 py-1.5 -mb-[2px] shadow-xs z-10'
                  : 'bg-[#cad9e2] hover:bg-white/70 text-[#4d6675] hover:text-[#16323f] border-t border-l border-r border-transparent hover:border-[#b8cdd6] px-2.5 py-1.5 font-bold mb-0'
              }`}
            >
              <BookOpen className="w-3.5 h-3.5" />
              Indicaciones
            </button>

            <button
              type="button"
              onClick={() => setActiveTab('pedidos_estudios')}
              className={`transition-all flex items-center gap-1.5 whitespace-nowrap rounded-t-lg text-xs ${
                activeTab === 'pedidos_estudios'
                  ? 'bg-white text-[#0e7c86] border-t-[3px] border-l border-r border-t-[#0e7c86] border-l-[#b8cdd6] border-r-[#b8cdd6] font-black px-2.5 py-1.5 -mb-[2px] shadow-xs z-10'
                  : 'bg-[#cad9e2] hover:bg-white/70 text-[#4d6675] hover:text-[#16323f] border-t border-l border-r border-transparent hover:border-[#b8cdd6] px-2 py-1.5 font-bold mb-0'
              }`}
            >
              <ClipboardList className="w-3.5 h-3.5" />
              Pedidos
            </button>

            <button
              type="button"
              onClick={() => setActiveTab('quirofano')}
              className={`transition-all flex items-center gap-1.5 whitespace-nowrap rounded-t-lg text-xs ${
                activeTab === 'quirofano'
                  ? 'bg-white text-[#0e7c86] border-t-[3px] border-l border-r border-t-[#0e7c86] border-l-[#b8cdd6] border-r-[#b8cdd6] font-black px-2.5 py-1.5 -mb-[2px] shadow-xs z-10'
                  : 'bg-[#cad9e2] hover:bg-white/70 text-[#4d6675] hover:text-[#16323f] border-t border-l border-r border-transparent hover:border-[#b8cdd6] px-2 py-1.5 font-bold mb-0'
              }`}
            >
              <Scissors className="w-3.5 h-3.5" />
              Quirófano
            </button>

            <button
              type="button"
              onClick={() => setActiveTab('conversacion')}
              className={`transition-all flex items-center gap-1.5 whitespace-nowrap rounded-t-lg text-xs ${
                activeTab === 'conversacion'
                  ? 'bg-white text-[#0e7c86] border-t-[3px] border-l border-r border-t-[#0e7c86] border-l-[#b8cdd6] border-r-[#b8cdd6] font-black px-3 py-1.5 -mb-[2px] shadow-xs z-10'
                  : 'bg-[#cad9e2] hover:bg-white/70 text-[#4d6675] hover:text-[#16323f] border-t border-l border-r border-transparent hover:border-[#b8cdd6] px-2.5 py-1.5 font-bold mb-0'
              }`}
            >
              <MessageSquare className="w-3.5 h-3.5 text-emerald-600" />
              Conversación
            </button>

            <button
              type="button"
              onClick={() => setActiveTab('geclisa')}
              className={`transition-all flex items-center gap-1.5 whitespace-nowrap rounded-t-lg text-xs ${
                activeTab === 'geclisa'
                  ? 'bg-white text-[#0e7c86] border-t-[3px] border-l border-r border-t-[#0e7c86] border-l-[#b8cdd6] border-r-[#b8cdd6] font-black px-3 py-1.5 -mb-[2px] shadow-xs z-10'
                  : 'bg-[#cad9e2] hover:bg-white/70 text-[#4d6675] hover:text-[#16323f] border-t border-l border-r border-transparent hover:border-[#b8cdd6] px-2.5 py-1.5 font-bold mb-0'
              }`}
            >
              <FolderDown className="w-3.5 h-3.5" />
              Ficha Geclisa
            </button>
          </div>

          <div className="flex items-center gap-2 pb-1">
            <button
              type="button"
              onClick={handleAttemptClose}
              className="p-1 text-[#597182] hover:text-red-700 hover:bg-red-50 rounded-lg transition-colors border border-transparent hover:border-red-200"
              title="Cerrar modal"
            >
              <X className="w-5 h-5" />
            </button>
          </div>
        </div>

        {/* Recordatorio fijo cuando hay una evolución en borrador abierta y el médico está en otra vista */}
        {borradorActivo && (activeTab !== 'evolucion' || consultaActivaId !== borradorActivo.id) && (
          <div className="bg-amber-50 border-b border-amber-200 px-4 py-1.5 flex items-center justify-between gap-2 text-xs text-amber-900">
            <div className="flex items-center gap-2 font-semibold">
              <AlertTriangle className="w-3.5 h-3.5 text-amber-600 flex-shrink-0" />
              <span>Tenés una evolución en borrador pendiente de firma y cierre.</span>
            </div>
            <button
              type="button"
              onClick={() => {
                setActiveTab('evolucion')
                setConsultaActivaId(borradorActivo.id)
              }}
              className="px-2.5 py-0.5 bg-amber-600 hover:bg-amber-700 text-white rounded font-bold text-[11px] transition-colors"
            >
              Volver al borrador
            </button>
          </div>
        )}

        <div className="flex-1 overflow-y-auto p-3.5 bg-[#f0f4f7]">
          {cargando ? (
            <div className="h-full flex flex-col items-center justify-center text-xs text-[#728a99] gap-2 py-20">
              <Loader2 className="w-8 h-8 animate-spin text-[#0e7c86]" />
              <p className="font-bold text-[#16323f]">Cargando historia clínica oftalmológica...</p>
            </div>
          ) : (
            <>
              {activeTab === 'evolucion' && pacienteData && (
                <TabEvolucion
                  paciente={pacienteData}
                  consultas={consultas}
                  consultaActivaId={consultaActivaId}
                  hceConfig={hceConfig}
                  ajustesHce={ajustesHce}
                  onSelectConsulta={id => setConsultaActivaId(id)}
                  onNuevaConsulta={handleNuevaConsulta}
                  onEliminarConsulta={handleEliminarConsulta}
                  onUpdateConsultaActiva={handleUpdateConsultaActiva}
                  onSincronizarGeclisa={handleSincronizarGeclisa}
                  sincronizandoGeclisa={sincronizandoGeclisa}
                  onOpenOCR={() => setModalOcrOpen(true)}
                  onOpenResumenWA={() => setModalWaResumenOpen(true)}
                  onOpenVideosWA={(esp = false) => {
                    setVideosEspeciales(esp)
                    setModalWaVideosOpen(true)
                  }}
                  onImprimirFicha={() => {
                    void handleImprimirEvolucionPdf(consultaActiva?.id)
                  }}
                  onImprimirEvolucion={() => {
                    setModalImpresionOpen(true)
                  }}
                  onGenerarRecetaAnteojos={handleAddRecetaAnteojos}
                  onOpenDrawer={handleOpenDrawer}
                  onFirmarConsulta={handleFirmarConsulta}
                  firmandoConsulta={firmandoConsulta}
                  onActualizarGracia={handleActualizarGracia}
                  actualizandoGracia={actualizandoGracia}
                  creandoConsulta={creandoConsulta}
                  onAgregarEnmienda={handleAgregarEnmienda}
                  cirugiasCompletadas={cirugiasCompletadas}
                  onApplyVoiceDraft={handleApplyVoiceDraft}
                />
              )}

              {activeTab === 'estudios' && (
                <TabEstudios
                  pacienteId={paciente.id}
                  pacienteNombre={paciente.nombre}
                  pacienteDni={pacienteData?.dni || paciente.dni || ''}
                  geclisaFichaId={pacienteData?.geclisa_ficha_id ?? paciente.geclisa_ficha_id ?? null}
                  geclisaPacId={(pacienteData as any)?.geclisa_pac_id ?? null}
                  currentUserId={currentUserId}
                  currentUserPreId={currentUserPreId}
                  consultaId={consultaActiva?.id || null}
                  canApplyDraft={Boolean(consultaActiva && !isConsultaBloqueadaDefinitiva(consultaActiva))}
                  applyDisabledReason={
                    !consultaActiva
                      ? 'No hay una consulta activa para aplicar el borrador.'
                      : isConsultaBloqueadaDefinitiva(consultaActiva)
                      ? 'La consulta activa está firmada/cerrada. Creá una nueva consulta para aplicar el borrador.'
                      : undefined
                  }
                  estudios={estudios.filter(e => e.estado !== 'anulado')}
                  archivosGeclisa={archivosGeclisa}
                  cargandoGeclisa={cargandoArchivosGeclisa}
                  errorGeclisa={errorArchivosGeclisa}
                  onRetryGeclisa={() =>
                    void cargarArchivosGeclisa(
                      pacienteData?.geclisa_ficha_id || paciente.geclisa_ficha_id || paciente.id || paciente.dni
                    )
                  }
                  analysesByAsId={analysesByAsId}
                  onRefreshAnalyses={() => void cargarAnalisisPaciente(paciente.id)}
                  onOpenPdf={archivo => setVisorArchivo(archivo)}
                  onEstudioUploaded={nuevo => {
                    setEstudios(prev => [nuevo, ...prev.filter(e => e.id !== nuevo.id)])
                  }}
                  onEstudioAnulado={(estudioId, geclisaAsId) => {
                    setEstudios(prev => prev.filter(e => e.id !== estudioId))
                    if (geclisaAsId) {
                      setArchivosGeclisa(prev => prev.filter(a => Number(a.as_id) !== Number(geclisaAsId)))
                    }
                    void cargarAnalisisPaciente(paciente.id)
                  }}
                  onAddEstudio={handleAddEstudio}
                  onDeleteEstudio={handleDeleteEstudio}
                  onApplyDraftToConsulta={
                    consultaActiva && !isConsultaBloqueadaDefinitiva(consultaActiva)
                      ? ({ evolution, conclusions }) => {
                          const existingObs = consultaActiva.observaciones_consulta || ''
                          const mergedObs = evolution
                            ? existingObs
                              ? `${existingObs}\n\n${evolution}`
                              : evolution
                            : existingObs
                          const existingDx = consultaActiva.conducta?.dx_presuntivo || ''
                          const mergedDx = conclusions
                            ? existingDx
                              ? `${existingDx}\n${conclusions}`
                              : conclusions
                            : existingDx
                          const nextCuadros = Array.from(
                            new Set<CuadroKey>([
                              ...(consultaActiva.cuadros_activos || []),
                              ...(evolution ? (['motivo_observaciones'] as CuadroKey[]) : []),
                              ...(conclusions ? (['conducta'] as CuadroKey[]) : [])
                            ])
                          )
                          handleUpdateConsultaActiva({
                            observaciones_consulta: mergedObs,
                            conducta: {
                              ...(consultaActiva.conducta || {}),
                              dx_presuntivo: mergedDx
                            },
                            cuadros_activos: nextCuadros
                          })
                          setActiveTab('evolucion')
                        }
                      : undefined
                  }
                />
              )}

              {activeTab === 'recetas_anteojos' && pacienteData && (
                <TabRecetasAnteojos
                  paciente={pacienteData}
                  recetas={recetasAnteojos}
                  consultaActiva={consultaActiva}
                  prescripciones={prescripciones}
                  sesionGeclisa={sesionGeclisa}
                  onSolicitarLoginGeclisa={() => setModalSesionGeclisaOpen(true)}
                  onRefreshPrescripciones={() => {
                    if (paciente?.id) {
                      prescripcionesApi.listar({ paciente_id: paciente.id, include_legacy: true }).then((r) => {
                        setPrescripciones(r.prescripciones || [])
                        setLegacyIndicaciones(r.legacy_indicaciones || [])
                      }).catch(() => {})
                    }
                  }}
                  onAddReceta={handleAddRecetaAnteojos}
                  onDeleteReceta={handleDeleteRecetaAnteojos}
                  onImprimirReceta={receta => handleImprimirRecetaPdf(receta)}
                />
              )}

              {activeTab === 'recetas_farmacos' && pacienteData && (
                <TabRecetasMedicamentos
                  paciente={pacienteData}
                  recetas={recetasFarmacos}
                  consultaId={consultaActiva?.id}
                  diagnosticoInicial={consultaActiva?.conducta?.dx_presuntivo || ''}
                  prescripciones={prescripciones}
                  sesionGeclisa={sesionGeclisa}
                  onSolicitarLoginGeclisa={() => setModalSesionGeclisaOpen(true)}
                  onRefreshPrescripciones={() => {
                    if (paciente?.id) {
                      prescripcionesApi.listar({ paciente_id: paciente.id, include_legacy: true }).then((r) => {
                        setPrescripciones(r.prescripciones || [])
                        setLegacyIndicaciones(r.legacy_indicaciones || [])
                      }).catch(() => {})
                    }
                  }}
                  onAddReceta={handleAddRecetaFarmacos}
                  onDeleteReceta={handleDeleteRecetaFarmacos}
                  onImprimirReceta={receta => handleImprimirRecetaPdf(receta)}
                />
              )}

              {activeTab === 'indicaciones' && pacienteData && (
                <TabIndicaciones
                  paciente={pacienteData}
                  consultaId={consultaActiva?.id}
                  consultaActiva={consultaActiva}
                  prescripciones={prescripciones}
                  legacyIndicaciones={legacyIndicaciones}
                  sesionGeclisa={sesionGeclisa}
                  onSolicitarLoginGeclisa={() => setModalSesionGeclisaOpen(true)}
                  onRefreshPrescripciones={() => {
                    if (paciente?.id) {
                      prescripcionesApi.listar({ paciente_id: paciente.id, include_legacy: true }).then((r) => {
                        setPrescripciones(r.prescripciones || [])
                        setLegacyIndicaciones(r.legacy_indicaciones || [])
                      }).catch(() => {})
                    }
                  }}
                  onImprimirTexto={(titulo, contenido) => { void handleImprimirTextoIndicacionPdf(titulo, contenido) }}
                />
              )}

              {activeTab === 'pedidos_estudios' && pacienteData && (
                <TabPedidosEstudios
                  paciente={pacienteData}
                  pedidos={pedidosEstudios}
                  prescripciones={prescripciones}
                  consultas={consultas}
                  hceConfig={hceConfig}
                  estudiosConfig={estudiosConfig}
                  onAddPedido={handleAddPedidoEstudios}
                  onAddPedidos={handleAddPedidosEstudios}
                  onDeletePedido={handleDeletePedidoEstudios}
                  onImprimirPedido={pedido => { void handleImprimirLotePdf(pedido.lote_id || pedido.id) }}
                  onImprimirLotePdf={handleImprimirLotePdf}
                  onReenviarLoteWhatsapp={handleReenviarLoteWhatsapp}
                  onSincronizarLoteGeclisa={handleSincronizarLoteGeclisa}
                  onRefreshPedidos={handleRefreshPedidosYPrescripciones}
                />
              )}

              {activeTab === 'quirofano' && pacienteData && (
                <TabQuirofanoHCE
                  paciente={pacienteData}
                  onDataLoaded={setCirugiasCompletadas}
                />
              )}

              {activeTab === 'conversacion' && (
                <TabConversacionHCE
                  paciente={pacienteData}
                  consultaActiva={consultaActiva || null}
                  currentUserName={currentUserName}
                />
              )}

              {activeTab === 'geclisa' && (
                <TabGeclisaLegado
                  paciente={{
                    id: paciente.id,
                    nombre: paciente.nombre,
                    dni: paciente.dni,
                    geclisa_ficha_id: pacienteData?.geclisa_ficha_id ?? paciente.geclisa_ficha_id
                  }}
                  initialSubTab={initialSubTab}
                  archivosGeclisa={archivosGeclisa}
                  cargandoArchivos={cargandoArchivosGeclisa}
                  errorArchivos={errorArchivosGeclisa}
                  onRetryArchivos={() =>
                    void cargarArchivosGeclisa(
                      pacienteData?.geclisa_ficha_id || paciente.geclisa_ficha_id || paciente.id || paciente.dni
                    )
                  }
                  analysesByAsId={analysesByAsId}
                  onRefreshAnalyses={() => void cargarAnalisisPaciente(paciente.id)}
                  onOpenPdf={archivo => setVisorArchivo(archivo)}
                  onGoToEstudios={() => setActiveTab('estudios')}
                />
              )}
            </>
          )}
        </div>

        <ModalVisorPdfGeclisa
          archivo={visorArchivo}
          onClose={() => setVisorArchivo(null)}
        />

        {consultaActiva && modalOcrOpen && (
          <ModalTicketOCR
            isOpen={modalOcrOpen}
            onClose={() => setModalOcrOpen(false)}
            consultaActiva={consultaActiva}
            onApplyData={fields => {
              const merged = { ...consultaActiva, ...fields }
              const detectados = cuadrosConDatosNoVacios(merged)
              const nextCuadros = Array.from(
                new Set<CuadroKey>([...(consultaActiva.cuadros_activos || []), ...detectados])
              )
              handleUpdateConsultaActiva({ ...fields, cuadros_activos: nextCuadros })
            }}
          />
        )}

        {pacienteData && historiaData && consultaActiva && modalWaResumenOpen && (
          <ModalResumenWhatsApp
            isOpen={modalWaResumenOpen}
            onClose={() => setModalWaResumenOpen(false)}
            paciente={pacienteData}
            historia={historiaData}
            consulta={consultaActiva}
          />
        )}

        {pacienteData && modalWaVideosOpen && (
          <ModalVideosWhatsApp
            isOpen={modalWaVideosOpen}
            onClose={() => setModalWaVideosOpen(false)}
            paciente={pacienteData}
            especialesInicial={videosEspeciales}
          />
        )}

        {pacienteData && (
          <DrawerAccionesRapidas
            isOpen={drawerOpen}
            onClose={() => setDrawerOpen(false)}
            activeDrawerTab={drawerTab}
            setActiveDrawerTab={setDrawerTab}
            paciente={pacienteData}
            consultaActiva={consultaActiva || undefined}
            recetasFarmacos={recetasFarmacos}
            pedidosEstudios={pedidosEstudios}
            estudios={estudios}
            onAddRecetaFarmacos={handleAddRecetaFarmacos}
            onDeleteRecetaFarmacos={handleDeleteRecetaFarmacos}
            onImprimirRecetaFarmacos={receta => handleImprimirRecetaPdf(receta)}
            sesionGeclisa={sesionGeclisa}
            onSolicitarLoginGeclisa={() => setModalSesionGeclisaOpen(true)}
            onPrescripcionEmitida={(p) => setPrescripciones(prev => [p, ...prev])}
            onAddPedidoEstudios={handleAddPedidoEstudios}
            onDeletePedidoEstudios={handleDeletePedidoEstudios}
            onImprimirPedidoEstudios={pedido => { void handleImprimirLotePdf(pedido.lote_id || pedido.id) }}
            onAddEstudio={handleAddEstudio}
            onDeleteEstudio={handleDeleteEstudio}
          />
        )}

        {pacienteData && (
          <ModalImpresionEditable
            isOpen={modalImpresionOpen}
            onClose={() => setModalImpresionOpen(false)}
            paciente={pacienteData}
            consultas={consultas}
            onImprimirResumen={(seccionesResumen) => {
              setModalImpresionOpen(false)
              void handleImprimirResumenHcPdf(seccionesResumen)
            }}
          />
        )}

        <ModalSesionGeclisa
          isOpen={modalSesionGeclisaOpen}
          onClose={() => setModalSesionGeclisaOpen(false)}
          sesionEstado={sesionGeclisa}
          onSesionActualizada={(est) => setSesionGeclisa(est)}
        />

        {closeGuardOpen && borradorActivo && (
          <div className="fixed inset-0 z-[100] bg-black/60 flex items-center justify-center p-4">
            <div className="bg-white rounded-xl border border-[#dde6ec] shadow-2xl max-w-md w-full p-5 space-y-4 text-xs">
              <div className="flex items-start gap-3">
                <div className="p-2 rounded-lg bg-amber-100 text-amber-700 flex-shrink-0">
                  <AlertTriangle className="w-5 h-5" />
                </div>
                <div>
                  <h3 className="text-sm font-black text-[#16323f]">
                    Evolución en borrador sin firmar
                  </h3>
                  <p className="text-[#526b7a] mt-1 leading-relaxed">
                    Tenés una evolución cargada que todavía no fue firmada ni cerrada. Para mantener la integridad de la Historia Clínica, elegí cómo querés continuar:
                  </p>
                </div>
              </div>

              <div className="flex flex-col gap-2 pt-1">
                <button
                  type="button"
                  disabled={firmandoConsulta}
                  onClick={async () => {
                    const ok = await handleFirmarConsulta(borradorActivo.id)
                    if (ok) {
                      setCloseGuardOpen(false)
                      onClose()
                    }
                  }}
                  className="w-full py-2 px-3 bg-gradient-to-r from-emerald-600 to-teal-700 hover:from-emerald-700 hover:to-teal-800 text-white font-bold rounded-lg flex items-center justify-center gap-1.5 shadow-sm disabled:opacity-50"
                >
                  <PenTool className="w-3.5 h-3.5" />
                  {firmandoConsulta ? 'Firmando y cerrando...' : 'Firmar y Cerrar ahora'}
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setCloseGuardOpen(false)
                    setActiveTab('evolucion')
                    setConsultaActivaId(borradorActivo.id)
                  }}
                  className="w-full py-2 px-3 bg-[#f0f7f8] hover:bg-[#e4f3f4] text-[#0e7c86] border border-[#bfe0e3] font-bold rounded-lg"
                >
                  Seguir editando
                </button>
                <button
                  type="button"
                  onClick={async () => {
                    if (!confirm('¿Confirmás descartar este borrador y perder los datos cargados?')) return
                    await handleEliminarConsulta(borradorActivo.id)
                    setCloseGuardOpen(false)
                    onClose()
                  }}
                  className="w-full py-1.5 px-3 bg-white hover:bg-red-50 text-red-700 border border-red-200 font-semibold rounded-lg"
                >
                  Descartar borrador y salir
                </button>
              </div>
            </div>
          </div>
        )}
      </div>
    </div>
  )
}
