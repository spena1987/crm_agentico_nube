'use client'

import React, { useState, useRef, useEffect } from 'react'
import { AgudezaVisualData, AvOjo } from '../types'
import {
  AV_LEJOS_OPCIONES,
  AV_NM_OPCION,
  AV_MODIFICADORES,
  AV_CERCA,
  AvOpcion
} from '../catalogos'

interface AgudezaVisualCardProps {
  value?: AgudezaVisualData
  disabled?: boolean
  onChange: (updater: (prev?: AgudezaVisualData) => AgudezaVisualData) => void
}

const stripAvModifier = (raw: string): string =>
  raw.replace(/\s*[+-][12]\s*$/, '').trim()

const applyAvModifier = (raw: string, mod: string): string => {
  const base = stripAvModifier(raw)
  if (mod === 'sin') return base
  if (!base) return mod
  return `${base} ${mod}`
}

const getAvTooltip = (raw: string, includeNm: boolean): string | undefined => {
  const base = stripAvModifier(raw)
  if (!base) return undefined
  const pool = includeNm ? [AV_NM_OPCION, ...AV_LEJOS_OPCIONES] : AV_LEJOS_OPCIONES
  const found = pool.find(o => o.code.toLowerCase() === base.toLowerCase())
  return found ? `${found.code}: ${found.meaning}` : undefined
}

interface AvLejosCellProps {
  eye: 'od' | 'oi' | 'ao'
  field: 'sc' | 'cc' | 'est' | 'csc'
  cellValue: string
  includeNm: boolean
  eyeAmb?: boolean
  eyeDif?: boolean
  disabled?: boolean
  onChangeValue: (val: string) => void
  onToggleEyeFlag?: (flag: 'amb' | 'dif') => void
}

