'use client'

import React, { useEffect, useState } from 'react'
import {
  AlertCircle,
  ArrowRight,
  ChevronDown,
  ChevronUp,
  Eye,
  FileHeart,
  Loader2,
  Pill,
  RefreshCw,
  Search,
  FolderDown,
} from 'lucide-react'
import { BACKEND_URL, getAuthHeaders } from '@/lib/api'
import type { ClinicalStudyAnalysisSummary } from '@/types/clinicalAi'
import StudyAnalysisStatusCard from '../StudyAnalysisStatusCard'
import StudyAnalysisVerificationModal from '../StudyAnalysisVerificationModal'
import type { ArchivoGeclisa } from '../studyMergeUtils'
import type { VisorArchivoTarget } from '../ModalVisorPdfGeclisa'

type TabTipo = 'evoluciones' | 'indicaciones' | 'archivos'

interface EvolucionClinica {
  hc_id: number
  fecha: string
  fecha_hora?: string
  hora: string
  prestador: string
  especialidad: string
  area: string
  texto: string
  nombre_plantilla: string
}

interface IndicacionMedica {
  id: number
  tipo: string
  tipo_label: string
  fecha: string
  hora: string
  prestador: string
  especialidad: string
  titulo: string
  texto: string
  plantilla: string
}

interface TabGeclisaLegadoProps {
  paciente: {
    id: string
    nombre: string
    dni?: string | null
    geclisa_ficha_id?: number | null
  }
  initialSubTab?: TabTipo
  archivosGeclisa: ArchivoGeclisa[]
  cargandoArchivos: boolean
  errorArchivos: string
  onRetryArchivos: () => void
  analysesByAsId: Record<number, ClinicalStudyAnalysisSummary>
  onRefreshAnalyses: () => void
  onOpenPdf: (archivo: VisorArchivoTarget) => void
  onGoToEstudios: () => void
}

