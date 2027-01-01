'use client'

import React, { useState, useEffect } from 'react'
import { supabase } from '@/lib/supabase'
import { SYSTEM_MODULES, ModuleDefinition, LANDING_PAGE_OPTIONS } from '@/config/modules'
import {
  ShieldCheck,
  Plus,
  Check,
  Trash2,
  Edit3,
  Loader2,
  CheckCircle2,
  AlertCircle,
  XCircle,
  Lock,
  Layers,
  LayoutDashboard,
  MessageSquare,
  Users,
  FileText,
  Settings,
  Calendar,
  TrendingUp,
  UserCheck,
  Building2,
  Activity,
  Eye,
  ScrollText,
  Compass,
  HelpCircle,
  ClipboardPlus,
  ClipboardCheck,
  FileSignature,
  Stethoscope,
} from 'lucide-react'

// Mapa de iconos dinámicos
const ICON_MAP: Record<string, any> = {
  LayoutDashboard,
  Calendar,
  MessageSquare,
  TrendingUp,
  UserCheck,
  Building2,
  Activity,
  Eye,
  FileText,
  Users,
  ClipboardPlus,
  ClipboardCheck,
  FileSignature,
  Stethoscope,
  ScrollText,
  Settings,
  HelpCircle,
}

interface RolPermiso {
  id?: string
  modulo_codigo: string
  accion: string
  permitido: boolean
}

interface AssignedUser {
  id: string
  nombre_completo: string
  username?: string | null
  activo: boolean
}

interface RoleItem {
  id: string
  codigo: string
  nombre: string
  descripcion: string | null
  es_sistema: boolean
  landing_page?: string | null
  rol_permisos?: RolPermiso[]
  usuarios_count?: number
  usuarios_asignados?: AssignedUser[]
}