function AvLejosCell({
  eye,
  cellValue,
  includeNm,
  eyeAmb,
  eyeDif,
  disabled,
  onChangeValue,
  onToggleEyeFlag
}: AvLejosCellProps) {
  const [open, setOpen] = useState(false)
  const [modOpen, setModOpen] = useState(false)
  const [highlightIdx, setHighlightIdx] = useState(0)
  const containerRef = useRef<HTMLDivElement>(null)

  const options: AvOpcion[] = includeNm ? [AV_NM_OPCION, ...AV_LEJOS_OPCIONES] : AV_LEJOS_OPCIONES

  useEffect(() => {
    const handleOutside = (e: MouseEvent) => {
      if (containerRef.current && !containerRef.current.contains(e.target as Node)) {
        setOpen(false)
        setModOpen(false)
      }
    }
    document.addEventListener('mousedown', handleOutside)
    return () => document.removeEventListener('mousedown', handleOutside)
  }, [])

  const handleKeyDown = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (disabled) return
    if (e.key === 'ArrowDown') {
      e.preventDefault()
      if (!open) {
        const idx = options.findIndex(o => o.code === stripAvModifier(cellValue))
        setHighlightIdx(idx >= 0 ? idx : 0)
        setOpen(true)
      } else {
        setHighlightIdx(prev => (prev + 1) % options.length)
      }
    } else if (e.key === 'ArrowUp') {
      e.preventDefault()
      if (!open) {
        setHighlightIdx(options.length - 1)
        setOpen(true)
      } else {
        setHighlightIdx(prev => (prev - 1 + options.length) % options.length)
      }
    } else if (e.key === 'Enter' && open) {
      e.preventDefault()
      const picked = options[highlightIdx]
      if (picked) {
        onChangeValue(picked.code)
      }
      setOpen(false)
    } else if (e.key === 'Escape') {
      setOpen(false)
      setModOpen(false)
    }
  }

  return (
    <div ref={containerRef} className="relative group/avcell">
      <div className="flex items-center border border-[#dde6ec] focus-within:border-[#0e7c86] rounded bg-white">
        <input
          type="text"
          disabled={disabled}
          value={cellValue}
          title={getAvTooltip(cellValue, includeNm)}
          onFocus={() => {
            if (disabled) return
            const idx = options.findIndex(o => o.code === stripAvModifier(cellValue))
            setHighlightIdx(idx >= 0 ? idx : 0)
            setOpen(true)
          }}
          onChange={e => onChangeValue(e.target.value)}
          onKeyDown={handleKeyDown}
          className="w-full min-w-[6ch] bg-transparent py-0.5 pl-1 pr-0.5 text-center text-xs font-semibold outline-none disabled:text-slate-500"
        />
        {!disabled && eye !== 'ao' && (
          <button
            type="button"
            tabIndex={-1}
            onClick={() => {
              setOpen(false)
              setModOpen(m => !m)
            }}
            title="Ajuste ± letras o marcar Ambliopía / Difícil"
            className={`px-1 py-0.5 text-[10px] font-bold transition-opacity select-none ${
              modOpen
                ? 'opacity-100 text-[#0e7c86]'
                : 'opacity-20 group-hover/avcell:opacity-90 text-[#728a99] hover:text-[#0e7c86]'
            }`}
          >
            ±
          </button>
        )}
      </div>

      {open && !disabled && (
        <div className="absolute left-0 top-full mt-0.5 z-50 w-48 max-h-56 overflow-y-auto bg-white border border-[#dde6ec] rounded-lg shadow-xl py-1 text-left">
          {options.map((opt, idx) => {
            const isHighlighted = idx === highlightIdx
            const isSelected = stripAvModifier(cellValue) === opt.code
            return (
              <button
                key={opt.code}
                type="button"
                title={opt.meaning}
                onMouseEnter={() => setHighlightIdx(idx)}
                onMouseDown={e => {
                  e.preventDefault()
                  onChangeValue(opt.code)
                  setOpen(false)
                }}
                className={`w-full px-2.5 py-1 text-xs flex items-center justify-between gap-2 transition-colors ${
                  isHighlighted
                    ? 'bg-[#e4f3f4] text-[#0e7c86] font-bold'
                    : isSelected
                    ? 'bg-[#f7fafb] text-[#0e7c86] font-semibold'
                    : 'text-[#16323f] hover:bg-slate-50'
                }`}
              >
                <span>{opt.code}</span>
                {opt.meaning !== opt.code && (
                  <span className="text-[10px] text-[#728a99] truncate">{opt.meaning}</span>
                )}
              </button>
            )
          })}
        </div>
      )}

      {modOpen && !disabled && eye !== 'ao' && (
        <div className="absolute right-0 top-full mt-0.5 z-50 w-44 bg-white border border-[#dde6ec] rounded-lg shadow-xl p-2 space-y-2 text-left">
          <div>
            <div className="text-[9px] uppercase font-bold text-[#728a99] mb-1">Letras de la línea</div>
            <div className="flex items-center justify-between gap-0.5">
              {AV_MODIFICADORES.map(mod => (
                <button
                  key={mod}
                  type="button"
                  onMouseDown={e => {
                    e.preventDefault()
                    onChangeValue(applyAvModifier(cellValue, mod))
                    setModOpen(false)
                  }}
                  className="px-1.5 py-0.5 rounded border border-[#dde6ec] bg-[#f7fafb] hover:bg-[#e4f3f4] hover:border-[#0e7c86] text-[10px] font-bold text-[#16323f]"
                >
                  {mod}
                </button>
              ))}
            </div>
          </div>
          {onToggleEyeFlag && (
            <div className="pt-1.5 border-t border-[#eef3f6] flex items-center gap-1">
              <button
                type="button"
                onMouseDown={e => {
                  e.preventDefault()
                  onToggleEyeFlag('amb')
                  setModOpen(false)
                }}
                className={`flex-1 px-1.5 py-1 rounded text-[10px] font-bold border transition-colors ${
                  eyeAmb
                    ? 'bg-orange-100 text-orange-800 border-orange-300'
                    : 'bg-white text-[#526b7a] border-[#dde6ec] hover:bg-orange-50'
                }`}
              >
                Ambliopía
              </button>
              <button
                type="button"
                onMouseDown={e => {
                  e.preventDefault()
                  onToggleEyeFlag('dif')
                  setModOpen(false)
                }}
                className={`flex-1 px-1.5 py-1 rounded text-[10px] font-bold border transition-colors ${
                  eyeDif
                    ? 'bg-orange-100 text-orange-800 border-orange-300'
                    : 'bg-white text-[#526b7a] border-[#dde6ec] hover:bg-orange-50'
                }`}
              >
                Difícil
              </button>
            </div>
          )}
        </div>
      )}
    </div>
  )
}

