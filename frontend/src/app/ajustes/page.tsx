'use client'

import React, { useState, useEffect, useMemo, Suspense } from 'react'
import { useSearchParams } from 'next/navigation'
import { 
  QrCode, 
  Bot, 
  Building2, 
  Terminal, 
  BookOpen, 
  FileCheck, 
  FileText,
  ShieldCheck, 
  Stethoscope, 
  CalendarClock, 
  Users, 
  Eye,
  Loader2,
  Search,
  ChevronRight,
  Sparkles,
  SlidersHorizontal,
  X,
  MessageSquareText,
  PanelLeftClose,
  PanelLeftOpen,
  Menu,
  Cpu,
  Pill
} from 'lucide-react'
import WhatsAppConfigCard from '@/components/settings/WhatsAppConfigCard'
import WhatsAppTemplatesSettingsCard from '@/components/settings/WhatsAppTemplatesSettingsCard'
import BotSettingsCard from '@/components/settings/BotSettingsCard'
import AutomatismosSettingsCard from '@/components/settings/AutomatismosSettingsCard'
import ConfiguracionNotificacionesCirugiasCard from '@/components/settings/ConfiguracionNotificacionesCirugiasCard'

import ClinicProfileCard from '@/components/settings/ClinicProfileCard'
import SystemLogsCard from '@/components/settings/SystemLogsCard'
import NomencladorSettingsCard from '@/components/settings/NomencladorSettingsCard'
import BudgetTemplateDesignerCard from '@/components/settings/BudgetTemplateDesignerCard'
import IndicacionesTemplateDesignerCard from '@/components/settings/IndicacionesTemplateDesignerCard'
import SecuritySettingsCard from '@/components/settings/SecuritySettingsCard'
import SurgicalSettingsCard from '@/components/settings/SurgicalSettingsCard'
import QuirofanoSettingsCard from '@/components/settings/QuirofanoSettingsCard'
import PrestadoresSettingsCard from '@/components/settings/PrestadoresSettingsCard'
import LioSettingsCard from '@/components/settings/LioSettingsCard'
import EstudiosOftalmologicosSettingsCard from '@/components/settings/EstudiosOftalmologicosSettingsCard'
import HceConfigSettingsCard from '@/components/settings/HceConfigSettingsCard'
import TiposPedidoMedicoSettingsCard from '@/components/settings/TiposPedidoMedicoSettingsCard'
import { usePermissions } from '@/hooks/usePermissions'

type TabType = 
  | 'automatismos'
  | 'whatsapp' 
  | 'plantillas_whatsapp'
  | 'bot' 
  | 'quirurgicos_turnos' 
  | 'prestadores' 
  | 'lios'
  | 'quirurgico' 
  | 'estudios_oftalmologicos'
  | 'config_hce'
  | 'tipos_pedido_medico'
  | 'clinica' 
  | 'nomenclador' 
  | 'plantilla_presupuesto' 
  | 'plantilla_indicaciones'
  | 'seguridad' 
  | 'logs'

const TAB_PERMISSION_MAP: Record<TabType, string> = {
  automatismos: 'ver_automatismos',
  whatsapp: 'ver_whatsapp',
  plantillas_whatsapp: 'ver_plantillas_whatsapp',
  bot: 'ver_bot',
  quirurgicos_turnos: 'ver_quirofano',
  prestadores: 'ver_prestadores',
  lios: 'ver_lios',
  quirurgico: 'ver_quirurgico',
  estudios_oftalmologicos: 'ver_estudios_oftalmologicos',
  config_hce: 'ver_config_hce',
  tipos_pedido_medico: 'ver_tipos_pedido_medico',
  clinica: 'ver_clinica',
  nomenclador: 'ver_nomencladores',
  plantilla_presupuesto: 'ver_plantilla_presupuesto',
  plantilla_indicaciones: 'ver_plantilla_presupuesto',
  seguridad: 'ver_seguridad',
  logs: 'ver_logs',
}

interface TabItem {
  id: TabType
  label: string
  icon: any
  description: string
  badge?: string
}

interface TabCategory {
  id: string
  label: string
  icon: any
  items: TabItem[]
}

