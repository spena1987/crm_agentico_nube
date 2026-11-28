'use client'

import React, { useState } from 'react'
import { Ban } from 'lucide-react'
import { apiFetch } from '@/lib/api'

interface ExclusionEncuestaToggleProps {
  turnoId: string
  initialExcluded: boolean
  initialMotivo?: string | null
  canEdit: boolean
}

export function ExclusionEncuestaToggle({
  turnoId,
  initialExcluded,
  initialMotivo,
  canEdit,
}: ExclusionEncuestaToggleProps) {
  const [excluded, setExcluded] = useState(initialExcluded)
  const [motivo, setMotivo] = useState(initialMotivo || '')
  const [saving, setSaving] = useState(false)
  const [msg, setMsg] = useState<string | null>(null)

  const handleSave = async (nextExcluded: boolean, nextMotivo: string) => {
    if (!canEdit || !turnoId) return
    try {
      setSaving(true)
      setMsg(null)
      const res = await apiFetch(`/api/encuestas/quirofano/${encodeURIComponent(turnoId)}/exclusion`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          excluir_encuesta: nextExcluded,
          motivo: nextExcluded ? nextMotivo.trim() || null : null,
        }),
      })
      if (!res.ok) throw new Error('No se pudo actualizar la exclusión.')
      setExcluded(nextExcluded)
      if (!nextExcluded) setMotivo('')
      setMsg(nextExcluded ? 'Excluido de encuestas D+1 y D+30.' : 'Exclusión quitada.')
    } catch (err: any) {
      setMsg(err?.message || 'Error guardando exclusión.')
    } finally {
      setSaving(false)
    }
  }

  return (
    <div className="p-3 rounded-xl bg-slate-50 dark:bg-slate-800/40 border border-slate-200 dark:border-slate-700 space-y-2">
      <div className="flex items-center justify-between gap-2">
        <label className="inline-flex items-center gap-2 text-xs font-semibold text-slate-800 dark:text-slate-200 cursor-pointer">
          <input
            type="checkbox"
            disabled={!canEdit || saving}
            checked={excluded}
            onChange={(e) => handleSave(e.target.checked, motivo)}
            className="w-4 h-4 accent-red-600"
          />
          <Ban className="w-3.5 h-3.5 text-red-500" />
          <span>Excluir de encuestas de satisfacción (D+1 y D+30)</span>
        </label>
        {msg && <span className="text-[11px] text-slate-500 dark:text-slate-400">{msg}</span>}
      </div>
      {excluded && (
        <div className="flex gap-2">
          <input
            type="text"
            disabled={!canEdit || saving}
            value={motivo}
            onChange={(e) => setMotivo(e.target.value)}
            placeholder="Motivo clínico opcional (ej. complicación / reintervención)"
            className="flex-1 rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 px-2.5 py-1 text-xs text-slate-900 dark:text-slate-100"
          />
          {canEdit && (
            <button
              type="button"
              disabled={saving}
              onClick={() => handleSave(true, motivo)}
              className="px-2.5 py-1 rounded-lg bg-slate-800 dark:bg-slate-700 text-white text-[11px] font-medium hover:bg-slate-900"
            >
              Guardar motivo
            </button>
          )}
        </div>
      )}
    </div>
  )
}
