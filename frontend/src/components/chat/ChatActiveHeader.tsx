'use client'

import React from 'react'
import {
  AlertCircle,
  ArchiveRestore,
  ArrowLeft,
  CheckCircle2,
  ExternalLink,
  FolderOpen,
  Loader2,
  Lock,
  MoreVertical,
  Phone,
  Share2,
  ShieldCheck,
  Sparkles,
  UserCheck,
  UserPlus,
} from 'lucide-react'
import { formatPhoneDisplay } from '@/lib/phoneUtils'
import ToggleHuman from '../ToggleHuman'
import { Conversacion, OperadorAsignado, Paciente, getInitials } from './chatTypes'

interface MetaWindowStatus {
  isOpen: boolean
  hoursLeft: number
  minutesLeft: number
  isExpired: boolean
  isUrgent: boolean
}

interface ChatActiveHeaderProps {
  selectedConv: Conversacion
  currentPaciente: Paciente | null
  currentUserId?: string
  operadorHeader: OperadorAsignado | null
  metaWindow: MetaWindowStatus
  tomandoCaso: boolean
  finalizandoCaso: boolean
  copilotLoading: 'sugerir' | 'mejorar' | 'resumir' | null
  showPatientSidebar: boolean
  showHeaderMenu: boolean
  headerMenuRef: React.RefObject<HTMLDivElement>
  isInternalNote: boolean
  onBackMobile: () => void
  onOpenHistoriaClinica: (paciente: Paciente) => void
  onOpenTemplateModal: () => void
  onTomarConversacion: () => void
  onBotToggle: (disabled: boolean) => void
  onModoChange: (modo: string) => void
  onTogglePatientSidebar: () => void
  onToggleHeaderMenu: () => void
  onCloseHeaderMenu: () => void
  onCopilotResumir: () => void
  onOpenDerivarModal: () => void
  onToggleInternalNote: () => void
  onFinalizarConversacion: () => void
  onReabrirConversacion: () => void
}

