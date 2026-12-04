'use client'

import React from 'react'
import { Lock } from 'lucide-react'
import type { Mensaje } from './chatTypes'

interface ChatAuditEventPillProps {
  msg: Mensaje
  fullDateTooltip: string
}

export default function ChatAuditEventPill({ msg, fullDateTooltip }: ChatAuditEventPillProps) {
  return (
    <div className="flex justify-center my-2 px-2">
      <div
        className="max-w-lg w-fit rounded-xl px-3.5 py-2 bg-indigo-950/50 border border-indigo-500/35 text-indigo-100 text-[11px] shadow-xs flex flex-col items-center gap-1 text-center"
        title={fullDateTooltip}
      >
        <div className="flex items-center gap-1.5 text-[9.5px] font-bold uppercase tracking-wider text-indigo-300/90">
          <Lock size={11} className="text-indigo-400 shrink-0" />
          <span>Evento interno del equipo · No enviado al paciente</span>
          <span className="font-mono text-indigo-300/70">
            · {new Date(msg.created_at).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}
          </span>
        </div>
        <span className="text-slate-100 leading-snug">{msg.contenido}</span>
      </div>
    </div>
  )
}