export default function TabGeclisaLegado({
  paciente,
  initialSubTab,
  archivosGeclisa,
  cargandoArchivos,
  errorArchivos,
  onRetryArchivos,
  analysesByAsId,
  onRefreshAnalyses,
  onOpenPdf,
  onGoToEstudios,
}: TabGeclisaLegadoProps) {
  const [activeTab, setActiveTab] = useState<TabTipo>(initialSubTab || 'evoluciones')

  useEffect(() => {
    if (initialSubTab) {
      setActiveTab(initialSubTab)
    }
  }, [initialSubTab])

  const [cargandoEvoluciones, setCargandoEvoluciones] = useState(false)
  const [cargandoIndicaciones, setCargandoIndicaciones] = useState(false)
  const [dataHc, setDataHc] = useState<{ evoluciones_recientes?: EvolucionClinica[] } | null>(null)
  const [dataInd, setDataInd] = useState<{ indicaciones?: IndicacionMedica[] } | null>(null)
  const [errorHc, setErrorHc] = useState('')
  const [errorInd, setErrorInd] = useState('')
  const [busqueda, setBusqueda] = useState('')
  const [expandedItems, setExpandedItems] = useState<Record<string, boolean>>({})
  const [openAnalysisId, setOpenAnalysisId] = useState<string | null>(null)

  const queryId = paciente.geclisa_ficha_id || paciente.id || paciente.dni

  useEffect(() => {
    setDataHc(null)
    setDataInd(null)
    setErrorHc('')
    setErrorInd('')
    setOpenAnalysisId(null)
  }, [paciente.id, paciente.geclisa_ficha_id])

  useEffect(() => {
    if (activeTab === 'evoluciones' && !dataHc && !cargandoEvoluciones && !errorHc) {
      void cargarEvoluciones()
    } else if (activeTab === 'indicaciones' && !dataInd && !cargandoIndicaciones && !errorInd) {
      void cargarIndicaciones()
    }
  }, [activeTab, paciente.id, paciente.geclisa_ficha_id, dataHc, dataInd, cargandoEvoluciones, cargandoIndicaciones, errorHc, errorInd])

  const cargarEvoluciones = async () => {
    if (!queryId) return
    setCargandoEvoluciones(true)
    setErrorHc('')
    try {
      const headers = await getAuthHeaders()
      const res = await fetch(`${BACKEND_URL}/api/geclisa/pacientes/${encodeURIComponent(queryId)}/historia-clinica`, {
        headers,
      })
      if (!res.ok) {
        const errData = await res.json().catch(() => null)
        throw new Error(errData?.detail || `Error ${res.status}`)
      }
      const data = await res.json()
      setDataHc(data)
    } catch (err: any) {
      setErrorHc(err.message || 'No se pudo conectar con Geclisa.')
    } finally {
      setCargandoEvoluciones(false)
    }
  }

  const cargarIndicaciones = async () => {
    if (!queryId) return
    setCargandoIndicaciones(true)
    setErrorInd('')
    try {
      const headers = await getAuthHeaders()
      const res = await fetch(`${BACKEND_URL}/api/geclisa/pacientes/${encodeURIComponent(queryId)}/indicaciones`, {
        headers,
      })
      if (!res.ok) {
        const errData = await res.json().catch(() => null)
        throw new Error(errData?.detail || `Error ${res.status}`)
      }
      const data = await res.json()
      setDataInd(data)
    } catch (err: any) {
      setErrorInd(err.message || 'No se pudo conectar con Geclisa.')
    } finally {
      setCargandoIndicaciones(false)
    }
  }

  const toggleExpand = (id: string) => {
    setExpandedItems(prev => ({ ...prev, [id]: !prev[id] }))
  }

  const filteredArchivos = busqueda.trim()
    ? archivosGeclisa.filter(a =>
        `${a.titulo || ''} ${a.clase || ''} ${a.fecha || ''}`
          .toLowerCase()
          .includes(busqueda.trim().toLowerCase())
      )
    : archivosGeclisa

  return (
    <div className="space-y-3 text-[#16323f]">
      {/* Selector de subpestañas */}
      <div className="flex items-center justify-between border-b border-[#dde6ec] pb-2 gap-2 flex-wrap">
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => setActiveTab('evoluciones')}
            className={`px-3 py-1.5 rounded-lg text-xs font-bold transition-all flex items-center gap-1.5 ${
              activeTab === 'evoluciones'
                ? 'bg-[#0e7c86] text-white shadow-sm'
                : 'bg-white border border-[#dde6ec] text-[#728a99] hover:text-[#16323f]'
            }`}
          >
            <FileHeart className="w-3.5 h-3.5" />
            Evoluciones Geclisa
          </button>
          <button
            type="button"
            onClick={() => setActiveTab('indicaciones')}
            className={`px-3 py-1.5 rounded-lg text-xs font-bold transition-all flex items-center gap-1.5 ${
              activeTab === 'indicaciones'
                ? 'bg-[#0e7c86] text-white shadow-sm'
                : 'bg-white border border-[#dde6ec] text-[#728a99] hover:text-[#16323f]'
            }`}
          >
            <Pill className="w-3.5 h-3.5" />
            Indicaciones Geclisa
          </button>
          <button
            type="button"
            onClick={() => setActiveTab('archivos')}
            className={`px-3 py-1.5 rounded-lg text-xs font-bold transition-all flex items-center gap-1.5 ${
              activeTab === 'archivos'
                ? 'bg-[#0e7c86] text-white shadow-sm'
                : 'bg-white border border-[#dde6ec] text-[#728a99] hover:text-[#16323f]'
            }`}
          >
            <FolderDown className="w-3.5 h-3.5" />
            Archivos Geclisa
          </button>
        </div>

        <div className="relative w-64">
          <Search className="w-3.5 h-3.5 absolute left-2.5 top-2 text-[#9db0bc]" />
          <input
            type="text"
            placeholder="Buscar en Geclisa..."
            value={busqueda}
            onChange={e => setBusqueda(e.target.value)}
            className="w-full pl-8 pr-3 py-1 text-xs border border-[#dde6ec] rounded-lg bg-white outline-none focus:border-[#0e7c86]"
          />
        </div>
      </div>

      {activeTab === 'evoluciones' && (
        <div className="space-y-2">
          {cargandoEvoluciones ? (
            <div className="py-12 text-center text-xs text-[#728a99] flex items-center justify-center gap-2">
              <Loader2 className="w-4 h-4 animate-spin text-[#0e7c86]" />
              Consultando evoluciones en Geclisa...
            </div>
          ) : errorHc ? (
            <div className="p-4 bg-red-50 text-red-600 rounded-lg text-xs border border-red-200">
              {errorHc}
            </div>
          ) : dataHc?.evoluciones_recientes?.length ? (
            dataHc.evoluciones_recientes.map(ev => {
              const isExpanded = expandedItems[`ev_${ev.hc_id}`] !== false
              const isCrm = ev.texto?.includes('CRM Oftalmológico') || (ev as any).origen === 'crm' || (ev as any).es_crm
              return (
                <div key={ev.hc_id} className="bg-white border border-[#dde6ec] rounded-lg p-3 text-xs shadow-sm space-y-2">
                  <div className="flex items-center justify-between">
                    <div className="flex items-center gap-2 flex-wrap">
                      <span className="font-extrabold text-[#0e7c86]">{ev.fecha}</span>
                      <span className="text-[10px] text-[#728a99]">{ev.hora}</span>
                      <span className="text-[10px] bg-gray-100 px-2 py-0.5 rounded font-semibold text-gray-700">
                        {ev.prestador} ({ev.especialidad || 'Oftalmología'})
                      </span>
                      {isCrm ? (
                        <span className="text-[9.5px] bg-[#e4f3f4] text-[#0e7c86] border border-[#c3e2e4] px-2 py-0.5 rounded-full font-black">
                          CRM Oftalmológico • hcId #{ev.hc_id}
                        </span>
                      ) : (
                        <span className="text-[9.5px] bg-amber-50 text-amber-800 border border-amber-200 px-2 py-0.5 rounded-full font-bold">
                          Geclisa Escritorio • hcId #{ev.hc_id}
                        </span>
                      )}
                    </div>
                    <button
                      type="button"
                      onClick={() => toggleExpand(`ev_${ev.hc_id}`)}
                      className="text-[#728a99] hover:text-[#16323f]"
                    >
                      {isExpanded ? <ChevronUp className="w-4 h-4" /> : <ChevronDown className="w-4 h-4" />}
                    </button>
                  </div>
                  {isExpanded && (
                    <div className="bg-[#f7fafb] p-3 rounded border border-[#eef3f6] font-mono text-[11px] whitespace-pre-wrap leading-relaxed">
                      {ev.texto}
                    </div>
                  )}
                </div>
              )
            })
          ) : (
            <div className="py-8 text-center text-xs text-[#728a99] italic">
              No se encontraron evoluciones registradas en Geclisa para este paciente.
            </div>
          )}
        </div>
      )}

      {activeTab === 'indicaciones' && (
        <div className="space-y-2">
          {cargandoIndicaciones ? (
            <div className="py-12 text-center text-xs text-[#728a99] flex items-center justify-center gap-2">
              <Loader2 className="w-4 h-4 animate-spin text-[#0e7c86]" />
              Consultando indicaciones en Geclisa...
            </div>
          ) : errorInd ? (
            <div className="p-4 bg-red-50 text-red-600 rounded-lg text-xs border border-red-200">
              {errorInd}
            </div>
          ) : dataInd?.indicaciones?.length ? (
            dataInd.indicaciones.map(ind => (
              <div key={ind.id} className="bg-white border border-[#dde6ec] rounded-lg p-3 text-xs shadow-sm space-y-1.5">
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-2">
                    <span className="font-extrabold text-[#1a7f4b]">{ind.fecha} {ind.hora}</span>
                    <span className="text-[10px] bg-[#e6f5ec] text-[#1a7f4b] font-bold px-2 py-0.5 rounded">
                      {ind.tipo_label || ind.tipo}
                    </span>
                    <span className="text-[10px] text-[#728a99]">{ind.prestador}</span>
                  </div>
                </div>
                <div className="font-bold text-[#16323f]">{ind.titulo}</div>
                <div className="bg-[#f7fafb] p-2.5 rounded border border-[#eef3f6] whitespace-pre-wrap text-[11px]">
                  {ind.texto}
                </div>
              </div>
            ))
          ) : (
            <div className="py-8 text-center text-xs text-[#728a99] italic">
              No hay indicaciones registradas en Geclisa para este paciente.
            </div>
          )}
        </div>
      )}

      {activeTab === 'archivos' && (
        <div className="space-y-3">
          <div className="bg-[#eef7f8] border border-[#cfe3e5] rounded-lg px-3 py-2 flex items-center justify-between gap-2 text-xs">
            <span className="text-[#16323f]">
              Vista de consulta histórica (<b>solo lectura</b>). Para analizar estudios con IA o combinarlos, ir a <b>Estudios</b>.
            </span>
            <button
              type="button"
              onClick={onGoToEstudios}
              className="px-2.5 py-1 rounded-lg bg-[#0e7c86] hover:bg-[#0b666e] text-white font-bold text-[11px] flex items-center gap-1 shrink-0"
            >
              Ir a Estudios
              <ArrowRight className="w-3 h-3" />
            </button>
          </div>

          {cargandoArchivos ? (
            <div className="py-12 text-center text-xs text-[#728a99] flex items-center justify-center gap-2">
              <Loader2 className="w-4 h-4 animate-spin text-[#0e7c86]" />
              Consultando archivos en Geclisa...
            </div>
          ) : errorArchivos ? (
            <div className="p-3 bg-red-50 text-red-600 rounded-lg text-xs border border-red-200 flex items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <AlertCircle className="w-4 h-4 shrink-0" />
                <span>{errorArchivos}</span>
              </div>
              <button
                type="button"
                onClick={onRetryArchivos}
                className="px-2 py-1 rounded bg-white border border-red-200 font-bold flex items-center gap-1"
              >
                <RefreshCw className="w-3 h-3" />
                Reintentar
              </button>
            </div>
          ) : filteredArchivos.length > 0 ? (
            <div className="grid grid-cols-1 md:grid-cols-2 gap-2">
              {filteredArchivos.map(arch => {
                const summary = analysesByAsId[Number(arch.as_id)]
                return (
                  <div
                    key={arch.as_id}
                    className="bg-white border border-[#dde6ec] hover:border-[#0e7c86] rounded-lg p-3 text-xs shadow-sm space-y-2 transition-colors"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <div className="space-y-0.5 min-w-0">
                        <div className="font-bold text-[#16323f] truncate max-w-xs">{arch.titulo}</div>
                        <div className="text-[10px] text-[#728a99]">
                          {arch.fecha} · {arch.clase} ({arch.formato})
                        </div>
                      </div>
                      <button
                        type="button"
                        onClick={() => onOpenPdf({ as_id: arch.as_id, titulo: arch.titulo })}
                        className="px-2.5 py-1 bg-[#e4f3f4] text-[#0e7c86] font-bold rounded hover:bg-[#c3e2e4] text-xs flex items-center gap-1 shrink-0"
                      >
                        <Eye className="w-3.5 h-3.5" />
                        Ver
                      </button>
                    </div>
                    {summary && (
                      <StudyAnalysisStatusCard
                        summary={summary}
                        onOpenAnalysis={id => setOpenAnalysisId(id)}
                      />
                    )}
                  </div>
                )
              })}
            </div>
          ) : (
            <div className="py-8 text-center text-xs text-[#728a99] italic">
              No hay archivos adjuntos en Geclisa para este paciente.
            </div>
          )}
        </div>
      )}

      <StudyAnalysisVerificationModal
        analysisId={openAnalysisId}
        onClose={() => setOpenAnalysisId(null)}
        onChanged={onRefreshAnalyses}
        onOpenPdf={asId => {
          const found = archivosGeclisa.find(a => Number(a.as_id) === Number(asId))
          onOpenPdf({ as_id: asId, titulo: found?.titulo || `Estudio #${asId}` })
        }}
      />
    </div>
  )
}