export default function ChatActiveHeader({
  selectedConv,
  currentPaciente,
  currentUserId,
  operadorHeader,
  metaWindow,
  tomandoCaso,
  finalizandoCaso,
  copilotLoading,
  showPatientSidebar,
  showHeaderMenu,
  headerMenuRef,
  isInternalNote,
  onBackMobile,
  onOpenHistoriaClinica,
  onOpenTemplateModal,
  onTomarConversacion,
  onBotToggle,
  onModoChange,
  onTogglePatientSidebar,
  onToggleHeaderMenu,
  onCloseHeaderMenu,
  onCopilotResumir,
  onOpenDerivarModal,
  onToggleInternalNote,
  onFinalizarConversacion,
  onReabrirConversacion,
}: ChatActiveHeaderProps) {
  return (
    <div className="p-2.5 sm:p-3 border-b border-slate-800 bg-[#101b33] flex flex-wrap items-center justify-between gap-x-2 gap-y-2 shadow-xs shrink-0">
      {/* Info del Paciente y Navegación Móvil */}
      <div className="flex items-center gap-2 sm:gap-3 min-w-[220px] flex-1">
        <button
          type="button"
          onClick={onBackMobile}
          className="p-1.5 -ml-1 text-slate-400 hover:text-white rounded-xl hover:bg-slate-800/80 lg:hidden flex items-center justify-center shrink-0 transition-colors cursor-pointer"
          title="Volver a la lista de conversaciones"
        >
          <ArrowLeft size={19} />
        </button>

        <div className="w-9 h-9 sm:w-10 sm:h-10 rounded-full bg-blue-950 text-blue-300 border border-blue-700/60 font-bold flex items-center justify-center text-xs sm:text-sm shrink-0 shadow-sm">
          {getInitials(currentPaciente?.nombre)}
        </div>

        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-1.5 sm:gap-2">
            <h3 className="font-bold text-xs sm:text-sm truncate text-slate-100 max-w-[130px] sm:max-w-[200px] md:max-w-[280px]">
              {currentPaciente?.nombre || 'Paciente'}
            </h3>
            {currentPaciente?.id && (
              <>
                <button
                  onClick={() => onOpenHistoriaClinica(currentPaciente)}
                  className="px-1.5 py-0.5 rounded-md bg-blue-950/80 border border-blue-700/50 text-[9.5px] sm:text-[10px] font-semibold text-blue-300 hover:text-white hover:bg-blue-900 transition-colors flex items-center gap-1 shrink-0 cursor-pointer"
                  title="Ver Historia Clínica Completa"
                >
                  <span>HC</span> <ExternalLink size={10} />
                </button>
                <a
                  href={`/pacientes?id=${currentPaciente.id}`}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="hidden sm:inline-flex px-1.5 py-0.5 rounded-md bg-indigo-950/80 border border-indigo-700/50 text-[9.5px] sm:text-[10px] font-semibold text-indigo-300 hover:text-white hover:bg-indigo-900 transition-colors items-center gap-1 shrink-0 cursor-pointer"
                  title="Abrir expediente completo en Módulo Pacientes (Nueva pestaña)"
                >
                  <FolderOpen size={10} />
                  <span>Expediente</span>
                  <ExternalLink size={9} />
                </a>
              </>
            )}
          </div>

          <div className="flex items-center gap-1.5 sm:gap-2 flex-wrap mt-0.5">
            <p className="text-[10.5px] sm:text-[11px] text-slate-400 flex items-center gap-1 shrink-0">
              <Phone size={10} className="text-slate-500" />{' '}
              {currentPaciente?.telefono ? formatPhoneDisplay(currentPaciente.telefono) : 'Sin teléfono'}
            </p>

            {/* Badge Ventana de 24 Horas de Meta */}
            {metaWindow.isExpired ? (
              <button
                type="button"
                onClick={onOpenTemplateModal}
                className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[9.5px] sm:text-[10px] font-bold bg-rose-950/80 text-rose-300 border border-rose-700/80 hover:bg-rose-900 transition-all cursor-pointer shadow-xs shrink-0"
                title="La ventana de 24h cerró. Haz clic para enviar una plantilla homologada de Meta."
              >
                <AlertCircle size={10} className="text-rose-400 shrink-0" />
                <span>Ventana 24h cerrada • Reabrir</span>
              </button>
            ) : metaWindow.isUrgent ? (
              <span
                className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[9.5px] sm:text-[10px] font-medium bg-amber-950/70 text-amber-300 border border-amber-800/70 shrink-0"
                title="Menos de 2 horas restantes para el cierre de la ventana."
              >
                <span className="w-1.5 h-1.5 rounded-full bg-amber-400 animate-pulse" />
                <span>
                  24h: {metaWindow.hoursLeft}h {metaWindow.minutesLeft}m
                </span>
              </span>
            ) : (
              <span
                className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[9.5px] sm:text-[10px] font-medium bg-emerald-950/70 text-emerald-300 border border-emerald-800/70 shrink-0"
                title="Ventana de 24 horas de Meta abierta."
              >
                <span className="w-1.5 h-1.5 rounded-full bg-emerald-400" />
                <span>
                  24h activa ({metaWindow.hoursLeft}h {metaWindow.minutesLeft}m)
                </span>
              </span>
            )}

            {/* Badge de Operador Asignado */}
            {operadorHeader ? (
              <span
                className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[9.5px] sm:text-[10px] font-semibold bg-indigo-950/80 text-indigo-300 border border-indigo-700/60 shrink-0"
                title={
                  operadorHeader.email
                    ? `Asignado a: ${operadorHeader.email}`
                    : `Asignado a: ${operadorHeader.nombre_completo}`
                }
              >
                <UserCheck size={10} className="text-indigo-400" />
                <span>{operadorHeader.nombre_completo}</span>
              </span>
            ) : !selectedConv.archivada ? (
              <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[9.5px] sm:text-[10px] font-bold bg-amber-950/80 text-amber-300 border border-amber-800/60 shrink-0">
                <UserPlus size={10} className="text-amber-400" />
                <span>Sin Asignar</span>
              </span>
            ) : null}
          </div>
        </div>
      </div>

      {/* Acciones Rápidas y Menú de la Cabecera */}
      <div className="flex items-center gap-1 sm:gap-1.5 flex-wrap justify-end shrink-0 max-w-full">
        {(!selectedConv.asignado_a_usuario_id || selectedConv.asignado_a_usuario_id !== currentUserId) &&
          !selectedConv.archivada && (
            <button
              type="button"
              onClick={onTomarConversacion}
              disabled={tomandoCaso}
              className="px-2 sm:px-2.5 py-1.5 rounded-xl bg-blue-600 hover:bg-blue-500 text-white text-xs font-bold flex items-center gap-1 sm:gap-1.5 transition-all shadow-sm shadow-blue-600/30 disabled:opacity-50 shrink-0 cursor-pointer"
              title="Asignarme este paciente para atenderlo de forma exclusiva"
            >
              <UserCheck size={13} />
              <span className="hidden md:inline">{tomandoCaso ? 'Tomando...' : 'Tomar Caso'}</span>
            </button>
          )}

        <ToggleHuman
          conversacionId={selectedConv.id}
          botDisabled={selectedConv.bot_disabled}
          modoAtencion={selectedConv.metadata_json?.modo_atencion}
          onToggle={onBotToggle}
          onModoChange={onModoChange}
        />

        <button
          type="button"
          onClick={onTogglePatientSidebar}
          className={`px-2 sm:px-2.5 py-1.5 rounded-xl text-xs font-semibold transition-all border flex items-center gap-1.5 shrink-0 cursor-pointer ${
            showPatientSidebar
              ? 'bg-blue-600 text-white border-blue-500 shadow-sm shadow-blue-600/30'
              : 'text-slate-300 hover:text-white border-slate-700/80 hover:bg-slate-800/80 bg-[#131d35]'
          }`}
          title={showPatientSidebar ? 'Ocultar Ficha 360°' : 'Ver Ficha 360° del Paciente'}
        >
          <ShieldCheck size={15} className={showPatientSidebar ? 'text-white' : 'text-blue-400'} />
          <span className="hidden xl:inline text-[11px]">Ficha 360°</span>
        </button>

        {/* Menú Desplegable '...' de Acciones Secundarias */}
        <div className="relative" ref={headerMenuRef}>
          <button
            type="button"
            onClick={onToggleHeaderMenu}
            className={`p-1.5 rounded-xl text-xs transition-colors border shrink-0 cursor-pointer ${
              showHeaderMenu
                ? 'bg-slate-700 text-white border-slate-600 shadow-sm'
                : 'text-slate-400 hover:text-slate-200 border-slate-700/60 hover:bg-slate-800/60 bg-[#131d35]'
            }`}
            title="Más acciones de la conversación"
          >
            <MoreVertical size={16} />
          </button>

          {showHeaderMenu && (
            <div className="absolute right-0 mt-2 w-56 bg-[#131d35] border border-slate-700/80 rounded-2xl shadow-2xl py-1 z-30 text-xs animate-fadeIn divide-y divide-slate-800/80">
              <div className="px-1 py-1 space-y-0.5">
                <button
                  type="button"
                  onClick={() => {
                    onCloseHeaderMenu()
                    onCopilotResumir()
                  }}
                  disabled={copilotLoading === 'resumir'}
                  className="w-full flex items-center gap-2.5 px-3 py-2 rounded-xl text-purple-300 hover:bg-purple-950/50 hover:text-purple-200 transition-colors text-left disabled:opacity-50 cursor-pointer"
                >
                  {copilotLoading === 'resumir' ? (
                    <Loader2 size={14} className="animate-spin text-purple-400 shrink-0" />
                  ) : (
                    <Sparkles size={14} className="text-purple-400 shrink-0" />
                  )}
                  <div className="flex flex-col min-w-0">
                    <span className="font-semibold text-[11.5px]">Resumir Chat con IA</span>
                    <span className="text-[10px] text-slate-400">Resumen con Gemini</span>
                  </div>
                </button>

                {currentPaciente?.id && (
                  <a
                    href={`/pacientes?id=${currentPaciente.id}`}
                    target="_blank"
                    rel="noopener noreferrer"
                    onClick={onCloseHeaderMenu}
                    className="w-full flex items-center gap-2.5 px-3 py-2 rounded-xl text-blue-300 hover:bg-blue-950/50 hover:text-blue-200 transition-colors text-left cursor-pointer"
                  >
                    <FolderOpen size={14} className="text-blue-400 shrink-0" />
                    <div className="flex flex-col min-w-0">
                      <span className="font-semibold text-[11.5px] flex items-center gap-1">
                        <span>Abrir Expediente</span>
                        <ExternalLink size={10} className="text-blue-400" />
                      </span>
                      <span className="text-[10px] text-slate-400">Ver ficha en Módulo Pacientes</span>
                    </div>
                  </a>
                )}

                {!selectedConv.archivada && (
                  <button
                    type="button"
                    onClick={() => {
                      onCloseHeaderMenu()
                      onOpenDerivarModal()
                    }}
                    className="w-full flex items-center gap-2.5 px-3 py-2 rounded-xl text-indigo-300 hover:bg-indigo-950/50 hover:text-indigo-200 transition-colors text-left cursor-pointer"
                  >
                    <Share2 size={14} className="text-indigo-400 shrink-0" />
                    <div className="flex flex-col min-w-0">
                      <span className="font-semibold text-[11.5px]">Derivar Paciente</span>
                      <span className="text-[10px] text-slate-400">Transferir a colega</span>
                    </div>
                  </button>
                )}

                <button
                  type="button"
                  onClick={() => {
                    onCloseHeaderMenu()
                    onToggleInternalNote()
                  }}
                  className={`w-full flex items-center gap-2.5 px-3 py-2 rounded-xl transition-colors text-left cursor-pointer ${
                    isInternalNote
                      ? 'bg-amber-950/50 text-amber-300'
                      : 'text-amber-400 hover:bg-amber-950/40 hover:text-amber-300'
                  }`}
                >
                  <Lock size={14} className="text-amber-400 shrink-0" />
                  <div className="flex flex-col min-w-0">
                    <span className="font-semibold text-[11.5px]">
                      {isInternalNote ? 'Volver a WhatsApp' : 'Nota Interna Médica'}
                    </span>
                    <span className="text-[10px] text-slate-400">
                      {isInternalNote ? 'Modo nota activo' : 'Privada para el equipo'}
                    </span>
                  </div>
                </button>
              </div>

              <div className="px-1 py-1">
                {!selectedConv.archivada ? (
                  <button
                    type="button"
                    onClick={() => {
                      onCloseHeaderMenu()
                      onFinalizarConversacion()
                    }}
                    disabled={finalizandoCaso}
                    className="w-full flex items-center gap-2.5 px-3 py-2 rounded-xl text-rose-300 hover:bg-rose-950/50 hover:text-rose-200 transition-colors text-left disabled:opacity-50 cursor-pointer"
                  >
                    <CheckCircle2 size={14} className="text-emerald-400 shrink-0" />
                    <div className="flex flex-col min-w-0">
                      <span className="font-semibold text-[11.5px]">
                        {finalizandoCaso ? 'Finalizando...' : 'Finalizar Atención'}
                      </span>
                      <span className="text-[10px] text-slate-400">Archivar y reactivar bot</span>
                    </div>
                  </button>
                ) : (
                  <button
                    type="button"
                    onClick={() => {
                      onCloseHeaderMenu()
                      onReabrirConversacion()
                    }}
                    className="w-full flex items-center gap-2.5 px-3 py-2 rounded-xl text-slate-300 hover:bg-slate-800 hover:text-slate-100 transition-colors text-left cursor-pointer"
                  >
                    <ArchiveRestore size={14} className="text-slate-400 shrink-0" />
                    <div className="flex flex-col min-w-0">
                      <span className="font-semibold text-[11.5px]">Reabrir Conversación</span>
                      <span className="text-[10px] text-slate-400">Mover a activos</span>
                    </div>
                  </button>
                )}
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  )
}
