'use client'

import React, { useEffect, useMemo, useRef, useState } from 'react'
import {
  AlertCircle,
  Eye,
  ExternalLink,
  Loader2,
  Paperclip,
  Plus,
  RefreshCw,
  Sparkles,
  Trash2,
} from 'lucide-react'
import { EstudioOftalmo } from '../types'
import { ESTUDIOS } from '../catalogos'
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

interface TabEstudiosProps {
  pacienteId: string
  pacienteNombre?: string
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
  onAddEstudio: (estudio: Omit<EstudioOftalmo, 'id' | 'paciente_id'>) => Promise<void>
  onDeleteEstudio: (id: string) => Promise<void>
  onApplyDraftToConsulta?: (draft: { evolution: string; conclusions: string }) => void
}

interface UnifiedStudyRow {
  rowKey: string
  origin: 'crm' | 'geclisa'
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
  onAddEstudio,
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

  const [formOpen, setFormOpen] = useState(false)
  const [nuevoTipo, setNuevoTipo] = useState('')
  const [nuevaFecha, setNuevaFecha] = useState(new Date().toISOString().slice(0, 10))
  const [nuevoOjo, setNuevoOjo] = useState<'OD' | 'OI' | 'AO'>('AO')
  const [nuevoInforme, setNuevoInforme] = useState('')
  const [guardando, setGuardando] = useState(false)

  const [selectedAsIds, setSelectedAsIds] = useState<number[]>([])
  const [launchStudies, setLaunchStudies] = useState<GeclisaStudyOption[] | null>(null)
  const [openAnalysisId, setOpenAnalysisId] = useState<string | null>(null)

  useEffect(() => {
    setSelectedAsIds([])
    setLaunchStudies(null)
    setOpenAnalysisId(null)
  }, [pacienteId])

  useEffect(() => {
    if (status === 'success' && jobId && !notifiedJobIdsRef.current.has(jobId)) {
      notifiedJobIdsRef.current.add(jobId)
      onRefreshAnalyses()
    }
  }, [status, jobId, onRefreshAnalyses])

