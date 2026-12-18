'use client'

import React from 'react'
import { Save, Search } from 'lucide-react'

interface FilterOption {
  id: number
  label: string
}

interface MisPacientesFiltrosProps {
  ubicaciones: FilterOption[]
  consultorios: FilterOption[]
  servicios: FilterOption[]
  ubicId: number | ''
  consId: number | ''
  servId: number | ''
  onUbicChange: (val: number | '') => void
  onConsChange: (val: number | '') => void
  onServChange: (val: number | '') => void
  ocultarLibres: boolean
  ocultarAtendidosNoRecep: boolean
  soloSinDiagnostico: boolean
  onOcultarLibresChange: (val: boolean) => void
  onOcultarAtendidosChange: (val: boolean) => void
  onSoloSinDiagnosticoChange: (val: boolean) => void
  searchText: string
  onSearchTextChange: (val: string) => void
  onGuardarFiltros: () => void
  savingFiltros: boolean
}

export default function MisPacientesFiltros({
  ubicaciones,
  consultorios,
  servicios,
  ubicId,
  consId,
  servId,
  onUbicChange,
  onConsChange,
  onServChange,
  ocultarLibres,
  ocultarAtendidosNoRecep,
  soloSinDiagnostico,
  onOcultarLibresChange,
  onOcultarAtendidosChange,
  onSoloSinDiagnosticoChange,
  searchText,
  onSearchTextChange,
  onGuardarFiltros,
  savingFiltros,
}: MisPacientesFiltrosProps) {
  return (
    <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-xs space-y-3">
      <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2 lg:grid-cols-4">
        <div className="relative">
          <Search className="pointer-events-none absolute left-3 top-2.5 h-3.5 w-3.5 text-slate-400" />
          <input
            type="text"
            value={searchText}
            onChange={(e) => onSearchTextChange(e.target.value)}
            placeholder="Buscar paciente, DNI o ficha..."
            className="w-full rounded-xl border border-slate-200 py-2 pl-8 pr-3 text-xs text-slate-800 focus:border-teal-500 focus:outline-none"
          />
        </div>

        <select
          value={ubicId}
          onChange={(e) => onUbicChange(e.target.value ? Number(e.target.value) : '')}
          className="rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs text-slate-700 focus:border-teal-500 focus:outline-none"
        >
          <option value="">Todas las ubicaciones</option>
          {ubicaciones.map((u) => (
            <option key={u.id} value={u.id}>
              {u.label}
            </option>
          ))}
        </select>

        <select
          value={consId}
          onChange={(e) => onConsChange(e.target.value ? Number(e.target.value) : '')}
          className="rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs text-slate-700 focus:border-teal-500 focus:outline-none"
        >
          <option value="">Todos los consultorios</option>
          {consultorios.map((c) => (
            <option key={c.id} value={c.id}>
              {c.label}
            </option>
          ))}
        </select>

        <select
          value={servId}
          onChange={(e) => onServChange(e.target.value ? Number(e.target.value) : '')}
          className="rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs text-slate-700 focus:border-teal-500 focus:outline-none"
        >
          <option value="">Todos los servicios</option>
          {servicios.map((s) => (
            <option key={s.id} value={s.id}>
              {s.label}
            </option>
          ))}
        </select>
      </div>

      <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
        <div className="flex flex-wrap items-center gap-4 text-xs text-slate-700">
          <label className="inline-flex cursor-pointer items-center gap-1.5">
            <input
              type="checkbox"
              checked={ocultarLibres}
              onChange={(e) => onOcultarLibresChange(e.target.checked)}
              className="rounded border-slate-300 text-teal-600 focus:ring-teal-500"
            />
            Ocultar turnos libres
          </label>
          <label className="inline-flex cursor-pointer items-center gap-1.5">
            <input
              type="checkbox"
              checked={ocultarAtendidosNoRecep}
              onChange={(e) => onOcultarAtendidosChange(e.target.checked)}
              className="rounded border-slate-300 text-teal-600 focus:ring-teal-500"
            />
            Ocultar atendidos / no recepcionados
          </label>
          <label className="inline-flex cursor-pointer items-center gap-1.5">
            <input
              type="checkbox"
              checked={soloSinDiagnostico}
              onChange={(e) => onSoloSinDiagnosticoChange(e.target.checked)}
              className="rounded border-slate-300 text-teal-600 focus:ring-teal-500"
            />
            Solo sin diagnóstico
          </label>
        </div>

        <button
          type="button"
          onClick={onGuardarFiltros}
          disabled={savingFiltros}
          className="inline-flex items-center gap-1.5 rounded-xl border border-teal-200 bg-teal-50 px-3 py-1.5 text-xs font-semibold text-teal-800 hover:bg-teal-100 disabled:opacity-50"
        >
          <Save className="h-3.5 w-3.5" />
          {savingFiltros ? 'Guardando...' : 'Guardar filtros'}
        </button>
      </div>
    </div>
  )
}
