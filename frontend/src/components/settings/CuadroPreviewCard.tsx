'use client'

import React from 'react'
import { Lock, ListChecks, Eye } from 'lucide-react'
import {
  CuadroCatalogBinding,
} from '@/components/historia-clinica/catalogos'
import { HceClaveCatalogo, HceConfigMap } from '@/components/historia-clinica/types'
import AgudezaVisualCard from '@/components/historia-clinica/tabs/AgudezaVisualCard'

const CATALOGO_TITULOS: Record<HceClaveCatalogo, string> = {
  motivos: 'Motivos de consulta',
  diagnosticos_presuntivos: 'Diagnósticos presuntivos',
  conductas: 'Conductas propuestas',
  antOc: 'Antecedentes oculares',
  antGr: 'Antecedentes generales',
  medic: 'Medicación habitual',
  complic: 'Complicaciones postoperatorias',
  explico: 'Explico al paciente',
  valores: 'Pasar valores a asesoría',
  cirugias: 'Cirugías',
  uso_lentes: 'Uso de lentes',
  catarata: 'Clasificación de catarata',
  alineacion: 'Alineación ocular',
  estereopsis: 'Estereopsis / PPC',
  packs_estudios: 'Packs de estudios'
}

interface CuadroPreviewCardProps {
  binding: CuadroCatalogBinding
  configMap: HceConfigMap
  selectedCatalog?: HceClaveCatalogo | null
  onSelectCatalog: (clave: HceClaveCatalogo) => void
}

export default function CuadroPreviewCard({
  binding,
  configMap,
  selectedCatalog,
  onSelectCatalog
}: CuadroPreviewCardProps) {
  return (
    <div className="border border-slate-200 rounded-xl bg-slate-50/70 p-4 space-y-3">
      <div className="flex items-center justify-between gap-2 border-b border-slate-200 pb-2">
        <div className="flex items-center gap-2 min-w-0">
          <Eye className="w-4 h-4 text-[#0e7c86] flex-shrink-0" />
          <div className="min-w-0">
            <h4 className="text-xs font-extrabold text-slate-800 truncate">{binding.label}</h4>
            <p className="text-[10px] text-slate-500">Vista previa de solo lectura — actualizada en vivo</p>
          </div>
        </div>
        <span className="text-[10px] font-bold px-2 py-0.5 rounded-full bg-white border border-slate-200 text-slate-500 flex-shrink-0">
          {binding.catalogos.length > 0
            ? `${binding.catalogos.length} lista(s) editable(s)`
            : 'Sin listas editables'}
        </span>
      </div>

      {binding.key === 'agudeza_visual' ? (
        <div className="pointer-events-none opacity-90">
          <AgudezaVisualCard
            value={{ od: {}, oi: {}, ao: {} }}
            onChange={() => {}}
            disabled
          />
        </div>
      ) : null}

      {binding.catalogos.length > 0 ? (
        <div className="space-y-2">
          <div className="text-[10px] font-extrabold uppercase tracking-wider text-[#0e7c86]">
            Listas desplegables vinculadas (clic para editar)
          </div>
          {binding.catalogos.map(clave => {
            const activeItems = (configMap[clave]?.items || [])
              .filter(it => it.activo !== false)
              .sort((a, b) => (a.orden || 0) - (b.orden || 0))
            const isSelected = selectedCatalog === clave
            const previewItems = activeItems.slice(0, 6)
            const extraCount = activeItems.length - previewItems.length

            return (
              <button
                key={clave}
                type="button"
                onClick={() => onSelectCatalog(clave)}
                className={`w-full text-left rounded-lg border p-3 transition-colors bg-white ${
                  isSelected
                    ? 'border-[#0e7c86] ring-2 ring-[#0e7c86]/20'
                    : 'border-[#bfe0e3] hover:border-[#0e7c86]'
                }`}
              >
                <div className="flex items-center justify-between gap-2 mb-1.5">
                  <span className="text-xs font-bold text-[#0a636b] flex items-center gap-1.5">
                    <ListChecks className="w-3.5 h-3.5" />
                    {CATALOGO_TITULOS[clave] || clave}
                  </span>
                  <span className="text-[10px] font-bold px-1.5 py-0.5 rounded bg-[#e7f4f5] text-[#0e7c86]">
                    {activeItems.length} activas
                  </span>
                </div>
                {previewItems.length > 0 ? (
                  <div className="flex flex-wrap gap-1">
                    {previewItems.map(it => (
                      <span
                        key={it.id}
                        className={`text-[10px] px-2 py-0.5 rounded border ${
                          it.alerta
                            ? 'bg-amber-50 border-amber-200 text-amber-800'
                            : 'bg-slate-50 border-slate-200 text-slate-700'
                        }`}
                      >
                        {it.label}
                      </span>
                    ))}
                    {extraCount > 0 && (
                      <span className="text-[10px] px-2 py-0.5 rounded bg-slate-100 text-slate-500 font-semibold">
                        +{extraCount} más
                      </span>
                    )}
                  </div>
                ) : (
                  <div className="text-[11px] text-slate-400 italic">Lista vacía</div>
                )}
              </button>
            )
          })}
        </div>
      ) : (
        <div className="rounded-lg border border-dashed border-slate-300 bg-white px-3 py-2.5 text-[11px] text-slate-500">
          Este cuadro no utiliza listas desplegables configurables desde Ajustes. Todos sus campos son fijos en código.
        </div>
      )}

      {binding.camposFijos.length > 0 && (
        <div className="space-y-1.5 pt-1">
          <div className="text-[10px] font-extrabold uppercase tracking-wider text-slate-400 flex items-center gap-1">
            <Lock className="w-3 h-3" />
            Campos fijos en código
          </div>
          <div className="flex flex-wrap gap-1.5">
            {binding.camposFijos.map(campo => (
              <span
                key={campo}
                className="text-[10px] font-medium px-2 py-0.5 rounded bg-slate-100 border border-slate-200 text-slate-600 flex items-center gap-1"
              >
                <Lock className="w-2.5 h-2.5 text-slate-400" />
                {campo}
              </span>
            ))}
          </div>
        </div>
      )}
    </div>
  )
}
