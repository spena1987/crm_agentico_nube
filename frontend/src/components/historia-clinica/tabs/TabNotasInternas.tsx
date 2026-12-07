'use client'

import React, { useState, useEffect, useCallback } from 'react'
import { Lock, Send, Clock, User, AlertCircle, Ban, RefreshCw } from 'lucide-react'
import { apiFetch } from '@/lib/api'
import { NotaInternaHce } from '../types'

interface TabNotasInternasProps {
  pacienteId: string
  consultaActivaId?: string | null
}

export default function TabNotasInternas({
  pacienteId,
  consultaActivaId
}: TabNotasInternasProps) {
  const [notas, setNotas] = useState<NotaInternaHce[]>([])
  const [total, setTotal] = useState(0)
  const [loading, setLoading] = useState(true)
  const [submitting, setSubmitting] = useState(false)
  const [texto, setTexto] = useState('')
  const [vincularConsulta, setVincularConsulta] = useState(true)
  const [anulandoId, setAnulandoId] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)

  const cargarNotas = useCallback(async (offset = 0, append = false) => {
    if (!pacienteId) return
    setLoading(true)
    setError(null)
    try {
      const res = await apiFetch(`/api/oftalmo/pacientes/${pacienteId}/notas-internas?limit=50&offset=${offset}`)
      if (!res.ok) throw new Error(`HTTP ${res.status}`)
      const data = await res.json()
      const list: NotaInternaHce[] = data.notas || []
      setNotas(prev => (append ? [...prev, ...list] : list))
      setTotal(data.total ?? list.length)
    } catch (e: any) {
      setError(e?.message || 'Error al cargar las notas internas.')
    } finally {
      setLoading(false)
    }
  }, [pacienteId])

  useEffect(() => {
    cargarNotas(0, false)
  }, [cargarNotas])

  const handleAgregarNota = async (e: React.FormEvent) => {
    e.preventDefault()
    const clean = texto.trim()
    if (!clean || submitting) return
    setSubmitting(true)
    setError(null)
    try {
      const res = await apiFetch(`/api/oftalmo/pacientes/${pacienteId}/notas-internas`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          texto: clean,
          consulta_id: vincularConsulta && consultaActivaId ? consultaActivaId : null,
          anula_nota_id: anulandoId
        })
      })
      if (!res.ok) {
        const err = await res.json().catch(() => ({}))
        throw new Error(err?.detail || `HTTP ${res.status}`)
      }
      setTexto('')
      setAnulandoId(null)
      await cargarNotas(0, false)
    } catch (e: any) {
      setError(e?.message || 'No se pudo guardar la nota interna.')
    } finally {
      setSubmitting(false)
    }
  }

  const notasAnuladas = new Set(
    notas.map(n => n.anula_nota_id).filter(Boolean) as string[]
  )

  return (
    <div className="space-y-4 max-w-4xl mx-auto">
      {/* Banner de uso interno */}
      <div className="bg-amber-50 border border-amber-200 rounded-xl px-4 py-2.5 flex items-center justify-between gap-3">
        <div className="flex items-center gap-2 text-xs text-amber-900">
          <Lock className="w-4 h-4 text-amber-700 flex-shrink-0" />
          <span>
            <strong>Uso interno exclusivo del equipo</strong> — Registro cronológico <em>append-only</em>. No se imprime ni se envía a Geclisa.
          </span>
        </div>
        <button
          type="button"
          onClick={() => cargarNotas(0, false)}
          className="text-xs font-semibold text-amber-800 hover:bg-amber-100 px-2 py-1 rounded flex items-center gap-1"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
          Actualizar
        </button>
      </div>

      {/* Formulario de alta rápida */}
      <form onSubmit={handleAgregarNota} className="bg-white border border-[#dde6ec] rounded-xl p-3.5 shadow-xs space-y-2.5">
        {anulandoId && (
          <div className="bg-red-50 border border-red-200 rounded-lg px-3 py-1.5 text-xs text-red-800 flex items-center justify-between">
            <span>Registrando nota de anulación sobre un apunte previo.</span>
            <button
              type="button"
              onClick={() => setAnulandoId(null)}
              className="font-bold underline"
            >
              Cancelar anulación
            </button>
          </div>
        )}
        <textarea
          rows={3}
          value={texto}
          onChange={e => setTexto(e.target.value)}
          placeholder={
            anulandoId
              ? 'Escribí el motivo de anulación o corrección...'
              : 'Escribí una nota interna operativa o de seguimiento para el equipo...'
          }
          className="w-full border border-[#dde6ec] rounded-lg px-3 py-2 text-xs bg-[#fffdf5] focus:border-[#0e7c86] outline-none resize-y"
        />
        <div className="flex flex-wrap items-center justify-between gap-2">
          {consultaActivaId ? (
            <label className="flex items-center gap-1.5 text-xs text-slate-600 cursor-pointer">
              <input
                type="checkbox"
                checked={vincularConsulta}
                onChange={e => setVincularConsulta(e.target.checked)}
                className="accent-[#0e7c86]"
              />
              <span>Asociar a la consulta abierta</span>
            </label>
          ) : (
            <span />
          )}
          <button
            type="submit"
            disabled={!texto.trim() || submitting}
            className="px-4 py-1.5 bg-[#0e7c86] hover:bg-[#0a636b] text-white rounded-lg text-xs font-bold flex items-center gap-1.5 disabled:opacity-50"
          >
            <Send className="w-3.5 h-3.5" />
            {submitting ? 'Registrando...' : anulandoId ? 'Registrar Anulación' : 'Agregar Nota'}
          </button>
        </div>
      </form>

      {error && (
        <div className="bg-red-50 border border-red-200 rounded-lg px-3 py-2 text-xs text-red-700 flex items-center gap-2">
          <AlertCircle className="w-4 h-4 flex-shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {/* Listado cronológico */}
      <div className="space-y-2.5">
        {notas.map(n => {
          const estaAnulada = notasAnuladas.has(n.id)
          const esAnulacion = !!n.anula_nota_id
          return (
            <div
              key={n.id}
              className={`bg-white border rounded-xl p-3.5 shadow-xs space-y-1.5 ${
                esAnulacion
                  ? 'border-red-200 bg-red-50/40'
                  : estaAnulada
                  ? 'border-slate-200 opacity-60'
                  : 'border-[#dde6ec]'
              }`}
            >
              <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-slate-500">
                <div className="flex items-center gap-2">
                  <span className="inline-flex items-center gap-1 font-bold text-[#16323f]">
                    <User className="w-3.5 h-3.5 text-[#0e7c86]" />
                    {n.profesional_nombre}
                  </span>
                  {n.legacy && (
                    <span className="px-2 py-0.5 rounded-full bg-slate-100 text-slate-600 font-bold text-[10px]">
                      Histórico de consulta
                    </span>
                  )}
                  {esAnulacion && (
                    <span className="px-2 py-0.5 rounded-full bg-red-100 text-red-700 font-bold text-[10px]">
                      Nota de anulación
                    </span>
                  )}
                  {estaAnulada && (
                    <span className="px-2 py-0.5 rounded-full bg-slate-200 text-slate-600 font-bold text-[10px]">
                      Anulada
                    </span>
                  )}
                </div>
                <div className="flex items-center gap-2">
                  <span className="inline-flex items-center gap-1">
                    <Clock className="w-3 h-3" />
                    {n.created_at ? new Date(n.created_at).toLocaleString('es-AR') : '—'}
                  </span>
                  {!n.legacy && !estaAnulada && !esAnulacion && (
                    <button
                      type="button"
                      onClick={() => setAnulandoId(n.id)}
                      className="text-[10px] font-bold text-slate-400 hover:text-red-600 flex items-center gap-0.5"
                      title="Registrar anulación de esta nota"
                    >
                      <Ban className="w-3 h-3" />
                      Anular
                    </button>
                  )}
                </div>
              </div>
              <p className={`text-xs text-[#16323f] whitespace-pre-wrap leading-relaxed ${estaAnulada ? 'line-through' : ''}`}>
                {n.texto}
              </p>
            </div>
          )
        })}

        {!loading && notas.length === 0 && (
          <div className="bg-white border border-dashed border-[#dde6ec] rounded-xl p-8 text-center text-xs text-slate-400">
            No hay notas internas registradas para este paciente.
          </div>
        )}

        {notas.length < total && (
          <div className="text-center pt-2">
            <button
              type="button"
              onClick={() => cargarNotas(notas.length, true)}
              className="px-4 py-1.5 text-xs font-bold text-[#0e7c86] bg-white border border-[#bfe0e3] rounded-lg hover:bg-[#e7f4f5]"
            >
              Cargar más notas ({notas.length} de {total})
            </button>
          </div>
        )}
      </div>
    </div>
  )
}
