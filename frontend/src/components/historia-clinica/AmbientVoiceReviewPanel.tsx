'use client'

import React, { useMemo, useState } from 'react'
import {
  AlertTriangle,
  CheckCircle2,
  ClipboardCopy,
  FileAudio,
  Info,
  X,
} from 'lucide-react'
import type { CompletedVoiceDraftPayload } from '@/context/AmbientVoiceContext'

export interface ApplyVoiceDraftPayload {
  consultaId: string
  evolution: string
  dxPresuntivo?: string | null
  mode: 'append' | 'replace'
}

export interface ApplyVoiceDraftResult {
  ok: boolean
  error?: string
  needsReconfirm?: boolean
  latestObservaciones?: string
}

interface AmbientVoiceReviewPanelProps {
  payload: CompletedVoiceDraftPayload
  activePacienteId: string
  activeConsultaId: string | null
  isBloqueadaDefinitiva: boolean
  onApply: (payload: ApplyVoiceDraftPayload) => Promise<ApplyVoiceDraftResult>
  onDismiss: () => void
}

const HIGHLIGHT_RE =
  /(\[VERIFICAR OJO\]|\[INAUDIBLE\]|\b(?:OD|OI|AO|AV|AVSC|AVCC|PIO)\b|\b\d+(?:[.,]\d+)?\s*(?:mmHg|D|mm|µm|um)?\b)/g

function renderHighlightedText(text: string): React.ReactNode {
  const parts = text.split(HIGHLIGHT_RE)
  return parts.map((part, idx) => {
    if (!part) return null
    if (part === '[VERIFICAR OJO]' || part === '[INAUDIBLE]') {
      return (
        <mark
          key={idx}
          className="bg-red-100 text-red-800 font-bold px-1 rounded border border-red-300"
        >
          {part}
        </mark>
      )
    }
    if (/^(OD|OI|AO|AV|AVSC|AVCC|PIO)$/.test(part)) {
      return (
        <mark
          key={idx}
          className="bg-teal-100 text-teal-900 font-bold px-0.5 rounded"
        >
          {part}
        </mark>
      )
    }
    if (/^\d+(?:[.,]\d+)?\s*(?:mmHg|D|mm|µm|um)?$/.test(part)) {
      return (
        <span key={idx} className="font-mono font-semibold text-amber-900 bg-amber-100/70 px-0.5 rounded">
          {part}
        </span>
      )
    }
    return <React.Fragment key={idx}>{part}</React.Fragment>
  })
}