const tabCategories: TabCategory[] = [
  {
    id: 'automation',
    label: 'Canales & Automatización',
    icon: Bot,
    items: [
      { id: 'automatismos', label: 'Centro de Automatismos', icon: Cpu, description: 'Gobernanza y switches maestros de tareas en segundo plano', badge: 'Central' },
      { id: 'whatsapp', label: 'WhatsApp & Gateway', icon: QrCode, description: 'Sincronización y estado de sesión Meta' },
      { id: 'plantillas_whatsapp', label: 'Plantillas WhatsApp (Meta)', icon: MessageSquareText, description: 'Diseñador, variables de turnos y sincronización con Meta', badge: 'v21+' },
      { id: 'bot', label: 'Agente IA Gemini', icon: Bot, description: 'Directivas, prompt y escalamiento', badge: 'v2.5' },
    ]
  },
  {
    id: 'surgical',
    label: 'Gestión Médica & Quirúrgica',
    icon: Stethoscope,
    items: [
      { id: 'quirurgicos_turnos', label: 'Quirófano & Consentimientos', icon: CalendarClock, description: 'Salas, slots y confirmaciones' },
      { id: 'prestadores', label: 'Equipo & Prestadores', icon: Users, description: 'Cirujanos, Anestesistas & Firmas' },
      { id: 'lios', label: 'Lentes Intraoculares (LIO)', icon: Eye, description: 'Catálogo de marcas, modelos y ópticas' },
      { id: 'quirurgico', label: 'Asesoría & Lead-to-Surgery', icon: Stethoscope, description: 'SLA, alertas y checklist quirúrgico' },
      { id: 'estudios_oftalmologicos', label: 'Estudios Oftalmológicos', icon: FileText, description: 'Etiquetas rápidas, carátula PDF y parámetros del módulo de estudios', badge: 'Híbrido' },
      { id: 'config_hce', label: 'Historia Clínica Oftalmológica', icon: SlidersHorizontal, description: 'Listas desplegables y cuadros de evolución por motivo de consulta' },
    ]
  },
  {
    id: 'clinic_billing',
    label: 'Clínica & Facturación',
    icon: Building2,
    items: [
      { id: 'clinica', label: 'Perfil del Centro Médico', icon: Building2, description: 'Datos y membrete institucional' },
      { id: 'nomenclador', label: 'Nomencladores & Aranceles', icon: BookOpen, description: 'Catálogo de prácticas y valores' },
      { id: 'plantilla_presupuesto', label: 'Diseñador de Presupuestos', icon: FileCheck, description: 'Plantillas y estilo PDF' },
      { id: 'plantilla_indicaciones', label: 'Diseñador de Indicaciones', icon: Pill, description: 'Órdenes médicas, recetas y PDF quirúrgico', badge: 'Geclisa' },
    ]
  },
  {
    id: 'system',
    label: 'Sistema & Diagnóstico',
    icon: ShieldCheck,
    items: [
      { id: 'seguridad', label: 'Seguridad & Sesión', icon: ShieldCheck, description: 'Inactividad y bloqueo de pantalla' },
      { id: 'tipos_pedido_medico', label: 'Tipos de Pedido Médico', icon: SlidersHorizontal, description: 'Catálogo de pendientes médicos y WhatsApp opcional' },
      { id: 'logs', label: 'Monitor de Logs & Auditoría', icon: Terminal, description: 'Consola técnica en tiempo real' },
    ]
  }
]

