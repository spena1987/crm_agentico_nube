'use client'

import React, { useMemo, useState, useRef, useEffect } from 'react'
import { ConsultaOftalmo, RecetaAnteojos, HceConfigMap, HceAjustesGlobales, CuadroKey, CirugiaCompletadaHce } from '../types'
import TagSelectorPopover from '../TagSelectorPopover'
import ComboBuscable from '../ComboBuscable'
import AgudezaVisualCard from './AgudezaVisualCard'
import TabNotasInternas from './TabNotasInternas'
import {
  MOTIVOS,
  USO_LENTES,
  CATARATA,
  CONDUCTAS,
  CIRUGIAS,
  DX_COMUNES,
  CUADROS_CLINICOS_META,
  cuadrosConDatosNoVacios
} from '../catalogos'
import {
  resolveCuadrosForMotivos,
  resolveSugerenciasDx,
  resolveSugerenciasConducta
} from '../hceResolver'
import { parseQuickEntry, QeChip } from '../quickEntryParser'
import { BACKEND_URL, getAuthHeaders } from '@/lib/api'
import { 
  MessageSquare, 
  Video, 
  Sparkles, 
  Glasses, 
  Copy, 
  AlertTriangle, 
  CheckCircle2,
  RotateCcw,
  Pill,
  ClipboardList,
  FileText,
  UserCheck,
  Lock,
  ShieldCheck,
  Mic,
  MicOff,
  Zap,
  PlusCircle,
  X
} from 'lucide-react'
import { useAuth } from '@/context/AuthContext'
import { usePermissions } from '@/hooks/usePermissions'

interface FormConsultaProps {
  consulta: ConsultaOftalmo
  consultaPrevia?: ConsultaOftalmo | null
  hceConfig?: HceConfigMap
  ajustesHce?: HceAjustesGlobales
  onChange: (fields: Partial<ConsultaOftalmo> | ((prev: ConsultaOftalmo) => Partial<ConsultaOftalmo>)) => void
  onOpenResumenWA: () => void
  onOpenVideosWA: (esp?: boolean) => void
  onGenerarRecetaAnteojos?: (receta: Omit<RecetaAnteojos, 'id' | 'paciente_id'>) => Promise<void>
  onOpenDrawer?: (tab: 'farmacos' | 'pedidos' | 'estudios') => void
  cirugiasCompletadas?: CirugiaCompletadaHce[]
}

interface CompactClinicalInputProps {
  value: string | number
  onChange?: (val: string) => void
  readOnly?: boolean
  minCh?: number
  maxCh?: number
  className?: string
  title?: string
  placeholder?: string
}

function CompactClinicalInput({
  value,
  onChange,
  readOnly = false,
  minCh = 5,
  maxCh = 14,
  className = '',
  title,
  placeholder
}: CompactClinicalInputProps) {
  const strValue = value == null ? '' : String(value)
  const chWidth = Math.min(Math.max(strValue.length + 2, minCh), maxCh)
  return (
    <input
      type="text"
      value={strValue}
      readOnly={readOnly}
      onChange={onChange ? e => onChange(e.target.value) : undefined}
      style={{ width: `${chWidth}ch` }}
      title={title}
      placeholder={placeholder}
      className={`min-w-[4ch] border rounded py-0.5 px-1 text-center text-xs font-semibold outline-none transition-[width] duration-75 ${
        readOnly
          ? 'border-[#c3e2e4] bg-[#e4f3f4] text-[#0e7c86] font-bold cursor-default'
          : 'border-[#dde6ec] focus:border-[#0e7c86] bg-white'
      } ${className}`}
    />
  )
}

function AutoTextarea({
  value,
  onChange,
  minRows = 1,
  className = '',
  style,
  ...rest
}: React.TextareaHTMLAttributes<HTMLTextAreaElement> & { minRows?: number }) {
  const ref = useRef<HTMLTextAreaElement | null>(null)
  useEffect(() => {
    const el = ref.current
    if (!el) return
    el.style.height = 'auto'
    el.style.height = `${el.scrollHeight}px`
  }, [value])

  return (
    <textarea
      ref={ref}
      rows={minRows}
      value={value}
      onChange={onChange}
      style={{ overflow: 'hidden', ...style }}
      className={`resize-none ${className}`}
      {...rest}
    />
  )
}

