'use client'

import React, { useState, useRef, useEffect, useMemo } from 'react'
import { ChevronDown, AlertTriangle } from 'lucide-react'
import { HceCatalogoItem } from './types'

interface ComboBuscableProps {
  value: string
  onChange: (newValue: string) => void
  items?: HceCatalogoItem[]
  fallbackOptions?: string[]
  placeholder?: string
  disabled?: boolean
  className?: string
}

const deacc = (s: string) =>
  s.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase()

export default function ComboBuscable({
  value = '',
  onChange,
  items,
  fallbackOptions = [],
  placeholder = 'elegir o escribir...',
  disabled = false,
  className = ''
}: ComboBuscableProps) {
  const [open, setOpen] = useState(false)
  const [fullList, setFullList] = useState(true)
  const [activeIdx, setActiveIdx] = useState(-1)
  const containerRef = useRef<HTMLDivElement>(null)

  const normalizedItems = useMemo<HceCatalogoItem[]>(() => {
    if (items && items.length > 0) {
      return [...items].sort((a, b) => (a.orden || 0) - (b.orden || 0))
    }
    return fallbackOptions.map((label, idx) => ({
      id: `fb_${idx}`,
      label,
      activo: true,
      orden: idx + 1
    }))
  }, [items, fallbackOptions])

  const filtered = useMemo(() => {
    const activeOnly = normalizedItems.filter(i => i.activo !== false)
    if (fullList || !value.trim()) return activeOnly
    const words = deacc(value.trim()).split(/\s+/).filter(Boolean)
    return activeOnly.filter(it => {
      const target = deacc(`${it.label} ${it.grupo || ''}`)
      return words.every(w => target.includes(w))
    })
  }, [normalizedItems, fullList, value])

  useEffect(() => {
    const onDocDown = (e: MouseEvent) => {
      if (containerRef.current && !containerRef.current.contains(e.target as Node)) {
        setOpen(false)
      }
    }
    document.addEventListener('mousedown', onDocDown)
    return () => document.removeEventListener('mousedown', onDocDown)
  }, [])

  const pick = (label: string) => {
    onChange(label)
    setOpen(false)
    setActiveIdx(-1)
  }

  const handleKeyDown = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (!open && (e.key === 'ArrowDown' || e.key === 'ArrowUp')) {
      setOpen(true)
      return
    }
    if (!open) return
    if (e.key === 'ArrowDown') {
      e.preventDefault()
      setActiveIdx(i => (filtered.length ? (i + 1) % filtered.length : -1))
    } else if (e.key === 'ArrowUp') {
      e.preventDefault()
      setActiveIdx(i => (filtered.length ? (i - 1 + filtered.length) % filtered.length : -1))
    } else if (e.key === 'Enter' && activeIdx >= 0 && filtered[activeIdx]) {
      e.preventDefault()
      pick(filtered[activeIdx].label)
    } else if (e.key === 'Escape') {
      setOpen(false)
    }
  }

  return (
    <div ref={containerRef} className={`relative ${className}`}>
      <div className="relative flex items-center">
        <input
          type="text"
          value={value}
          disabled={disabled}
          placeholder={placeholder}
          onFocus={() => {
            if (!disabled) {
              setFullList(true)
              setOpen(true)
            }
          }}
          onChange={e => {
            setFullList(false)
            onChange(e.target.value)
            setOpen(true)
            setActiveIdx(-1)
          }}
          onKeyDown={handleKeyDown}
          className="w-full border border-[#dde6ec] rounded px-2 py-1 pr-6 text-xs bg-white focus:border-[#0e7c86] outline-none disabled:bg-slate-100 disabled:text-slate-600"
        />
        <ChevronDown
          onClick={() => {
            if (!disabled) {
              setFullList(true)
              setOpen(o => !o)
            }
          }}
          className="w-3.5 h-3.5 text-slate-400 absolute right-1.5 cursor-pointer"
        />
      </div>

      {open && !disabled && (
        <div className="absolute z-50 left-0 right-0 mt-1 bg-white border border-[#dde6ec] rounded-lg shadow-xl max-h-64 overflow-y-auto py-1">
          {filtered.length > 0 ? (
            filtered.map((it, idx) => (
              <button
                key={it.id}
                type="button"
                onMouseDown={e => {
                  e.preventDefault()
                  pick(it.label)
                }}
                className={`w-full text-left px-2.5 py-1.5 text-xs flex items-center justify-between gap-2 ${
                  idx === activeIdx || it.label === value
                    ? 'bg-[#e7f4f5] text-[#0a636b] font-semibold'
                    : 'hover:bg-slate-50 text-[#16323f]'
                }`}
              >
                <span className="truncate">{it.label}</span>
                {it.alerta && <AlertTriangle className="w-3 h-3 text-amber-600 flex-shrink-0" />}
              </button>
            ))
          ) : (
            <div className="px-2.5 py-2 text-[11px] text-slate-400">
              Sin coincidencias — queda escrito como lo pusiste
            </div>
          )}
        </div>
      )}
    </div>
  )
}