function AjustesContent() {
  const searchParams = useSearchParams()
  const rawTabParam = searchParams.get('tab')
  const tabParam = (rawTabParam === 'caratula_estudios' ? 'estudios_oftalmologicos' : rawTabParam) as TabType | null
  const rawSubParam = searchParams.get('sub') as any
  const subParam = rawTabParam === 'caratula_estudios' && !rawSubParam ? 'caratula' : rawSubParam
  const { can, isAdmin, loading } = usePermissions()

  // Comprobar si una pestaña específica está permitida para este usuario
  const isTabAllowed = React.useCallback((tabId: TabType): boolean => {
    if (isAdmin) return true
    if (tabId === 'automatismos') {
      return can('ajustes', 'ver_automatismos') || can('ajustes', 'ver_bot') || can('ajustes', 'ver_quirurgico') || true
    }
    if (tabId === 'estudios_oftalmologicos') {
      return can('ajustes', 'ver_estudios_oftalmologicos') || can('ajustes', 'ver_clinica')
    }
    if (tabId === 'tipos_pedido_medico') {
      return can('ajustes', 'ver_tipos_pedido_medico') || can('pendientes-medicos', 'configurar_catalogo')
    }
    const permAction = TAB_PERMISSION_MAP[tabId]
    return permAction ? can('ajustes', permAction) : true
  }, [isAdmin, can])

  // Categorías con pestañas filtradas por permisos
  const permittedCategories = useMemo(() => {
    return tabCategories.map((cat) => ({
      ...cat,
      items: cat.items.filter((item) => isTabAllowed(item.id))
    })).filter((cat) => cat.items.length > 0)
  }, [isTabAllowed])

  // Primera pestaña permitida para fallback automático
  const firstAllowedTab = useMemo((): TabType | null => {
    for (const cat of permittedCategories) {
      if (cat.items.length > 0) return cat.items[0].id
    }
    return null
  }, [permittedCategories])

  const [activeTab, setActiveTab] = useState<TabType>(() => {
    if (tabParam && isTabAllowed(tabParam)) return tabParam
    return firstAllowedTab || 'whatsapp'
  })
  const [searchTerm, setSearchTerm] = useState('')

  useEffect(() => {
    if (tabParam && isTabAllowed(tabParam)) {
      setActiveTab(tabParam)
    } else if (firstAllowedTab && (!isTabAllowed(activeTab) || !activeTab)) {
      setActiveTab(firstAllowedTab)
    }
  }, [tabParam, firstAllowedTab, activeTab, isTabAllowed])

  // Filtrar pestañas si el usuario escribe en el buscador
  const filteredCategories = useMemo(() => {
    if (!searchTerm.trim()) return permittedCategories
    const q = searchTerm.toLowerCase().trim()
    
    return permittedCategories.map((cat) => ({
      ...cat,
      items: cat.items.filter((item) => 
        item.label.toLowerCase().includes(q) || 
        item.description.toLowerCase().includes(q)
      )
    })).filter((cat) => cat.items.length > 0)
  }, [permittedCategories, searchTerm])

  // Obtener ítem actualmente activo para el encabezado del panel
  const currentTabItem = useMemo(() => {
    for (const cat of permittedCategories) {
      const found = cat.items.find((it) => it.id === activeTab)
      if (found) return found
    }
    return permittedCategories[0]?.items[0] || tabCategories[0].items[0]
  }, [permittedCategories, activeTab])

  const CurrentIcon = currentTabItem.icon

  const [menuColapsado, setMenuColapsado] = useState(false)
  const [menuMovilAbierto, setMenuMovilAbierto] = useState(false)

  if (!loading && permittedCategories.length === 0) {
    return (
      <div className="max-w-md mx-auto my-12 p-8 bg-[var(--card)] border border-[var(--border)] rounded-3xl text-center space-y-4 shadow-sm">
        <div className="w-14 h-14 rounded-2xl bg-amber-500/10 text-amber-500 flex items-center justify-center mx-auto ring-8 ring-amber-500/5">
          <ShieldCheck size={30} />
        </div>
        <div>
          <h2 className="text-base font-extrabold text-[var(--foreground)]">Sin secciones asignadas</h2>
          <p className="text-xs text-[var(--secondary)] mt-1.5 leading-relaxed">
            Tu perfil actual no posee permisos para visualizar ninguna sección de Ajustes Generales.
          </p>
        </div>
      </div>
    )
  }

  // Contenido del Menú de Categorías (reutilizable en desktop y en drawer móvil)
  const renderContenidoMenu = (esMovil: boolean = false) => (
    <div className="flex flex-col h-full">
      {/* Header del menú lateral con buscador */}
      <div className="p-3.5 border-b border-[var(--border)] bg-slate-50/50 dark:bg-slate-900/30 space-y-2.5 shrink-0">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-[var(--secondary)]">
            <SlidersHorizontal size={14} className="text-blue-600" />
            <span>Módulos de Ajustes</span>
          </div>
          <div className="flex items-center gap-1.5">
            <span className="text-[10px] font-mono font-semibold px-2 py-0.5 rounded-full bg-blue-50 dark:bg-blue-950/40 text-blue-600 border border-blue-200 dark:border-blue-800/40">
              {filteredCategories.reduce((acc, c) => acc + c.items.length, 0)} secciones
            </span>
            {!esMovil && (
              <button
                type="button"
                onClick={() => setMenuColapsado(true)}
                className="p-1 rounded-lg hover:bg-slate-200 dark:hover:bg-slate-800 text-[var(--secondary)] hover:text-[var(--foreground)] transition cursor-pointer"
                title="Contraer menú para ganar espacio"
              >
                <PanelLeftClose size={15} />
              </button>
            )}
            {esMovil && (
              <button
                type="button"
                onClick={() => setMenuMovilAbierto(false)}
                className="p-1 rounded-lg hover:bg-slate-200 dark:hover:bg-slate-800 text-[var(--secondary)] hover:text-[var(--foreground)] transition"
              >
                <X size={16} />
              </button>
            )}
          </div>
        </div>

        {/* Buscador de Ajustes */}
        <div className="relative">
          <Search size={14} className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-400" />
          <input
            type="text"
            placeholder="Buscar módulo o ajuste..."
            value={searchTerm}
            onChange={(e) => setSearchTerm(e.target.value)}
            className="w-full pl-8 pr-7 py-1.5 text-xs rounded-xl bg-white dark:bg-slate-900 border border-[var(--border)] text-[var(--foreground)] placeholder-slate-400 focus:outline-none focus:ring-2 focus:ring-blue-500/30 focus:border-blue-500 transition-all font-medium"
          />
          {searchTerm && (
            <button
              onClick={() => setSearchTerm('')}
              className="absolute right-2.5 top-1/2 -translate-y-1/2 text-slate-400 hover:text-[var(--foreground)]"
            >
              <X size={12} />
            </button>
          )}
        </div>
      </div>

      {/* Navegación por Categorías */}
      <div className="p-2 space-y-3 overflow-y-auto panel-scroll flex-1">
        {filteredCategories.length === 0 ? (
          <div className="p-6 text-center text-xs text-[var(--secondary)] space-y-1">
            <p className="font-semibold">No se encontraron ajustes</p>
            <p className="text-[10px]">Intenta con otro término de búsqueda.</p>
          </div>
        ) : (
          filteredCategories.map((category) => (
            <div key={category.id} className="space-y-1">
              {/* Título de Categoría */}
              <div className="px-3 py-1 flex items-center gap-1.5 text-[10px] font-extrabold uppercase tracking-wider text-slate-400 dark:text-slate-500">
                <span>{category.label}</span>
              </div>

              {/* Ítems de la Categoría */}
              <div className="space-y-0.5">
                {category.items.map((item) => {
                  const Icon = item.icon
                  const isActive = activeTab === item.id

                  return (
                    <button
                      key={item.id}
                      onClick={() => {
                        setActiveTab(item.id)
                        if (esMovil) setMenuMovilAbierto(false)
                      }}
                      className={`w-full text-left p-2 rounded-xl transition-all duration-200 flex items-center justify-between group relative cursor-pointer ${
                        isActive
                          ? 'bg-blue-600 text-white shadow-sm glow-primary'
                          : 'text-[var(--secondary)] hover:bg-slate-100 dark:hover:bg-slate-800/60 hover:text-[var(--foreground)]'
                      }`}
                    >
                      <div className="flex items-center gap-2.5 min-w-0 pr-2">
                        <div className={`p-1.5 rounded-lg transition-colors shrink-0 ${
                          isActive 
                            ? 'bg-white/20 text-white' 
                            : 'bg-slate-100 dark:bg-slate-800 text-slate-500 dark:text-slate-400 group-hover:text-blue-600'
                        }`}>
                          <Icon size={15} />
                        </div>

                        <div className="truncate min-w-0">
                          <div className="flex items-center gap-1.5">
                            <p className={`text-xs font-bold truncate leading-tight ${
                              isActive ? 'text-white' : 'text-[var(--foreground)]'
                            }`}>
                              {item.label}
                            </p>
                            {item.badge && (
                              <span className={`text-[9px] px-1.5 py-0.2 rounded-md font-mono font-bold shrink-0 ${
                                isActive ? 'bg-white/25 text-white' : 'bg-blue-500/10 text-blue-600 dark:text-blue-400'
                              }`}>
                                {item.badge}
                              </span>
                            )}
                          </div>
                          <p className={`text-[10px] truncate mt-0.5 font-normal ${
                            isActive ? 'text-blue-100' : 'text-slate-400'
                          }`}>
                            {item.description}
                          </p>
                        </div>
                      </div>

                      <ChevronRight size={13} className={`shrink-0 transition-transform ${
                        isActive ? 'text-white translate-x-0.5' : 'text-slate-400 opacity-0 group-hover:opacity-100'
                      }`} />
                    </button>
                  )
                })}
              </div>
            </div>
          ))
        )}
      </div>
    </div>
  )

  return (
    <div className="w-full space-y-4 pb-12">
      
      {/* ==================================================================== */}
      {/* BARRA RESPONSIVE PARA TABLETS Y CELULARES (< LG) */}
      {/* ==================================================================== */}
      <div className="lg:hidden p-3 rounded-2xl bg-[var(--card)] border border-[var(--border)] shadow-xs flex items-center justify-between gap-3">
        <div className="flex items-center gap-2.5 min-w-0">
          <div className="p-2 rounded-xl bg-blue-500/10 text-blue-600 shrink-0">
            <CurrentIcon size={18} />
          </div>
          <div className="truncate min-w-0">
            <span className="text-[10px] font-bold text-[var(--secondary)] uppercase tracking-wider block">
              Módulo Activo
            </span>
            <span className="text-xs font-extrabold text-[var(--foreground)] truncate block">
              {currentTabItem.label}
            </span>
          </div>
        </div>

        <button
          type="button"
          onClick={() => setMenuMovilAbierto(true)}
          className="px-3 py-1.5 rounded-xl bg-blue-600 text-white font-bold text-xs flex items-center gap-1.5 shadow-sm hover:bg-blue-700 transition shrink-0"
        >
          <Menu size={14} />
          <span>Cambiar Sección</span>
        </button>
      </div>

      {/* DRAWER MÓVIL / TABLET */}
      {menuMovilAbierto && (
        <div className="fixed inset-0 z-50 flex lg:hidden animate-fade-in">
          <div 
            className="fixed inset-0 bg-black/60 backdrop-blur-xs"
            onClick={() => setMenuMovilAbierto(false)}
          />
          <div className="relative w-80 max-w-[85vw] h-full bg-[var(--card)] border-r border-[var(--border)] shadow-2xl z-10 flex flex-col">
            {renderContenidoMenu(true)}
          </div>
        </div>
      )}

      {/* ==================================================================== */}
      {/* LAYOUT PRINCIPAL MASTER-DETAIL FLUIDO (100% ANCHO) */}
      {/* ==================================================================== */}
      <div className="flex gap-5 items-start">
        
        {/* PANEL LATERAL IZQUIERDO DESKTOP (COLAPSABLE) */}
        {!menuColapsado && (
          <aside className="hidden lg:flex w-72 xl:w-80 shrink-0 bg-[var(--card)] border border-[var(--border)] rounded-3xl shadow-xs overflow-hidden flex-col h-[calc(100vh-14rem)] sticky top-4">
            {renderContenidoMenu(false)}
          </aside>
        )}

        {/* PANEL PRINCIPAL DERECHO: TARJETA DE CONFIGURACIÓN ACTIVA */}
        <div className="flex-1 w-full min-w-0 space-y-4">
          
          {/* Header Contextual con botón para descolapsar menú */}
          <div className="p-3.5 sm:p-4 rounded-3xl bg-[var(--card)] border border-[var(--border)] shadow-xs flex items-center justify-between gap-4">
            <div className="flex items-center gap-3 min-w-0">
              {menuColapsado && (
                <button
                  type="button"
                  onClick={() => setMenuColapsado(false)}
                  className="hidden lg:inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-slate-100 dark:bg-slate-800 hover:bg-blue-500/10 hover:text-blue-600 text-xs font-extrabold text-[var(--foreground)] border border-[var(--border)] transition cursor-pointer shrink-0"
                  title="Mostrar menú de módulos"
                >
                  <PanelLeftOpen size={16} className="text-blue-600" />
                  <span>Ver Módulos</span>
                </button>
              )}

              <div className="p-2.5 rounded-2xl bg-blue-500/10 text-blue-600 border border-blue-500/20 shrink-0">
                <CurrentIcon size={20} />
              </div>

              <div className="truncate min-w-0">
                <div className="flex items-center gap-2">
                  <h2 className="text-base font-extrabold text-[var(--foreground)] tracking-tight truncate">
                    {currentTabItem.label}
                  </h2>
                  {currentTabItem.badge && (
                    <span className="text-[10px] px-2 py-0.5 rounded-full font-mono font-bold bg-blue-500/10 text-blue-600 border border-blue-500/20">
                      {currentTabItem.badge}
                    </span>
                  )}
                </div>
                <p className="text-xs text-[var(--secondary)] truncate">
                  {currentTabItem.description}
                </p>
              </div>
            </div>

            {/* Acceso rápido a colapso si está abierto */}
            {!menuColapsado && (
              <button
                type="button"
                onClick={() => setMenuColapsado(true)}
                className="hidden lg:flex items-center gap-1 text-[11px] font-bold text-slate-400 hover:text-blue-600 transition shrink-0"
                title="Contraer menú para maximizar área de trabajo"
              >
                <span>Maximizar pantalla</span>
                <PanelLeftClose size={14} />
              </button>
            )}
          </div>

          {/* Componente Activo Renderizado con doble verificación de permisos */}
          <div className="transition-all duration-300">
            {activeTab === 'automatismos' && isTabAllowed('automatismos') && (
              <div className="space-y-6">
                <AutomatismosSettingsCard />
                <ConfiguracionNotificacionesCirugiasCard />
              </div>
            )}
            {activeTab === 'whatsapp' && isTabAllowed('whatsapp') && <WhatsAppConfigCard />}
            {activeTab === 'plantillas_whatsapp' && isTabAllowed('plantillas_whatsapp') && <WhatsAppTemplatesSettingsCard />}
            {activeTab === 'bot' && isTabAllowed('bot') && <BotSettingsCard />}
            {activeTab === 'quirurgicos_turnos' && isTabAllowed('quirurgicos_turnos') && <QuirofanoSettingsCard initialSubSection={subParam} />}
            {activeTab === 'prestadores' && isTabAllowed('prestadores') && <PrestadoresSettingsCard />}
            {activeTab === 'lios' && isTabAllowed('lios') && <LioSettingsCard />}
            {activeTab === 'quirurgico' && isTabAllowed('quirurgico') && <SurgicalSettingsCard />}
            {activeTab === 'clinica' && isTabAllowed('clinica') && <ClinicProfileCard />}
            {activeTab === 'nomenclador' && isTabAllowed('nomenclador') && <NomencladorSettingsCard />}
            {activeTab === 'plantilla_presupuesto' && isTabAllowed('plantilla_presupuesto') && <BudgetTemplateDesignerCard />}
            {activeTab === 'plantilla_indicaciones' && isTabAllowed('plantilla_indicaciones') && <IndicacionesTemplateDesignerCard />}
            {activeTab === 'estudios_oftalmologicos' && isTabAllowed('estudios_oftalmologicos') && <EstudiosOftalmologicosSettingsCard initialSubSection={subParam} />}
            {activeTab === 'config_hce' && isTabAllowed('config_hce') && <HceConfigSettingsCard />}
            {activeTab === 'tipos_pedido_medico' && isTabAllowed('tipos_pedido_medico') && <TiposPedidoMedicoSettingsCard />}
            {activeTab === 'seguridad' && isTabAllowed('seguridad') && <SecuritySettingsCard />}
            {activeTab === 'logs' && isTabAllowed('logs') && <SystemLogsCard />}
          </div>

        </div>

      </div>

    </div>
  )
}

export default function AjustesPage() {
  return (
    <Suspense fallback={
      <div className="p-12 text-center text-xs text-[var(--secondary)] flex items-center justify-center gap-2">
        <Loader2 size={20} className="animate-spin text-blue-600" />
        <span>Cargando panel de configuración...</span>
      </div>
    }>
      <AjustesContent />
    </Suspense>
  )
}