export default function AgudezaVisualCard({
  value,
  disabled,
  onChange
}: AgudezaVisualCardProps) {
  const av = value || {}
  const hasLegacyAo = Boolean(
    av.ao && (av.ao.sc || av.ao.cc || av.ao.est || av.ao.csc)
  )
  const lejosEyes: ('od' | 'oi' | 'ao')[] = hasLegacyAo ? ['od', 'oi', 'ao'] : ['od', 'oi']

  const cercaDifiere =
    JSON.stringify(av.cerca_od || {}) !== JSON.stringify(av.cerca_oi || {}) &&
    (Boolean(av.cerca_od && Object.values(av.cerca_od).some(Boolean)) ||
      Boolean(av.cerca_oi && Object.values(av.cerca_oi).some(Boolean)))

  const cercaModo: 'ao' | 'od_oi' =
    av.cerca_modo || (cercaDifiere ? 'od_oi' : 'ao')

  const updateLejos = (eye: 'od' | 'oi' | 'ao', field: keyof AvOjo, val: string | boolean) => {
    onChange(prev => {
      const cur = prev || {}
      const curEye = cur[eye] || {}
      return {
        ...cur,
        [eye]: { ...curEye, [field]: val }
      }
    })
  }

  const updateCerca = (eyeKey: 'cerca_ao' | 'cerca_od' | 'cerca_oi', field: 'sc' | 'cl' | 'cc', val: string) => {
    onChange(prev => {
      const cur = prev || {}
      const curRow = cur[eyeKey] || {}
      return {
        ...cur,
        [eyeKey]: { ...curRow, [field]: val }
      }
    })
  }

  const toggleCercaModo = () => {
    onChange(prev => {
      const cur = prev || {}
      const nextModo = (cur.cerca_modo || (cercaDifiere ? 'od_oi' : 'ao')) === 'ao' ? 'od_oi' : 'ao'
      if (nextModo === 'od_oi' && cur.cerca_ao) {
        return {
          ...cur,
          cerca_modo: 'od_oi',
          cerca_od: cur.cerca_od && Object.values(cur.cerca_od).some(Boolean) ? cur.cerca_od : { ...cur.cerca_ao },
          cerca_oi: cur.cerca_oi && Object.values(cur.cerca_oi).some(Boolean) ? cur.cerca_oi : { ...cur.cerca_ao }
        }
      }
      return { ...cur, cerca_modo: nextModo }
    })
  }

  return (
    <div className="bg-white border border-[#dde6ec] rounded-lg p-3 shadow-sm text-xs">
      <fieldset disabled={disabled} className="contents">
        <h2 className="text-xs font-black uppercase text-[#0e7c86] tracking-wider pb-1.5 mb-2 border-b border-[#eef3f6]">
          Agudeza Visual
        </h2>

        <div className="space-y-2.5">
          {/* Lejos */}
          <div>
            <div className="text-[9.5px] uppercase font-extrabold text-[#728a99] mb-1">
              Lejos
            </div>
            <table className="w-full border-collapse text-center text-xs">
              <thead>
                <tr className="bg-[#f7fafb] text-[9px] uppercase text-[#728a99] font-bold">
                  <th className="p-1 w-9"></th>
                  <th className="p-1">AVSC</th>
                  <th className="p-1">AVCC</th>
                  <th className="p-1">Estenop.</th>
                  <th className="p-1">AVCSC</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#eef3f6]">
                {lejosEyes.map(eye => {
                  const eyeData = av[eye] || {}
                  return (
                    <tr key={eye}>
                      <td className="p-1 font-extrabold text-[#0e7c86] bg-[#f7fafb] rounded align-middle">
                        <div className="leading-tight">{eye.toUpperCase()}</div>
                        {eye !== 'ao' && (eyeData.amb || eyeData.dif) && (
                          <div className="flex items-center justify-center gap-0.5 mt-0.5">
                            {eyeData.amb && (
                              <button
                                type="button"
                                tabIndex={-1}
                                onClick={() => updateLejos(eye, 'amb', false)}
                                title="Ambliopía (clic para quitar)"
                                className="text-[8.5px] font-black text-orange-700 bg-orange-100 border border-orange-300 px-1 rounded leading-tight"
                              >
                                amb
                              </button>
                            )}
                            {eyeData.dif && (
                              <button
                                type="button"
                                tabIndex={-1}
                                onClick={() => updateLejos(eye, 'dif', false)}
                                title="Difícil (clic para quitar)"
                                className="text-[8.5px] font-black text-orange-700 bg-orange-100 border border-orange-300 px-1 rounded leading-tight"
                              >
                                dif
                              </button>
                            )}
                          </div>
                        )}
                      </td>
                      {(['sc', 'cc', 'est', 'csc'] as const).map(fld => (
                        <td key={fld} className="p-0.5">
                          <AvLejosCell
                            eye={eye}
                            field={fld}
                            cellValue={eyeData[fld] || ''}
                            includeNm={fld !== 'sc'}
                            eyeAmb={eyeData.amb}
                            eyeDif={eyeData.dif}
                            disabled={disabled}
                            onChangeValue={val => updateLejos(eye, fld, val)}
                            onToggleEyeFlag={
                              eye === 'ao'
                                ? undefined
                                : flag => updateLejos(eye, flag, !eyeData[flag])
                            }
                          />
                        </td>
                      ))}
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>

          {/* Cerca */}
          <div>
            <div className="flex items-center justify-between mb-1">
              <span className="text-[9.5px] uppercase font-extrabold text-[#728a99]">Cerca</span>
              <button
                type="button"
                onClick={toggleCercaModo}
                className="text-[10px] text-[#0e7c86] font-bold hover:underline"
              >
                {cercaModo === 'ao' ? 'separar OD / OI' : 'unificar AO'}
              </button>
            </div>
            <table className="w-full border-collapse text-center text-xs">
              <thead>
                <tr className="bg-[#f7fafb] text-[9px] uppercase text-[#728a99] font-bold">
                  <th className="p-1 w-9"></th>
                  <th className="p-1">SC</th>
                  <th className="p-1">CC lejos</th>
                  <th className="p-1">CC cerca</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#eef3f6]">
                {(cercaModo === 'ao' ? (['cerca_ao'] as const) : (['cerca_od', 'cerca_oi'] as const)).map(eyeKey => {
                  const eyeLabel = eyeKey === 'cerca_ao' ? 'AO' : eyeKey.replace('cerca_', '').toUpperCase()
                  const rowData = av[eyeKey] || {}
                  return (
                    <tr key={eyeKey}>
                      <td className="p-1 font-extrabold text-[#0e7c86] bg-[#f7fafb] rounded">
                        {eyeLabel}
                      </td>
                      {(['sc', 'cl', 'cc'] as const).map(fld => (
                        <td key={fld} className="p-0.5">
                          <select
                            value={rowData[fld] || ''}
                            onChange={e => updateCerca(eyeKey, fld, e.target.value)}
                            className="w-full min-w-[6ch] border border-[#dde6ec] rounded py-0.5 px-1 text-center font-semibold text-xs bg-white focus:border-[#0e7c86] outline-none"
                          >
                            <option value=""></option>
                            {AV_CERCA.map(opt => (
                              <option key={opt} value={opt}>{opt}</option>
                            ))}
                          </select>
                        </td>
                      ))}
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        </div>
      </fieldset>
    </div>
  )
}
