'use client'

import React from 'react'
import { AlertTriangle, ClipboardCheck, FileSignature, PhoneCall, Plus } from 'lucide-react'
import { ResumenPendientes, VistaPedidos } from '@/lib/pendientesMedicosApi'

interface GlobalTopBarProps {
  resumen: ResumenPendientes
  visible: boolean
  canCrear: boolean
  canVerPedidos: boolean
  canVerFirmas: boolean
  onOpenNewPedido: () => void
  onOpenDrawer: (initialTab: 'pedidos' | 'firmas', initialVista?: VistaPedidos) => void
}

export default function GlobalTopBar({
  resumen,
  visible,
  canCrear,
  canVerPedidos,
  canVerFirmas,
  onOpenNewPedido,
  onOpenDrawer,
}: GlobalTopBarProps) {
  if (!visible) return null

  const defaultTab: 'pedidos' | 'firmas' = canVerPedidos ? 'pedidos' : 'firmas'

  return (
    <header className="w-full h-12 shrink-0 border-b border-[var(--border)] bg-[var(--card)]/95 backdrop-blur-xs pl-14 lg:pl-4 pr-4 flex items-center justify-between gap-3 z-30">
      <div className="flex items-center gap-2 min-w-0 overflow-x-auto">
        {canVerPedidos && (
          <button
            type="button"
            onClick={() => onOpenDrawer('pedidos')}
            className="inline-flex items-center gap-2 px-3 py-1.5 rounded-lg border border-[var(--border)] hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors text-xs font-semibold text-[var(--foreground)] cursor-pointer shrink-0"
            title="Abrir bandeja de Pendientes Médicos"
          >
            <ClipboardCheck size={15} className="text-blue-600 shrink-0" />
            <span className="hidden sm:inline">Pendientes</span>
            {resumen.pendientes_medicos > 0 && (
              <span className="px-1.5 py-0.5 rounded-full bg-blue-600 text-white text-[10px] font-bold min-w-[20px] text-center">
                {resumen.pendientes_medicos > 99 ? '99+' : resumen.pendientes_medicos}
              </span>
            )}
            {resumen.observados_recepcion > 0 && (
              <span
                role="button"
                tabIndex={0}
                onClick={(e) => {
                  e.stopPropagation()
                  onOpenDrawer('pedidos', 'observados')
                }}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' || e.key === ' ') {
                    e.stopPropagation()
                    onOpenDrawer('pedidos', 'observados')
                  }
                }}
                className="px-1.5 py-0.5 rounded-full bg-amber-500 hover:bg-amber-600 text-white text-[10px] font-bold min-w-[20px] text-center"
                title="Pedidos observados devueltos a recepción"
              >
                Obs {resumen.observados_recepcion > 99 ? '99+' : resumen.observados_recepcion}
              </span>
            )}
            {resumen.devoluciones_pendientes > 0 && (
              <span
                role="button"
                tabIndex={0}
                onClick={(e) => {
                  e.stopPropagation()
                  onOpenDrawer('pedidos', 'devoluciones')
                }}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' || e.key === ' ') {
                    e.stopPropagation()
                    onOpenDrawer('pedidos', 'devoluciones')
                  }
                }}
                className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded-full bg-violet-600 hover:bg-violet-700 text-white text-[10px] font-bold min-w-[20px] text-center"
                title="Devoluciones pendientes de llamar/comunicar al paciente"
              >
                <PhoneCall size={10} />
                Dev {resumen.devoluciones_pendientes > 99 ? '99+' : resumen.devoluciones_pendientes}
              </span>
            )}
            {resumen.demorados_count > 0 && (
              <span
                className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded-full bg-rose-100 dark:bg-rose-950/60 text-rose-700 dark:text-rose-300 text-[10px] font-bold"
                title="Pedidos arrastrados de días anteriores"
              >
                <AlertTriangle size={11} />
                {resumen.demorados_count}
              </span>
            )}
          </button>
        )}

        {canVerFirmas && (
          <button
            type="button"
            onClick={() => onOpenDrawer('firmas')}
            className="inline-flex items-center gap-2 px-3 py-1.5 rounded-lg border border-blue-200/80 dark:border-blue-800/70 bg-blue-50/70 dark:bg-blue-950/30 hover:bg-blue-100/80 dark:hover:bg-blue-900/40 transition-colors text-xs font-semibold text-blue-700 dark:text-blue-300 cursor-pointer shrink-0"
            title="Abrir Firmas Electrónicas pendientes"
          >
            <FileSignature size={15} className="shrink-0" />
            <span className="hidden sm:inline">Firmas</span>
            {resumen.firmas_pendientes > 0 && (
              <span className="px-1.5 py-0.5 rounded-full bg-amber-500 text-white text-[10px] font-bold min-w-[20px] text-center">
                {resumen.firmas_pendientes > 99 ? '99+' : resumen.firmas_pendientes}
              </span>
            )}
          </button>
        )}

        {!canVerPedidos && !canVerFirmas && (
          <span className="text-xs text-[var(--secondary)] font-medium truncate">
            Pedidos Médicos
          </span>
        )}
      </div>

      <div className="flex items-center gap-2 shrink-0">
        {canCrear && (
          <button
            type="button"
            onClick={onOpenNewPedido}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-blue-600 hover:bg-blue-700 text-white text-xs font-bold shadow-xs transition-colors cursor-pointer"
          >
            <Plus size={14} />
            <span>Nuevo pedido</span>
          </button>
        )}
        {(canVerPedidos || canVerFirmas) && resumen.total_badge > 0 && (
          <button
            type="button"
            onClick={() => onOpenDrawer(defaultTab)}
            className="hidden md:inline-flex items-center gap-1 text-[11px] font-semibold text-[var(--secondary)] hover:text-[var(--foreground)] cursor-pointer"
          >
            <span>Total:</span>
            <span className="font-bold text-[var(--foreground)]">{resumen.total_badge}</span>
          </button>
        )}
      </div>
    </header>
  )
}