export default function RolesPage() {
  const [roles, setRoles] = useState<RoleItem[]>([])
  const [selectedRoleId, setSelectedRoleId] = useState<string | null>(null)
  const [currentPerms, setCurrentPerms] = useState<Record<string, Record<string, boolean>>>({})
  const [currentLandingPage, setCurrentLandingPage] = useState<string>('/')
  const [currentRoleName, setCurrentRoleName] = useState<string>('')
  const [currentRoleDesc, setCurrentRoleDesc] = useState<string>('')
  const [editingMeta, setEditingMeta] = useState(false)
  const [isDirty, setIsDirty] = useState(false)
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [feedback, setFeedback] = useState<{ type: 'success' | 'error'; message: string } | null>(null)

  // Modales
  const [showCreateModal, setShowCreateModal] = useState(false)
  const [showDeleteModal, setShowDeleteModal] = useState(false)
  const [newRoleName, setNewRoleName] = useState('')
  const [newRoleDesc, setNewRoleDesc] = useState('')
  const [newRoleLandingPage, setNewRoleLandingPage] = useState<string>('/')
  const [copyFromRoleId, setCopyFromRoleId] = useState('')

  // Obtener headers con token Bearer actual de Supabase
  const getHeaders = async (contentType = true) => {
    const headers: Record<string, string> = {}
    if (contentType) headers['Content-Type'] = 'application/json'
    try {
      const { data } = await supabase.auth.getSession()
      if (data.session?.access_token) {
        headers['Authorization'] = `Bearer ${data.session.access_token}`
      }
    } catch {
      // ignore
    }
    return headers
  }

  // Cargar roles y permisos
  const loadRoles = async (targetRoleId?: string) => {
    try {
      setLoading(true)
      const headers = await getHeaders(false)
      const res = await fetch('/api/admin/roles', { headers })
      const data = await res.json()

      if (data.roles) {
        setRoles(data.roles)
        const activeId = targetRoleId || selectedRoleId || data.roles[0]?.id
        if (activeId) {
          setSelectedRoleId(activeId)
          const found = data.roles.find((r: RoleItem) => r.id === activeId)
          populatePermsMap(found)
          setCurrentLandingPage(found?.landing_page || '/')
          setCurrentRoleName(found?.nombre || '')
          setCurrentRoleDesc(found?.descripcion || '')
          setIsDirty(false)
          setEditingMeta(false)
        }
      }
    } catch (err: any) {
      console.error('Error al cargar roles:', err)
      setFeedback({ type: 'error', message: 'Error al conectar con el servidor.' })
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    loadRoles()
  }, [])

  // Inicializar mapa de permisos para el rol seleccionado
  const populatePermsMap = (role?: RoleItem) => {
    const map: Record<string, Record<string, boolean>> = {}

    // Inicializar todos los módulos y acciones del sistema en false
    SYSTEM_MODULES.forEach((mod) => {
      map[mod.code] = {}
      mod.actions.forEach((act) => {
        map[mod.code][act.code] = false
      })
    })

    // Si el rol es admin, todos son true
    if (role?.codigo === 'admin') {
      SYSTEM_MODULES.forEach((mod) => {
        mod.actions.forEach((act) => {
          map[mod.code][act.code] = true
        })
      })
    } else if (role?.rol_permisos) {
      // Mapear los permisos guardados
      role.rol_permisos.forEach((p) => {
        if (map[p.modulo_codigo]) {
          map[p.modulo_codigo][p.accion] = p.permitido
        }
      })
    }

    setCurrentPerms(map)
  }

  // Al cambiar de rol seleccionado
  const handleSelectRole = (roleId: string) => {
    if (roleId === selectedRoleId) return
    if (isDirty) {
      const ok = window.confirm(
        'Tienes cambios de permisos o configuración sin guardar en este perfil. ¿Deseas descartarlos y cambiar de rol?'
      )
      if (!ok) return
    }
    setSelectedRoleId(roleId)
    const role = roles.find((r) => r.id === roleId)
    populatePermsMap(role)
    setCurrentLandingPage(role?.landing_page || '/')
    setCurrentRoleName(role?.nombre || '')
    setCurrentRoleDesc(role?.descripcion || '')
    setIsDirty(false)
    setEditingMeta(false)
    setFeedback(null)
  }

  // Alternar checkbox individual
  const togglePermission = (modCode: string, actCode: string) => {
    const activeRole = roles.find((r) => r.id === selectedRoleId)
    if (activeRole?.codigo === 'admin') return // Admin siempre tiene acceso total

    setIsDirty(true)
    setCurrentPerms((prev) => {
      const modPerms = { ...prev[modCode] }
      const nextVal = !modPerms[actCode]
      modPerms[actCode] = nextVal

      // Si activa una acción de escritura/edición, activar también 'ver' automáticamente
      if (nextVal && actCode !== 'ver') {
        modPerms['ver'] = true
      }
      // Si desactiva 'ver', desactivar todas las demás acciones de ese módulo
      if (!nextVal && actCode === 'ver') {
        Object.keys(modPerms).forEach((k) => {
          modPerms[k] = false
        })
      }

      return {
        ...prev,
        [modCode]: modPerms,
      }
    })
  }

  // Alternar todas las acciones de un módulo
  const toggleAllModule = (mod: ModuleDefinition) => {
    const activeRole = roles.find((r) => r.id === selectedRoleId)
    if (activeRole?.codigo === 'admin') return

    const modPerms = currentPerms[mod.code] || {}
    const allChecked = mod.actions.every((a) => modPerms[a.code])

    setIsDirty(true)
    setCurrentPerms((prev) => {
      const nextModPerms: Record<string, boolean> = {}
      mod.actions.forEach((a) => {
        nextModPerms[a.code] = !allChecked
      })
      return {
        ...prev,
        [mod.code]: nextModPerms,
      }
    })
  }

  // Guardar cambios de configuración y permisos
  const handleSavePermissions = async () => {
    if (!selectedRoleId) return
    setSaving(true)
    setFeedback(null)

    try {
      const activeRole = roles.find((r) => r.id === selectedRoleId)

      // Transformar el mapa en array de permisos planos
      const flatPerms: { modulo_codigo: string; accion: string; permitido: boolean }[] = []
      Object.entries(currentPerms).forEach(([modCode, acts]) => {
        Object.entries(acts).forEach(([actCode, allowed]) => {
          if (allowed) {
            flatPerms.push({
              modulo_codigo: modCode,
              accion: actCode,
              permitido: true,
            })
          }
        })
      })

      const headers = await getHeaders(true)
      const res = await fetch(`/api/admin/roles/${selectedRoleId}`, {
        method: 'PATCH',
        headers,
        body: JSON.stringify({
          nombre: !activeRole?.es_sistema && currentRoleName.trim() ? currentRoleName.trim() : undefined,
          descripcion: currentRoleDesc.trim() || null,
          landing_page: currentLandingPage,
          permisos: activeRole?.codigo === 'admin' ? undefined : flatPerms,
        }),
      })

      const data = await res.json()

      if (!res.ok) {
        throw new Error(data.error || 'Error al guardar configuración.')
      }

      setFeedback({
        type: 'success',
        message: `Configuración y matriz de permisos de "${currentRoleName || activeRole?.nombre}" guardadas con éxito.`,
      })
      setIsDirty(false)
      setEditingMeta(false)
      await loadRoles(selectedRoleId)
    } catch (err: any) {
      setFeedback({ type: 'error', message: err.message })
    } finally {
      setSaving(false)
    }
  }

  // Crear nuevo rol
  const handleCreateRole = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!newRoleName.trim()) return
    setSaving(true)
    setFeedback(null)

    try {
      // Copiar permisos de rol base si se seleccionó
      let initialPerms: any[] = []
      if (copyFromRoleId) {
        const sourceRole = roles.find((r) => r.id === copyFromRoleId)
        if (sourceRole?.rol_permisos) {
          initialPerms = sourceRole.rol_permisos.filter((p) => p.permitido)
        }
      }

      const headers = await getHeaders(true)
      const res = await fetch('/api/admin/roles', {
        method: 'POST',
        headers,
        body: JSON.stringify({
          nombre: newRoleName.trim(),
          descripcion: newRoleDesc.trim(),
          landing_page: newRoleLandingPage,
          permisos: initialPerms,
        }),
      })

      const data = await res.json()

      if (!res.ok) {
        throw new Error(data.error || 'Error al crear el rol.')
      }

      setFeedback({
        type: 'success',
        message: `Perfil ${newRoleName} creado exitosamente.`,
      })
      setShowCreateModal(false)
      setNewRoleName('')
      setNewRoleDesc('')
      setNewRoleLandingPage('/')
      setCopyFromRoleId('')
      await loadRoles(data.role.id)
    } catch (err: any) {
      setFeedback({ type: 'error', message: err.message })
    } finally {
      setSaving(false)
    }
  }

  // Eliminar rol personalizado
  const handleDeleteRole = async () => {
    if (!selectedRoleId) return
    setSaving(true)
    setFeedback(null)

    try {
      const headers = await getHeaders(false)
      const res = await fetch(`/api/admin/roles/${selectedRoleId}`, {
        method: 'DELETE',
        headers,
      })

      const data = await res.json()

      if (!res.ok) {
        throw new Error(data.error || 'Error al eliminar el rol.')
      }

      setFeedback({
        type: 'success',
        message: 'Rol personalizado eliminado correctamente.',
      })
      setShowDeleteModal(false)
      setSelectedRoleId(null)
      setIsDirty(false)
      await loadRoles()
    } catch (err: any) {
      setFeedback({ type: 'error', message: err.message })
    } finally {
      setSaving(false)
    }
  }

  const activeRole = roles.find((r) => r.id === selectedRoleId)

  return (
    <div className="space-y-6">
      {/* Selector de Roles en Tarjetas */}
      <div>
        <div className="flex items-center justify-between mb-3">
          <h2 className="text-xs font-bold uppercase tracking-wider text-[var(--secondary)] flex items-center gap-1.5">
            <Layers size={14} />
            Perfiles de Acceso Disponibles ({roles.length})
          </h2>
          <button
            onClick={() => setShowCreateModal(true)}
            className="px-3 py-1.5 bg-blue-600 hover:bg-blue-700 text-white rounded-xl text-xs font-bold transition-all shadow flex items-center gap-1.5 glow-primary"
          >
            <Plus size={14} />
            <span>Crear Nuevo Perfil</span>
          </button>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
          {roles.map((role) => {
            const isSelected = role.id === selectedRoleId
            const userCount = role.usuarios_count ?? 0
            return (
              <button
                key={role.id}
                onClick={() => handleSelectRole(role.id)}
                className={`p-4 rounded-2xl border text-left transition-all relative flex flex-col justify-between ${
                  isSelected
                    ? 'bg-blue-600/10 border-blue-600 dark:border-blue-500 shadow-sm ring-2 ring-blue-500/20'
                    : 'bg-[var(--card)] border-[var(--border)] hover:border-slate-300 dark:hover:border-slate-700'
                }`}
              >
                <div>
                  <div className="flex items-center justify-between mb-1 gap-1">
                    <span className="font-bold text-xs text-[var(--foreground)] truncate">{role.nombre}</span>
                    {role.es_sistema ? (
                      <span className="px-1.5 py-0.5 rounded text-[9px] font-bold bg-slate-100 dark:bg-slate-800 text-slate-500 flex items-center gap-0.5 shrink-0">
                        <Lock size={9} /> Sistema
                      </span>
                    ) : (
                      <span className="px-1.5 py-0.5 rounded text-[9px] font-bold bg-emerald-100 dark:bg-emerald-950/40 text-emerald-600 shrink-0">
                        Personalizado
                      </span>
                    )}
                  </div>
                  <p className="text-[10px] text-[var(--secondary)] line-clamp-2 leading-relaxed">
                    {role.descripcion || 'Sin descripción detallada.'}
                  </p>
                </div>

                <div className="mt-3 pt-2 border-t border-[var(--border)] flex items-center justify-between text-[10px]">
                  <span className="text-blue-600 font-bold">
                    {isSelected ? '✓ Seleccionado' : 'Hacer clic para editar'}
                  </span>
                  <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-slate-100 dark:bg-slate-800 text-[var(--secondary)] font-semibold">
                    <Users size={10} />
                    <span>{userCount}</span>
                  </span>
                </div>
              </button>
            )
          })}
        </div>
      </div>

      {/* Alerta de Feedback */}
      {feedback && (
        <div
          className={`p-4 rounded-xl text-xs font-semibold flex items-center justify-between gap-3 border ${
            feedback.type === 'success'
              ? 'bg-emerald-50 text-emerald-800 border-emerald-200 dark:bg-emerald-950/30 dark:text-emerald-300 dark:border-emerald-800'
              : 'bg-red-50 text-red-800 border-red-200 dark:bg-red-950/30 dark:text-red-300 dark:border-red-800'
          }`}
        >
          <div className="flex items-center gap-2">
            {feedback.type === 'success' ? <CheckCircle2 size={16} /> : <AlertCircle size={16} />}
            <span>{feedback.message}</span>
          </div>
          <button onClick={() => setFeedback(null)} className="text-slate-400 hover:text-slate-600">
            <XCircle size={16} />
          </button>
        </div>
      )}

      {/* Matriz de Permisos del Rol Seleccionado */}
      {activeRole && (
        <div className="bg-[var(--card)] border border-[var(--border)] rounded-2xl p-6 shadow-sm space-y-6">
          <div className="flex flex-col sm:flex-row sm:items-start justify-between gap-4 border-b border-[var(--border)] pb-4">
            <div className="space-y-2 flex-1">
              <div className="flex items-center gap-2 flex-wrap">
                <ShieldCheck size={20} className="text-blue-600 shrink-0" />
                <h3 className="text-sm font-extrabold text-[var(--foreground)]">
                  Matriz de Permisos: {currentRoleName || activeRole.nombre}
                </h3>
                <button
                  type="button"
                  onClick={() => setEditingMeta(!editingMeta)}
                  className="inline-flex items-center gap-1 px-2 py-0.5 rounded-lg text-[10px] font-bold text-blue-600 hover:bg-blue-50 dark:hover:bg-blue-950/40 border border-blue-200 dark:border-blue-800/60 transition-colors"
                  title="Editar nombre o descripción del perfil"
                >
                  <Edit3 size={11} />
                  <span>{editingMeta ? 'Ocultar edición' : 'Editar nombre / descripción'}</span>
                </button>
                {isDirty && (
                  <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-[10px] font-bold bg-amber-100 text-amber-800 dark:bg-amber-950/50 dark:text-amber-300 border border-amber-300 dark:border-amber-800 animate-pulse">
                    ● Cambios sin guardar
                  </span>
                )}
              </div>

              {editingMeta ? (
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 pt-1 max-w-2xl">
                  <div>
                    <label className="block text-[10px] font-bold text-slate-500 uppercase mb-1">
                      Nombre del Rol {activeRole.es_sistema && '(Rol de Sistema Fijo)'}
                    </label>
                    <input
                      type="text"
                      disabled={activeRole.es_sistema}
                      value={currentRoleName}
                      onChange={(e) => {
                        setCurrentRoleName(e.target.value)
                        setIsDirty(true)
                      }}
                      className="w-full px-3 py-1.5 text-xs border border-[var(--border)] rounded-xl bg-slate-50 dark:bg-slate-800 focus:outline-none focus:ring-2 focus:ring-blue-500/20 disabled:opacity-60"
                    />
                  </div>
                  <div>
                    <label className="block text-[10px] font-bold text-slate-500 uppercase mb-1">
                      Descripción Operativa
                    </label>
                    <input
                      type="text"
                      placeholder="Describe qué personal utiliza este perfil..."
                      value={currentRoleDesc}
                      onChange={(e) => {
                        setCurrentRoleDesc(e.target.value)
                        setIsDirty(true)
                      }}
                      className="w-full px-3 py-1.5 text-xs border border-[var(--border)] rounded-xl bg-slate-50 dark:bg-slate-800 focus:outline-none focus:ring-2 focus:ring-blue-500/20"
                    />
                  </div>
                </div>
              ) : (
                <p className="text-xs text-[var(--secondary)]">
                  {activeRole.codigo === 'admin'
                    ? 'El Administrador General posee permiso total e irrevocable sobre todas las acciones y módulos del CRM.'
                    : currentRoleDesc || 'Marca o desmarca las acciones que los usuarios con este rol podrán ejecutar en cada módulo del sistema.'}
                </p>
              )}

              {/* Lista de usuarios asignados a este rol */}
              {activeRole.usuarios_asignados && activeRole.usuarios_asignados.length > 0 && (
                <div className="flex items-center gap-1.5 flex-wrap pt-0.5">
                  <span className="text-[10px] font-bold text-[var(--secondary)] uppercase flex items-center gap-1">
                    <Users size={11} className="text-blue-600" />
                    Personal con este perfil ({activeRole.usuarios_asignados.length}):
                  </span>
                  {activeRole.usuarios_asignados.map((u) => (
                    <span
                      key={u.id}
                      className="px-2 py-0.5 rounded-md text-[10px] font-semibold bg-slate-100 dark:bg-slate-800 text-[var(--foreground)] border border-[var(--border)]"
                    >
                      {u.nombre_completo} {u.username ? `(@${u.username})` : ''}
                    </span>
                  ))}
                </div>
              )}
            </div>

            <div className="flex items-center gap-2 shrink-0">
              {!activeRole.es_sistema && (
                <button
                  onClick={() => setShowDeleteModal(true)}
                  className="px-3 py-2 border border-red-200 dark:border-red-900/50 text-red-600 hover:bg-red-50 dark:hover:bg-red-950/20 rounded-xl text-xs font-bold transition-all flex items-center gap-1.5"
                >
                  <Trash2 size={14} />
                  <span>Eliminar Rol</span>
                </button>
              )}

              <button
                onClick={handleSavePermissions}
                disabled={saving}
                className="px-4 py-2 bg-blue-600 hover:bg-blue-700 text-white rounded-xl text-xs font-bold transition-all shadow flex items-center gap-2 glow-primary disabled:opacity-50"
              >
                {saving ? <Loader2 size={15} className="animate-spin" /> : <Check size={15} />}
                <span>Guardar Configuración</span>
              </button>
            </div>
          </div>

          {/* Selector de Página de Inicio (Landing Page) */}
          <div className="p-4 rounded-2xl bg-blue-50/50 dark:bg-blue-950/20 border border-blue-100 dark:border-blue-900/40 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
            <div className="flex items-start gap-3">
              <div className="p-2.5 rounded-xl bg-blue-600/10 text-blue-600 shrink-0 mt-0.5">
                <Compass size={20} />
              </div>
              <div>
                <h4 className="text-xs font-extrabold text-[var(--foreground)] flex items-center gap-2">
                  <span>Página de Inicio Predeterminada</span>
                  <span className="text-[10px] font-semibold px-2 py-0.5 rounded-full bg-blue-100 dark:bg-blue-900/50 text-blue-700 dark:text-blue-300">
                    Landing Page
                  </span>
                </h4>
                <p className="text-[11px] text-[var(--secondary)] mt-0.5 leading-relaxed">
                  Módulo al que se redirige automáticamente este perfil al iniciar sesión o ingresar a la raíz del CRM.
                </p>
              </div>
            </div>
            <div className="sm:w-72 shrink-0">
              <select
                value={currentLandingPage}
                onChange={(e) => {
                  setCurrentLandingPage(e.target.value)
                  setIsDirty(true)
                }}
                className="w-full px-3 py-2 text-xs border border-[var(--border)] rounded-xl bg-[var(--card)] font-medium text-[var(--foreground)] focus:outline-none focus:ring-2 focus:ring-blue-500/20 shadow-sm"
              >
                {LANDING_PAGE_OPTIONS.map((opt) => (
                  <option key={opt.route} value={opt.route}>
                    {opt.label} ({opt.route})
                  </option>
                ))}
              </select>
            </div>
          </div>

          {/* Cuadrícula de Módulos */}
          <div className="space-y-4">
            {SYSTEM_MODULES.map((mod) => {
              const Icon = ICON_MAP[mod.icon] || LayoutDashboard
              const modPerms = currentPerms[mod.code] || {}
              const allChecked = mod.actions.every((a) => modPerms[a.code])

              return (
                <div
                  key={mod.code}
                  className="border border-[var(--border)] rounded-2xl p-4 bg-slate-50/50 dark:bg-slate-800/30 space-y-3"
                >
                  {/* Encabezado del Módulo */}
                  <div className="flex items-center justify-between">
                    <div className="flex items-center gap-3">
                      <div className="p-2 rounded-xl bg-blue-600/10 text-blue-600">
                        <Icon size={18} />
                      </div>
                      <div>
                        <h4 className="text-xs font-extrabold text-[var(--foreground)]">{mod.name}</h4>
                        <p className="text-[11px] text-[var(--secondary)]">{mod.description}</p>
                      </div>
                    </div>

                    {activeRole.codigo !== 'admin' && (
                      <button
                        type="button"
                        onClick={() => toggleAllModule(mod)}
                        className="text-[11px] font-bold text-blue-600 hover:underline"
                      >
                        {allChecked ? 'Desmarcar todo' : 'Seleccionar todo'}
                      </button>
                    )}
                  </div>

                  {/* Checkboxes de Acciones Granulares */}
                  <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-2.5 pt-2 border-t border-[var(--border)]">
                    {mod.actions.map((act) => {
                      const isAllowed = modPerms[act.code] || activeRole.codigo === 'admin'
                      return (
                        <label
                          key={act.code}
                          className={`flex items-start gap-2.5 p-2.5 rounded-xl border transition-all cursor-pointer select-none ${
                            isAllowed
                              ? 'bg-blue-50/60 dark:bg-blue-950/30 border-blue-200 dark:border-blue-800/50'
                              : 'bg-[var(--card)] border-[var(--border)] opacity-70 hover:opacity-100'
                          } ${activeRole.codigo === 'admin' ? 'cursor-not-allowed' : ''}`}
                        >
                          <input
                            type="checkbox"
                            checked={isAllowed}
                            disabled={activeRole.codigo === 'admin'}
                            onChange={() => togglePermission(mod.code, act.code)}
                            className="mt-0.5 rounded text-blue-600 focus:ring-blue-500 border-slate-300"
                          />
                          <div>
                            <p className="text-xs font-bold leading-tight text-[var(--foreground)]">
                              {act.label}
                            </p>
                            {act.description && (
                              <p className="text-[10px] text-[var(--secondary)] mt-0.5 leading-snug">
                                {act.description}
                              </p>
                            )}
                          </div>
                        </label>
                      )
                    })}
                  </div>
                </div>
              )
            })}
          </div>
        </div>
      )}

      {/* Modal: Crear Rol */}
      {showCreateModal && (
        <div className="fixed inset-0 bg-slate-900/60 backdrop-blur-sm flex items-center justify-center p-4 z-50 animate-fade-in">
          <div className="bg-[var(--card)] border border-[var(--border)] w-full max-w-md p-6 rounded-2xl shadow-xl space-y-4 relative">
            <div className="flex items-center justify-between border-b border-[var(--border)] pb-3">
              <h2 className="text-sm font-bold flex items-center gap-2 text-[var(--foreground)]">
                <Plus className="text-blue-600" size={18} />
                Crear Nuevo Perfil / Rol
              </h2>
              <button onClick={() => setShowCreateModal(false)} className="text-slate-400 hover:text-slate-600">
                <XCircle size={18} />
              </button>
            </div>

            <form onSubmit={handleCreateRole} className="space-y-4">
              <div>
                <label className="block text-xs font-bold text-slate-500 uppercase mb-1">
                  Nombre del Rol
                </label>
                <input
                  type="text"
                  required
                  placeholder="Ej: Enfermero / Coordinador Clínico"
                  value={newRoleName}
                  onChange={(e) => setNewRoleName(e.target.value)}
                  className="w-full px-3.5 py-2.5 text-xs border border-[var(--border)] rounded-xl bg-slate-50 dark:bg-slate-800 focus:outline-none focus:ring-2 focus:ring-blue-500/20"
                />
              </div>

              <div>
                <label className="block text-xs font-bold text-slate-500 uppercase mb-1">
                  Descripción (Opcional)
                </label>
                <textarea
                  rows={2}
                  placeholder="Describe las responsabilidades y nivel de acceso..."
                  value={newRoleDesc}
                  onChange={(e) => setNewRoleDesc(e.target.value)}
                  className="w-full px-3.5 py-2.5 text-xs border border-[var(--border)] rounded-xl bg-slate-50 dark:bg-slate-800 focus:outline-none focus:ring-2 focus:ring-blue-500/20 resize-none"
                />
              </div>

              <div>
                <label className="block text-xs font-bold text-slate-500 uppercase mb-1">
                  Copiar Permisos Iniciales de:
                </label>
                <select
                  value={copyFromRoleId}
                  onChange={(e) => setCopyFromRoleId(e.target.value)}
                  className="w-full px-3.5 py-2.5 text-xs border border-[var(--border)] rounded-xl bg-slate-50 dark:bg-slate-800 focus:outline-none focus:ring-2 focus:ring-blue-500/20"
                >
                  <option value="">Comenzar con permisos en blanco</option>
                  {roles.map((r) => (
                    <option key={r.id} value={r.id}>
                      Copiar de {r.nombre}
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <label className="block text-xs font-bold text-slate-500 uppercase mb-1">
                  Página de Inicio Inicial:
                </label>
                <select
                  value={newRoleLandingPage}
                  onChange={(e) => setNewRoleLandingPage(e.target.value)}
                  className="w-full px-3.5 py-2.5 text-xs border border-[var(--border)] rounded-xl bg-slate-50 dark:bg-slate-800 focus:outline-none focus:ring-2 focus:ring-blue-500/20"
                >
                  {LANDING_PAGE_OPTIONS.map((opt) => (
                    <option key={opt.route} value={opt.route}>
                      {opt.label} ({opt.route})
                    </option>
                  ))}
                </select>
              </div>

              <div className="flex gap-2 justify-end pt-2 border-t border-[var(--border)]">
                <button
                  type="button"
                  onClick={() => setShowCreateModal(false)}
                  className="px-4 py-2 border border-[var(--border)] rounded-xl text-slate-500 hover:bg-slate-50 text-xs font-bold transition-all"
                  disabled={saving}
                >
                  Cancelar
                </button>
                <button
                  type="submit"
                  disabled={saving}
                  className="px-4 py-2 bg-blue-600 hover:bg-blue-700 text-white rounded-xl text-xs font-bold transition-all flex items-center gap-2 glow-primary disabled:opacity-50"
                >
                  {saving ? <Loader2 size={15} className="animate-spin" /> : <Plus size={15} />}
                  <span>Crear Rol</span>
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Modal: Confirmar Eliminación de Rol */}
      {showDeleteModal && activeRole && (
        <div className="fixed inset-0 bg-slate-900/60 backdrop-blur-sm flex items-center justify-center p-4 z-50 animate-fade-in">
          <div className="bg-[var(--card)] border border-[var(--border)] w-full max-w-md p-6 rounded-2xl shadow-xl space-y-4">
            <h2 className="text-sm font-bold text-red-600 flex items-center gap-2">
              <Trash2 size={18} />
              ¿Eliminar rol &quot;{activeRole.nombre}&quot;?
            </h2>

            <p className="text-xs text-[var(--secondary)] leading-relaxed">
              Esta acción eliminará de forma permanente el perfil y toda su configuración de permisos.
            </p>

            {activeRole.usuarios_asignados && activeRole.usuarios_asignados.length > 0 && (
              <div className="p-3 rounded-xl bg-amber-50 dark:bg-amber-950/30 border border-amber-200 dark:border-amber-800 text-xs text-amber-800 dark:text-amber-300 space-y-1">
                <p className="font-bold">
                  Atención: Hay {activeRole.usuarios_asignados.length} usuario(s) con este rol asignado:
                </p>
                <p className="text-[11px]">
                  {activeRole.usuarios_asignados.map((u) => u.nombre_completo).join(', ')}. Debes reasignarlos a otro
                  rol en Usuarios &amp; Accesos antes de poder eliminar este perfil.
                </p>
              </div>
            )}

            <div className="flex gap-2 justify-end pt-2">
              <button
                type="button"
                onClick={() => setShowDeleteModal(false)}
                className="px-4 py-2 border border-[var(--border)] rounded-xl text-slate-500 hover:bg-slate-50 text-xs font-bold transition-all"
                disabled={saving}
              >
                Cancelar
              </button>
              <button
                type="button"
                onClick={handleDeleteRole}
                disabled={saving || Boolean(activeRole.usuarios_count && activeRole.usuarios_count > 0)}
                className="px-4 py-2 bg-red-600 hover:bg-red-700 text-white rounded-xl text-xs font-bold transition-all flex items-center gap-2 disabled:opacity-50"
              >
                {saving ? <Loader2 size={15} className="animate-spin" /> : <Trash2 size={15} />}
                <span>Eliminar Rol</span>
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