export default function FormConsulta({
  consulta,
  consultaPrevia,
  hceConfig,
  ajustesHce,
  onChange,
  onOpenResumenWA,
  onOpenVideosWA,
  onGenerarRecetaAnteojos,
  onOpenDrawer,
  cirugiasCompletadas
}: FormConsultaProps) {
  const { user } = useAuth()
  const { profile } = usePermissions()

  const enVentanaGracia = Boolean(
    consulta.estado_legal === 'SIGNED' &&
    consulta.grace_until &&
    new Date() < new Date(consulta.grace_until)
  )
  const isReadOnly =
    consulta.estado_legal === 'AMENDED' ||
    (consulta.estado_legal === 'SIGNED' && !enVentanaGracia)

  // Estado Carga Rápida y Dictado por Voz (solo en DRAFT)
  const [qeText, setQeText] = useState('')
  const [qeChips, setQeChips] = useState<QeChip[]>([])
  const [qeWarnings, setQeWarnings] = useState<string[]>([])
  const [dictOn, setDictOn] = useState(false)
  const [dictInterim, setDictInterim] = useState('')
  const [iaLoading, setIaLoading] = useState(false)
  const [iaModal, setIaModal] = useState<{
    resumen: string
    cargaTexto: string
    guardarResumenEnObs: boolean
    sobrescribirConflictos: boolean
  } | null>(null)
  const [addCuadroOpen, setAddCuadroOpen] = useState(false)
  const addCuadroRef = useRef<HTMLDivElement>(null)
  const recRef = useRef<any>(null)

  useEffect(() => {
    const handleOutside = (e: MouseEvent) => {
      if (addCuadroRef.current && !addCuadroRef.current.contains(e.target as Node)) {
        setAddCuadroOpen(false)
      }
    }
    document.addEventListener('mousedown', handleOutside)
    return () => document.removeEventListener('mousedown', handleOutside)
  }, [])

  const motivosSeleccionados = useMemo<string[]>(() => {
    if (Array.isArray(consulta.motivos_consulta) && consulta.motivos_consulta.length > 0) {
      return consulta.motivos_consulta
    }
    if (consulta.motivo_consulta && consulta.motivo_consulta.trim()) {
      // Si es una consulta previa sin motivos_consulta o con datos ya cargados, respetar motivo_consulta
      const conDatos = cuadrosConDatosNoVacios(consulta)
      if (isReadOnly || conDatos.length > 1 || (consulta.cuadros_activos && consulta.cuadros_activos.length > 1)) {
        return consulta.motivo_consulta
          .split(',')
          .map(s => s.trim())
          .filter(Boolean)
      }
    }
    return []
  }, [consulta, isReadOnly])

  const faltaMotivoObligatorio = useMemo(() => {
    if (isReadOnly) return false
    const conDatos = cuadrosConDatosNoVacios(consulta)
    return motivosSeleccionados.length === 0 && conDatos.length <= 1
  }, [isReadOnly, motivosSeleccionados, consulta])

  // Regla de inmutabilidad: SIGNED/AMENDED o consultas sin cuadros_activos ignoran filtros vigentes de /ajustes
  // Preserva estrictamente el orden configurado en consulta.cuadros_activos
  const cuadrosOrdenados = useMemo<CuadroKey[]>(() => {
    if (faltaMotivoObligatorio) {
      return ['motivo_observaciones']
    }
    const conDatos = cuadrosConDatosNoVacios(consulta)
    const baseOrden = consulta.cuadros_activos
      ? consulta.cuadros_activos
      : CUADROS_CLINICOS_META.map(m => m.key)
    const result: CuadroKey[] = ['motivo_observaciones']
    const seen = new Set<CuadroKey>(result)
    for (const k of baseOrden) {
      if (!seen.has(k)) {
        seen.add(k)
        result.push(k)
      }
    }
    for (const k of conDatos) {
      if (!seen.has(k)) {
        seen.add(k)
        const idxConducta = result.indexOf('conducta')
        if (idxConducta >= 0) {
          result.splice(idxConducta, 0, k)
        } else {
          result.push(k)
        }
      }
    }
    return result
  }, [consulta, faltaMotivoObligatorio])

  const cuadrosVisibles = useMemo<Set<CuadroKey>>(() => {
    return new Set<CuadroKey>(cuadrosOrdenados)
  }, [cuadrosOrdenados])

  const isCuadroVisible = (key: CuadroKey) => {
    if (key === 'motivo_observaciones') return true
    if (faltaMotivoObligatorio) return false
    return cuadrosVisibles.has(key)
  }

  const mergeCuadrosPreservingOrder = (base: CuadroKey[], extras: CuadroKey[]): CuadroKey[] => {
    const out = [...base]
    const seen = new Set<CuadroKey>(out)
    for (const k of extras) {
      if (!seen.has(k)) {
        seen.add(k)
        const idxConducta = out.indexOf('conducta')
        if (idxConducta >= 0 && k !== 'conducta') {
          out.splice(idxConducta, 0, k)
        } else {
          out.push(k)
        }
      }
    }
    return out
  }

  const handleMotivosChange = (nuevosMotivos: string[]) => {
    if (isReadOnly) return
    const resolved = resolveCuadrosForMotivos(nuevosMotivos, hceConfig, ajustesHce)
    let ordered: CuadroKey[] = resolved.cuadros
    if (nuevosMotivos.length === 0 && consulta.cuadros_activos) {
      ordered = mergeCuadrosPreservingOrder(ordered, consulta.cuadros_activos)
    }
    ordered = mergeCuadrosPreservingOrder(ordered, cuadrosConDatosNoVacios(consulta))
    const incluyePostop = resolved.esPostop
    const patch: Partial<ConsultaOftalmo> = {
      motivos_consulta: nuevosMotivos,
      motivo_consulta: nuevosMotivos.join(', '),
      cuadros_activos: ordered
    }
    if (incluyePostop && cirugiasCompletadas && cirugiasCompletadas.length > 0) {
      const actual = consulta.datos_postop
      const camposVacios = !actual?.fecha_cx && !actual?.cx_realizada
      const esPlaceholder =
        actual?.cx_realizada === 'Facoemulsificacion + LIO' &&
        actual?.fecha_cx === new Date().toISOString().slice(0, 10)
      if (camposVacios || esPlaceholder) {
        const latest = cirugiasCompletadas[0]
        patch.datos_postop = {
          ...(actual || {}),
          fecha_cx: latest.fecha_cx || '',
          ojo: (latest.ojo as 'OD' | 'OI' | 'AO') || 'OD',
          cx_realizada: latest.cx_realizada || ''
        }
      }
    }
    onChange(patch)
  }

  const handleAgregarCuadro = (key: CuadroKey) => {
    if (isReadOnly) return
    const next = mergeCuadrosPreservingOrder(cuadrosOrdenados, [key])
    onChange({ cuadros_activos: next })
    setAddCuadroOpen(false)
  }

  const deepMergeNonDestructive = (base: any, patch: any, overwrite: boolean): any => {
    if (!patch || typeof patch !== 'object' || Array.isArray(patch)) {
      return overwrite || base == null || base === '' ? patch : base
    }
    const out = { ...(base || {}) }
    for (const [k, v] of Object.entries(patch)) {
      if (v === undefined) continue
      if (v && typeof v === 'object' && !Array.isArray(v)) {
        out[k] = deepMergeNonDestructive(out[k], v, overwrite)
      } else if (overwrite || out[k] == null || out[k] === '') {
        out[k] = v
      }
    }
    return out
  }

  const aplicarQuickEntry = (texto: string, overwrite = true, extraObsResumen?: string) => {
    if (isReadOnly || !texto.trim()) return
    const parsed = parseQuickEntry(texto)
    const nextPatch = deepMergeNonDestructive(consulta, parsed.patch, overwrite)
    if (extraObsResumen) {
      const prevObs = (nextPatch.observaciones_consulta || '').trim()
      nextPatch.observaciones_consulta = prevObs ? `${prevObs}\n${extraObsResumen}` : extraObsResumen
    }
    const nextCuadros = mergeCuadrosPreservingOrder(cuadrosOrdenados, parsed.cuadrosActivados)
    onChange({ ...nextPatch, cuadros_activos: nextCuadros })
    setQeChips(parsed.chips)
    setQeWarnings(parsed.warnings)
  }

  const toggleDictado = () => {
    if (isReadOnly) return
    if (dictOn) {
      setDictOn(false)
      try { recRef.current?.stop() } catch {}
      return
    }
    const SR = (window as any).SpeechRecognition || (window as any).webkitSpeechRecognition
    if (!SR) {
      setQeWarnings(['Tu navegador no soporta dictado por voz (usá Chrome o Edge, o escribí directo en Carga Rápida).'])
      return
    }
    const rec = new SR()
    rec.lang = 'es-AR'
    rec.continuous = true
    rec.interimResults = true
    rec.onresult = (e: any) => {
      let finals = ''
      let interim = ''
      for (let i = e.resultIndex; i < e.results.length; i++) {
        const tr = e.results[i][0].transcript
        if (e.results[i].isFinal) finals += tr + ' '
        else interim += tr
      }
      if (finals.trim()) {
        setQeText(prev => (prev ? `${prev.trim()} ${finals.trim()}` : finals.trim()))
      }
      setDictInterim(interim)
    }
    rec.onerror = () => {
      setDictOn(false)
      setQeWarnings(['No se pudo acceder al micrófono. Verificá permisos del navegador.'])
    }
    rec.onend = () => {
      setDictOn(false)
      setDictInterim('')
    }
    recRef.current = rec
    setDictOn(true)
    try { rec.start() } catch {}
  }

  const handleResumirConIA = async () => {
    if (isReadOnly || !qeText.trim() || iaLoading) return
    setIaLoading(true)
    setQeWarnings([])
    try {
      const res = await fetch(`${BACKEND_URL}/api/oftalmo/dictado-resumir`, {
        method: 'POST',
        headers: await getAuthHeaders(),
        body: JSON.stringify({ texto: qeText })
      })
      if (!res.ok) throw new Error(`HTTP ${res.status}`)
      const data = await res.json()
      setIaModal({
        resumen: data.resumen || '',
        cargaTexto: data.carga_rapida_texto || '',
        guardarResumenEnObs: true,
        sobrescribirConflictos: false
      })
    } catch {
      setQeWarnings(['El resumen IA no respondió; aplicando parser local directo sobre la transcripción.'])
      aplicarQuickEntry(qeText, false)
    } finally {
      setIaLoading(false)
    }
  }

  const diasPostopCalc = useMemo(() => {
    const fechaCx = consulta.datos_postop?.fecha_cx
    const fechaVisita = consulta.fecha
    if (!fechaCx || !fechaVisita) return ''
    const fCx = new Date(fechaCx)
    const fV = new Date(fechaVisita)
    const diff = Math.round((fV.getTime() - fCx.getTime()) / 86400000)
    if (isNaN(diff)) return ''
    if (diff === 0) return 'el mismo día'
    if (diff === 1) return '1 día'
    if (diff < 0) return 'cirugía posterior (revisar)'
    if (diff < 30) return `${diff} días`
    if (diff < 365) return `${diff} días (${(diff / 30.44).toFixed(1)} meses)`
    return `${diff} días (${(diff / 365.25).toFixed(1)} años)`
  }, [consulta.datos_postop?.fecha_cx, consulta.fecha])

  // Autocompletar profesional si viene vacio (solo en borradores editables)
  useEffect(() => {
    const currentUserName = profile?.geclisa_prestador_nombre || profile?.nombre_completo || user?.email?.split('@')[0] || ''
    if (!isReadOnly && currentUserName && !consulta.profesional_nombre) {
      onChange({ profesional_nombre: currentUserName })
    }
  }, [profile, user, consulta.profesional_nombre, isReadOnly])
  const [generandoReceta, setGenerandoReceta] = useState(false)
  const [recetaGeneradaOk, setRecetaGeneradaOk] = useState(false)

  // Auto-resize para observaciones de la consulta
  const obsConsultaRef = useRef<HTMLTextAreaElement>(null)
  useEffect(() => {
    if (obsConsultaRef.current) {
      obsConsultaRef.current.style.height = 'auto'
      obsConsultaRef.current.style.height = `${Math.min(Math.max(obsConsultaRef.current.scrollHeight, 26), 130)}px`
    }
  }, [consulta.observaciones_consulta])

  // Auto-resize para indicaciones al paciente
  const indicacionesRef = useRef<HTMLTextAreaElement>(null)
  useEffect(() => {
    if (indicacionesRef.current) {
      indicacionesRef.current.style.height = 'auto'
      indicacionesRef.current.style.height = `${Math.min(Math.max(indicacionesRef.current.scrollHeight, 36), 140)}px`
    }
  }, [consulta.indicaciones_texto])

  const updateNested = (parentKey: keyof ConsultaOftalmo, subKey: string, val: any) => {
    onChange(prev => {
      const parentObj = (prev[parentKey] as Record<string, any>) || {}
      return {
        [parentKey]: {
          ...parentObj,
          [subKey]: val
        }
      }
    })
  }

  const updateEyeNested = (parentKey: keyof ConsultaOftalmo, eye: 'od' | 'oi', subKey: string, val: any) => {
    onChange(prev => {
      const parentObj = (prev[parentKey] as Record<string, any>) || {}
      const eyeObj = (parentObj[eye] as Record<string, any>) || {}
      return {
        [parentKey]: {
          ...parentObj,
          [eye]: {
            ...eyeObj,
            [subKey]: val
          }
        }
      }
    })
  }

  const rxOd = consulta.refraccion?.od || {}
  const rxOi = consulta.refraccion?.oi || {}

  const calcEE = (esfStr?: string, cilStr?: string) => {
    const e = parseFloat(String(esfStr || '').replace(',', '.'))
    const c = parseFloat(String(cilStr || '').replace(',', '.'))
    if (isNaN(e) && isNaN(c)) return ''
    return ((isNaN(e) ? 0 : e) + (isNaN(c) ? 0 : c) / 2).toFixed(2)
  }

  const eeOd = useMemo(() => calcEE(rxOd.esf, rxOd.cil), [rxOd.esf, rxOd.cil])
  const eeOi = useMemo(() => calcEE(rxOi.esf, rxOi.cil), [rxOi.esf, rxOi.cil])

  const modoSo = consulta.superficie_ocular?.modo || 'ao'
  const modoBmc = consulta.biomicroscopia?.modo || 'ao'
  const modoFo = consulta.fondo_ojo?.modo || 'ao'
  const modoPlan = consulta.conducta?.modo_plan || 'ao'

  const toggleDual = (section: 'so' | 'bmc' | 'fo' | 'plan') => {
    if (section === 'so') {
      const nuevo = modoSo === 'ao' ? 'sep' : 'ao'
      updateNested('superficie_ocular', 'modo', nuevo)
    } else if (section === 'bmc') {
      const nuevo = modoBmc === 'ao' ? 'sep' : 'ao'
      updateNested('biomicroscopia', 'modo', nuevo)
    } else if (section === 'fo') {
      const nuevo = modoFo === 'ao' ? 'sep' : 'ao'
      updateNested('fondo_ojo', 'modo', nuevo)
    } else if (section === 'plan') {
      const nuevo = modoPlan === 'ao' ? 'sep' : 'ao'
      updateNested('conducta', 'modo_plan', nuevo)
    }
  }

  // Duplicar Refracción OD -> OI
  const handleCopiarOdAOi = () => {
    const od = consulta.refraccion?.od || {}
    onChange({
      refraccion: {
        od: {
          esf: od.esf || '',
          cil: od.cil || '',
          eje: od.eje || '',
          add: od.add || ''
        },
        oi: {
          esf: od.esf || '',
          cil: od.cil || '',
          eje: od.eje || '',
          add: od.add || ''
        }
      }
    })
  }

  // Sincronización automática de Adición OD -> OI si OI está vacío o sincronizado
  const handleUpdateAddOd = (val: string) => {
    const prevOd = consulta.refraccion?.od || {}
    const prevOi = consulta.refraccion?.oi || {}
    const debeSincronizarOi = !prevOi.add || prevOi.add === prevOd.add
    onChange({
      refraccion: {
        od: { ...prevOd, add: val },
        oi: debeSincronizarOi ? { ...prevOi, add: val } : prevOi
      }
    })
  }


  // Traer Refraccion de la visita previa
  const handleTraerRefraccionPrevia = () => {
    if (!consultaPrevia?.refraccion) return
    const prevRx = consultaPrevia.refraccion
    onChange({
      refraccion: {
        od: { ...(prevRx.od || {}) },
        oi: { ...(prevRx.oi || {}) }
      },
      lentes_anteriores: consultaPrevia.lentes_anteriores ? { ...consultaPrevia.lentes_anteriores } : consulta.lentes_anteriores
    })
  }

  // Prescripción Óptica 1-Clic
  const handleGenerarReceta1Clic = async () => {
    if (!onGenerarRecetaAnteojos) return
    const od = consulta.refraccion?.od || {}
    const oi = consulta.refraccion?.oi || {}

    const calcCercaEsf = (esfStr?: string, addStr?: string) => {
      const e = parseFloat(String(esfStr || '').replace(',', '.'))
      const a = parseFloat(String(addStr || '').replace(',', '.'))
      if (isNaN(e) && isNaN(a)) return ''
      const total = (isNaN(e) ? 0 : e) + (isNaN(a) ? 0 : a)
      return total > 0 ? `+${total.toFixed(2)}` : total.toFixed(2)
    }

    const tieneAdd = !!(od.add?.trim() || oi.add?.trim())
    const cercaOdEsf = calcCercaEsf(od.esf, od.add)
    const cercaOiEsf = calcCercaEsf(oi.esf, oi.add)

    let tipoCristal = 'Monofocales'
    if (tieneAdd) {
      if (consulta.lentes_anteriores?.tipo?.toLowerCase().includes('bifocal')) {
        tipoCristal = 'Bifocales'
      } else {
        tipoCristal = 'Multifocales / progresivos'
      }
    } else if (consulta.lentes_anteriores?.tipo) {
      tipoCristal = consulta.lentes_anteriores.tipo
    }

    const obsArray: string[] = []
    if (consulta.lentes_anteriores?.tipo) {
      obsArray.push(`Uso previo: ${consulta.lentes_anteriores.tipo}`)
    }
    if (consulta.estabilidad_refractiva) {
      obsArray.push(`Estabilidad: ${consulta.estabilidad_refractiva}`)
    }
    const observaciones = obsArray.join('. ')

    const payload: Omit<RecetaAnteojos, 'id' | 'paciente_id'> = {
      consulta_id: consulta.id,
      fecha: consulta.fecha || new Date().toISOString().slice(0, 10),
      tipo_lente: tipoCristal,
      tipo_cristal: tipoCristal,
      od_esfera: od.esf || '',
      od_cilindro: od.cil || '',
      od_eje: od.eje || '',
      od_adicion: od.add || '',
      oi_esfera: oi.esf || '',
      oi_cilindro: oi.cil || '',
      oi_eje: oi.eje || '',
      oi_adicion: oi.add || '',
      observaciones,
      indicaciones_optico: observaciones,
      lejos: {
        od: { esf: od.esf || '', cil: od.cil || '', eje: od.eje || '', dnp: '' },
        oi: { esf: oi.esf || '', cil: oi.cil || '', eje: oi.eje || '', dnp: '' }
      },
      cerca: {
        od: { esf: tieneAdd ? cercaOdEsf : '', cil: tieneAdd ? (od.cil || '') : '', eje: tieneAdd ? (od.eje || '') : '', dnp: '' },
        oi: { esf: tieneAdd ? cercaOiEsf : '', cil: tieneAdd ? (oi.cil || '') : '', eje: tieneAdd ? (oi.eje || '') : '', dnp: '' }
      }
    }

    try {
      setGenerandoReceta(true)
      await onGenerarRecetaAnteojos(payload)
      setRecetaGeneradaOk(true)
      setTimeout(() => setRecetaGeneradaOk(false), 4000)
    } finally {
      setGenerandoReceta(false)
    }
  }

  // Macro Examen Normal AO (1-Clic)
  const handleCargarExamenNormalAO = () => {
    onChange({
      superficie_ocular: {
        ...(consulta.superficie_ocular || {}),
        modo: 'ao',
        od: { but: '10', tin: 'Negativa', mei: 'Normal y clara' },
        oi: { but: '10', tin: 'Negativa', mei: 'Normal y clara' },
        blef: 'No',
        demodex: 'No',
        frota: 'No'
      },
      biomicroscopia: {
        ...(consulta.biomicroscopia || {}),
        modo: 'ao',
        od: 'Córnea transparente, cámara anterior profunda, libre de Tyndall y Flare, iris regular, cristalino transparente, pupila reactiva.',
        oi: 'Córnea transparente, cámara anterior profunda, libre de Tyndall y Flare, iris regular, cristalino transparente, pupila reactiva.',
        cat_od: 'Transparente',
        cat_oi: 'Transparente',
        dilata: 'Buena'
      },
      fondo_ojo: {
        ...(consulta.fondo_ojo || {}),
        modo: 'ao',
        od: 'Papila de bordes netos, coloración rosada fisiológica, excavación 0.3, mácula con brillo foveal conservado, retina aplicada, vasos de calibre y trayecto normales.',
        oi: 'Papila de bordes netos, coloración rosada fisiológica, excavación 0.3, mácula con brillo foveal conservado, retina aplicada, vasos de calibre y trayecto normales.'
      }
    })
  }

  // Presets Agudeza Visual
  const handleSetAvPresetLejos = (valor: string) => {
    const curAv = consulta.agudeza_visual || {}
    onChange({
      agudeza_visual: {
        ...curAv,
        od: { ...(curAv.od || {}), sc: valor },
        oi: { ...(curAv.oi || {}), sc: valor },
        ao: { ...(curAv.ao || {}), sc: valor }
      }
    })
  }

  const handleSetAvPresetCerca = (valor: string) => {
    const curAv = consulta.agudeza_visual || {}
    onChange({
      agudeza_visual: {
        ...curAv,
        cerca_od: { ...((curAv as any).cerca_od || {}), sc: valor },
        cerca_oi: { ...((curAv as any).cerca_oi || {}), sc: valor },
        cerca_ao: { ...((curAv as any).cerca_ao || {}), sc: valor }
      }
    })
  }

  // Helper alerta PIO
  const isHighPio = (val?: string) => {
    if (!val) return false
    const num = parseFloat(String(val).replace(',', '.'))
    return !isNaN(num) && num >= 21
  }

  const hayPioElevada = 
    isHighPio(consulta.presion_intraocular?.od?.aire) ||
    isHighPio(consulta.presion_intraocular?.od?.apl) ||
    isHighPio(consulta.presion_intraocular?.oi?.aire) ||
    isHighPio(consulta.presion_intraocular?.oi?.apl)

  return (
    <div className="space-y-3 text-[#16323f]">
      {/* Banner de Consulta Firmada e Inmutable (Ley 26.529) */}
      {isReadOnly ? (
        <div className="bg-emerald-50 border border-emerald-300 rounded-xl p-3 flex flex-wrap items-center justify-between gap-2 text-xs text-emerald-950 shadow-sm animate-in fade-in">
          <div className="flex items-center gap-2.5">
            <div className="p-1.5 bg-emerald-100 rounded-lg text-emerald-800">
              <Lock className="w-4 h-4" />
            </div>
            <div>
              <div className="font-extrabold text-emerald-900 flex items-center gap-2">
                <span>Consulta Médica Firmada y Cerrada</span>
                <span className="text-[10px] uppercase font-bold px-2 py-0.2 bg-emerald-200/60 text-emerald-800 rounded">
                  Inmutable · Ley 26.529
                </span>
              </div>
              <div className="text-[11px] text-emerald-700 mt-0.5">
                Firmada {consulta.signed_at ? new Date(consulta.signed_at).toLocaleString('es-AR') : 'recientemente'} por <strong>{consulta.profesional_nombre}</strong> {consulta.profesional_matricula ? `(M.P. ${consulta.profesional_matricula})` : ''}.
              </div>
            </div>
          </div>
          {consulta.signature_sha256 && (
            <div className="flex items-center gap-1.5 bg-white/90 border border-emerald-200 px-2.5 py-1 rounded-md text-[10px] font-mono text-emerald-800" title={`Hash canónico SHA-256:\n${consulta.signature_sha256}`}>
              <ShieldCheck className="w-3.5 h-3.5 text-emerald-600" />
              <span>SHA: {consulta.signature_sha256.slice(0, 16)}...</span>
            </div>
          )}
        </div>
      ) : enVentanaGracia ? (
        <div className="bg-amber-50 border border-amber-300 rounded-xl px-3 py-2 flex flex-wrap items-center justify-between gap-2 text-xs text-amber-950 shadow-xs">
          <div className="flex items-center gap-2">
            <ShieldCheck className="w-4 h-4 text-amber-700 flex-shrink-0" />
            <span>
              <strong>Ventana de edición activa:</strong> podés completar o corregir esta evolución hasta{' '}
              <strong>{new Date(consulta.grace_until!).toLocaleString('es-AR')}</strong> y luego presionar{' '}
              <em>Actualizar evolución e inyección en Geclisa</em>.
            </span>
          </div>
        </div>
      ) : null}

      {/* Barra de Carga Rápida (en DRAFT o dentro de ventana de gracia) */}
      {!isReadOnly && (
        <div className={`bg-white border border-[#bfe0e3] rounded-lg p-2.5 shadow-xs space-y-1.5 ${faltaMotivoObligatorio ? 'opacity-60' : ''}`}>
          <div ref={addCuadroRef} className="flex flex-wrap items-center justify-between gap-2 relative">
            <div className="flex flex-wrap items-center gap-1.5">
              <div className="flex items-center gap-1.5 text-[11px] font-black uppercase text-[#0e7c86] mr-1">
                <Zap className="w-3.5 h-3.5" />
                <span>Carga rápida</span>
              </div>
              <button
                type="button"
                disabled={faltaMotivoObligatorio}
                onClick={() => aplicarQuickEntry(qeText, true)}
                className="px-2.5 py-1 bg-[#0e7c86] hover:bg-[#0a636b] text-white rounded text-[11px] font-bold disabled:opacity-50"
              >
                Cargar (Ctrl+Enter)
              </button>
              <button
                type="button"
                disabled={faltaMotivoObligatorio}
                onClick={toggleDictado}
                className={`px-2 py-1 rounded text-[11px] font-bold border flex items-center justify-center gap-1 disabled:opacity-50 ${
                  dictOn
                    ? 'bg-red-600 text-white border-red-600 animate-pulse'
                    : 'bg-white text-red-700 border-red-200 hover:bg-red-50'
                }`}
              >
                {dictOn ? <MicOff className="w-3 h-3" /> : <Mic className="w-3 h-3" />}
                {dictOn ? 'Detener' : 'Dictar'}
              </button>
              <button
                type="button"
                disabled={!qeText.trim() || iaLoading}
                onClick={handleResumirConIA}
                className="px-2 py-1 rounded text-[11px] font-bold bg-indigo-50 text-indigo-700 border border-indigo-200 hover:bg-indigo-100 disabled:opacity-50"
                title="Resumir dictado con IA y prellenar borrador"
              >
                {iaLoading ? 'IA...' : 'IA'}
              </button>
              <button
                type="button"
                disabled={faltaMotivoObligatorio}
                onClick={handleCargarExamenNormalAO}
                className="px-2.5 py-1 text-[11px] font-bold bg-emerald-600 hover:bg-emerald-700 text-white rounded flex items-center gap-1 shadow-xs disabled:opacity-50 disabled:cursor-not-allowed transition-colors"
                title="Pre-carga automática de hallazgos fisiológicos normales bilaterales (AO)"
              >
                <Sparkles className="w-3.5 h-3.5" />
                Cargar Examen Normal AO
              </button>
              <button
                type="button"
                disabled={faltaMotivoObligatorio}
                onClick={() => setAddCuadroOpen(o => !o)}
                className="px-2.5 py-1 text-[11px] font-bold bg-[#f0f7f8] hover:bg-[#e4f3f4] text-[#0e7c86] border border-[#bfe0e3] rounded flex items-center gap-1 disabled:opacity-50 disabled:cursor-not-allowed"
              >
                <PlusCircle className="w-3.5 h-3.5" />
                Agregar cuadro clínico
              </button>
            </div>
            {addCuadroOpen && (
              <div className="absolute right-0 top-full mt-1 z-50 w-64 bg-white border border-[#dde6ec] rounded-lg shadow-xl p-1.5 max-h-72 overflow-y-auto">
                {CUADROS_CLINICOS_META.filter(m => !m.siempreVisible && !isCuadroVisible(m.key)).map(m => (
                  <button
                    key={m.key}
                    type="button"
                    onClick={() => handleAgregarCuadro(m.key)}
                    className="w-full text-left px-2.5 py-1.5 text-xs hover:bg-[#e7f4f5] hover:text-[#0a636b] rounded font-medium"
                  >
                    + {m.label}
                  </button>
                ))}
                {CUADROS_CLINICOS_META.every(m => m.siempreVisible || isCuadroVisible(m.key)) && (
                  <div className="px-2.5 py-2 text-[11px] text-slate-400">Todos los cuadros ya están visibles</div>
                )}
              </div>
            )}
          </div>

          <AutoTextarea
            minRows={1}
            disabled={faltaMotivoObligatorio}
            value={qeText + (dictInterim ? ` ${dictInterim}` : '')}
            onChange={e => setQeText(e.target.value)}
            onKeyDown={e => {
              if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') {
                e.preventDefault()
                aplicarQuickEntry(qeText, true)
              }
            }}
            placeholder={faltaMotivoObligatorio ? 'Elegí primero un motivo de consulta para habilitar la carga rápida...' : 'Escribí o dictá valores de AV, Rx, ARM, K, PIO, Paq, BMC, FO, Dx o indicaciones...'}
            className="w-full border border-[#dde6ec] rounded px-2.5 py-1.5 text-xs focus:border-[#0e7c86] outline-none disabled:bg-slate-50"
          />

          {(qeChips.length > 0 || qeWarnings.length > 0) && (
            <div className="flex flex-wrap items-center gap-1.5 pt-0.5">
              {qeChips.map((ch, idx) => (
                <span
                  key={`${ch.key}_${idx}`}
                  className="text-[11px] px-2 py-0.5 rounded-full bg-emerald-50 text-emerald-800 border border-emerald-200 font-semibold"
                >
                  ✓ {ch.label}: <strong>{ch.value}</strong>
                </span>
              ))}
              {qeWarnings.map((w, idx) => (
                <span
                  key={`w_${idx}`}
                  className="text-[11px] px-2 py-0.5 rounded-full bg-amber-50 text-amber-800 border border-amber-200 font-semibold"
                >
                  ⚠ {w}
                </span>
              ))}
              <button
                type="button"
                onClick={() => { setQeChips([]); setQeWarnings([]) }}
                className="text-[10px] text-slate-400 hover:text-slate-700 ml-1"
              >
                ocultar
              </button>
            </div>
          )}
        </div>
      )}

      {/* Modal de confirmación de resumen IA (merge no destructivo) */}
      {iaModal && (
        <div className="fixed inset-0 z-50 bg-black/50 flex items-center justify-center p-4">
          <div className="bg-white rounded-xl border border-[#dde6ec] shadow-2xl max-w-2xl w-full p-4 space-y-3 text-xs">
            <div className="flex items-center justify-between border-b border-[#eef3f6] pb-2">
              <h3 className="font-black text-sm text-[#16323f]">Confirmar Resumen IA del Dictado</h3>
              <button type="button" onClick={() => setIaModal(null)} className="text-slate-400 hover:text-slate-700">
                <X className="w-4 h-4" />
              </button>
            </div>
            <div className="space-y-1">
              <label className="font-bold text-[#728a99] uppercase text-[10px]">Resumen clínico</label>
              <textarea
                rows={4}
                value={iaModal.resumen}
                onChange={e => setIaModal({ ...iaModal, resumen: e.target.value })}
                className="w-full border border-[#dde6ec] rounded p-2 text-xs"
              />
            </div>
            <div className="space-y-1">
              <label className="font-bold text-[#728a99] uppercase text-[10px]">Valores canónicos para Carga Rápida</label>
              <textarea
                rows={4}
                value={iaModal.cargaTexto}
                onChange={e => setIaModal({ ...iaModal, cargaTexto: e.target.value })}
                className="w-full border border-[#dde6ec] rounded p-2 text-xs font-mono"
              />
            </div>
            <div className="flex flex-wrap gap-4 pt-1">
              <label className="flex items-center gap-1.5 cursor-pointer">
                <input
                  type="checkbox"
                  checked={iaModal.guardarResumenEnObs}
                  onChange={e => setIaModal({ ...iaModal, guardarResumenEnObs: e.target.checked })}
                  className="accent-[#0e7c86]"
                />
                <span>Agregar resumen a Observaciones de la consulta</span>
              </label>
              <label className="flex items-center gap-1.5 cursor-pointer">
                <input
                  type="checkbox"
                  checked={iaModal.sobrescribirConflictos}
                  onChange={e => setIaModal({ ...iaModal, sobrescribirConflictos: e.target.checked })}
                  className="accent-[#0e7c86]"
                />
                <span>Sobrescribir campos ya cargados en el borrador</span>
              </label>
            </div>
            <div className="flex justify-end gap-2 pt-2 border-t border-[#eef3f6]">
              <button type="button" onClick={() => setIaModal(null)} className="px-3 py-1.5 rounded border border-slate-200 font-semibold">
                Descartar
              </button>
              <button
                type="button"
                onClick={() => {
                  aplicarQuickEntry(
                    iaModal.cargaTexto,
                    iaModal.sobrescribirConflictos,
                    iaModal.guardarResumenEnObs ? iaModal.resumen : undefined
                  )
                  setIaModal(null)
                }}
                className="px-4 py-1.5 rounded bg-[#0e7c86] hover:bg-[#0a636b] text-white font-bold"
              >
                Aplicar al borrador
              </button>
            </div>
          </div>
        </div>
      )}

      <fieldset disabled={isReadOnly} className="contents">
      {/* 1. Datos de la consulta (Compacto y Ergonómico) */}
      <div className="bg-white border border-[#dde6ec] rounded-lg p-2.5 shadow-xs space-y-1.5">
        <div className="flex items-center justify-between">
          <h2 className="text-[10px] font-black uppercase text-[#0e7c86] tracking-wider flex items-center gap-1">
            <span>Consulta Médica</span>
          </h2>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-12 gap-1.5 text-xs items-end">
          <div className={`${(consulta.tipo === 'postop' || cuadrosVisibles.has('datos_cirugia_postop')) ? 'md:col-span-12' : 'md:col-span-9'} ${faltaMotivoObligatorio ? 'ring-2 ring-amber-400 rounded-md p-1 bg-amber-50/40' : ''}`}>
            <label className="text-[8.5px] uppercase font-bold text-[#8ba0ae] block mb-0.5">
              Motivos de consulta <span className="text-red-600 font-black">* Obligatorio</span>
            </label>
            <TagSelectorPopover
              catKey="motivos"
              configItems={hceConfig?.motivos?.items}
              values={motivosSeleccionados}
              onChange={handleMotivosChange}
              placeholder="elegir motivos de consulta..."
              label="Motivos de consulta"
              disabled={isReadOnly}
            />
          </div>
          {!(consulta.tipo === 'postop' || cuadrosVisibles.has('datos_cirugia_postop')) && (
            <div className="md:col-span-3">
              <label className="text-[8.5px] uppercase font-bold text-[#8ba0ae] block mb-0.5">Derivado por</label>
              <input
                type="text"
                value={consulta.derivado_por || ''}
                onChange={e => onChange({ derivado_por: e.target.value })}
                className="w-full border border-[#dde6ec] rounded px-2 py-1 focus:border-[#0e7c86] outline-none text-xs"
              />
            </div>
          )}
          <div className="md:col-span-12 pt-0.5">
            <label className="text-[8.5px] uppercase font-bold text-[#8ba0ae] block mb-0.5">
              Observaciones
            </label>
            <AutoTextarea
              minRows={1}
              placeholder="anotaciones clínicas, síntomas referidos o evolución de hoy (se amplía dinámicamente)..."
              value={consulta.observaciones_consulta || ''}
              onChange={e => onChange({ observaciones_consulta: e.target.value })}
              className="w-full border border-[#dde6ec] rounded px-2 py-1 text-xs focus:border-[#0e7c86] outline-none leading-relaxed"
              style={{ minHeight: '28px' }}
            />
          </div>
        </div>
      </div>

      {faltaMotivoObligatorio && (
        <div className="bg-amber-50 border border-amber-300 rounded-lg p-5 text-center space-y-1.5">
          <div className="text-xs font-extrabold text-amber-900 flex items-center justify-center gap-1.5">
            <AlertTriangle className="w-4 h-4 text-amber-600" />
            <span>Seleccioná al menos un motivo de consulta para iniciar la evolución</span>
          </div>
          <p className="text-[11px] text-amber-800">
            Los cuadros clínicos (Agudeza Visual, Refracción, PIO, Biomicroscopía, Conducta, etc.) se habilitarán automáticamente según el motivo elegido.
          </p>
        </div>
      )}
      </fieldset>

      {/* CUADROS CLÍNICOS DINÁMICOS EN FLUJO CONTINUO (RESPETA ORDEN ESTRICTO) */}
      {!faltaMotivoObligatorio && (
      <div className="flex flex-wrap gap-2.5 items-stretch">
        {cuadrosOrdenados
          .filter(k => k !== 'motivo_observaciones')
          .map(cuadroKey => {
            switch (cuadroKey) {
              case 'datos_cirugia_postop':
                return (
        <div key={cuadroKey} className="basis-full w-full bg-white border border-[#dde6ec] rounded-lg p-3 shadow-xs space-y-2 text-xs">
          <fieldset disabled={isReadOnly} className="contents">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#eef3f6] pb-1">
            <h2 className="text-xs font-black uppercase text-[#1a7f4b] tracking-wider">
              Datos de Cirugía (Postoperatorio)
            </h2>
            {cirugiasCompletadas && cirugiasCompletadas.length > 0 && (
              <div className="flex flex-wrap items-center gap-1">
                <span className="text-[10px] font-bold text-[#728a99] mr-0.5">Cirugías realizadas:</span>
                {cirugiasCompletadas.map((cx) => {
                  const activa =
                    consulta.datos_postop?.fecha_cx === cx.fecha_cx &&
                    consulta.datos_postop?.ojo === cx.ojo &&
                    consulta.datos_postop?.cx_realizada === cx.cx_realizada
                  return (
                    <button
                      key={cx.turno_id}
                      type="button"
                      disabled={isReadOnly}
                      onClick={() =>
                        onChange({
                          datos_postop: {
                            ...(consulta.datos_postop || {}),
                            fecha_cx: cx.fecha_cx || '',
                            ojo: (cx.ojo as 'OD' | 'OI' | 'AO') || 'OD',
                            cx_realizada: cx.cx_realizada || ''
                          }
                        })
                      }
                      className={`text-[10px] font-bold px-2 py-0.5 rounded-full border transition-colors ${
                        activa
                          ? 'bg-[#1a7f4b] text-white border-[#1a7f4b]'
                          : 'bg-[#f4fbf7] text-[#1a7f4b] border-[#b8e5cb] hover:bg-[#e6f5ec]'
                      }`}
                      title={`${cx.fecha_cx || ''} · ${cx.ojo || ''} · ${cx.cx_realizada || ''}`}
                    >
                      {cx.ojo || 'CX'} · {cx.fecha_cx ? cx.fecha_cx.slice(5).split('-').reverse().join('/') : 's/f'}
                    </button>
                  )
                })}
              </div>
            )}
          </div>
          <div className="grid grid-cols-1 md:grid-cols-12 gap-2">
            <div className="md:col-span-2">
              <label className="text-[9px] uppercase font-bold text-[#728a99] block mb-0.5">Fecha Cirugía</label>
              <input
                type="date"
                value={consulta.datos_postop?.fecha_cx || ''}
                onChange={e => updateNested('datos_postop', 'fecha_cx', e.target.value)}
                className="w-full border border-[#dde6ec] rounded px-2 py-1 text-xs"
              />
            </div>
            <div className="md:col-span-2">
              <label className="text-[9px] uppercase font-bold text-[#728a99] block mb-0.5">Postoperatorio</label>
              <input
                type="text"
                readOnly
                value={diasPostopCalc}
                className="w-full border border-[#c3e2e4] bg-[#e4f3f4] text-[#0e7c86] font-bold rounded px-2 py-1 text-xs"
              />
            </div>
            <div className="md:col-span-4">
              <label className="text-[9px] uppercase font-bold text-[#728a99] block mb-0.5">Cirugía realizada</label>
              <ComboBuscable
                value={consulta.datos_postop?.cx_realizada || ''}
                onChange={val => updateNested('datos_postop', 'cx_realizada', val)}
                items={hceConfig?.cirugias?.items}
                fallbackOptions={CIRUGIAS}
                disabled={isReadOnly}
                placeholder="elegir cirugía..."
              />
            </div>
            <div className="md:col-span-1">
              <label className="text-[9px] uppercase font-bold text-[#728a99] block mb-0.5">Ojo</label>
              <select
                value={consulta.datos_postop?.ojo || ''}
                onChange={e => updateNested('datos_postop', 'ojo', e.target.value)}
                className="w-full border border-[#dde6ec] rounded px-1.5 py-1 text-xs bg-white"
              >
                <option value=""></option>
                <option value="OD">OD</option>
                <option value="OI">OI</option>
                <option value="AO">AO</option>
              </select>
            </div>
            <div className="md:col-span-3">
              <label className="text-[9px] uppercase font-bold text-[#728a99] block mb-0.5">Cirujano/a</label>
              <input
                type="text"
                value={consulta.datos_postop?.cirujano || ''}
                onChange={e => updateNested('datos_postop', 'cirujano', e.target.value)}
                className="w-full border border-[#dde6ec] rounded px-2 py-1 text-xs"
              />
            </div>
          </div>
          </fieldset>
        </div>
                )

              case 'agudeza_visual':
                return (
        <div key={cuadroKey} className="flex-1 min-w-[330px] basis-[380px]">
          <AgudezaVisualCard
            value={consulta.agudeza_visual}
            disabled={isReadOnly}
            onChange={updater => onChange(prev => ({ agudeza_visual: updater(prev.agudeza_visual) }))}
          />
        </div>
                )

              case 'arm_cicloplejia':
                return (
        <div key={cuadroKey} className="flex-1 min-w-[310px] basis-[340px] bg-white border border-[#dde6ec] rounded-lg p-3 shadow-sm text-xs">
          <fieldset disabled={isReadOnly} className="contents">
          <h2 className="text-xs font-black uppercase text-[#0e7c86] tracking-wider pb-1 mb-2 border-b border-[#eef3f6]">
            ARM y Cicloplejia
          </h2>
          <div className="flex flex-wrap sm:flex-nowrap items-start gap-2.5">
            <div className="flex-1 min-w-[140px]">
              <table className="w-full border-collapse text-center">
                <thead>
                  <tr className="bg-[#f7fafb] text-[9px] uppercase text-[#0e7c86] font-bold">
                    <th className="p-1 w-6"></th>
                    <th colSpan={3} className="p-1 border-b border-[#eef3f6]">ARM</th>
                  </tr>
                  <tr className="text-[8.5px] uppercase text-[#9db0bc] font-extrabold">
                    <th></th>
                    <th>Esf</th><th>Cil</th><th>Eje</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#eef3f6]">
                  {(['od', 'oi'] as const).map(eye => (
                    <tr key={`arm_${eye}`}>
                      <td className="p-1 font-extrabold text-[#0e7c86] bg-[#f7fafb] rounded">{eye.toUpperCase()}</td>
                      {(['esf', 'cil', 'eje'] as const).map(c => (
                        <td key={`arm_${c}`} className="p-0.5">
                          <CompactClinicalInput
                            value={consulta.arm_cicloplejia?.[`arm_${eye}_${c}`] || ''}
                            minCh={c === 'eje' ? 4 : 5}
                            maxCh={10}
                            onChange={val => updateNested('arm_cicloplejia', `arm_${eye}_${c}`, val)}
                          />
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div className="flex-1 min-w-[140px] sm:border-l sm:border-[#dde6ec] sm:pl-2.5">
              <table className="w-full border-collapse text-center">
                <thead>
                  <tr className="bg-[#f7fafb] text-[9px] uppercase text-[#728a99] font-bold">
                    <th className="p-1 w-6"></th>
                    <th colSpan={3} className="p-1 border-b border-[#eef3f6]">Con Cicloplejia</th>
                  </tr>
                  <tr className="text-[8.5px] uppercase text-[#9db0bc] font-extrabold">
                    <th></th>
                    <th>Esf</th><th>Cil</th><th>Eje</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#eef3f6]">
                  {(['od', 'oi'] as const).map(eye => (
                    <tr key={`cic_${eye}`}>
                      <td className="p-1 font-extrabold text-[#0e7c86] bg-[#f7fafb] rounded">{eye.toUpperCase()}</td>
                      {(['esf', 'cil', 'eje'] as const).map(c => (
                        <td key={`cic_${c}`} className="p-0.5">
                          <CompactClinicalInput
                            value={consulta.arm_cicloplejia?.[`cic_${eye}_${c}`] || ''}
                            minCh={c === 'eje' ? 4 : 5}
                            maxCh={10}
                            onChange={val => updateNested('arm_cicloplejia', `cic_${eye}_${c}`, val)}
                          />
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
          </fieldset>
        </div>
                )

              case 'queratometria':
                return (
        <div key={cuadroKey} className="flex-1 min-w-[230px] basis-[250px] bg-white border border-[#dde6ec] rounded-lg p-3 shadow-sm text-xs">
          <fieldset disabled={isReadOnly} className="contents">
          <h2 className="text-xs font-black uppercase text-[#0e7c86] tracking-wider pb-1 mb-2 border-b border-[#eef3f6]">
            Queratometría
          </h2>
          <table className="w-full border-collapse text-center">
            <thead>
              <tr className="bg-[#f7fafb] text-[8.5px] uppercase text-[#728a99] font-bold">
                <th className="p-1 w-7"></th>
                <th className="p-1">K1</th>
                <th className="p-1">K2</th>
                <th className="p-1">Eje c.</th>
                <th className="p-1">Cil</th>
                <th className="p-1">Eje</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#eef3f6]">
              {(['od', 'oi'] as const).map(eye => {
                const qEye = consulta.queratometria?.[eye] || {}
                return (
                  <tr key={eye}>
                    <td className="p-1 font-extrabold text-[#0e7c86] bg-[#f7fafb] rounded">{eye.toUpperCase()}</td>
                    <td className="p-0.5">
                      <CompactClinicalInput
                        value={qEye.k1 || ''}
                        minCh={5}
                        maxCh={10}
                        onChange={val => updateEyeNested('queratometria', eye, 'k1', val)}
                      />
                    </td>
                    <td className="p-0.5">
                      <CompactClinicalInput
                        value={qEye.k2 || ''}
                        minCh={5}
                        maxCh={10}
                        onChange={val => updateEyeNested('queratometria', eye, 'k2', val)}
                      />
                    </td>
                    <td className="p-0.5">
                      <CompactClinicalInput
                        value={qEye.ejec || ''}
                        minCh={4}
                        maxCh={9}
                        onChange={val => updateEyeNested('queratometria', eye, 'ejec', val)}
                      />
                    </td>
                    <td className="p-0.5">
                      <CompactClinicalInput
                        value={qEye.cil || ''}
                        readOnly
                        minCh={5}
                        maxCh={10}
                      />
                    </td>
                    <td className="p-0.5">
                      <CompactClinicalInput
                        value={qEye.eje || ''}
                        minCh={4}
                        maxCh={9}
                        onChange={val => updateEyeNested('queratometria', eye, 'eje', val)}
                      />
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
          </fieldset>
        </div>
                )

              case 'presion_intraocular':
                return (
        <div key={cuadroKey} className="flex-1 min-w-[200px] basis-[220px] bg-white border border-[#dde6ec] rounded-lg p-3 shadow-sm text-xs">
          <fieldset disabled={isReadOnly} className="contents">
          <h2 className="text-xs font-black uppercase text-[#0e7c86] tracking-wider pb-1 mb-2 border-b border-[#eef3f6]">
            PIO y Paquimetría
          </h2>
          <table className="w-full border-collapse text-center">
            <thead>
              <tr className="bg-[#f7fafb] text-[8.5px] uppercase text-[#728a99] font-bold">
                <th className="p-1 w-7"></th>
                <th className="p-1">Aire</th>
                <th className="p-1">Aplan.</th>
                <th className="p-1">Paq.</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#eef3f6]">
              {(['od', 'oi'] as const).map(eye => {
                const pioEye = consulta.presion_intraocular?.[eye] || {}
                const aireElevada = isHighPio(pioEye.aire)
                const aplElevada = isHighPio(pioEye.apl)
                return (
                  <tr key={eye}>
                    <td className="p-1 font-extrabold text-[#0e7c86] bg-[#f7fafb] rounded">{eye.toUpperCase()}</td>
                    <td className="p-0.5">
                      <CompactClinicalInput
                        value={pioEye.aire || ''}
                        minCh={4}
                        maxCh={8}
                        onChange={val => updateEyeNested('presion_intraocular', eye, 'aire', val)}
                        className={
                          aireElevada
                            ? '!bg-red-50 !text-red-700 !border-red-400 ring-1 ring-red-400 font-black'
                            : ''
                        }
                        title={aireElevada ? 'PIO Aire elevada (≥21 mmHg)' : ''}
                      />
                    </td>
                    <td className="p-0.5">
                      <CompactClinicalInput
                        value={pioEye.apl || ''}
                        minCh={4}
                        maxCh={8}
                        onChange={val => updateEyeNested('presion_intraocular', eye, 'apl', val)}
                        className={
                          aplElevada
                            ? '!bg-red-50 !text-red-700 !border-red-400 ring-1 ring-red-400 font-black'
                            : ''
                        }
                        title={aplElevada ? 'PIO Aplanación elevada (≥21 mmHg)' : ''}
                      />
                    </td>
                    <td className="p-0.5">
                      <CompactClinicalInput
                        value={pioEye.paq_aire || ''}
                        minCh={4}
                        maxCh={9}
                        onChange={val => updateEyeNested('presion_intraocular', eye, 'paq_aire', val)}
                      />
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
          {hayPioElevada && (
            <div className="mt-1.5 p-1.5 bg-red-50 border border-red-200 rounded text-[10px] text-red-700 font-bold flex items-center gap-1.5 animate-pulse">
              <AlertTriangle className="w-3.5 h-3.5 flex-shrink-0 text-red-600" />
              <span>PIO ≥ 21 mmHg detectada.</span>
            </div>
          )}
          <div className="mt-2">
            <input
              type="text"
              placeholder="tratamiento hipotensor..."
              value={consulta.presion_intraocular?.tto || ''}
              onChange={e => updateNested('presion_intraocular', 'tto', e.target.value)}
              className="w-full border border-[#dde6ec] rounded px-1.5 py-0.5 text-xs"
            />
          </div>
          </fieldset>
        </div>
                )

              case 'refraccion':
                return (
        <div key={cuadroKey} className="flex-1 min-w-[330px] basis-[360px] bg-white border border-[#dde6ec] rounded-lg p-3 shadow-sm text-xs">
          <fieldset disabled={isReadOnly} className="contents">
          <div className="flex items-center justify-between pb-1.5 mb-2 border-b border-[#eef3f6]">
            <div className="flex items-center gap-2">
              <h2 className="text-xs font-black uppercase text-[#0e7c86] tracking-wider">
                Refracción Subjetiva
              </h2>
              {consultaPrevia?.refraccion && (
                <button
                  type="button"
                  onClick={handleTraerRefraccionPrevia}
                  className="text-[10px] text-[#0e7c86] hover:text-[#095f67] font-bold flex items-center gap-1 bg-[#e4f3f4] hover:bg-[#c3e2e4] px-2 py-0.5 rounded transition-colors"
                  title="Copiar graduacion de la ultima visita"
                >
                  <RotateCcw className="w-3 h-3" />
                  Traer Previa ({consultaPrevia.fecha ? consultaPrevia.fecha.slice(0, 10) : ''})
                </button>
              )}
            </div>
          </div>

          <table className="w-full border-collapse text-center text-xs mb-2">
            <thead>
              <tr className="bg-[#f7fafb] text-[9px] uppercase text-[#728a99] font-bold">
                <th className="p-1 w-8"></th>
                <th className="p-1">Esfera</th>
                <th className="p-1">Cilindro</th>
                <th className="p-1">Eje</th>
                <th className="p-1">EE</th>
                <th className="p-1">Adición</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#eef3f6]">
              {(['od', 'oi'] as const).map(eye => {
                const curRx = eye === 'od' ? rxOd : rxOi
                const curEE = eye === 'od' ? eeOd : eeOi
                return (
                  <tr key={eye}>
                    <td className="p-1 font-extrabold text-[#0e7c86] bg-[#f7fafb] rounded">{eye.toUpperCase()}</td>
                    <td className="p-0.5">
                      <CompactClinicalInput
                        value={curRx.esf || ''}
                        minCh={5}
                        maxCh={10}
                        className="py-1 font-bold"
                        onChange={val => updateEyeNested('refraccion', eye, 'esf', val)}
                      />
                    </td>
                    <td className="p-0.5">
                      <CompactClinicalInput
                        value={curRx.cil || ''}
                        minCh={5}
                        maxCh={10}
                        className="py-1 font-bold"
                        onChange={val => updateEyeNested('refraccion', eye, 'cil', val)}
                      />
                    </td>
                    <td className="p-0.5">
                      <CompactClinicalInput
                        value={curRx.eje || ''}
                        minCh={4}
                        maxCh={8}
                        className="py-1 font-bold"
                        onChange={val => updateEyeNested('refraccion', eye, 'eje', val)}
                      />
                    </td>
                    <td className="p-0.5">
                      <CompactClinicalInput
                        value={curEE || ''}
                        readOnly
                        minCh={5}
                        maxCh={10}
                        className="py-1 font-extrabold"
                      />
                    </td>
                    <td className="p-0.5">
                      <CompactClinicalInput
                        value={curRx.add || ''}
                        minCh={5}
                        maxCh={10}
                        className="py-1 font-bold"
                        onChange={val => {
                          if (eye === 'od') {
                            handleUpdateAddOd(val)
                          } else {
                            updateEyeNested('refraccion', eye, 'add', val)
                          }
                        }}
                      />
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
          </fieldset>
        </div>
                )

              case 'lentes_anteriores':
                return (
        <div key={cuadroKey} className="flex-1 min-w-[300px] basis-[350px] bg-white border border-[#dde6ec] rounded-lg p-3 shadow-sm text-xs space-y-2">
          <fieldset disabled={isReadOnly} className="contents">
            <div className="flex items-center justify-between pb-1.5 border-b border-[#eef3f6]">
              <h2 className="text-xs font-black uppercase text-[#0e7c86] tracking-wider">
                Lentes Anteriores
              </h2>
              {consultaPrevia?.refraccion && (
                <button
                  type="button"
                  onClick={() => {
                    const pRx = consultaPrevia.refraccion!
                    onChange(prev => ({
                      lentes_anteriores: {
                        ...(prev.lentes_anteriores || {}),
                        od: { ...(pRx.od || {}) },
                        oi: { ...(pRx.oi || {}) }
                      }
                    }))
                  }}
                  className="text-[10px] text-[#0e7c86] hover:text-[#095f67] font-bold flex items-center gap-1 bg-[#e4f3f4] hover:bg-[#c3e2e4] px-2 py-0.5 rounded transition-colors"
                  title="Copiar graduación de la visita previa"
                >
                  <RotateCcw className="w-3 h-3" />
                  Traer refracción previa
                </button>
              )}
            </div>
            <table className="w-full border-collapse text-center text-xs">
              <thead>
                <tr className="bg-[#f7fafb] text-[9px] uppercase text-[#728a99] font-bold">
                  <th className="p-1 w-7"></th>
                  <th className="p-1">Esfera</th>
                  <th className="p-1">Cilindro</th>
                  <th className="p-1">Eje</th>
                  <th className="p-1">Adición</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#eef3f6]">
                {(['od', 'oi'] as const).map(eye => {
                  const laEye = (consulta.lentes_anteriores?.[eye] as Record<string, any>) || {}
                  return (
                    <tr key={eye}>
                      <td className="p-1 font-extrabold text-[#0e7c86] bg-[#f7fafb] rounded">{eye.toUpperCase()}</td>
                      {(['esf', 'cil', 'eje', 'add'] as const).map(fld => (
                        <td key={fld} className="p-0.5">
                          <CompactClinicalInput
                            value={laEye[fld] || ''}
                            minCh={fld === 'eje' ? 4 : 5}
                            maxCh={10}
                            onChange={val => updateEyeNested('lentes_anteriores', eye, fld, val)}
                          />
                        </td>
                      ))}
                    </tr>
                  )
                })}
              </tbody>
            </table>
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
              <div>
                <label className="text-[9px] uppercase font-bold text-[#728a99] block mb-0.5">Tipo de lentes</label>
                <select
                  value={consulta.lentes_anteriores?.tipo || ''}
                  onChange={e => updateNested('lentes_anteriores', 'tipo', e.target.value)}
                  className="w-full border border-[#dde6ec] rounded px-2 py-1 bg-white text-xs"
                >
                  <option value=""></option>
                  <option>Monofocales</option>
                  <option>Multifocales / progresivos</option>
                  <option>Bifocales</option>
                  <option>Ocupacionales</option>
                </select>
              </div>
              <div>
                <label className="text-[9px] uppercase font-bold text-[#728a99] block mb-0.5">Cuánto los usa</label>
                <ComboBuscable
                  value={consulta.lentes_anteriores?.uso || ''}
                  onChange={val => updateNested('lentes_anteriores', 'uso', val)}
                  items={hceConfig?.uso_lentes?.items}
                  fallbackOptions={USO_LENTES}
                  disabled={isReadOnly}
                  placeholder="elegir uso..."
                />
              </div>
              <div>
                <label className="text-[9px] uppercase font-bold text-[#728a99] block mb-0.5">Antigüedad</label>
                <input
                  type="text"
                  placeholder="ej. 2 años..."
                  value={consulta.lentes_anteriores?.antiguedad ?? consulta.estabilidad_refractiva ?? ''}
                  onChange={e => updateNested('lentes_anteriores', 'antiguedad', e.target.value)}
                  className="w-full border border-[#dde6ec] rounded px-2 py-1 text-xs focus:border-[#0e7c86] outline-none"
                />
              </div>
            </div>
          </fieldset>
        </div>
                )

              case 'superficie_ocular':
                return (
        <div key={cuadroKey} className="flex-1 min-w-[280px] basis-[310px] bg-white border border-[#dde6ec] rounded-lg p-3 shadow-sm text-xs">
          <fieldset disabled={isReadOnly} className="contents">
          <div className="flex items-center justify-between pb-1 mb-2 border-b border-[#eef3f6]">
            <h2 className="text-xs font-black uppercase text-[#0e7c86] tracking-wider">
              Superficie Ocular
            </h2>
            <button
              type="button"
              onClick={() => toggleDual('so')}
              className="text-[10px] text-[#0e7c86] font-bold hover:underline"
            >
              {modoSo === 'ao' ? 'separar OD/OI' : 'unificar AO'}
            </button>
          </div>

          <table className="w-full border-collapse text-center mb-2">
            <thead>
              <tr className="bg-[#f7fafb] text-[8.5px] uppercase text-[#728a99] font-bold">
                <th className="p-1 w-8"></th>
                <th className="p-1">BUT (s)</th>
                <th className="p-1">Tinción</th>
                <th className="p-1">Meibomio</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#eef3f6]">
              {(modoSo === 'ao' ? (['od'] as const) : (['od', 'oi'] as const)).map(eye => {
                const soEye = consulta.superficie_ocular?.[eye] || {}
                const label = modoSo === 'ao' ? 'AO' : eye.toUpperCase()
                return (
                  <tr key={eye}>
                    <td className="p-1 font-extrabold text-[#0e7c86] bg-[#f7fafb] rounded">{label}</td>
                    <td className="p-0.5">
                      <CompactClinicalInput
                        value={soEye.but || ''}
                        minCh={4}
                        maxCh={8}
                        onChange={val => updateEyeNested('superficie_ocular', eye, 'but', val)}
                      />
                    </td>
                    <td className="p-0.5">
                      <select
                        value={soEye.tin || ''}
                        onChange={e => updateEyeNested('superficie_ocular', eye, 'tin', e.target.value)}
                        className="w-full border border-[#dde6ec] rounded py-0.5 px-1 bg-white text-xs"
                      >
                        <option value=""></option>
                        <option>Negativa</option>
                        <option>Punteado leve</option>
                        <option>Punteado moderado</option>
                        <option>Punteado severo</option>
                        <option>Confluente</option>
                        <option>Defecto epitelial</option>
                      </select>
                    </td>
                    <td className="p-0.5">
                      <select
                        value={soEye.mei || ''}
                        onChange={e => updateEyeNested('superficie_ocular', eye, 'mei', e.target.value)}
                        className="w-full border border-[#dde6ec] rounded py-0.5 px-1 bg-white text-xs"
                      >
                        <option value=""></option>
                        <option>Normal y clara</option>
                        <option>Turbia</option>
                        <option>Espesa o pastosa</option>
                        <option>En pasta de dientes</option>
                        <option>No expresible</option>
                      </select>
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>

          <div className="grid grid-cols-3 gap-1.5 pt-2 border-t border-[#eef3f6]">
            <div>
              <label className="text-[8.5px] uppercase font-bold text-[#728a99] block mb-0.5">Blefaritis</label>
              <select
                value={consulta.superficie_ocular?.blef || ''}
                onChange={e => updateNested('superficie_ocular', 'blef', e.target.value)}
                className="w-full border border-[#dde6ec] rounded px-1 py-0.5 bg-white text-xs"
              >
                <option value=""></option>
                <option>No</option>
                <option>Anterior</option>
                <option>Posterior / DGM</option>
                <option>Mixta</option>
              </select>
            </div>
            <div>
              <label className="text-[8.5px] uppercase font-bold text-[#728a99] block mb-0.5">Demodex</label>
              <select
                value={consulta.superficie_ocular?.demodex || ''}
                onChange={e => updateNested('superficie_ocular', 'demodex', e.target.value)}
                className="w-full border border-[#dde6ec] rounded px-1 py-0.5 bg-white text-xs"
              >
                <option value=""></option>
                <option>No</option>
                <option>Sí</option>
                <option>No evaluado</option>
              </select>
            </div>
            <div>
              <label className="text-[8.5px] uppercase font-bold text-[#728a99] block mb-0.5">Frota ojos</label>
              <select
                value={consulta.superficie_ocular?.frota || ''}
                onChange={e => updateNested('superficie_ocular', 'frota', e.target.value)}
                className="w-full border border-[#dde6ec] rounded px-1 py-0.5 bg-white text-xs"
              >
                <option value=""></option>
                <option>No</option>
                <option>Ocasional</option>
                <option>Sí, frecuente</option>
                <option>Sí, intenso</option>
              </select>
            </div>
          </div>
          </fieldset>
        </div>
                )

              case 'biomicroscopia':
                return (
        <div key={cuadroKey} className="flex-1 min-w-[280px] basis-[310px] bg-white border border-[#dde6ec] rounded-lg p-3 shadow-sm text-xs">
          <fieldset disabled={isReadOnly} className="contents">
          <div className="flex items-center justify-between pb-1 mb-2 border-b border-[#eef3f6]">
            <h2 className="text-xs font-black uppercase text-[#0e7c86] tracking-wider">
              Biomicroscopía
            </h2>
            <button
              type="button"
              onClick={() => toggleDual('bmc')}
              className="text-[10px] text-[#0e7c86] font-bold hover:underline"
            >
              {modoBmc === 'ao' ? 'separar OD/OI' : 'unificar AO'}
            </button>
          </div>

          {modoBmc === 'ao' ? (
            <div className="mb-2">
              <label className="text-[9px] uppercase font-bold text-[#728a99] block mb-0.5">Ambos Ojos (AO)</label>
              <AutoTextarea
                minRows={2}
                value={consulta.biomicroscopia?.od || ''}
                onChange={e => {
                  const val = e.target.value
                  onChange(prev => ({
                    biomicroscopia: {
                      ...(prev.biomicroscopia || {}),
                      modo: 'ao',
                      od: val,
                      oi: val
                    }
                  }))
                }}
                className="w-full border border-[#dde6ec] rounded px-2 py-1 text-xs focus:border-[#0e7c86] outline-none leading-relaxed"
              />
            </div>
          ) : (
            <div className="grid grid-cols-2 gap-2 mb-2">
              <div>
                <label className="text-[9px] uppercase font-bold text-[#728a99] block mb-0.5">OD</label>
                <AutoTextarea
                  minRows={2}
                  value={consulta.biomicroscopia?.od || ''}
                  onChange={e => updateNested('biomicroscopia', 'od', e.target.value)}
                  className="w-full border border-[#dde6ec] rounded px-2 py-1 text-xs focus:border-[#0e7c86] outline-none leading-relaxed"
                />
              </div>
              <div>
                <label className="text-[9px] uppercase font-bold text-[#728a99] block mb-0.5">OI</label>
                <AutoTextarea
                  minRows={2}
                  value={consulta.biomicroscopia?.oi || ''}
                  onChange={e => updateNested('biomicroscopia', 'oi', e.target.value)}
                  className="w-full border border-[#dde6ec] rounded px-2 py-1 text-xs focus:border-[#0e7c86] outline-none leading-relaxed"
                />
              </div>
            </div>
          )}

          <div className="grid grid-cols-3 gap-2 pt-2 border-t border-[#eef3f6]">
            {(() => {
              const catItems = hceConfig?.catarata?.items
              const baseOpts =
                catItems && catItems.length > 0
                  ? [...catItems]
                      .filter(it => it.activo !== false)
                      .sort((a, b) => (a.orden || 0) - (b.orden || 0))
                      .map(it => it.label)
                  : CATARATA
              const odVal = consulta.biomicroscopia?.cat_od || ''
              const oiVal = consulta.biomicroscopia?.cat_oi || ''
              const odOpts = odVal && !baseOpts.includes(odVal) ? [odVal, ...baseOpts] : baseOpts
              const oiOpts = oiVal && !baseOpts.includes(oiVal) ? [oiVal, ...baseOpts] : baseOpts
              return (
                <>
                  <div>
                    <label className="text-[8.5px] uppercase font-bold text-[#728a99] block mb-0.5">Catarata OD</label>
                    <select
                      disabled={isReadOnly}
                      value={odVal}
                      onChange={e => updateNested('biomicroscopia', 'cat_od', e.target.value)}
                      className="w-full border border-[#dde6ec] rounded px-1 py-0.5 bg-white text-xs disabled:bg-slate-100 disabled:text-slate-500"
                    >
                      <option value=""></option>
                      {odOpts.map(c => (
                        <option key={c} value={c}>{c}</option>
                      ))}
                    </select>
                  </div>
                  <div>
                    <label className="text-[8.5px] uppercase font-bold text-[#728a99] block mb-0.5">Catarata OI</label>
                    <select
                      disabled={isReadOnly}
                      value={oiVal}
                      onChange={e => updateNested('biomicroscopia', 'cat_oi', e.target.value)}
                      className="w-full border border-[#dde6ec] rounded px-1 py-0.5 bg-white text-xs disabled:bg-slate-100 disabled:text-slate-500"
                    >
                      <option value=""></option>
                      {oiOpts.map(c => (
                        <option key={c} value={c}>{c}</option>
                      ))}
                    </select>
                  </div>
                </>
              )
            })()}
            <div>
              <label className="text-[8.5px] uppercase font-bold text-[#728a99] block mb-0.5">Dilatación</label>
              <select
                value={consulta.biomicroscopia?.dilata || ''}
                onChange={e => updateNested('biomicroscopia', 'dilata', e.target.value)}
                className="w-full border border-[#dde6ec] rounded px-1 py-0.5 bg-white text-xs"
              >
                <option value=""></option>
                <option>Buena</option>
                <option>Pobre / riesgo IFIS</option>
              </select>
            </div>
          </div>
          </fieldset>
        </div>
                )

              case 'fondo_ojo':
                return (
        <div key={cuadroKey} className="flex-1 min-w-[260px] basis-[290px] bg-white border border-[#dde6ec] rounded-lg p-3 shadow-sm text-xs">
          <fieldset disabled={isReadOnly} className="contents">
          <div className="flex items-center justify-between pb-1 mb-2 border-b border-[#eef3f6]">
            <h2 className="text-xs font-black uppercase text-[#0e7c86] tracking-wider">
              Fondo de Ojo
            </h2>
            <button
              type="button"
              onClick={() => toggleDual('fo')}
              className="text-[10px] text-[#0e7c86] font-bold hover:underline"
            >
              {modoFo === 'ao' ? 'separar OD/OI' : 'unificar AO'}
            </button>
          </div>

          {modoFo === 'ao' ? (
            <div>
              <label className="text-[9px] uppercase font-bold text-[#728a99] block mb-0.5">Ambos Ojos (AO)</label>
              <AutoTextarea
                minRows={2}
                value={consulta.fondo_ojo?.od || ''}
                onChange={e => {
                  const val = e.target.value
                  onChange(prev => ({
                    fondo_ojo: {
                      ...(prev.fondo_ojo || {}),
                      modo: 'ao',
                      od: val,
                      oi: val
                    }
                  }))
                }}
                className="w-full border border-[#dde6ec] rounded px-2 py-1 text-xs focus:border-[#0e7c86] outline-none leading-relaxed"
              />
            </div>
          ) : (
            <div className="grid grid-cols-2 gap-2">
              <div>
                <label className="text-[9px] uppercase font-bold text-[#728a99] block mb-0.5">OD</label>
                <AutoTextarea
                  minRows={2}
                  value={consulta.fondo_ojo?.od || ''}
                  onChange={e => updateNested('fondo_ojo', 'od', e.target.value)}
                  className="w-full border border-[#dde6ec] rounded px-2 py-1 text-xs focus:border-[#0e7c86] outline-none leading-relaxed"
                />
              </div>
              <div>
                <label className="text-[9px] uppercase font-bold text-[#728a99] block mb-0.5">OI</label>
                <AutoTextarea
                  minRows={2}
                  value={consulta.fondo_ojo?.oi || ''}
                  onChange={e => updateNested('fondo_ojo', 'oi', e.target.value)}
                  className="w-full border border-[#dde6ec] rounded px-2 py-1 text-xs focus:border-[#0e7c86] outline-none leading-relaxed"
                />
              </div>
            </div>
          )}
          </fieldset>
        </div>
                )

              case 'lentes_contacto':
                return (
            <div key={cuadroKey} className="flex-1 min-w-[300px] basis-[340px] bg-white border border-[#dde6ec] rounded-lg p-3 shadow-sm space-y-2 text-xs">
              <fieldset disabled={isReadOnly} className="contents">
              <h2 className="text-xs font-black uppercase text-[#0e7c86] tracking-wider border-b border-[#eef3f6] pb-1">
                Lentes de Contacto
              </h2>
              <div className="grid grid-cols-3 gap-2">
                <div>
                  <label className="text-[9px] uppercase font-bold text-[#728a99] block mb-0.5">Usa LC</label>
                  <select
                    value={consulta.lentes_contacto?.usa || ''}
                    disabled={isReadOnly}
                    onChange={e => updateNested('lentes_contacto', 'usa', e.target.value)}
                    className="w-full border border-[#dde6ec] rounded px-2 py-1 text-xs bg-white"
                  >
                    <option value=""></option>
                    <option>No</option>
                    <option>Sí, todo el tiempo</option>
                    <option>Sí, esporádicamente</option>
                    <option>Usó y abandonó</option>
                  </select>
                </div>
                <div>
                  <label className="text-[9px] uppercase font-bold text-[#728a99] block mb-0.5">Tipo</label>
                  <select
                    value={consulta.lentes_contacto?.tipo || ''}
                    disabled={isReadOnly}
                    onChange={e => updateNested('lentes_contacto', 'tipo', e.target.value)}
                    className="w-full border border-[#dde6ec] rounded px-2 py-1 text-xs bg-white"
                  >
                    <option value=""></option>
                    <option>Blando esférico</option>
                    <option>Blando tórico</option>
                    <option>Blando multifocal</option>
                    <option>RGP</option>
                    <option>Esclerales</option>
                    <option>Híbridas</option>
                    <option>Ortoqueratología</option>
                  </select>
                </div>
                <div>
                  <label className="text-[9px] uppercase font-bold text-[#728a99] block mb-0.5">Tolerancia</label>
                  <select
                    value={consulta.lentes_contacto?.tolerancia || ''}
                    disabled={isReadOnly}
                    onChange={e => updateNested('lentes_contacto', 'tolerancia', e.target.value)}
                    className="w-full border border-[#dde6ec] rounded px-2 py-1 text-xs bg-white"
                  >
                    <option value=""></option>
                    <option>Buena</option>
                    <option>Regular</option>
                    <option>Intolerancia</option>
                  </select>
                </div>
              </div>
              </fieldset>
            </div>
                )

              case 'examen_sensoriomotor':
                return (
            <div key={cuadroKey} className="flex-1 min-w-[260px] basis-[300px] bg-white border border-[#dde6ec] rounded-lg p-3 shadow-sm space-y-2 text-xs">
              <fieldset disabled={isReadOnly} className="contents">
              <h2 className="text-xs font-black uppercase text-[#0e7c86] tracking-wider border-b border-[#eef3f6] pb-1">
                Alineación y Sensoriomotor
              </h2>
              <div className="grid grid-cols-3 gap-2">
                <div>
                  <label className="text-[9px] uppercase font-bold text-[#728a99] block mb-0.5">Ojo dominante</label>
                  <select
                    value={consulta.examen_sensoriomotor?.dominante || ''}
                    disabled={isReadOnly}
                    onChange={e => updateNested('examen_sensoriomotor', 'dominante', e.target.value)}
                    className="w-full border border-[#dde6ec] rounded px-2 py-1 text-xs bg-white"
                  >
                    <option value=""></option>
                    <option>OD</option>
                    <option>OI</option>
                    <option>No definido</option>
                  </select>
                </div>
                <div>
                  <label className="text-[9px] uppercase font-bold text-[#728a99] block mb-0.5">Alineación</label>
                  <ComboBuscable
                    value={consulta.examen_sensoriomotor?.alineacion || ''}
                    onChange={val => updateNested('examen_sensoriomotor', 'alineacion', val)}
                    items={hceConfig?.alineacion?.items}
                    fallbackOptions={[]}
                    disabled={isReadOnly}
                    placeholder="Ortoforia / Cover test..."
                  />
                </div>
                <div>
                  <label className="text-[9px] uppercase font-bold text-[#728a99] block mb-0.5">Estereopsis / PPC</label>
                  <ComboBuscable
                    value={consulta.examen_sensoriomotor?.estereopsis || ''}
                    onChange={val => updateNested('examen_sensoriomotor', 'estereopsis', val)}
                    items={hceConfig?.estereopsis?.items}
                    fallbackOptions={[]}
                    disabled={isReadOnly}
                    placeholder="Titmus / Lang / PPC..."
                  />
                </div>
              </div>
              <div>
                <label className="text-[9px] uppercase font-bold text-[#728a99] block mb-0.5">Observaciones</label>
                <input
                  type="text"
                  disabled={isReadOnly}
                  placeholder="Observaciones sensoriomotoras..."
                  value={consulta.examen_sensoriomotor?.observaciones || ''}
                  onChange={e => updateNested('examen_sensoriomotor', 'observaciones', e.target.value)}
                  className="w-full border border-[#dde6ec] rounded px-2 py-1 text-xs"
                />
              </div>
              </fieldset>
            </div>
                )

              case 'complicaciones_postop':
                return (
            <div key={cuadroKey} className="flex-1 min-w-[280px] basis-[320px] bg-white border border-[#dde6ec] rounded-lg p-3 shadow-sm space-y-2 text-xs">
              <fieldset disabled={isReadOnly} className="contents">
              <h2 className="text-xs font-black uppercase text-[#1a7f4b] tracking-wider border-b border-[#eef3f6] pb-1">
                Complicaciones Postoperatorias
              </h2>
              <TagSelectorPopover
                catKey="complic"
                configItems={hceConfig?.complic?.items}
                values={consulta.datos_postop?.complicaciones || []}
                onChange={tags => updateNested('datos_postop', 'complicaciones', tags)}
                placeholder="agregar complicaciones..."
                label="Complicaciones"
                disabled={isReadOnly}
              />
              <input
                type="text"
                disabled={isReadOnly}
                placeholder="Detalle / conducta tomada..."
                value={consulta.datos_postop?.complic_detalle || ''}
                onChange={e => updateNested('datos_postop', 'complic_detalle', e.target.value)}
                className="w-full border border-[#dde6ec] rounded px-2 py-1 text-xs"
              />
              </fieldset>
            </div>
                )

              case 'satisfaccion_postop':
                return (
            <div key={cuadroKey} className="flex-1 min-w-[280px] basis-[320px] bg-white border border-[#dde6ec] rounded-lg p-3 shadow-sm space-y-2 text-xs">
              <fieldset disabled={isReadOnly} className="contents">
              <h2 className="text-xs font-black uppercase text-[#1a7f4b] tracking-wider border-b border-[#eef3f6] pb-1">
                Satisfacción y Evolución Postop
              </h2>
              <div className="grid grid-cols-3 gap-2">
                <div>
                  <label className="text-[9px] uppercase font-bold text-[#728a99] block mb-0.5">Satisfacción</label>
                  <select
                    value={consulta.datos_postop?.satisfaccion || ''}
                    disabled={isReadOnly}
                    onChange={e => updateNested('datos_postop', 'satisfaccion', e.target.value)}
                    className="w-full border border-[#dde6ec] rounded px-2 py-1 text-xs bg-white"
                  >
                    <option value=""></option>
                    <option>Muy satisfecho</option>
                    <option>Satisfecho</option>
                    <option>Neutral</option>
                    <option>Insatisfecho</option>
                    <option>Muy insatisfecho</option>
                  </select>
                </div>
                <div>
                  <label className="text-[9px] uppercase font-bold text-[#728a99] block mb-0.5">Síntomas</label>
                  <select
                    value={consulta.datos_postop?.sintomas || ''}
                    disabled={isReadOnly}
                    onChange={e => updateNested('datos_postop', 'sintomas', e.target.value)}
                    className="w-full border border-[#dde6ec] rounded px-2 py-1 text-xs bg-white"
                  >
                    <option value=""></option>
                    <option>Sin síntomas</option>
                    <option>Halos / glare</option>
                    <option>Ojo seco</option>
                    <option>Fluctuación visual</option>
                    <option>Dolor / molestia</option>
                    <option>Visión borrosa</option>
                  </select>
                </div>
                <div>
                  <label className="text-[9px] uppercase font-bold text-[#728a99] block mb-0.5">Evolución</label>
                  <select
                    value={consulta.datos_postop?.evolucion || ''}
                    disabled={isReadOnly}
                    onChange={e => updateNested('datos_postop', 'evolucion', e.target.value)}
                    className="w-full border border-[#dde6ec] rounded px-2 py-1 text-xs bg-white"
                  >
                    <option value=""></option>
                    <option>Favorable</option>
                    <option>Lenta pero favorable</option>
                    <option>Estacionaria</option>
                    <option>Desfavorable</option>
                  </select>
                </div>
              </div>
              <input
                type="text"
                disabled={isReadOnly}
                placeholder="Comentario del paciente..."
                value={consulta.datos_postop?.comentario_paciente || ''}
                onChange={e => updateNested('datos_postop', 'comentario_paciente', e.target.value)}
                className="w-full border border-[#dde6ec] rounded px-2 py-1 text-xs"
              />
              </fieldset>
            </div>
                )

              case 'conducta':
                return (
      <div key={cuadroKey} className="basis-full w-full bg-white border border-[#dde6ec] rounded-lg p-3 shadow-sm text-xs">
        <div className="grid grid-cols-1 xl:grid-cols-12 gap-4 items-start">
          <div className="xl:col-span-7 space-y-3">
            <fieldset disabled={isReadOnly} className="contents">
            <div className="flex items-center justify-between pb-1.5 border-b border-[#eef3f6]">
              <h2 className="text-xs font-black uppercase text-[#0e7c86] tracking-wider">
                Conducta Médica y Quirúrgica
              </h2>
              <button
                type="button"
                onClick={() => toggleDual('plan')}
                className="text-[10px] text-[#0e7c86] font-bold hover:underline"
              >
                {modoPlan === 'ao' ? 'separar conducta OD/OI' : 'unificar conducta AO'}
              </button>
            </div>
          <div>
            <label className="text-[9px] uppercase font-bold text-[#728a99] block mb-0.5">
              Diagnóstico Presuntivo
            </label>
            <ComboBuscable
              value={consulta.conducta?.dx_presuntivo || ''}
              onChange={val => updateNested('conducta', 'dx_presuntivo', val)}
              items={hceConfig?.diagnosticos_presuntivos?.items}
              fallbackOptions={DX_COMUNES}
              suggestedGroups={resolveSugerenciasDx(motivosSeleccionados, hceConfig, ajustesHce)}
              disabled={isReadOnly}
              placeholder="elegí de la lista o escribí (si queda vacío usa antecedentes oculares)..."
            />
          </div>

          {modoPlan === 'ao' ? (
            <div className="flex items-center gap-2">
              <span className="text-[10px] font-extrabold px-2 py-1 rounded bg-[#e4f3f4] text-[#0e7c86] border border-[#c3e2e4]">
                AO
              </span>
              <div className="flex-1">
                <ComboBuscable
                  value={consulta.conducta?.plan_cx || ''}
                  onChange={val => updateNested('conducta', 'plan_cx', val)}
                  items={hceConfig?.conductas?.items}
                  fallbackOptions={CONDUCTAS}
                  suggestedGroups={resolveSugerenciasConducta(consulta.conducta?.dx_presuntivo, motivosSeleccionados, hceConfig, ajustesHce)}
                  disabled={isReadOnly}
                  placeholder="Seleccione conducta..."
                />
              </div>
            </div>
          ) : (
            <div className="grid grid-cols-1 md:grid-cols-2 gap-2">
              <div className="flex items-center gap-2">
                <span className="text-[10px] font-extrabold px-2 py-1 rounded bg-[#e4f3f4] text-[#0e7c86] border border-[#c3e2e4]">
                  OD
                </span>
                <div className="flex-1">
                  <ComboBuscable
                    value={consulta.conducta?.plan_cx || ''}
                    onChange={val => updateNested('conducta', 'plan_cx', val)}
                    items={hceConfig?.conductas?.items}
                    fallbackOptions={CONDUCTAS}
                    suggestedGroups={resolveSugerenciasConducta(consulta.conducta?.dx_presuntivo, motivosSeleccionados, hceConfig, ajustesHce)}
                    disabled={isReadOnly}
                    placeholder="Conducta Ojo Derecho..."
                  />
                </div>
              </div>
              <div className="flex items-center gap-2">
                <span className="text-[10px] font-extrabold px-2 py-1 rounded bg-[#e4f3f4] text-[#0e7c86] border border-[#c3e2e4]">
                  OI
                </span>
                <div className="flex-1">
                  <ComboBuscable
                    value={consulta.conducta?.plan_cx2 || ''}
                    onChange={val => updateNested('conducta', 'plan_cx2', val)}
                    items={hceConfig?.conductas?.items}
                    fallbackOptions={CONDUCTAS}
                    suggestedGroups={resolveSugerenciasConducta(consulta.conducta?.dx_presuntivo, motivosSeleccionados, hceConfig, ajustesHce)}
                    disabled={isReadOnly}
                    placeholder="Conducta Ojo Izquierdo..."
                  />
                </div>
              </div>
            </div>
          )}

          <div>
            <label className="text-[9px] uppercase font-bold text-[#728a99] block mb-0.5">
              Explico al Paciente (genera el texto informado para WhatsApp y consentimiento)
            </label>
            <TagSelectorPopover
              catKey="explico"
              configItems={hceConfig?.explico?.items}
              values={consulta.conducta?.explico || []}
              onChange={tags => updateNested('conducta', 'explico', tags)}
              placeholder="agregar temas conversados con el paciente..."
              label="Temas conversados"
              disabled={isReadOnly}
            />
          </div>

          <div className="grid grid-cols-1 md:grid-cols-12 gap-2">
            <div className="md:col-span-8">
              <label className="text-[9px] uppercase font-bold text-[#728a99] block mb-0.5">Indicaciones (auto-expansible)</label>
              <AutoTextarea
                minRows={2}
                placeholder="Olopatadina + lubricación. Explico NO FROTAR (se amplía automáticamente)..."
                value={consulta.indicaciones_texto || ''}
                onChange={e => onChange({ indicaciones_texto: e.target.value })}
                className="w-full border border-[#dde6ec] rounded px-2 py-1 text-xs focus:border-[#0e7c86] outline-none leading-relaxed"
                style={{ minHeight: '36px' }}
              />
            </div>
            <div className="md:col-span-4">
              <label className="text-[9px] uppercase font-bold text-[#728a99] block mb-0.5">Próximo control</label>
              <input
                type="text"
                placeholder="en 6 meses, tras el CXL..."
                value={consulta.proximo_control || ''}
                onChange={e => onChange({ proximo_control: e.target.value })}
                className="w-full border border-[#dde6ec] rounded px-2 py-1 text-xs focus:border-[#0e7c86] outline-none"
              />
            </div>
          </div>

          <div>
            <div className="flex items-center gap-1.5 mb-0.5">
              <Sparkles className="w-3 h-3 text-[#0e7c86]" />
              <label className="text-[9px] uppercase font-extrabold text-[#0e7c86]">
                Para Asesoramiento Quirúrgico Pasar Valores De
              </label>
            </div>
            <TagSelectorPopover
              catKey="valores"
              configItems={hceConfig?.valores?.items}
              values={consulta.conducta?.valores_pasar || []}
              onChange={tags => updateNested('conducta', 'valores_pasar', tags)}
              placeholder="seleccionar opciones para cotización en asesoría..."
              label="Valores a pasar"
              disabled={isReadOnly}
            />
          </div>
          </fieldset>
          </div>

          {/* Columna derecha: Notas Internas embebidas (append-only, independiente de firma y excluida de Geclisa/impresión) */}
          <div className="xl:col-span-5 xl:border-l xl:border-[#eef3f6] xl:pl-4">
            <TabNotasInternas
              pacienteId={consulta.paciente_id}
              consultaActivaId={consulta.id}
            />
          </div>
        </div>
      </div>
                )

              default:
                return null
            }
          })}
      </div>
      )}

      {/* ACCIONES FINALES DE LA CONSULTA (siempre visibles al haber motivo, independientes de Conducta) */}
      {!faltaMotivoObligatorio && (
        <div className="bg-white border border-[#dde6ec] rounded-lg px-3 py-2.5 shadow-sm flex flex-wrap items-center justify-between gap-2 text-xs">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-[10px] uppercase font-bold text-[#728a99] mr-1">
              Enviar al paciente:
            </span>
            <button
              type="button"
              onClick={onOpenResumenWA}
              className="px-3 py-1.5 bg-[#0e7c86] text-white rounded text-xs font-bold hover:bg-[#0a636b] flex items-center gap-1.5 shadow-sm"
            >
              <MessageSquare className="w-3.5 h-3.5" />
              Resumen WA
            </button>
            <button
              type="button"
              onClick={() => onOpenVideosWA(false)}
              className="px-2.5 py-1.5 bg-white border border-[#dde6ec] rounded text-xs font-bold hover:bg-[#e4f3f4] text-[#16323f] flex items-center gap-1.5"
            >
              <Video className="w-3.5 h-3.5 text-[#0e7c86]" />
              Video explicativo
            </button>
          </div>

          {onOpenDrawer && (
            <div className="flex items-center gap-1.5">
              <span className="text-[10px] uppercase font-bold text-[#728a99] mr-1 hidden sm:inline">
                Acciones Rápidas:
              </span>
              <button
                type="button"
                onClick={() => onOpenDrawer('farmacos')}
                className="px-2.5 py-1.5 bg-[#e4f3f4] hover:bg-[#c3e2e4] text-[#0e7c86] font-extrabold rounded text-xs flex items-center gap-1 transition-colors"
                title="Prescribir colirios y fármacos sin salir de la consulta"
              >
                <Pill className="w-3.5 h-3.5" />
                <span>+ Receta Rp</span>
              </button>
              <button
                type="button"
                onClick={() => onOpenDrawer('pedidos')}
                className="px-2.5 py-1.5 bg-[#e4f3f4] hover:bg-[#c3e2e4] text-[#0e7c86] font-extrabold rounded text-xs flex items-center gap-1 transition-colors"
                title="Solicitar estudios diagnósticos sin salir de la consulta"
              >
                <ClipboardList className="w-3.5 h-3.5" />
                <span>+ Pedido Estudios</span>
              </button>
              <button
                type="button"
                onClick={() => onOpenDrawer('estudios')}
                className="px-2.5 py-1.5 bg-white border border-[#dde6ec] hover:border-[#0e7c86] text-[#526b7a] font-bold rounded text-xs flex items-center gap-1 transition-colors"
                title="Ver estudios realizados lado a lado"
              >
                <FileText className="w-3.5 h-3.5 text-[#0e7c86]" />
                <span>Ver Estudios</span>
              </button>
            </div>
          )}
        </div>
      )}
    </div>
  )
}