  const uniqueGeclisa = useMemo(
    () => getUniqueGeclisaFiles(estudios, archivosGeclisa),
    [estudios, archivosGeclisa]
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

    for (const est of estudios) {
      const asId = est.geclisa_as_id != null ? Number(est.geclisa_as_id) : undefined
      const linkedGeclisa = asId ? geclisaByAsId[asId] : undefined
      const titulo = est.tipo || est.tipo_estudio || linkedGeclisa?.titulo || 'Estudio'
      const formato = linkedGeclisa?.formato
      const hasAiAnalysis = asId ? Boolean(analysesByAsId[asId]) : false
      const isPdf = asId
        ? isPdfFile(formato, linkedGeclisa?.titulo || est.archivo_nombre, est.archivo_url) || hasAiAnalysis
        : false
      rows.push({
        rowKey: `crm-${est.id}`,
        origin: 'crm',
        fechaRaw: est.fecha ? est.fecha.slice(0, 10) : 'Sin fecha',
        fechaSort: normalizeDateToIso(est.fecha),
        titulo,
        ojo: est.ojo || 'AO',
        notas: est.notas || est.informe || '',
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
  }, [estudios, uniqueGeclisa, geclisaByAsId, analysesByAsId])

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
    if (!nuevoTipo) {
      alert('Seleccione o ingrese el tipo de estudio')
      return
    }
    setGuardando(true)
    try {
      await onAddEstudio({
        tipo: nuevoTipo,
        tipo_estudio: nuevoTipo,
        fecha: nuevaFecha,
        ojo: nuevoOjo,
        notas: nuevoInforme,
        informe: nuevoInforme,
      })
      setNuevoTipo('')
      setNuevoInforme('')
      setFormOpen(false)
    } finally {
      setGuardando(false)
    }
  }

  const isExternalSafeHttp = (url?: string) =>
    Boolean(url && /^https?:\/\//i.test(url) && !url.includes('/api/geclisa/'))

  const handleOpenAnalysisPdf = (asId: number) => {
    const linked = geclisaByAsId[asId]
    onOpenPdf({ as_id: asId, titulo: linked?.titulo || `Estudio #${asId}` })
  }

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
          onClick={() => setFormOpen(prev => !prev)}
          className="px-3 py-1.5 bg-[#0e7c86] hover:bg-[#0a636b] text-white rounded-lg text-xs font-bold flex items-center gap-1.5 shadow-sm transition-colors"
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
        <div className="bg-white border border-[#dde6ec] rounded-lg p-3 shadow-sm text-xs space-y-2.5">
          <div className="grid grid-cols-1 md:grid-cols-12 gap-2.5">
            <div className="md:col-span-6">
              <label className="text-[9px] uppercase font-bold text-[#728a99] block mb-0.5">Tipo de estudio</label>
              <select
                value={nuevoTipo}
                onChange={e => setNuevoTipo(e.target.value)}
                className="w-full border border-[#dde6ec] rounded px-2 py-1.5 bg-white text-xs font-bold"
              >
                <option value="">Seleccione estudio...</option>
                {ESTUDIOS.map(e => (
                  <option key={e.t} value={e.t}>{e.t}</option>
                ))}
              </select>
            </div>
            <div className="md:col-span-6">
              <label className="text-[9px] uppercase font-bold text-[#728a99] block mb-0.5">Notas / Informe</label>
              <input
                type="text"
                placeholder="Kmax, paquimetría, espesor foveal, conclusiones..."
                value={nuevoInforme}
                onChange={e => setNuevoInforme(e.target.value)}
                className="w-full border border-[#dde6ec] rounded px-2 py-1.5 text-xs focus:border-[#0e7c86] outline-none"
              />
            </div>
            <div className="md:col-span-4">
              <label className="text-[9px] uppercase font-bold text-[#728a99] block mb-0.5">Fecha realización</label>
              <input
                type="date"
                value={nuevaFecha}
                onChange={e => setNuevaFecha(e.target.value)}
                className="w-full border border-[#dde6ec] rounded px-2 py-1 text-xs"
              />
            </div>
            <div className="md:col-span-3">
              <label className="text-[9px] uppercase font-bold text-[#728a99] block mb-0.5">Ojo</label>
              <select
                value={nuevoOjo}
                onChange={e => setNuevoOjo(e.target.value as any)}
                className="w-full border border-[#dde6ec] rounded px-2 py-1 bg-white text-xs font-bold text-center"
              >
                <option>AO</option>
                <option>OD</option>
                <option>OI</option>
              </select>
            </div>
            <div className="md:col-span-5 flex items-end justify-end">
              <button
                type="button"
                disabled={guardando}
                onClick={handleCreate}
                className="px-4 py-1.5 bg-[#0e7c86] hover:bg-[#0a636b] text-white rounded text-xs font-bold transition-colors disabled:opacity-50"
              >
                {guardando ? 'Guardando...' : 'Guardar Estudio'}
              </button>
            </div>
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
                  <div className="flex md:flex-col items-center md:items-start gap-2 md:gap-1 min-w-[110px]">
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
                      <span
                        className={`text-[9px] font-bold uppercase px-1.5 py-0.5 rounded border ${
                          row.origin === 'crm'
                            ? 'bg-slate-100 text-slate-700 border-slate-200'
                            : 'bg-teal-50 text-teal-800 border-teal-200'
                        }`}
                      >
                        {row.origin === 'crm' ? 'CRM' : 'Geclisa'}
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
                    ) : row.origin === 'geclisa' ? (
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
                        onClick={() => {
                          const msg = row.geclisaAsId
                            ? '¿Eliminar este registro del CRM? El archivo original en Geclisa no se borra y seguirá apareciendo en la lista.'
                            : '¿Desea eliminar este registro de estudio del CRM?'
                          if (confirm(msg)) {
                            void onDeleteEstudio(row.crm!.id)
                          }
                        }}
                        className="p-1.5 text-[#9db0bc] hover:text-red-600 hover:bg-red-50 rounded transition-colors"
                        title="Eliminar registro del CRM"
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