export default function AmbientVoiceReviewPanel({
  payload,
  activePacienteId,
  activeConsultaId,
  isBloqueadaDefinitiva,
  onApply,
  onDismiss,
}: AmbientVoiceReviewPanelProps) {
  const { draft } = payload
  const [evolutionText, setEvolutionText] = useState(draft.draft_evolution || '')
  const [selectedDx, setSelectedDx] = useState<string>(draft.suggested_dx_presuntivo || '')
  const [includeDx, setIncludeDx] = useState(Boolean(draft.suggested_dx_presuntivo))
  const [mode, setMode] = useState<'append' | 'replace'>('append')
  const [applying, setApplying] = useState(false)
  const [copied, setCopied] = useState(false)
  const [statusError, setStatusError] = useState<string | null>(null)
  const [reconfirmInfo, setReconfirmInfo] = useState<{ latestObservaciones: string } | null>(null)

  const targetMatches =
    activePacienteId === payload.pacienteId && activeConsultaId === payload.consultaId
  const canApply = targetMatches && !isBloqueadaDefinitiva && evolutionText.trim().length > 0

  const highlightedPreview = useMemo(
    () => renderHighlightedText(evolutionText),
    [evolutionText]
  )

  const handleCopy = async () => {
    try {
      const blocks = [evolutionText.trim()]
      if (includeDx && selectedDx.trim()) {
        blocks.push(`Dx presuntivo sugerido: ${selectedDx.trim()}`)
      }
      await navigator.clipboard.writeText(blocks.join('\n\n'))
      setCopied(true)
      setTimeout(() => setCopied(false), 2000)
    } catch {
      // noop
    }
  }

  const handleApplyClick = async () => {
    if (!canApply) return
    setApplying(true)
    setStatusError(null)
    try {
      const res = await onApply({
        consultaId: payload.consultaId,
        evolution: evolutionText.trim(),
        dxPresuntivo: includeDx && selectedDx.trim() ? selectedDx.trim() : null,
        mode,
      })
      if (res.ok) {
        setReconfirmInfo(null)
        onDismiss()
        return
      }
      if (res.needsReconfirm) {
        setReconfirmInfo({ latestObservaciones: res.latestObservaciones || '' })
        setStatusError(
          'La consulta cambió en otra sesión. Revisá la última evolución antes de confirmar el reemplazo.'
        )
        return
      }
      setStatusError(res.error || 'No se pudo aplicar el borrador en la consulta.')
    } finally {
      setApplying(false)
    }
  }

  return (
    <div className="bg-teal-50/60 border border-teal-300 rounded-xl p-3.5 space-y-3 shadow-sm text-xs">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-teal-200 pb-2">
        <div className="flex items-center gap-2 font-bold text-teal-950">
          <FileAudio className="w-4 h-4 text-teal-700" />
          <span>Borrador clínico de grabación ambiental (editable)</span>
        </div>
        <div className="flex flex-wrap items-center gap-1.5 text-[10px]">
          <span
            className={`px-2 py-0.5 rounded-full border font-semibold ${
              draft.geclisa_context_available
                ? 'bg-emerald-100 border-emerald-300 text-emerald-800'
                : 'bg-slate-100 border-slate-300 text-slate-600'
            }`}
          >
            Geclisa: {draft.geclisa_context_available ? 'incluido' : 'no disponible'}
          </span>
          <span
            className={`px-2 py-0.5 rounded-full border font-semibold ${
              draft.ephemeral_cleanup_confirmed
                ? 'bg-emerald-100 border-emerald-300 text-emerald-800'
                : 'bg-amber-100 border-amber-300 text-amber-800'
            }`}
          >
            Audio efímero: {draft.ephemeral_cleanup_confirmed ? 'eliminado' : 'pendiente'}
          </span>
          <button
            type="button"
            onClick={onDismiss}
            className="p-1 rounded hover:bg-teal-100 text-teal-800"
            title="Descartar borrador"
          >
            <X className="w-3.5 h-3.5" />
          </button>
        </div>
      </div>

      {!targetMatches && (
        <div className="bg-amber-50 border border-amber-300 rounded-lg px-2.5 py-1.5 text-amber-900 flex items-center gap-2">
          <AlertTriangle className="w-4 h-4 shrink-0 text-amber-600" />
          <span>
            Este borrador pertenece a otra consulta o paciente. Cambiá a la ficha original para
            aplicarlo o copialo al portapapeles.
          </span>
        </div>
      )}

      {targetMatches && isBloqueadaDefinitiva && (
        <div className="bg-red-50 border border-red-300 rounded-lg px-2.5 py-1.5 text-red-900 flex items-center gap-2">
          <AlertTriangle className="w-4 h-4 shrink-0 text-red-600" />
          <span>
            La consulta está bloqueada definitivamente (firmada fuera de gracia o enmendada).
            Podés copiar el borrador al portapapeles.
          </span>
        </div>
      )}

      {/* 1. Borrador de evolución editable + vista previa resaltada */}
      <div className="space-y-1.5">
        <label className="font-bold text-[#16323f] block">
          Evolución sugerida (destino: observaciones de la consulta)
        </label>
        <textarea
          value={evolutionText}
          onChange={(e) => setEvolutionText(e.target.value)}
          rows={5}
          className="w-full rounded-lg border border-teal-300 bg-white px-2.5 py-2 text-xs text-[#16323f] focus:outline-none focus:ring-2 focus:ring-teal-500"
        />
        <div className="bg-white/80 border border-teal-200 rounded-lg px-2.5 py-1.5 text-[11px] text-slate-700 whitespace-pre-wrap leading-relaxed">
          <span className="text-[10px] font-bold uppercase text-teal-800 block mb-0.5">
            Vista previa con resaltado OD/OI/AO y alertas
          </span>
          {highlightedPreview}
        </div>
      </div>

      {/* 2. Diagnóstico presuntivo seleccionable */}
      <div className="space-y-1">
        <label className="flex items-center gap-1.5 font-bold text-[#16323f]">
          <input
            type="checkbox"
            checked={includeDx}
            onChange={(e) => setIncludeDx(e.target.checked)}
            className="rounded border-teal-400 text-teal-600"
          />
          Aplicar diagnóstico presuntivo (destino: conducta.dx_presuntivo)
        </label>
        <input
          type="text"
          value={selectedDx}
          onChange={(e) => {
            setSelectedDx(e.target.value)
            if (!includeDx && e.target.value.trim()) setIncludeDx(true)
          }}
          placeholder="Sin diagnóstico presuntivo sugerido"
          className="w-full rounded-lg border border-teal-200 bg-white px-2.5 py-1.5 text-xs text-[#16323f] focus:outline-none focus:ring-2 focus:ring-teal-500"
        />
      </div>

      {/* 3. Diagnósticos diferenciales (informativos) */}
      {draft.differential_diagnoses.length > 0 && (
        <div className="space-y-1">
          <div className="font-bold text-[#16323f]">Diagnósticos diferenciales (informativo)</div>
          <div className="flex flex-wrap gap-1.5">
            {draft.differential_diagnoses.map((dx, idx) => (
              <button
                key={idx}
                type="button"
                onClick={() => {
                  setSelectedDx(dx)
                  setIncludeDx(true)
                }}
                title="Clic para seleccionar como diagnóstico presuntivo"
                className="px-2 py-0.5 rounded-full bg-white border border-teal-300 text-teal-900 hover:bg-teal-100 text-[11px]"
              >
                {dx}
              </button>
            ))}
          </div>
        </div>
      )}

      {/* 4. Hallazgos numéricos detectados (SOLO LECTURA) */}
      {draft.detected_numeric_findings.length > 0 && (
        <div className="bg-amber-50/70 border border-amber-300 rounded-lg p-2 space-y-1.5">
          <div className="flex items-center gap-1.5 font-bold text-amber-900 text-[11px]">
            <Info className="w-3.5 h-3.5 text-amber-600 shrink-0" />
            <span>
              Valores numéricos detectados (solo lectura — verificá antes de cargar en AV/PIO/Rx/K)
            </span>
          </div>
          <div className="flex flex-wrap gap-1.5">
            {draft.detected_numeric_findings.map((f, idx) => (
              <span
                key={idx}
                className="px-2 py-0.5 rounded bg-white border border-amber-200 text-amber-950 font-mono text-[11px]"
              >
                {f.eye !== 'no_especificado' ? `[${f.eye}] ` : ''}
                {f.label}: {f.value}
              </span>
            ))}
          </div>
        </div>
      )}

      {reconfirmInfo && (
        <div className="bg-amber-50 border border-amber-400 rounded-lg p-2 space-y-1">
          <div className="font-bold text-amber-950 text-[11px]">
            Última versión en servidor (revisar antes de confirmar reemplazo):
          </div>
          <div className="bg-white border border-amber-200 rounded p-1.5 text-[11px] text-slate-700 whitespace-pre-wrap max-h-24 overflow-y-auto">
            {reconfirmInfo.latestObservaciones || '(vacía)'}
          </div>
        </div>
      )}

      {statusError && (
        <div className="text-[11px] text-red-700 font-semibold">{statusError}</div>
      )}

      {/* Acciones */}
      <div className="flex flex-wrap items-center justify-between gap-2 pt-1 border-t border-teal-200">
        <div className="flex items-center gap-3 text-[11px]">
          <label className="flex items-center gap-1 cursor-pointer">
            <input
              type="radio"
              name="voice-apply-mode"
              checked={mode === 'append'}
              onChange={() => {
                setMode('append')
                setReconfirmInfo(null)
              }}
            />
            Agregar al final (append)
          </label>
          <label className="flex items-center gap-1 cursor-pointer">
            <input
              type="radio"
              name="voice-apply-mode"
              checked={mode === 'replace'}
              onChange={() => setMode('replace')}
            />
            Reemplazar evolución
          </label>
        </div>

        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => void handleCopy()}
            className="px-2.5 py-1.5 rounded border border-teal-300 bg-white hover:bg-teal-50 text-teal-900 font-semibold flex items-center gap-1"
          >
            {copied ? (
              <>
                <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600" />
                Copiado
              </>
            ) : (
              <>
                <ClipboardCopy className="w-3.5 h-3.5" />
                Copiar
              </>
            )}
          </button>

          <button
            type="button"
            disabled={!canApply || applying}
            onClick={() => void handleApplyClick()}
            className="px-3 py-1.5 rounded bg-teal-700 hover:bg-teal-800 text-white font-bold disabled:opacity-40"
          >
            {applying
              ? 'Aplicando...'
              : reconfirmInfo
              ? 'Confirmar reemplazo'
              : mode === 'append'
              ? 'Agregar a la consulta'
              : 'Reemplazar en la consulta'}
          </button>
        </div>
      </div>
    </div>
  )
}
