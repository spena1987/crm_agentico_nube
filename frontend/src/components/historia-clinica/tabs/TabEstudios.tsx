'use client'

import React, { useEffect, useState } from 'react'
import { EstudioOftalmo } from '../types'
import { ESTUDIOS } from '../catalogos'
import { Plus, Trash2, FileText, ExternalLink, Paperclip } from 'lucide-react'
import { BACKEND_URL } from '@/lib/api'
import { listPatientStudyAnalyses } from '@/lib/clinicalStudyAnalysesApi'
import type { ClinicalStudyAnalysisSummary } from '@/types/clinicalAi'
import StudyAnalysisStatusCard from '../StudyAnalysisStatusCard'
import StudyAnalysisVerificationModal from '../StudyAnalysisVerificationModal'

interface TabEstudiosProps {
  pacienteId?: string
  estudios: EstudioOftalmo[]
  onAddEstudio: (estudio: Omit<EstudioOftalmo, 'id' | 'paciente_id'>) => Promise<void>
  onDeleteEstudio: (id: string) => Promise<void>
}

export default function TabEstudios({
  pacienteId,
  estudios,
  onAddEstudio,
  onDeleteEstudio
}: TabEstudiosProps) {
  const [formOpen, setFormOpen] = useState(false)
  const [nuevoTipo, setNuevoTipo] = useState('')
  const [nuevaFecha, setNuevaFecha] = useState(new Date().toISOString().slice(0, 10))
  const [nuevoOjo, setNuevoOjo] = useState<'OD' | 'OI' | 'AO'>('AO')
  const [nuevoInforme, setNuevoInforme] = useState('')
  const [guardando, setGuardando] = useState(false)
  const [analysesByAsId, setAnalysesByAsId] = useState<Record<number, ClinicalStudyAnalysisSummary>>({})
  const [openAnalysisId, setOpenAnalysisId] = useState<string | null>(null)

  const cargarAnalisis = async () => {
    if (!pacienteId) return
    try {
      const list = await listPatientStudyAnalyses(pacienteId)
      const map: Record<number, ClinicalStudyAnalysisSummary> = {}
      for (const item of list) {
        map[item.geclisa_as_id] = item
      }
      setAnalysesByAsId(map)
    } catch {
      // Silencioso si no hay tabla migrada aún
    }
  }

  useEffect(() => {
    setAnalysesByAsId({})
    setOpenAnalysisId(null)
    if (pacienteId) {
      void cargarAnalisis()
    }
  }, [pacienteId])

  const sortedEstudios = [...estudios].sort((a, b) => (b.fecha || '').localeCompare(a.fecha || ''))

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
        informe: nuevoInforme
      })
      setNuevoTipo('')
      setNuevoInforme('')
      setFormOpen(false)
    } finally {
      setGuardando(false)
    }
  }

  const isImageUrl = (url?: string) => Boolean(url && /\.(png|jpe?g|webp|gif)(\?.*)?$/i.test(url))
  const isPdfUrl = (url?: string) => Boolean(url && /\.pdf(\?.*)?$/i.test(url))

  return (
    <div className="space-y-4 text-[#16323f]">
      {/* Botón colapsable para nuevo estudio */}
      <div className="flex items-center justify-between">
        <h2 className="text-xs font-black uppercase text-[#0e7c86] tracking-wider">
          Estudios Realizados ({sortedEstudios.length})
        </h2>
        <button
          type="button"
          onClick={() => setFormOpen(prev => !prev)}
          className="px-3 py-1.5 bg-[#0e7c86] hover:bg-[#0a636b] text-white rounded-lg text-xs font-bold flex items-center gap-1.5 shadow-sm transition-colors"
        >
          <Plus className="w-3.5 h-3.5" />
          {formOpen ? 'Cerrar formulario' : '+ Nuevo Estudio'}
        </button>
      </div>

      {/* Formulario colapsado */}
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

      {/* Listado cronológico con fecha a la izquierda y preview inline a la derecha */}
      <div className="bg-white border border-[#dde6ec] rounded-lg p-3 shadow-sm text-xs">
        {sortedEstudios.length === 0 ? (
          <div className="py-8 text-center text-xs text-[#728a99] italic">
            No hay estudios cargados en la historia clínica.
          </div>
        ) : (
          <div className="space-y-2.5">
            {sortedEstudios.map(est => {
              const tituloEstudio = est.tipo || est.tipo_estudio || 'Estudio'
              const notasEstudio = est.notas || est.informe || ''
              return (
                <div
                  key={est.id}
                  className="p-3 rounded-lg border border-[#dde6ec] hover:border-[#b3c7d1] bg-[#f7fafb] grid grid-cols-1 md:grid-cols-12 gap-3 items-start"
                >
                  {/* Fecha a la izquierda */}
                  <div className="md:col-span-2 flex md:flex-col items-center md:items-start gap-2 md:gap-1">
                    <span className="font-mono font-black text-xs text-[#0e7c86]">
                      {est.fecha ? est.fecha.slice(0, 10) : 'Sin fecha'}
                    </span>
                    <span className="text-[10px] font-black uppercase px-2 py-0.5 rounded bg-[#e4f3f4] text-[#0e7c86] border border-[#c3e2e4]">
                      {est.ojo || 'AO'}
                    </span>
                  </div>

                  {/* Detalle e informe */}
                  <div className="md:col-span-6 space-y-1.5">
                    <div className="font-extrabold text-sm text-[#16323f]">
                      {tituloEstudio}
                    </div>
                    {notasEstudio ? (
                      <p className="text-xs text-[#16323f] bg-white p-2 rounded border border-[#eef3f6] whitespace-pre-wrap">
                        {notasEstudio}
                      </p>
                    ) : (
                      <p className="text-[11px] text-[#728a99] italic">Sin notas adicionales</p>
                    )}
                    {est.geclisa_as_id && analysesByAsId[est.geclisa_as_id] && (
                      <StudyAnalysisStatusCard
                        summary={analysesByAsId[est.geclisa_as_id]}
                        onOpenAnalysis={id => setOpenAnalysisId(id)}
                      />
                    )}
                  </div>

                  {/* Previsualización inline a la derecha + eliminar */}
                  <div className="md:col-span-4 flex flex-col items-end gap-2">
                    <div className="flex items-center gap-1.5 w-full justify-end">
                      {est.archivo_url && (
                        <a
                          href={est.archivo_url}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="inline-flex items-center gap-1 text-[11px] font-bold text-[#0e7c86] hover:underline bg-white px-2 py-1 rounded border border-[#dde6ec]"
                        >
                          <Paperclip className="w-3 h-3" />
                          Abrir archivo
                          <ExternalLink className="w-3 h-3" />
                        </a>
                      )}
                      <button
                        type="button"
                        onClick={() => {
                          if (confirm('¿Desea eliminar este registro de estudio?')) {
                            onDeleteEstudio(est.id)
                          }
                        }}
                        className="p-1.5 text-[#9db0bc] hover:text-red-600 hover:bg-red-50 rounded transition-colors"
                        title="Eliminar estudio"
                      >
                        <Trash2 className="w-4 h-4" />
                      </button>
                    </div>
                    {est.archivo_url && isImageUrl(est.archivo_url) && (
                      <a href={est.archivo_url} target="_blank" rel="noopener noreferrer" className="block w-full">
                        <img
                          src={est.archivo_url}
                          alt={tituloEstudio}
                          className="w-full max-h-32 object-cover rounded border border-[#dde6ec] bg-white"
                        />
                      </a>
                    )}
                    {est.archivo_url && isPdfUrl(est.archivo_url) && (
                      <iframe
                        src={est.archivo_url}
                        title={tituloEstudio}
                        className="w-full h-32 rounded border border-[#dde6ec] bg-white"
                      />
                    )}
                  </div>
                </div>
              )
            })}
          </div>
        )}
      </div>

      <StudyAnalysisVerificationModal
        analysisId={openAnalysisId}
        onClose={() => setOpenAnalysisId(null)}
        onChanged={() => void cargarAnalisis()}
        onOpenPdf={asId => {
          window.open(`${BACKEND_URL}/api/geclisa/archivos/${asId}/ver`, '_blank', 'noopener,noreferrer')
        }}
      />
    </div>
  )
}

