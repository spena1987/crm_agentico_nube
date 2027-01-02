'use client'

import React, { useEffect, useMemo, useRef, useState } from 'react'
import {
  AlertCircle,
  AlertTriangle,
  ArrowDown,
  ArrowUp,
  Eye,
  ExternalLink,
  FileText,
  Image as ImageIcon,
  Loader2,
  Paperclip,
  Plus,
  RefreshCw,
  Sparkles,
  Trash2,
  Upload,
  X,
} from 'lucide-react'
import { EstudioOftalmo } from '../types'
import {
  DEFAULT_ESTUDIOS_PRESETS,
  type EstudioPresetItem,
  getGeclisaTitleInfo,
} from '@/lib/estudiosDefaults'
import { useClinicalAiAnalysis } from '@/hooks/useClinicalAiAnalysis'
import type { ClinicalStudyAnalysisSummary, StudyRef } from '@/types/clinicalAi'
import StudyAnalysisStatusCard from '../StudyAnalysisStatusCard'
import StudyAnalysisVerificationModal from '../StudyAnalysisVerificationModal'
import ClinicalAiLaunchModal from '../ClinicalAiLaunchModal'
import ClinicalAiSynthesisPanel from '../ClinicalAiSynthesisPanel'
import {
  type ArchivoGeclisa,
  type GeclisaStudyOption,
  getUniqueGeclisaFiles,
  isPdfFile,
  normalizeDateToIso,
} from '../studyMergeUtils'
import type { VisorArchivoTarget } from '../ModalVisorPdfGeclisa'
import { apiFetch } from '@/lib/api'

const MAX_FINAL_MIB = 19
const MAX_FINAL_BYTES = MAX_FINAL_MIB * 1024 * 1024

function getTodayArtIso(): string {
  // Fecha local en zona horaria Argentina (UTC-3)
  const now = new Date()
  const utcMs = now.getTime() + now.getTimezoneOffset() * 60000
  const art = new Date(utcMs - 3 * 3600000)
  const y = art.getUTCFullYear()
  const m = String(art.getUTCMonth() + 1).padStart(2, '0')
  const d = String(art.getUTCDate()).padStart(2, '0')
  return `${y}-${m}-${d}`
}

function formatMiB(bytes: number): string {
  return (bytes / (1024 * 1024)).toFixed(1)
}

function isAllowedStudyFile(file: File): boolean {
  const lower = (file.name || '').toLowerCase()
  const mime = (file.type || '').toLowerCase()
  return (
    mime === 'application/pdf' ||
    mime === 'image/jpeg' ||
    mime === 'image/jpg' ||
    mime === 'image/png' ||
    lower.endsWith('.pdf') ||
    lower.endsWith('.jpg') ||
    lower.endsWith('.jpeg') ||
    lower.endsWith('.png')
  )
}

interface PendingUploadFile {
  localId: string
  file: File
  isPdf: boolean
  previewUrl?: string
}

interface TabEstudiosProps {
  pacienteId: string
  pacienteNombre?: string
  pacienteDni?: string
  geclisaFichaId?: number | null
  geclisaPacId?: number | null
  currentUserId?: string | null
  currentUserPreId?: number | null
  consultaId?: string | null
  canApplyDraft?: boolean
  applyDisabledReason?: string
  estudios: EstudioOftalmo[]
  archivosGeclisa: ArchivoGeclisa[]
  cargandoGeclisa: boolean
  errorGeclisa: string
  onRetryGeclisa: () => void
  analysesByAsId: Record<number, ClinicalStudyAnalysisSummary>
  onRefreshAnalyses: () => void
  onOpenPdf: (archivo: VisorArchivoTarget) => void
  onEstudioUploaded?: (estudio: EstudioOftalmo) => void
  onEstudioAnulado?: (estudioId: string, geclisaAsId?: number | null) => void
  onAddEstudio: (estudio: Omit<EstudioOftalmo, 'id' | 'paciente_id'>) => Promise<void>
  onDeleteEstudio: (id: string) => Promise<void>
  onApplyDraftToConsulta?: (draft: { evolution: string; conclusions: string }) => void
}

interface UnifiedStudyRow {
  rowKey: string
  origin: 'crm' | 'geclisa'
  estudioOrigen?: 'estudios_tecnicos' | 'hce'
  fechaRaw: string
  fechaSort: string
  titulo: string
  ojo?: string
  notas?: string
  prestador?: string
  clase?: string
  formato?: string
  geclisaAsId?: number
  amId: number
  isPdf: boolean
  crm?: EstudioOftalmo
  geclisa?: ArchivoGeclisa
}

export default function TabEstudios({
  pacienteId,
  pacienteNombre,
  pacienteDni,
  geclisaFichaId,
  geclisaPacId,
  currentUserId,
  currentUserPreId,
  consultaId,
  canApplyDraft = false,
  applyDisabledReason,
  estudios,
  archivosGeclisa,
  cargandoGeclisa,
  errorGeclisa,
  onRetryGeclisa,
  analysesByAsId,
  onRefreshAnalyses,
  onOpenPdf,
  onEstudioUploaded,
  onEstudioAnulado,
  onDeleteEstudio,
  onApplyDraftToConsulta,
}: TabEstudiosProps) {
  const aiEnabled = process.env.NEXT_PUBLIC_CLINICAL_AI_ENABLED === 'true'
  const { jobId, status, progress, data, error, analyze, cancel } = useClinicalAiAnalysis(
    pacienteId,
    consultaId,
    pacienteNombre
  )
  const notifiedJobIdsRef = useRef<Set<string>>(new Set())
  const fileInputRef = useRef<HTMLInputElement | null>(null)
  const hoyArt = useMemo(() => getTodayArtIso(), [])

  const [formOpen, setFormOpen] = useState(false)
  const [estudiosPresets, setEstudiosPresets] = useState<EstudioPresetItem[]>(DEFAULT_ESTUDIOS_PRESETS)
  const [nuevoTipo, setNuevoTipo] = useState('')
  const [usarTipoCustom, setUsarTipoCustom] = useState(false)
  const [nuevoTipoCustom, setNuevoTipoCustom] = useState('')
  const [nuevaFecha, setNuevaFecha] = useState(() => getTodayArtIso())
  const [nuevoOjo, setNuevoOjo] = useState<'OD' | 'OI' | 'AO'>('AO')
  const [nuevoInforme, setNuevoInforme] = useState('')
  const [pendingFiles, setPendingFiles] = useState<PendingUploadFile[]>([])
  const [dragActive, setDragActive] = useState(false)
  const [formError, setFormError] = useState('')
  const [guardando, setGuardando] = useState(false)
  const [uploadStage, setUploadStage] = useState('')
  const [uploadClientReqId, setUploadClientReqId] = useState<string>(() =>
    typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function'
      ? crypto.randomUUID()
      : `${Date.now()}-${Math.random().toString(36).slice(2, 10)}`
  )

  const [selectedAsIds, setSelectedAsIds] = useState<number[]>([])
  const [launchStudies, setLaunchStudies] = useState<GeclisaStudyOption[] | null>(null)
  const [openAnalysisId, setOpenAnalysisId] = useState<string | null>(null)

  // Modal inline de eliminación/anulación
  const [deleteTarget, setDeleteTarget] = useState<UnifiedStudyRow | null>(null)
  const [deleteStep, setDeleteStep] = useState<1 | 2>(1)
  const [deleteMotivo, setDeleteMotivo] = useState('')
  const [deleteError, setDeleteError] = useState('')
  const [deleting, setDeleting] = useState(false)

  // Limpiar URLs de vista previa al desmontar o resetear
  useEffect(() => {
    return () => {
      for (const item of pendingFiles) {
        if (item.previewUrl) URL.revokeObjectURL(item.previewUrl)
      }
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  useEffect(() => {
    let active = true
    apiFetch('/api/estudios-tecnicos/config')
      .then(r => (r.ok ? r.json() : null))
      .then(d => {
        if (!active || !d) return
        if (Array.isArray(d.presets)) {
          setEstudiosPresets(d.presets.filter((p: EstudioPresetItem) => p.activo))
        }
      })
      .catch(() => {})
    return () => {
      active = false
    }
  }, [])

  const sortedPresetNames = useMemo(() => {
    const names = Array.from(
      new Set(
        estudiosPresets
          .filter(p => p.activo !== false && (p.nombre || '').trim().length > 0)
          .map(p => p.nombre.trim())
      )
    )
    return names.sort((a, b) => a.localeCompare(b, 'es', { sensitivity: 'base' }))
  }, [estudiosPresets])

  const effectiveTipoEstudio = (usarTipoCustom ? nuevoTipoCustom : nuevoTipo).trim()
  const geclisaTitleInfo = useMemo(
    () => getGeclisaTitleInfo(effectiveTipoEstudio, nuevoOjo),
    [effectiveTipoEstudio, nuevoOjo]
  )

  useEffect(() => {
    setSelectedAsIds([])
    setLaunchStudies(null)
    setOpenAnalysisId(null)
    setDeleteTarget(null)
    setFormError('')
    setNuevaFecha(getTodayArtIso())
  }, [pacienteId])

  useEffect(() => {
    if (status === 'success' && jobId && !notifiedJobIdsRef.current.has(jobId)) {
      notifiedJobIdsRef.current.add(jobId)
      onRefreshAnalyses()
    }
  }, [status, jobId, onRefreshAnalyses])

  // Filtrar anulados ANTES de deduplicar contra Geclisa
  const estudiosActivos = useMemo(
    () => estudios.filter(e => e.estado !== 'anulado'),
    [estudios]
  )

  const uniqueGeclisa = useMemo(
    () => getUniqueGeclisaFiles(estudiosActivos, archivosGeclisa),
    [estudiosActivos, archivosGeclisa]
  )

  const geclisaByAsId = useMemo(() => {
    const map: Record<number, ArchivoGeclisa> = {}
    for (const a of archivosGeclisa) {
      const n = Number(a.as_id)
      if (!Number.isNaN(n) && n > 0) map[n] = { ...a, as_id: n }
    }
    return map
  }, [archivosGeclisa])

  const unifiedRows = useMemo<UnifiedStudyRow[]>(() => {
    const rows: UnifiedStudyRow[] = []

    for (const est of estudiosActivos) {
      const asId = est.geclisa_as_id != null ? Number(est.geclisa_as_id) : undefined
      const linkedGeclisa = asId ? geclisaByAsId[asId] : undefined
      const titulo = est.tipo || est.tipo_estudio || linkedGeclisa?.titulo || 'Estudio'
      const formato =
        linkedGeclisa?.formato ||
        (est.mime_type === 'application/pdf' ? 'pdf' : undefined)
      const hasAiAnalysis = asId ? Boolean(analysesByAsId[asId]) : false
      const isPdf = asId
        ? est.mime_type === 'application/pdf' ||
          isPdfFile(formato, linkedGeclisa?.titulo || est.archivo_nombre, est.archivo_url) ||
          hasAiAnalysis
        : false
      rows.push({
        rowKey: `crm-${est.id}`,
        origin: 'crm',
        estudioOrigen: est.origen,
        fechaRaw: est.fecha ? est.fecha.slice(0, 10) : 'Sin fecha',
        fechaSort: normalizeDateToIso(est.fecha),
        titulo,
        ojo: est.ojo || 'AO',
        notas: est.notas || est.informe || '',
        prestador: est.tecnico_nombre || linkedGeclisa?.prestador,
        formato,
        geclisaAsId: asId,
        amId: linkedGeclisa?.am_id || 1,
        isPdf,
        crm: est,
        geclisa: linkedGeclisa,
      })
    }

    for (const arch of uniqueGeclisa) {
      rows.push({
        rowKey: `geclisa-${arch.as_id}`,
        origin: 'geclisa',
        fechaRaw: arch.fecha || 'Sin fecha',
        fechaSort: normalizeDateToIso(arch.fecha),
        titulo: arch.titulo || `Estudio #${arch.as_id}`,
        prestador: arch.prestador,
        clase: arch.clase,
        formato: arch.formato,
        geclisaAsId: arch.as_id,
        amId: arch.am_id || 1,
        isPdf: isPdfFile(arch.formato, arch.titulo, arch.url),
        geclisa: arch,
      })
    }

    rows.sort((a, b) => {
      if (a.fechaSort !== b.fechaSort) {
        return b.fechaSort.localeCompare(a.fechaSort)
      }
      return (b.geclisaAsId || 0) - (a.geclisaAsId || 0)
    })
    return rows
  }, [estudiosActivos, uniqueGeclisa, geclisaByAsId, analysesByAsId])

  const selectableOptionsByAsId = useMemo(() => {
    const map: Record<number, GeclisaStudyOption> = {}
    for (const row of unifiedRows) {
      if (row.geclisaAsId && row.isPdf) {
        map[row.geclisaAsId] = {
          as_id: row.geclisaAsId,
          am_id: row.amId,
          titulo: row.titulo,
          fecha: row.fechaRaw,
          clase: row.clase,
          formato: row.formato,
        }
      }
    }
    return map
  }, [unifiedRows])

  const missingFichaId = !geclisaFichaId || Number(geclisaFichaId) <= 0
  const missingPreId = !currentUserPreId || Number(currentUserPreId) <= 0
  const uploadBlocked = missingFichaId || missingPreId

  const totalPendingBytes = useMemo(
    () => pendingFiles.reduce((acc, item) => acc + item.file.size, 0),
    [pendingFiles]
  )
  const overSizeBudget = totalPendingBytes > MAX_FINAL_BYTES

  const addFilesToPending = (incoming: FileList | File[]) => {
    if (uploadBlocked) return
    setFormError('')
    const list = Array.from(incoming)
    const rejected: string[] = []
    const accepted: PendingUploadFile[] = []
    for (const file of list) {
      if (!isAllowedStudyFile(file)) {
        rejected.push(file.name)
        continue
      }
      const isPdf =
        file.type === 'application/pdf' || file.name.toLowerCase().endsWith('.pdf')
      accepted.push({
        localId: `${Date.now()}-${Math.random().toString(36).slice(2, 9)}`,
        file,
        isPdf,
        previewUrl: !isPdf ? URL.createObjectURL(file) : undefined,
      })
    }
    if (rejected.length > 0) {
      setFormError(
        `Formato no admitido: ${rejected.join(', ')}. Solo se permiten PDF, JPG o PNG.`
      )
    }
    if (accepted.length > 0) {
      setPendingFiles(prev => [...prev, ...accepted])
    }
  }

  const removePendingFile = (localId: string) => {
    setPendingFiles(prev => {
      const target = prev.find(p => p.localId === localId)
      if (target?.previewUrl) URL.revokeObjectURL(target.previewUrl)
      return prev.filter(p => p.localId !== localId)
    })
  }

  const movePendingFile = (index: number, delta: -1 | 1) => {
    setPendingFiles(prev => {
      const next = [...prev]
      const targetIdx = index + delta
      if (targetIdx < 0 || targetIdx >= next.length) return prev
      const [moved] = next.splice(index, 1)
      next.splice(targetIdx, 0, moved)
      return next
    })
  }

  const resetUploadForm = () => {
    for (const item of pendingFiles) {
      if (item.previewUrl) URL.revokeObjectURL(item.previewUrl)
    }
    setPendingFiles([])
    setNuevoTipo('')
    setUsarTipoCustom(false)
    setNuevoTipoCustom('')
    setNuevoInforme('')
    setNuevoOjo('AO')
    setNuevaFecha(getTodayArtIso())
    setFormError('')
    setUploadStage('')
    setUploadClientReqId(
      typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function'
        ? crypto.randomUUID()
        : `${Date.now()}-${Math.random().toString(36).slice(2, 10)}`
    )
  }

  const toggleSelect = (asId: number) => {
    setSelectedAsIds(prev => {
      if (prev.includes(asId)) return prev.filter(id => id !== asId)
      if (prev.length >= 4) return prev
      return [...prev, asId]
    })
  }

  const handleLaunchSubmit = async (studies: StudyRef[], consultaNotes?: string) => {
    await analyze({
      paciente_id: pacienteId,
      studies,
      consulta_notes: consultaNotes,
    })
    setSelectedAsIds([])
  }

  const handleCreate = async () => {
    setFormError('')
    if (uploadBlocked) {
      setFormError('Faltan vínculos obligatorios con Geclisa para subir el estudio.')
      return
    }
    if (!effectiveTipoEstudio) {
      setFormError(
        usarTipoCustom
          ? 'Escribí el título del estudio antes de guardar.'
          : 'Seleccioná el tipo de estudio antes de guardar.'
      )
      return
    }
    if (pendingFiles.length === 0) {
      setFormError('Debés adjuntar al menos un archivo (PDF, JPG o PNG).')
      return
    }
    if (overSizeBudget) {
      setFormError(
        `El lote supera el límite máximo de ${MAX_FINAL_MIB}.0 MiB (${formatMiB(totalPendingBytes)} MiB). Quitá o comprimí algún archivo.`
      )
      return
    }
    if (!nuevaFecha || nuevaFecha > hoyArt) {
      setFormError(`La fecha de realización no puede ser futura (máximo: ${hoyArt}).`)
      return
    }

    setGuardando(true)
    const isMulti = pendingFiles.length > 1
    setUploadStage(isMulti ? 'Unificando archivos en PDF...' : 'Subiendo a Geclisa...')
    const stageTimer = window.setTimeout(() => {
      setUploadStage('Subiendo a Geclisa y guardando en HCE...')
    }, 900)

    try {
      const fd = new FormData()
      for (const item of pendingFiles) {
        fd.append('files', item.file, item.file.name)
      }
      fd.append('dni', (pacienteDni || '').trim())
      fd.append('nombre_paciente', (pacienteNombre || 'PACIENTE').trim())
      fd.append('telefono', '')
      fd.append('geclisa_ficha_id', String(geclisaFichaId))
      if (geclisaPacId) {
        fd.append('geclisa_pac_id', String(geclisaPacId))
      }
      fd.append('tipo_estudio', effectiveTipoEstudio)
      fd.append('ojo', nuevoOjo)
      fd.append('observaciones', nuevoInforme.trim())
      fd.append('fecha_iso', nuevaFecha)
      fd.append('origen', 'hce')
      fd.append('enviar_whatsapp', 'false')
      fd.append('aplicar_caratula', 'false')
      fd.append('guardar_en_geclisa', 'true')
      fd.append('unificar_en_pdf', isMulti ? 'true' : 'false')
      fd.append('client_request_id', uploadClientReqId)

      const res = await apiFetch('/api/estudios-tecnicos/enviar', {
        method: 'POST',
        body: fd,
      })

      if (!res.ok) {
        let msg = `Error HTTP ${res.status}`
        try {
          const errJson = await res.json()
          if (typeof errJson?.detail === 'string') {
            msg = errJson.detail
          } else if (errJson?.detail?.mensaje) {
            msg = errJson.detail.mensaje
          }
        } catch {
          // ignore JSON parse error
        }
        throw new Error(msg)
      }

      const payload = await res.json()
      const created: EstudioOftalmo | undefined = payload?.estudio
      if (created && created.id) {
        const normalizedCreated: EstudioOftalmo = {
          ...created,
          geclisa_as_id: created.geclisa_as_id ?? payload?.geclisa_as_id ?? null,
          origen: created.origen || 'hce',
          estado: created.estado || 'activo',
          mime_type: created.mime_type || (isMulti || pendingFiles[0]?.isPdf ? 'application/pdf' : undefined),
          tecnico_usuario_id: created.tecnico_usuario_id || currentUserId || null,
        }
        if (onEstudioUploaded) {
          onEstudioUploaded(normalizedCreated)
        }
      }
      onRetryGeclisa()
      resetUploadForm()
      setFormOpen(false)
    } catch (err: any) {
      setFormError(
        err?.message ||
          'No pudimos confirmar si el archivo llegó a Geclisa. Verificá la lista antes de volver a subir.'
      )
    } finally {
      window.clearTimeout(stageTimer)
      setGuardando(false)
      setUploadStage('')
    }
  }

  const openDeleteModal = (row: UnifiedStudyRow) => {
    setDeleteTarget(row)
    setDeleteStep(1)
    setDeleteMotivo('')
    setDeleteError('')
  }

  const handleConfirmDelete = async () => {
    if (!deleteTarget?.crm) return
    const target = deleteTarget
    const isHceSynced = Boolean(target.geclisaAsId && target.estudioOrigen === 'hce')
    const linkedAnalysis = target.geclisaAsId ? analysesByAsId[target.geclisaAsId] : undefined

    // Legado CRM sin archivo en Geclisa: borrado solo local
    if (!isHceSynced) {
      setDeleting(true)
      setDeleteError('')
      try {
        await onDeleteEstudio(target.crm!.id)
        setDeleteTarget(null)
      } catch (err: any) {
        setDeleteError(err?.message || 'No se pudo eliminar el registro.')
      } finally {
        setDeleting(false)
      }
      return
    }

    const motivo = deleteMotivo.trim()
    if (motivo.length < 3) {
      setDeleteError('Ingresá un motivo de eliminación (mínimo 3 caracteres).')
      return
    }

    if (linkedAnalysis && deleteStep === 1) {
      setDeleteError('')
      setDeleteStep(2)
      return
    }

    setDeleting(true)
    setDeleteError('')
    try {
      const res = await apiFetch(`/api/estudios-tecnicos/${target.crm!.id}/anular`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          motivo,
          eliminar_de_geclisa: true,
          notificar_whatsapp: false,
        }),
      })
      if (!res.ok) {
        let msg = `Error HTTP ${res.status}`
        try {
          const errJson = await res.json()
          if (typeof errJson?.detail === 'string') msg = errJson.detail
        } catch {
          // ignore
        }
        throw new Error(msg)
      }
      if (onEstudioAnulado) {
        onEstudioAnulado(target.crm!.id, target.geclisaAsId)
      } else {
        onRefreshAnalyses()
        onRetryGeclisa()
      }
      setDeleteTarget(null)
    } catch (err: any) {
      setDeleteError(err?.message || 'Error al eliminar el estudio en Geclisa.')
    } finally {
      setDeleting(false)
    }
  }

  const isExternalSafeHttp = (url?: string) =>
    Boolean(url && /^https?:\/\//i.test(url) && !url.includes('/api/geclisa/'))

  const handleOpenAnalysisPdf = (asId: number) => {
    const linked = geclisaByAsId[asId]
    onOpenPdf({ as_id: asId, titulo: linked?.titulo || `Estudio #${asId}` })
  }

  const deleteTargetAnalysis = deleteTarget?.geclisaAsId
    ? analysesByAsId[deleteTarget.geclisaAsId]
    : undefined
  const deleteTargetIsHceSynced = Boolean(
    deleteTarget?.geclisaAsId && deleteTarget?.estudioOrigen === 'hce'
  )

  return (
    <div className={`space-y-4 text-[#16323f] ${selectedAsIds.length > 0 ? 'pb-20' : ''}`}>
      <div className="flex items-center justify-between gap-2 flex-wrap">
        <div className="flex items-center gap-2">
          <h2 className="text-xs font-black uppercase text-[#0e7c86] tracking-wider">
            Estudios ({unifiedRows.length})
          </h2>
          {cargandoGeclisa && (
            <span className="inline-flex items-center gap-1 text-[10px] text-[#728a99] font-semibold">
              <Loader2 className="w-3 h-3 animate-spin text-[#0e7c86]" />
              Sincronizando Geclisa...
            </span>
          )}
        </div>
        <button
          type="button"
          disabled={guardando}
          onClick={() => {
            if (!guardando) setFormOpen(prev => !prev)
          }}
          className="px-3 py-1.5 bg-[#0e7c86] hover:bg-[#0a636b] text-white rounded-lg text-xs font-bold flex items-center gap-1.5 shadow-sm transition-colors disabled:opacity-50"
        >
          <Plus className="w-3.5 h-3.5" />
          {formOpen ? 'Cerrar formulario' : '+ Nuevo Estudio'}
        </button>
      </div>

      {errorGeclisa && (
        <div className="p-2.5 rounded-lg bg-amber-50 border border-amber-200 text-amber-900 text-xs flex items-center justify-between gap-2">
          <div className="flex items-center gap-2 min-w-0">
            <AlertCircle className="w-4 h-4 shrink-0" />
            <span className="truncate">
              No se pudieron cargar archivos de Geclisa ({errorGeclisa}). Mostrando estudios locales.
            </span>
          </div>
          <button
            type="button"
            onClick={onRetryGeclisa}
            className="px-2 py-1 rounded bg-white border border-amber-300 hover:bg-amber-100 text-[11px] font-bold flex items-center gap-1 shrink-0"
          >
            <RefreshCw className="w-3 h-3" />
            Reintentar
          </button>
        </div>
      )}

      {formOpen && (
        <div className="bg-white border border-[#dde6ec] rounded-lg p-3.5 shadow-sm text-xs space-y-3">
          {uploadBlocked && (
            <div className="p-2.5 rounded-lg bg-red-50 border border-red-200 text-red-900 text-xs flex items-start gap-2">
              <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5 text-red-600" />
              <div className="space-y-0.5">
                <div className="font-bold">Subida bloqueada: faltan vínculos con Geclisa</div>
                {missingFichaId && (
                  <div>
                    • El paciente no tiene <strong>Ficha Geclisa</strong> vinculada. Vinculalo desde el buscador/filiación de Geclisa en esta ficha.
                  </div>
                )}
                {missingPreId && (
                  <div>
                    • Tu usuario no tiene un <strong>Prestador Geclisa (PreId)</strong> asignado. Solicitá a un administrador que lo configure en <strong>Ajustes &gt; Usuarios</strong>.
                  </div>
                )}
              </div>
            </div>
          )}

          <div className="grid grid-cols-1 md:grid-cols-12 gap-2.5">
            <div className="md:col-span-5">
              <div className="flex items-center justify-between gap-2 mb-0.5">
                <label className="text-[9px] uppercase font-bold text-[#728a99]">
                  Tipo de estudio *
                </label>
                {effectiveTipoEstudio && (
                  <span
                    className={`text-[9px] font-mono ${
                      geclisaTitleInfo.exceedsLimit ? 'text-amber-600 font-bold' : 'text-[#728a99]'
                    }`}
                  >
                    {geclisaTitleInfo.length}/45 Geclisa
                  </span>
                )}
              </div>
              <select
                value={usarTipoCustom ? '__CUSTOM__' : nuevoTipo}
                disabled={uploadBlocked || guardando}
                onChange={e => {
                  const val = e.target.value
                  if (val === '__CUSTOM__') {
                    setUsarTipoCustom(true)
                    setNuevoTipo('')
                  } else {
                    setUsarTipoCustom(false)
                    setNuevoTipoCustom('')
                    setNuevoTipo(val)
                  }
                }}
                className="w-full border border-[#dde6ec] rounded px-2 py-1.5 bg-white text-xs font-bold disabled:opacity-50"
              >
                <option value="">Seleccione estudio...</option>
                {sortedPresetNames.map(nombre => (
                  <option key={nombre} value={nombre}>{nombre}</option>
                ))}
                <option value="__CUSTOM__">Otro (escribir título personalizado)...</option>
              </select>
              {usarTipoCustom && (
                <input
                  type="text"
                  autoFocus
                  disabled={uploadBlocked || guardando}
                  value={nuevoTipoCustom}
                  onChange={e => setNuevoTipoCustom(e.target.value)}
                  placeholder="Escribí el título del estudio..."
                  className="mt-1.5 w-full border border-[#0e7c86] rounded px-2 py-1.5 bg-white text-xs font-semibold focus:outline-none focus:ring-1 focus:ring-[#0e7c86] disabled:opacity-50"
                />
              )}
            </div>
            <div className="md:col-span-3">
              <label className="text-[9px] uppercase font-bold text-[#728a99] block mb-0.5">
                Ojo
              </label>
              <select
                value={nuevoOjo}
                disabled={uploadBlocked || guardando}
                onChange={e => setNuevoOjo(e.target.value as 'OD' | 'OI' | 'AO')}
                className="w-full border border-[#dde6ec] rounded px-2 py-1.5 bg-white text-xs font-bold text-center disabled:opacity-50"
              >
                <option value="AO">AO</option>
                <option value="OD">OD</option>
                <option value="OI">OI</option>
              </select>
            </div>
            <div className="md:col-span-4">
              <label className="text-[9px] uppercase font-bold text-[#728a99] block mb-0.5">
                Fecha realización *
              </label>
              <input
                type="date"
                max={hoyArt}
                value={nuevaFecha}
                disabled={uploadBlocked || guardando}
                onChange={e => setNuevaFecha(e.target.value)}
                className="w-full border border-[#dde6ec] rounded px-2 py-1.5 text-xs disabled:opacity-50"
              />
            </div>
            <div className="md:col-span-12">
              <label className="text-[9px] uppercase font-bold text-[#728a99] block mb-0.5">
                Notas / Informe (opcional)
              </label>
              <textarea
                rows={2}
                placeholder="Kmax, paquimetría, espesor foveal, conclusiones..."
                value={nuevoInforme}
                disabled={uploadBlocked || guardando}
                onChange={e => setNuevoInforme(e.target.value)}
                className="w-full border border-[#dde6ec] rounded px-2 py-1.5 text-xs focus:border-[#0e7c86] outline-none resize-y disabled:opacity-50"
              />
            </div>
          </div>

          {/* Dropzone de archivos obligatorios */}
          <div className="space-y-2">
            <div className="flex items-center justify-between gap-2">
              <label className="text-[9px] uppercase font-bold text-[#728a99]">
                Archivos adjuntos * (PDF, JPG, PNG)
              </label>
              <span
                className={`text-[10px] font-bold ${
                  overSizeBudget ? 'text-red-600' : totalPendingBytes > MAX_FINAL_BYTES * 0.8 ? 'text-amber-700' : 'text-[#728a99]'
                }`}
              >
                {formatMiB(totalPendingBytes)} / {MAX_FINAL_MIB}.0 MiB
              </span>
            </div>

            <div
              onDragOver={e => {
                e.preventDefault()
                if (!uploadBlocked && !guardando) setDragActive(true)
              }}
              onDragLeave={() => setDragActive(false)}
              onDrop={e => {
                e.preventDefault()
                setDragActive(false)
                if (!uploadBlocked && !guardando && e.dataTransfer.files?.length) {
                  addFilesToPending(e.dataTransfer.files)
                }
              }}
              onClick={() => {
                if (!uploadBlocked && !guardando) fileInputRef.current?.click()
              }}
              className={`border-2 border-dashed rounded-lg p-4 text-center transition-colors ${
                uploadBlocked || guardando
                  ? 'border-gray-200 bg-gray-50 cursor-not-allowed opacity-60'
                  : dragActive
                  ? 'border-[#0e7c86] bg-[#eef7f8] cursor-pointer'
                  : 'border-[#c3d3dc] hover:border-[#0e7c86] bg-[#f8fbfc] cursor-pointer'
              }`}
            >
              <input
                ref={fileInputRef}
                type="file"
                multiple
                accept=".pdf,.jpg,.jpeg,.png,application/pdf,image/jpeg,image/png"
                className="hidden"
                disabled={uploadBlocked || guardando}
                onChange={e => {
                  if (e.target.files?.length) addFilesToPending(e.target.files)
                  e.target.value = ''
                }}
              />
              <Upload className="w-5 h-5 mx-auto text-[#0e7c86] mb-1" />
              <div className="font-bold text-[#16323f]">
                Arrastrá archivos acá o hacé clic para seleccionar
              </div>
              <div className="text-[10px] text-[#728a99] mt-0.5">
                Múltiples imágenes o lotes mixtos (PDF + JPG/PNG) se unirán automáticamente en un único PDF en este orden, sin carátula.
              </div>
            </div>

            {pendingFiles.length > 0 && (
              <div className="space-y-1.5">
                {pendingFiles.map((item, idx) => (
                  <div
                    key={item.localId}
                    className="flex items-center gap-2 p-2 rounded-lg border border-[#dde6ec] bg-[#f7fafb]"
                  >
                    <span className="text-[10px] font-black text-[#0e7c86] w-11 shrink-0">
                      #{idx + 1}
                    </span>
                    {item.previewUrl ? (
                      <img
                        src={item.previewUrl}
                        alt={item.file.name}
                        className="w-8 h-8 rounded object-cover border border-[#dde6ec] shrink-0"
                      />
                    ) : item.isPdf ? (
                      <FileText className="w-5 h-5 text-red-600 shrink-0" />
                    ) : (
                      <ImageIcon className="w-5 h-5 text-[#0e7c86] shrink-0" />
                    )}
                    <div className="flex-1 min-w-0">
                      <div className="font-bold text-[#16323f] truncate">{item.file.name}</div>
                      <div className="text-[10px] text-[#728a99]">
                        {item.isPdf ? 'PDF' : 'Imagen'} · {formatMiB(item.file.size)} MiB
                      </div>
                    </div>
                    <div className="flex items-center gap-1 shrink-0">
                      <button
                        type="button"
                        disabled={idx === 0 || guardando}
                        onClick={() => movePendingFile(idx, -1)}
                        className="p-1 rounded hover:bg-white border border-transparent hover:border-[#dde6ec] disabled:opacity-30"
                        title="Subir orden"
                      >
                        <ArrowUp className="w-3.5 h-3.5" />
                      </button>
                      <button
                        type="button"
                        disabled={idx === pendingFiles.length - 1 || guardando}
                        onClick={() => movePendingFile(idx, 1)}
                        className="p-1 rounded hover:bg-white border border-transparent hover:border-[#dde6ec] disabled:opacity-30"
                        title="Bajar orden"
                      >
                        <ArrowDown className="w-3.5 h-3.5" />
                      </button>
                      <button
                        type="button"
                        disabled={guardando}
                        onClick={() => removePendingFile(item.localId)}
                        className="p-1 rounded text-[#728a99] hover:text-red-600 hover:bg-red-50 disabled:opacity-30"
                        title="Quitar archivo"
                      >
                        <X className="w-3.5 h-3.5" />
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>

          {formError && (
            <div className="p-2 rounded bg-red-50 border border-red-200 text-red-800 text-[11px] font-medium">
              {formError}
            </div>
          )}

          <div className="flex items-center justify-between gap-2 flex-wrap pt-1 border-t border-[#eef3f6]">
            <span className="text-[10px] text-[#728a99]">
              Se guarda directo en Geclisa · Sin carátula · Sin envío por WhatsApp
            </span>
            <button
              type="button"
              disabled={guardando || uploadBlocked || overSizeBudget}
              onClick={handleCreate}
              className="px-4 py-1.5 bg-[#0e7c86] hover:bg-[#0a636b] text-white rounded text-xs font-bold transition-colors disabled:opacity-50 inline-flex items-center gap-1.5"
            >
              {guardando && <Loader2 className="w-3.5 h-3.5 animate-spin" />}
              {guardando ? uploadStage || 'Subiendo...' : 'Subir Estudio a Geclisa'}
            </button>
          </div>
        </div>
      )}

      {aiEnabled && (
        <ClinicalAiSynthesisPanel
          status={status}
          progress={progress}
          data={data}
          error={error}
          onCancel={cancel}
          canApplyDraft={canApplyDraft}
          applyDisabledReason={applyDisabledReason}
          onApplyDraftToConsulta={onApplyDraftToConsulta}
        />
      )}

      <div className="bg-white border border-[#dde6ec] rounded-lg p-3 shadow-sm text-xs">
        {unifiedRows.length === 0 && !cargandoGeclisa ? (
          <div className="py-8 text-center text-xs text-[#728a99] italic">
            No hay estudios cargados en la historia clínica ni en Geclisa.
          </div>
        ) : (
          <div className="space-y-2.5">
            {unifiedRows.map(row => {
              const summary = row.geclisaAsId ? analysesByAsId[row.geclisaAsId] : undefined
              const isSelected = Boolean(row.geclisaAsId && selectedAsIds.includes(row.geclisaAsId))
              const checkboxDisabled =
                !row.isPdf || (!isSelected && selectedAsIds.length >= 4)
              const formatLabel = row.formato
                ? row.formato.toUpperCase()
                : row.isPdf
                ? 'PDF'
                : row.geclisaAsId
                ? 'ARCHIVO'
                : null

              const isHceSynced = Boolean(row.geclisaAsId && row.estudioOrigen === 'hce')
              const isAuthor =
                !row.crm?.tecnico_usuario_id ||
                (currentUserId && String(row.crm.tecnico_usuario_id) === String(currentUserId))
              const canDeleteHce =
                Boolean(row.crm?.tecnico_usuario_id) &&
                Boolean(currentUserId) &&
                String(row.crm?.tecnico_usuario_id) === String(currentUserId)

              const originBadgeLabel = isHceSynced
                ? 'HCE · Geclisa'
                : row.origin === 'crm'
                ? 'CRM'
                : 'Geclisa'
              const originBadgeClass = isHceSynced
                ? 'bg-emerald-50 text-emerald-800 border-emerald-200'
                : row.origin === 'crm'
                ? 'bg-slate-100 text-slate-700 border-slate-200'
                : 'bg-teal-50 text-teal-800 border-teal-200'

              return (
                <div
                  key={row.rowKey}
                  className={`p-3 rounded-lg border transition-colors flex flex-col md:flex-row gap-3 items-start ${
                    isSelected
                      ? 'border-[#0e7c86] bg-[#eef7f8]'
                      : 'border-[#dde6ec] hover:border-[#b3c7d1] bg-[#f7fafb]'
                  }`}
                >
                  {/* Checkbox (si IA habilitada y tiene as_id de Geclisa) + Fecha */}
                  <div className="flex md:flex-col items-center md:items-start gap-2 md:gap-1 min-w-[115px]">
                    <div className="flex items-center gap-2">
                      {aiEnabled && row.geclisaAsId && (
                        <input
                          type="checkbox"
                          checked={isSelected}
                          disabled={checkboxDisabled}
                          onChange={() => toggleSelect(row.geclisaAsId!)}
                          title={
                            !row.isPdf
                              ? 'El análisis IA solo admite PDF por el momento. Podés abrir el archivo con Ver.'
                              : !isSelected && selectedAsIds.length >= 4
                              ? 'Máximo 4 estudios por análisis. Desmarcá uno para cambiar.'
                              : 'Seleccionar para análisis IA combinado'
                          }
                          className="rounded border-gray-300 text-[#0e7c86] disabled:opacity-40 cursor-pointer disabled:cursor-not-allowed"
                        />
                      )}
                      <span className="font-mono font-black text-xs text-[#0e7c86]">
                        {row.fechaRaw}
                      </span>
                    </div>
                    <div className="flex items-center gap-1 flex-wrap">
                      {row.ojo && (
                        <span className="text-[10px] font-black uppercase px-1.5 py-0.5 rounded bg-[#e4f3f4] text-[#0e7c86] border border-[#c3e2e4]">
                          {row.ojo}
                        </span>
                      )}
                      <span className={`text-[9px] font-bold uppercase px-1.5 py-0.5 rounded border ${originBadgeClass}`}>
                        {originBadgeLabel}
                      </span>
                      {formatLabel && (
                        <span className="text-[9px] font-bold uppercase px-1.5 py-0.5 rounded bg-white text-[#4d6675] border border-[#dde6ec]">
                          {formatLabel}
                        </span>
                      )}
                    </div>
                  </div>

                  {/* Detalle + tarjeta de estado IA */}
                  <div className="flex-1 min-w-0 space-y-1.5">
                    <div className="font-extrabold text-sm text-[#16323f] break-words">
                      {row.titulo}
                    </div>
                    {row.notas ? (
                      <p className="text-xs text-[#16323f] bg-white p-2 rounded border border-[#eef3f6] whitespace-pre-wrap">
                        {row.notas}
                      </p>
                    ) : row.geclisaAsId ? (
                      <div className="text-[10px] text-[#728a99]">
                        Archivo Geclisa #{row.geclisaAsId}
                        {row.prestador ? ` · ${row.prestador}` : ''}
                      </div>
                    ) : (
                      <p className="text-[11px] text-[#728a99] italic">Sin notas adicionales</p>
                    )}
                    {summary && (
                      <StudyAnalysisStatusCard
                        summary={summary}
                        onOpenAnalysis={id => setOpenAnalysisId(id)}
                      />
                    )}
                  </div>

                  {/* Acciones */}
                  <div className="flex items-center gap-1.5 flex-wrap justify-end w-full md:w-auto shrink-0">
                    {row.geclisaAsId ? (
                      <button
                        type="button"
                        onClick={() =>
                          onOpenPdf({ as_id: row.geclisaAsId!, titulo: row.titulo })
                        }
                        className="px-2.5 py-1.5 bg-[#e4f3f4] text-[#0e7c86] font-bold rounded-lg hover:bg-[#c3e2e4] text-xs flex items-center gap-1"
                      >
                        <Eye className="w-3.5 h-3.5" />
                        Ver
                      </button>
                    ) : row.crm?.archivo_url && isExternalSafeHttp(row.crm.archivo_url) ? (
                      <a
                        href={row.crm.archivo_url}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="inline-flex items-center gap-1 text-[11px] font-bold text-[#0e7c86] hover:underline bg-white px-2.5 py-1.5 rounded-lg border border-[#dde6ec]"
                      >
                        <Paperclip className="w-3 h-3" />
                        Abrir archivo
                        <ExternalLink className="w-3 h-3" />
                      </a>
                    ) : null}

                    {aiEnabled && row.geclisaAsId && (
                      <button
                        type="button"
                        disabled={!row.isPdf || status === 'loading'}
                        title={
                          !row.isPdf
                            ? 'El análisis IA solo admite PDF por el momento. Podés abrir el archivo con Ver.'
                            : 'Analizar este estudio con IA'
                        }
                        onClick={() => {
                          const opt = selectableOptionsByAsId[row.geclisaAsId!]
                          if (opt) setLaunchStudies([opt])
                        }}
                        className="px-2.5 py-1.5 bg-[#0e7c86] hover:bg-[#0b666e] text-white font-bold rounded-lg text-xs flex items-center gap-1 disabled:opacity-40 disabled:cursor-not-allowed"
                      >
                        <Sparkles className="w-3.5 h-3.5" />
                        Analizar IA
                      </button>
                    )}

                    {row.origin === 'crm' && row.crm && (
                      <button
                        type="button"
                        disabled={isHceSynced ? !canDeleteHce : !isAuthor}
                        onClick={() => openDeleteModal(row)}
                        className="p-1.5 text-[#9db0bc] hover:text-red-600 hover:bg-red-50 rounded transition-colors disabled:opacity-35 disabled:cursor-not-allowed disabled:hover:bg-transparent disabled:hover:text-[#9db0bc]"
                        title={
                          isHceSynced
                            ? canDeleteHce
                              ? 'Eliminar estudio de HCE y Geclisa'
                              : 'Solo el profesional que cargó este estudio puede eliminarlo'
                            : 'Eliminar registro del CRM'
                        }
                      >
                        <Trash2 className="w-4 h-4" />
                      </button>
                    )}
                  </div>
                </div>
              )
            })}
          </div>
        )}
      </div>

      {/* Barra flotante de selección múltiple */}
      {aiEnabled && selectedAsIds.length > 0 && (
        <div className="sticky bottom-2 z-30 mx-auto max-w-xl bg-[#16323f] text-white rounded-xl shadow-xl border border-[#2c5364] px-3.5 py-2 flex items-center justify-between gap-3 text-xs">
          <span className="font-bold whitespace-nowrap">
            {selectedAsIds.length} / 4 seleccionados
          </span>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => setSelectedAsIds([])}
              className="px-2.5 py-1 rounded-lg text-[#cfe3e5] hover:text-white font-semibold"
            >
              Limpiar selección
            </button>
            <button
              type="button"
              disabled={status === 'loading'}
              onClick={() => {
                const chosen = selectedAsIds
                  .map(id => selectableOptionsByAsId[id])
                  .filter(Boolean)
                if (chosen.length > 0) setLaunchStudies(chosen)
              }}
              className="px-3 py-1 rounded-lg bg-[#0e7c86] hover:bg-[#129aa6] text-white font-bold flex items-center gap-1.5 disabled:opacity-50"
            >
              <Sparkles className="w-3.5 h-3.5" />
              Analizar seleccionados con IA
            </button>
          </div>
        </div>
      )}

      {/* Modal inline de confirmación de eliminación */}
      {deleteTarget && (
        <div className="fixed inset-0 z-50 bg-black/50 flex items-center justify-center p-4">
          <div className="bg-white rounded-xl shadow-2xl border border-[#dde6ec] max-w-md w-full p-4 space-y-3 text-xs text-[#16323f]">
            <div className="flex items-start justify-between gap-2">
              <div className="flex items-center gap-2">
                <AlertTriangle
                  className={`w-5 h-5 shrink-0 ${
                    deleteTargetAnalysis?.status === 'verificado'
                      ? 'text-red-600'
                      : deleteTargetIsHceSynced
                      ? 'text-amber-600'
                      : 'text-[#0e7c86]'
                  }`}
                />
                <h3 className="font-black text-sm">
                  {deleteTargetIsHceSynced
                    ? deleteStep === 2
                      ? 'Confirmación final de eliminación'
                      : 'Eliminar estudio de HCE y Geclisa'
                    : 'Eliminar registro del CRM'}
                </h3>
              </div>
              <button
                type="button"
                disabled={deleting}
                onClick={() => setDeleteTarget(null)}
                className="text-[#728a99] hover:text-[#16323f]"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            {!deleteTargetIsHceSynced ? (
              <p className="text-xs text-[#4d6675]">
                ¿Eliminar <strong>{deleteTarget.titulo}</strong> del CRM?
                {deleteTarget.geclisaAsId
                  ? ' El archivo original en Geclisa no se borra y seguirá apareciendo en la lista.'
                  : ' Solo se eliminará el registro local.'}
              </p>
            ) : (
              <div className="space-y-2.5">
                <p className="text-xs text-[#4d6675]">
                  Esta acción eliminará <strong>{deleteTarget.titulo}</strong> tanto de la{' '}
                  <strong>Historia Clínica</strong> como del archivo adjunto en{' '}
                  <strong>Geclisa (#{deleteTarget.geclisaAsId})</strong>.
                </p>

                {deleteTargetAnalysis && (
                  <div
                    className={`p-2.5 rounded-lg border text-xs space-y-1 ${
                      deleteTargetAnalysis.status === 'verificado'
                        ? 'bg-red-50 border-red-200 text-red-900'
                        : 'bg-amber-50 border-amber-200 text-amber-900'
                    }`}
                  >
                    <div className="font-bold">
                      {deleteTargetAnalysis.status === 'verificado'
                        ? 'Análisis IA verificado clínicamente — esta acción desactivará un registro validado.'
                        : 'Análisis IA pendiente de verificación — esta acción lo archivará.'}
                    </div>
                    {deleteStep === 2 && (
                      <div>
                        Confirmá nuevamente para eliminar el archivo en Geclisa y desactivar el análisis IA asociado.
                      </div>
                    )}
                  </div>
                )}

                <div>
                  <label className="text-[10px] uppercase font-bold text-[#728a99] block mb-1">
                    Motivo de eliminación *
                  </label>
                  <textarea
                    rows={2}
                    value={deleteMotivo}
                    disabled={deleting || deleteStep === 2}
                    onChange={e => setDeleteMotivo(e.target.value)}
                    placeholder="Ej.: archivo erróneo, paciente equivocado, calidad ilegible..."
                    className="w-full border border-[#dde6ec] rounded px-2 py-1.5 text-xs focus:border-[#0e7c86] outline-none disabled:bg-gray-50"
                  />
                </div>
              </div>
            )}

            {deleteError && (
              <div className="p-2 rounded bg-red-50 border border-red-200 text-red-800 text-[11px] font-medium">
                {deleteError}
              </div>
            )}

            <div className="flex items-center justify-end gap-2 pt-1">
              <button
                type="button"
                disabled={deleting}
                onClick={() => setDeleteTarget(null)}
                className="px-3 py-1.5 rounded-lg border border-[#dde6ec] font-bold text-[#4d6675] hover:bg-gray-50 disabled:opacity-50"
              >
                Cancelar
              </button>
              <button
                type="button"
                disabled={deleting}
                onClick={() => void handleConfirmDelete()}
                className={`px-3 py-1.5 rounded-lg text-white font-bold inline-flex items-center gap-1.5 disabled:opacity-50 ${
                  deleteTargetAnalysis?.status === 'verificado'
                    ? 'bg-red-600 hover:bg-red-700'
                    : 'bg-[#0e7c86] hover:bg-[#0a636b]'
                }`}
              >
                {deleting && <Loader2 className="w-3.5 h-3.5 animate-spin" />}
                {deleteTargetIsHceSynced
                  ? deleteTargetAnalysis && deleteStep === 1
                    ? 'Continuar'
                    : 'Confirmar eliminación'
                  : 'Eliminar'}
              </button>
            </div>
          </div>
        </div>
      )}

      <ClinicalAiLaunchModal
        isOpen={Boolean(launchStudies && launchStudies.length > 0)}
        studies={launchStudies || []}
        analysesByAsId={analysesByAsId}
        submitting={status === 'loading'}
        onClose={() => setLaunchStudies(null)}
        onLaunch={handleLaunchSubmit}
      />

      <StudyAnalysisVerificationModal
        analysisId={openAnalysisId}
        onClose={() => setOpenAnalysisId(null)}
        onChanged={onRefreshAnalyses}
        onOpenPdf={handleOpenAnalysisPdf}
      />
    </div>
  )
}
