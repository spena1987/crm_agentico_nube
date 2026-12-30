'use client'

import React, { useState, useEffect, useRef } from 'react'
import {
  Users,
  Plus,
  Trash2,
  Edit2,
  Save,
  Loader2,
  AlertCircle,
  CheckCircle2,
  Stethoscope,
  Scissors,
  Syringe,
  Phone,
  Hash,
  UserCheck,
  RefreshCw,
  Upload,
  FileSignature,
  Building2,
  Sparkles,
  Search,
  Filter,
  X
} from 'lucide-react'
import { apiFetch, BACKEND_URL, getAuthHeaders } from '@/lib/api'

interface CandidatoLimpieza {
  id: string
  nombre_apellido: string
  rol: string
  matricula?: string | null
  especialidad?: string | null
  geclisa_pre_id?: number | null
  tiene_firma?: boolean
  posible_duplicado?: boolean
}

interface ResumenLimpieza {
  total_evaluados: number
  usados_count: number
  excluidos_instrumentador_count: number
  candidatos_deshabilitar: CandidatoLimpieza[]
}

const normalizarTexto = (s?: string | null) =>
  (s || '')
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .toLowerCase()
    .trim()

interface Prestador {
  id?: string
  matricula: string
  nombre_apellido: string
  rol: 'Instrumentador' | 'Anestesista' | 'Cirujano' | 'Otro'
  geclisa_pre_id?: number | null
  especialidad?: string | null
  firma_url?: string | null
  telefono?: string
  email?: string
  activo: boolean
  usuario_perfil_id?: string | null
  geclisa_username?: string | null
  id_refeps?: string | null
  sexo?: 'M' | 'F' | string | null
  esp_id_default?: number | null
  permite_emision_delegada?: boolean
}

interface UsuarioCrmOption {
  id: string
  nombre_completo?: string | null
  username?: string | null
  email?: string | null
}

interface PrestadorGeclisa {
  pre_id: number
  nombre: string
  matricula: string | null
  especialidad: string | null
}

export default function PrestadoresSettingsCard() {
  const [prestadores, setPrestadores] = useState<Prestador[]>([])
  const [cargando, setCargando] = useState(true)
  const [guardando, setGuardando] = useState(false)
  const [sincronizandoGeclisa, setSincronizandoGeclisa] = useState(false)
  const [subiendoFirmaId, setSubiendoFirmaId] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [mensajeExito, setMensajeExito] = useState<string | null>(null)

  const [filtroRol, setFiltroRol] = useState<string>('todos')
  const [busquedaTexto, setBusquedaTexto] = useState<string>('')
  const [filtroEstado, setFiltroEstado] = useState<'todos' | 'activos' | 'deshabilitados'>('todos')
  const [togglingId, setTogglingId] = useState<string | null>(null)
  const [cargandoLimpieza, setCargandoLimpieza] = useState(false)
  const [ejecutandoLimpieza, setEjecutandoLimpieza] = useState(false)
  const [modalLimpiezaAbierto, setModalLimpiezaAbierto] = useState(false)
  const [resumenLimpieza, setResumenLimpieza] = useState<ResumenLimpieza | null>(null)
  const [seleccionadosLimpieza, setSeleccionadosLimpieza] = useState<Set<string>>(new Set())
  const [prestadorEnEdicion, setPrestadorEnEdicion] = useState<Prestador | null>(null)
  const [mostrandoFormulario, setMostrandoFormulario] = useState(false)
  const [usuariosCrm, setUsuariosCrm] = useState<UsuarioCrmOption[]>([])

  // Búsqueda en catálogo en vivo de Geclisa para autocompletar
  const [busquedaGeclisa, setBusquedaGeclisa] = useState('')
  const [resultadosGeclisa, setResultadosGeclisa] = useState<PrestadorGeclisa[]>([])
  const [buscandoGeclisa, setBuscandoGeclisa] = useState(false)
  const [mostrarDropdownGeclisa, setMostrarDropdownGeclisa] = useState(false)

  const fileInputRef = useRef<HTMLInputElement>(null)
  const [archivoFirmaSeleccionado, setArchivoFirmaSeleccionado] = useState<File | null>(null)
  const [previewFirmaLocal, setPreviewFirmaLocal] = useState<string | null>(null)

  const fetchPrestadores = async () => {
    try {
      setCargando(true)
      setError(null)
      const res = await apiFetch('/api/prestadores')
      const data = await res.json()
      if (data.success && data.prestadores) {
        setPrestadores(data.prestadores)
      }
    } catch (err: any) {
      console.error('Error cargando prestadores:', err)
      setError('No se pudo conectar con el servidor para cargar los prestadores.')
    } finally {
      setCargando(false)
    }
  }

  useEffect(() => {
    fetchPrestadores()
    ;(async () => {
      try {
        const headers = await getAuthHeaders()
        const res = await fetch('/api/admin/users', { headers })
        if (res.ok) {
          const data = await res.json()
          const rows = Array.isArray(data.users) ? data.users : []
          setUsuariosCrm(rows)
        }
      } catch {}
    })()
  }, [])

  // Buscar en Geclisa en vivo
  const handleBuscarGeclisa = async (query: string) => {
    setBusquedaGeclisa(query)
    const qClean = query.trim()
    if (!qClean) {
      setResultadosGeclisa([])
      setMostrarDropdownGeclisa(false)
      return
    }

    try {
      setBuscandoGeclisa(true)
      const res = await fetch(`${BACKEND_URL}/api/geclisa/prestadores?query=${encodeURIComponent(qClean)}`)
      const data = await res.json()
      if (res.ok && data.success) {
        setResultadosGeclisa(data.prestadores || [])
        setMostrarDropdownGeclisa(true)
      }
    } catch (err) {
      console.error('Error buscando prestadores en Geclisa:', err)
    } finally {
      setBuscandoGeclisa(false)
    }
  }

  const handleSeleccionarPrestadorGeclisa = (g: PrestadorGeclisa) => {
    if (!prestadorEnEdicion) return
    const espNorm = (g.especialidad || '').toUpperCase()
    const rolDetectado =
      espNorm.includes('ANEST') ? 'Anestesista' :
      espNorm.includes('INSTRUM') ? 'Instrumentador' : 'Cirujano'

    setPrestadorEnEdicion({
      ...prestadorEnEdicion,
      nombre_apellido: g.nombre,
      matricula: g.matricula || '',
      geclisa_pre_id: g.pre_id,
      rol: rolDetectado,
      especialidad: espNorm.includes('MEDICO') || espNorm.includes('OFTALMO') ? 'Médico Oftalmólogo' : (g.especialidad || 'Médico Oftalmólogo')
    })
    setBusquedaGeclisa('')
    setMostrarDropdownGeclisa(false)
  }

  // Sincronización masiva desde Geclisa
  const handleSincronizarGeclisa = async () => {
    try {
      setSincronizandoGeclisa(true)
      setError(null)
      const res = await apiFetch('/api/prestadores/sincronizar-geclisa', {
        method: 'POST'
      })
      const data = await res.json()
      if (res.ok && data.success) {
        setMensajeExito(`✔ ${data.mensaje || 'Sincronización completada con éxito.'}`)
        await fetchPrestadores()
        setTimeout(() => setMensajeExito(null), 4000)
      } else {
        throw new Error(data.error || data.detail || 'Error en la sincronización.')
      }
    } catch (err: any) {
      setError(err.message || 'Error al sincronizar con Geclisa.')
    } finally {
      setSincronizandoGeclisa(false)
    }
  }

  // Guardar datos básicos del prestador
  const handleGuardarPrestador = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!prestadorEnEdicion?.nombre_apellido.trim()) {
      setError('El nombre y apellido del prestador es obligatorio.')
      return
    }

    try {
      setGuardando(true)
      setError(null)
      const esEdicion = !!prestadorEnEdicion.id
      const path = esEdicion
        ? `/api/prestadores/${prestadorEnEdicion.id}`
        : `/api/prestadores`
      const method = esEdicion ? 'PUT' : 'POST'

      const res = await apiFetch(path, {
        method,
        body: JSON.stringify(prestadorEnEdicion)
      })

      const data = await res.json()
      if (res.ok && data.success) {
        const prestadorGuardado = data.prestador

        // Si hay archivo de firma seleccionado en el formulario, subirlo ahora
        if (archivoFirmaSeleccionado && prestadorGuardado?.id) {
          await subirFirmaParaPrestador(prestadorGuardado.id, archivoFirmaSeleccionado)
        }

        if (esEdicion) {
          setPrestadores((prev) => prev.map((p) => (p.id === prestadorGuardado.id ? { ...prestadorGuardado, firma_url: previewFirmaLocal || prestadorGuardado.firma_url } : p)))
          setMensajeExito('✔ Prestador actualizado con éxito.')
        } else {
          setPrestadores((prev) => [...prev, { ...prestadorGuardado, firma_url: previewFirmaLocal || prestadorGuardado.firma_url }])
          setMensajeExito('✔ Nuevo prestador registrado.')
        }
        setMostrandoFormulario(false)
        setPrestadorEnEdicion(null)
        setArchivoFirmaSeleccionado(null)
        setPreviewFirmaLocal(null)
        fetchPrestadores()
        setTimeout(() => setMensajeExito(null), 3000)
      } else {
        throw new Error(data.detail || 'Error al guardar prestador')
      }
    } catch (err: any) {
      setError(err.message || 'Error al guardar prestador')
    } finally {
      setGuardando(false)
    }
  }

  // Subir imagen de firma con procesamiento de fondo transparente
  const subirFirmaParaPrestador = async (prestadorId: string, file: File) => {
    const formData = new FormData()
    formData.append('file', file)

    const res = await fetch(`${BACKEND_URL}/api/prestadores/${prestadorId}/firma`, {
      method: 'POST',
      body: formData
    })
    const data = await res.json()
    if (!res.ok || !data.success) {
      throw new Error(data.detail || 'Error al procesar y subir la firma.')
    }
    return data
  }

  // Carga directa de firma desde tarjeta de prestador
  const handleCargaFirmaDirecta = async (prestadorId: string, e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0]
    if (!file) return

    try {
      setSubiendoFirmaId(prestadorId)
      setError(null)
      const data = await subirFirmaParaPrestador(prestadorId, file)
      setPrestadores((prev) =>
        prev.map((p) => (p.id === prestadorId ? { ...p, firma_url: data.firma_url } : p))
      )
      setMensajeExito('✔ Firma digitalizada con fondo transparente guardada.')
      setTimeout(() => setMensajeExito(null), 3500)
    } catch (err: any) {
      setError(err.message || 'Error al subir la firma.')
    } finally {
      setSubiendoFirmaId(null)
      e.target.value = ''
    }
  }

  // Eliminar firma de un prestador
  const handleEliminarFirma = async (prestadorId: string) => {
    if (!confirm('¿Desea eliminar la firma digital de este profesional?')) return
    try {
      setError(null)
      const res = await fetch(`${BACKEND_URL}/api/prestadores/${prestadorId}/firma`, {
        method: 'DELETE'
      })
      if (res.ok) {
        setPrestadores((prev) =>
          prev.map((p) => (p.id === prestadorId ? { ...p, firma_url: null } : p))
        )
        if (prestadorEnEdicion?.id === prestadorId) {
          setPrestadorEnEdicion({ ...prestadorEnEdicion, firma_url: null })
        }
        setMensajeExito('✔ Firma eliminada.')
        setTimeout(() => setMensajeExito(null), 3000)
      }
    } catch (err) {
      setError('Error al eliminar la firma.')
    }
  }

  const handleToggleActivo = async (p: Prestador) => {
    if (!p.id) return
    const nuevoEstado = !p.activo
    setTogglingId(p.id)
    setError(null)
    setPrestadores((prev) => prev.map((item) => (item.id === p.id ? { ...item, activo: nuevoEstado } : item)))
    try {
      const res = await apiFetch(`/api/prestadores/${p.id}`, {
        method: 'PUT',
        body: JSON.stringify({ activo: nuevoEstado }),
      })
      const data = await res.json()
      if (!res.ok || !data.success) {
        throw new Error(data.detail || 'No se pudo actualizar el estado del prestador.')
      }
      if (data.prestador) {
        setPrestadores((prev) => prev.map((item) => (item.id === p.id ? data.prestador : item)))
      }
    } catch (err: any) {
      setPrestadores((prev) => prev.map((item) => (item.id === p.id ? { ...item, activo: p.activo } : item)))
      setError(err.message || 'Error al cambiar visibilidad del prestador.')
    } finally {
      setTogglingId(null)
    }
  }

  const handleAbrirLimpieza = async () => {
    try {
      setCargandoLimpieza(true)
      setError(null)
      const res = await apiFetch('/api/prestadores/limpiar-no-usados', {
        method: 'POST',
        body: JSON.stringify({ dry_run: true }),
      })
      const data = await res.json()
      if (!res.ok || !data.success) {
        throw new Error(data.detail || 'No se pudo analizar el uso de prestadores.')
      }
      setResumenLimpieza(data)
      setSeleccionadosLimpieza(new Set((data.candidatos_deshabilitar || []).map((c: CandidatoLimpieza) => c.id)))
      setModalLimpiezaAbierto(true)
    } catch (err: any) {
      setError(err.message || 'Error al previsualizar limpieza de prestadores.')
    } finally {
      setCargandoLimpieza(false)
    }
  }

  const handleConfirmarLimpieza = async () => {
    try {
      setEjecutandoLimpieza(true)
      setError(null)
      const ids = Array.from(seleccionadosLimpieza)
      const res = await apiFetch('/api/prestadores/limpiar-no-usados', {
        method: 'POST',
        body: JSON.stringify({ dry_run: false, ids_a_deshabilitar: ids }),
      })
      const data = await res.json()
      if (!res.ok || !data.success) {
        throw new Error(data.detail || 'No se pudo ejecutar la limpieza.')
      }
      setModalLimpiezaAbierto(false)
      setMensajeExito(`✔ Limpieza completada: ${data.actualizados || 0} prestadores deshabilitados.`)
      await fetchPrestadores()
      setTimeout(() => setMensajeExito(null), 5000)
    } catch (err: any) {
      setError(err.message || 'Error al deshabilitar prestadores.')
    } finally {
      setEjecutandoLimpieza(false)
    }
  }

  const handleEliminarPrestador = async (id?: string) => {
    if (!id) return
    if (!confirm('¿Desea eliminar este prestador?')) return
    try {
      const res = await apiFetch(`/api/prestadores/${id}`, { method: 'DELETE' })
      if (res.ok) {
        setPrestadores((prev) => prev.filter((p) => p.id !== id))
        setMensajeExito('✔ Prestador eliminado.')
        setTimeout(() => setMensajeExito(null), 3000)
      }
    } catch (err) {
      setError('Error al eliminar prestador.')
    }
  }

  const prestadoresFiltrados = prestadores.filter((p) => {
    if (filtroRol !== 'todos' && p.rol !== filtroRol) return false
    if (filtroEstado === 'activos' && !p.activo) return false
    if (filtroEstado === 'deshabilitados' && p.activo) return false
    const q = normalizarTexto(busquedaTexto)
    if (q) {
      const coincide =
        normalizarTexto(p.nombre_apellido).includes(q) ||
        normalizarTexto(p.matricula).includes(q) ||
        normalizarTexto(p.especialidad).includes(q) ||
        (p.geclisa_pre_id != null && String(p.geclisa_pre_id).includes(q))
      if (!coincide) return false
    }
    return true
  })

  return (
    <div className="bg-[var(--card)] p-5 md:p-6 rounded-2xl border border-[var(--border)] space-y-6 shadow-sm">
      {/* Encabezado Principal */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 pb-4 border-b border-[var(--border)]">
        <div className="flex items-center gap-3">
          <div className="p-3 bg-blue-500/10 text-blue-600 rounded-xl border border-blue-500/20">
            <Users size={24} />
          </div>
          <div>
            <h2 className="text-lg font-bold text-[var(--foreground)]">
              Gestión de Prestadores & Firmas Digitales
            </h2>
            <p className="text-xs text-[var(--secondary)]">
              Sincronice cirujanos, anestesistas e instrumentadores con Geclisa y configure sus firmas para indicaciones y quirófano.
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={handleAbrirLimpieza}
            disabled={cargandoLimpieza}
            className="inline-flex items-center justify-center gap-2 px-3.5 py-2.5 bg-amber-500/10 hover:bg-amber-500/20 text-amber-700 dark:text-amber-300 text-xs font-bold rounded-xl border border-amber-500/30 shadow-sm transition-all"
            title="Detectar y deshabilitar prestadores sin uso en expedientes o turnos"
          >
            {cargandoLimpieza ? <Loader2 size={14} className="animate-spin" /> : <Filter size={14} />}
            <span>{cargandoLimpieza ? 'Analizando...' : 'Limpiar no utilizados'}</span>
          </button>

          <button
            type="button"
            onClick={handleSincronizarGeclisa}
            disabled={sincronizandoGeclisa}
            className="inline-flex items-center justify-center gap-2 px-3.5 py-2.5 bg-slate-100 dark:bg-slate-800 hover:bg-slate-200 dark:hover:bg-slate-700 text-[var(--foreground)] text-xs font-bold rounded-xl border border-[var(--border)] shadow-sm transition-all"
            title="Sincronizar catálogo oficial desde Geclisa"
          >
            <RefreshCw size={14} className={sincronizandoGeclisa ? 'animate-spin text-blue-600' : 'text-slate-500'} />
            <span>{sincronizandoGeclisa ? 'Sincronizando...' : 'Sincronizar con Geclisa'}</span>
          </button>

          <button
            type="button"
            onClick={() => {
              setPrestadorEnEdicion({
                matricula: '',
                nombre_apellido: '',
                rol: 'Cirujano',
                especialidad: 'Médico Oftalmólogo',
                telefono: '',
                email: '',
                activo: true
              })
              setArchivoFirmaSeleccionado(null)
              setPreviewFirmaLocal(null)
              setMostrandoFormulario(true)
            }}
            className="inline-flex items-center justify-center gap-2 px-4 py-2.5 bg-blue-600 hover:bg-blue-700 text-white text-xs font-bold rounded-xl shadow-md transition-all"
          >
            <Plus size={16} />
            <span>Nuevo Prestador</span>
          </button>
        </div>
      </div>

      {error && (
        <div className="p-3 rounded-xl bg-red-500/10 border border-red-500/20 text-red-600 dark:text-red-400 text-xs flex items-center gap-2">
          <AlertCircle size={16} className="shrink-0" />
          <span>{error}</span>
        </div>
      )}
      {mensajeExito && (
        <div className="p-3 rounded-xl bg-emerald-500/10 border border-emerald-500/20 text-emerald-600 dark:text-emerald-400 text-xs flex items-center gap-2">
          <CheckCircle2 size={16} className="shrink-0" />
          <span>{mensajeExito}</span>
        </div>
      )}

      {/* Formulario Crear / Editar */}
      {mostrandoFormulario && prestadorEnEdicion && (
        <form onSubmit={handleGuardarPrestador} className="p-4 md:p-5 rounded-2xl bg-slate-50 dark:bg-slate-800/60 border-2 border-blue-500/40 space-y-4 animate-fade-in shadow-md">
          <div className="flex items-center justify-between border-b border-[var(--border)] pb-2">
            <h4 className="text-xs font-bold text-blue-600 uppercase tracking-wider flex items-center gap-1.5">
              <UserCheck size={16} />
              <span>{prestadorEnEdicion.id ? 'Editar Prestador & Firma' : 'Registrar Nuevo Prestador'}</span>
            </h4>
            <button
              type="button"
              onClick={() => {
                setMostrandoFormulario(false)
                setPrestadorEnEdicion(null)
                setArchivoFirmaSeleccionado(null)
                setPreviewFirmaLocal(null)
              }}
              className="text-xs text-slate-400 hover:text-slate-600"
            >
              ✕ Cerrar
            </button>
          </div>

          {/* Buscador inteligente en Geclisa para autocompletar */}
          <div className="p-3 bg-blue-50/50 dark:bg-blue-950/20 rounded-xl border border-blue-200 dark:border-blue-900/50 space-y-2 relative">
            <label className="text-[11px] font-bold text-blue-700 dark:text-blue-300 flex items-center gap-1.5">
              <Sparkles size={13} className="text-blue-600" />
              <span>Vincular con Catálogo Oficial de Geclisa (Opcional)</span>
            </label>
            <div className="relative">
              <Search size={14} className="absolute left-3 top-2.5 text-slate-400" />
              <input
                type="text"
                value={busquedaGeclisa}
                onChange={(e) => handleBuscarGeclisa(e.target.value)}
                placeholder="Escriba apellido o matrícula del médico en Geclisa (Ej: GRAS, HERNAN)..."
                className="w-full pl-9 pr-3 py-2 rounded-xl bg-[var(--card)] border border-[var(--border)] text-xs text-[var(--foreground)] outline-none focus:border-blue-500 font-medium"
              />
              {buscandoGeclisa && (
                <Loader2 size={14} className="animate-spin text-blue-600 absolute right-3 top-2.5" />
              )}
            </div>

            {mostrarDropdownGeclisa && resultadosGeclisa.length > 0 && (
              <div className="absolute left-0 right-0 top-full mt-1 bg-[var(--card)] border border-[var(--border)] rounded-xl shadow-xl z-30 max-h-48 overflow-y-auto divide-y divide-[var(--border)]">
                {resultadosGeclisa.map((g) => (
                  <button
                    key={g.pre_id}
                    type="button"
                    onClick={() => handleSeleccionarPrestadorGeclisa(g)}
                    className="w-full px-3 py-2 text-left hover:bg-blue-50 dark:hover:bg-blue-900/30 text-xs flex items-center justify-between transition-colors"
                  >
                    <div>
                      <p className="font-bold text-[var(--foreground)]">{g.nombre}</p>
                      <p className="text-[10px] text-[var(--secondary)] font-mono">
                        PreId #{g.pre_id} • Matrícula: {g.matricula || 'S/D'} • {g.especialidad || 'Médico'}
                      </p>
                    </div>
                    <span className="text-[10px] px-2 py-0.5 bg-blue-100 dark:bg-blue-900/50 text-blue-700 dark:text-blue-300 font-bold rounded-lg">
                      Seleccionar
                    </span>
                  </button>
                ))}
              </div>
            )}
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-4 gap-3.5">
            <div>
              <label className="text-[11px] font-semibold text-[var(--secondary)]">Nombre y Apellido *</label>
              <input
                type="text"
                value={prestadorEnEdicion.nombre_apellido}
                onChange={(e) => setPrestadorEnEdicion({ ...prestadorEnEdicion, nombre_apellido: e.target.value })}
                placeholder="Ej: GRAS, HERNAN"
                className="w-full mt-1 px-3 py-2 rounded-xl bg-[var(--card)] border border-[var(--border)] text-xs text-[var(--foreground)] font-bold outline-none focus:border-blue-500"
                required
              />
            </div>

            <div>
              <label className="text-[11px] font-semibold text-[var(--secondary)]">Rol Quirúrgico *</label>
              <select
                value={prestadorEnEdicion.rol}
                onChange={(e) => setPrestadorEnEdicion({ ...prestadorEnEdicion, rol: e.target.value as any })}
                className="w-full mt-1 px-3 py-2 rounded-xl bg-[var(--card)] border border-[var(--border)] text-xs font-bold text-blue-600 dark:text-blue-400 outline-none focus:border-blue-500"
              >
                <option value="Cirujano">Cirujano</option>
                <option value="Anestesista">Anestesista</option>
                <option value="Instrumentador">Instrumentador</option>
                <option value="Otro">Otro Prestador</option>
              </select>
            </div>

            <div>
              <label className="text-[11px] font-semibold text-[var(--secondary)]">Matrícula Profesional</label>
              <input
                type="text"
                value={prestadorEnEdicion.matricula}
                onChange={(e) => setPrestadorEnEdicion({ ...prestadorEnEdicion, matricula: e.target.value })}
                placeholder="Ej: 7307"
                className="w-full mt-1 px-3 py-2 rounded-xl bg-[var(--card)] border border-[var(--border)] text-xs font-mono font-bold outline-none focus:border-blue-500"
              />
            </div>

            <div>
              <label className="text-[11px] font-semibold text-[var(--secondary)]">ID Geclisa (preId)</label>
              <input
                type="number"
                value={prestadorEnEdicion.geclisa_pre_id || ''}
                onChange={(e) => setPrestadorEnEdicion({ ...prestadorEnEdicion, geclisa_pre_id: e.target.value ? parseInt(e.target.value) : null })}
                placeholder="Ej: 945"
                className="w-full mt-1 px-3 py-2 rounded-xl bg-[var(--card)] border border-[var(--border)] text-xs font-mono outline-none focus:border-blue-500"
              />
            </div>

            <div>
              <label className="text-[11px] font-semibold text-[var(--secondary)]">Especialidad / Título</label>
              <input
                type="text"
                value={prestadorEnEdicion.especialidad || ''}
                onChange={(e) => setPrestadorEnEdicion({ ...prestadorEnEdicion, especialidad: e.target.value })}
                placeholder="Ej: Médico Oftalmólogo"
                className="w-full mt-1 px-3 py-2 rounded-xl bg-[var(--card)] border border-[var(--border)] text-xs outline-none focus:border-blue-500 font-medium"
              />
            </div>

              <div>
              <label className="text-[11px] font-semibold text-[var(--secondary)]">Teléfono / WhatsApp</label>
              <input
                type="text"
                value={prestadorEnEdicion.telefono || ''}
                onChange={(e) => setPrestadorEnEdicion({ ...prestadorEnEdicion, telefono: e.target.value })}
                placeholder="Ej: +5492615555566"
                className="w-full mt-1 px-3 py-2 rounded-xl bg-[var(--card)] border border-[var(--border)] text-xs font-mono outline-none focus:border-blue-500"
              />
            </div>
          </div>

          {/* Configuración Prescripción Electrónica (Ley 27.553 / Geclisa) */}
          <div className="p-3.5 bg-blue-50/50 dark:bg-blue-950/20 rounded-xl border border-blue-200 dark:border-blue-800/50 space-y-2.5">
            <div className="flex items-center justify-between gap-2">
              <span className="text-xs font-bold text-blue-800 dark:text-blue-300">
                Prescripción Electrónica (Ley 27.553 / Geclisa)
              </span>
              <span className="text-[10px] text-[var(--secondary)]">
                Requerido para firma médica y emisión QBI2/REFEPS
              </span>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3">
              <div>
                <label className="text-[11px] font-semibold text-[var(--secondary)]">Usuario CRM Vinculado</label>
                {usuariosCrm.length > 0 ? (
                  <select
                    value={prestadorEnEdicion.usuario_perfil_id || ''}
                    onChange={(e) =>
                      setPrestadorEnEdicion({
                        ...prestadorEnEdicion,
                        usuario_perfil_id: e.target.value || null,
                      })
                    }
                    className="w-full mt-1 px-3 py-2 rounded-xl bg-[var(--card)] border border-[var(--border)] text-xs outline-none focus:border-blue-500"
                  >
                    <option value="">-- Sin vincular --</option>
                    {usuariosCrm.map((u) => (
                      <option key={u.id} value={u.id}>
                        {u.nombre_completo || u.email || u.id}
                        {u.username ? ` (@${u.username})` : ''}
                      </option>
                    ))}
                  </select>
                ) : (
                  <input
                    type="text"
                    value={prestadorEnEdicion.usuario_perfil_id || ''}
                    onChange={(e) =>
                      setPrestadorEnEdicion({
                        ...prestadorEnEdicion,
                        usuario_perfil_id: e.target.value || null,
                      })
                    }
                    placeholder="UUID de usuario CRM"
                    className="w-full mt-1 px-3 py-2 rounded-xl bg-[var(--card)] border border-[var(--border)] text-xs font-mono outline-none focus:border-blue-500"
                  />
                )}
              </div>

              <div>
                <label className="text-[11px] font-semibold text-[var(--secondary)]">Usuario Geclisa</label>
                <input
                  type="text"
                  value={prestadorEnEdicion.geclisa_username || ''}
                  onChange={(e) =>
                    setPrestadorEnEdicion({ ...prestadorEnEdicion, geclisa_username: e.target.value })
                  }
                  placeholder="Ej: MSABATINI"
                  className="w-full mt-1 px-3 py-2 rounded-xl bg-[var(--card)] border border-[var(--border)] text-xs font-mono uppercase outline-none focus:border-blue-500"
                />
              </div>

              <div>
                <label className="text-[11px] font-semibold text-[var(--secondary)]">ID REFEPS (SISA)</label>
                <input
                  type="text"
                  value={prestadorEnEdicion.id_refeps || ''}
                  onChange={(e) =>
                    setPrestadorEnEdicion({ ...prestadorEnEdicion, id_refeps: e.target.value })
                  }
                  placeholder="Ej: 123456"
                  className="w-full mt-1 px-3 py-2 rounded-xl bg-[var(--card)] border border-[var(--border)] text-xs font-mono outline-none focus:border-blue-500"
                />
              </div>

              <div>
                <label className="text-[11px] font-semibold text-[var(--secondary)]">Sexo Profesional</label>
                <select
                  value={prestadorEnEdicion.sexo || ''}
                  onChange={(e) =>
                    setPrestadorEnEdicion({
                      ...prestadorEnEdicion,
                      sexo: e.target.value ? (e.target.value as 'M' | 'F') : null,
                    })
                  }
                  className="w-full mt-1 px-3 py-2 rounded-xl bg-[var(--card)] border border-[var(--border)] text-xs outline-none focus:border-blue-500"
                >
                  <option value="">Sin especificar</option>
                  <option value="M">Masculino (M)</option>
                  <option value="F">Femenino (F)</option>
                </select>
              </div>

              <div>
                <label className="text-[11px] font-semibold text-[var(--secondary)]">Especialidad ID Geclisa (espId)</label>
                <input
                  type="number"
                  value={prestadorEnEdicion.esp_id_default ?? ''}
                  onChange={(e) =>
                    setPrestadorEnEdicion({
                      ...prestadorEnEdicion,
                      esp_id_default: e.target.value ? parseInt(e.target.value, 10) : null,
                    })
                  }
                  placeholder="37 (Oftalmología)"
                  className="w-full mt-1 px-3 py-2 rounded-xl bg-[var(--card)] border border-[var(--border)] text-xs font-mono outline-none focus:border-blue-500"
                />
              </div>

              <div className="sm:col-span-2 pt-1">
                <label className="flex items-start gap-2.5 p-2.5 rounded-xl bg-[var(--card)] border border-[var(--border)] cursor-pointer hover:border-blue-400">
                  <input
                    type="checkbox"
                    checked={Boolean(prestadorEnEdicion.permite_emision_delegada)}
                    onChange={(e) =>
                      setPrestadorEnEdicion({
                        ...prestadorEnEdicion,
                        permite_emision_delegada: e.target.checked,
                      })
                    }
                    className="mt-0.5 h-4 w-4 rounded border-slate-300 text-blue-600 focus:ring-blue-500"
                  />
                  <span className="text-[11px] leading-snug">
                    <span className="font-semibold text-[var(--foreground)] block">
                      Permite emisión delegada (Camino C + B)
                    </span>
                    <span className="text-[var(--secondary)]">
                      Habilita a coordinadores autorizados a emitir y anular recetas e indicaciones en nombre de este prestador. Desactivarlo cierra de inmediato su sesión delegada en Redis.
                    </span>
                  </span>
                </label>
              </div>
            </div>
          </div>

          {/* Sección de Firma Digitalizada */}
          <div className="p-3.5 bg-slate-100 dark:bg-slate-900/60 rounded-xl border border-[var(--border)] space-y-2.5">
            <div className="flex items-center justify-between">
              <label className="text-xs font-bold text-[var(--foreground)] flex items-center gap-1.5">
                <FileSignature size={15} className="text-blue-600" />
                <span>Firma & Sello Digitalizado (Fondo Transparente)</span>
              </label>
              <span className="text-[10px] text-[var(--secondary)]">
                Se estampa automáticamente en Indicaciones Médicas, Certificados y Quirófano
              </span>
            </div>

            <div className="flex flex-col sm:flex-row items-center gap-4">
              {/* Contenedor de previsualización */}
              <div className="w-48 h-20 rounded-xl border border-dashed border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 flex items-center justify-center p-2 relative shadow-inner overflow-hidden">
                {previewFirmaLocal || prestadorEnEdicion.firma_url ? (
                  <img
                    src={previewFirmaLocal || prestadorEnEdicion.firma_url!}
                    alt="Firma del profesional"
                    className="max-h-full max-w-full object-contain filter drop-shadow-sm"
                  />
                ) : (
                  <span className="text-[11px] text-slate-400 font-medium text-center">
                    Sin firma asignada
                  </span>
                )}
              </div>

              <div className="flex flex-col gap-2">
                <input
                  type="file"
                  accept="image/png,image/jpeg,image/jpg,image/webp"
                  ref={fileInputRef}
                  className="hidden"
                  onChange={(e) => {
                    const file = e.target.files?.[0]
                    if (file) {
                      setArchivoFirmaSeleccionado(file)
                      const objUrl = URL.createObjectURL(file)
                      setPreviewFirmaLocal(objUrl)
                    }
                  }}
                />

                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    onClick={() => fileInputRef.current?.click()}
                    className="px-3 py-1.5 bg-blue-50 hover:bg-blue-100 dark:bg-blue-950/60 dark:hover:bg-blue-900/80 text-blue-700 dark:text-blue-300 rounded-xl text-xs font-bold border border-blue-200 dark:border-blue-900 flex items-center gap-1.5 transition-all shadow-sm"
                  >
                    <Upload size={14} />
                    <span>{prestadorEnEdicion.firma_url || previewFirmaLocal ? 'Cambiar Imagen de Firma' : 'Subir Foto de Sello & Firma'}</span>
                  </button>

                  {(prestadorEnEdicion.firma_url || previewFirmaLocal) && (
                    <button
                      type="button"
                      onClick={() => {
                        setArchivoFirmaSeleccionado(null)
                        setPreviewFirmaLocal(null)
                        if (prestadorEnEdicion.id) {
                          handleEliminarFirma(prestadorEnEdicion.id)
                        } else {
                          setPrestadorEnEdicion({ ...prestadorEnEdicion, firma_url: null })
                        }
                      }}
                      className="px-2.5 py-1.5 text-xs text-red-500 hover:text-red-700 hover:bg-red-50 dark:hover:bg-red-950/40 rounded-xl border border-red-200 dark:border-red-900/40 font-bold transition-all"
                    >
                      Quitar Firma
                    </button>
                  )}
                </div>
                <p className="text-[10px] text-[var(--secondary)]">
                  ⚡ La imagen se procesará automáticamente eliminando el fondo blanco de papel para que quede solo la tinta y el sello.
                </p>
              </div>
            </div>
          </div>

          <div className="flex justify-end gap-2 pt-2 border-t border-[var(--border)]">
            <button
              type="button"
              onClick={() => {
                setMostrandoFormulario(false)
                setPrestadorEnEdicion(null)
                setArchivoFirmaSeleccionado(null)
                setPreviewFirmaLocal(null)
              }}
              className="px-3.5 py-1.5 rounded-xl border border-[var(--border)] text-xs font-bold"
            >
              Cancelar
            </button>
            <button
              type="submit"
              disabled={guardando}
              className="px-5 py-1.5 bg-blue-600 hover:bg-blue-700 text-white rounded-xl text-xs font-bold shadow flex items-center gap-1.5"
            >
              {guardando ? <Loader2 size={14} className="animate-spin" /> : <Save size={14} />}
              <span>Guardar Prestador</span>
            </button>
          </div>
        </form>
      )}

      {/* Buscador y Filtros de Rol / Estado */}
      <div className="space-y-3">
        <div className="flex flex-col sm:flex-row items-stretch sm:items-center gap-2.5">
          <div className="relative flex-1">
            <Search size={14} className="absolute left-3 top-1/2 -translate-y-1/2 text-[var(--secondary)]" />
            <input
              type="text"
              value={busquedaTexto}
              onChange={(e) => setBusquedaTexto(e.target.value)}
              placeholder="Buscar por nombre, matrícula, especialidad o Geclisa ID..."
              className="w-full pl-9 pr-8 py-2 rounded-xl bg-slate-50 dark:bg-slate-800/60 border border-[var(--border)] text-xs text-[var(--foreground)] focus:outline-none focus:border-blue-500"
            />
            {busquedaTexto && (
              <button
                type="button"
                onClick={() => setBusquedaTexto('')}
                className="absolute right-2.5 top-1/2 -translate-y-1/2 text-[var(--secondary)] hover:text-[var(--foreground)]"
                title="Limpiar búsqueda"
              >
                <X size={13} />
              </button>
            )}
          </div>

          <div className="flex items-center gap-1 bg-slate-100 dark:bg-slate-800 p-1 rounded-xl border border-[var(--border)] text-xs font-bold shrink-0">
            {[
              { id: 'todos', label: 'Todos' },
              { id: 'activos', label: 'Activos' },
              { id: 'deshabilitados', label: 'Deshabilitados' },
            ].map((est) => (
              <button
                key={est.id}
                type="button"
                onClick={() => setFiltroEstado(est.id as any)}
                className={`px-2.5 py-1 rounded-lg transition-all ${
                  filtroEstado === est.id
                    ? 'bg-white dark:bg-slate-700 text-blue-600 dark:text-blue-400 shadow-sm'
                    : 'text-[var(--secondary)] hover:text-[var(--foreground)]'
                }`}
              >
                {est.label}
              </button>
            ))}
          </div>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-1.5 bg-slate-100 dark:bg-slate-800 p-1 rounded-xl border border-[var(--border)] text-xs font-bold">
            {[
              { id: 'todos', label: 'Todos los Prestadores' },
              { id: 'Cirujano', label: 'Cirujanos' },
              { id: 'Otro', label: 'Otros' },
              { id: 'Anestesista', label: 'Anestesistas' },
              { id: 'Instrumentador', label: 'Instrumentadores' },
            ].map((item) => (
              <button
                key={item.id}
                type="button"
                onClick={() => setFiltroRol(item.id)}
                className={`px-3 py-1 rounded-lg transition-all ${
                  filtroRol === item.id
                    ? 'bg-white dark:bg-slate-700 text-blue-600 dark:text-blue-400 shadow-sm'
                    : 'text-[var(--secondary)] hover:text-[var(--foreground)]'
                }`}
              >
                {item.label}
              </button>
            ))}
          </div>
          <span className="text-xs text-[var(--secondary)] font-mono font-bold">
            Total: {prestadoresFiltrados.length}
          </span>
        </div>
      </div>

      {cargando ? (
        <div className="p-8 text-center text-xs text-[var(--secondary)] flex items-center justify-center gap-2">
          <Loader2 size={18} className="animate-spin text-blue-600" />
          <span>Cargando catálogo de prestadores...</span>
        </div>
      ) : prestadoresFiltrados.length === 0 ? (
        <div className="p-8 text-center text-xs text-[var(--secondary)] border border-dashed rounded-2xl space-y-2">
          <p>No hay prestadores registrados con el filtro seleccionado.</p>
          <button
            type="button"
            onClick={handleSincronizarGeclisa}
            className="text-xs text-blue-600 hover:underline font-bold"
          >
            Sincronizar médicos desde Geclisa ahora
          </button>
        </div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3.5">
          {prestadoresFiltrados.map((p) => {
            const isCirujano = p.rol === 'Cirujano'
            const isAnest = p.rol === 'Anestesista'
            const isOtro = p.rol === 'Otro'

            const badgeBg = isCirujano
              ? 'bg-blue-100 dark:bg-blue-950 text-blue-700 dark:text-blue-300 border-blue-200 dark:border-blue-900'
              : isAnest
              ? 'bg-teal-100 dark:bg-teal-950 text-teal-700 dark:text-teal-300 border-teal-200 dark:border-teal-900'
              : isOtro
              ? 'bg-amber-100 dark:bg-amber-950 text-amber-700 dark:text-amber-300 border-amber-200 dark:border-amber-900'
              : 'bg-purple-100 dark:bg-purple-950 text-purple-700 dark:text-purple-300 border-purple-200 dark:border-purple-900'

            const iconBg = isCirujano
              ? 'bg-blue-500/10 text-blue-600 border-blue-500/20'
              : isAnest
              ? 'bg-teal-500/10 text-teal-600 border-teal-500/20'
              : isOtro
              ? 'bg-amber-500/10 text-amber-600 border-amber-500/20'
              : 'bg-purple-500/10 text-purple-600 border-purple-500/20'

            return (
              <div
                key={p.id}
                className={`p-4 rounded-2xl border border-[var(--border)] bg-slate-50/50 dark:bg-slate-800/30 flex flex-col justify-between gap-3 hover:border-blue-500/50 transition-all shadow-sm ${
                  !p.activo ? 'opacity-65' : ''
                }`}
              >
                <div className="flex items-start justify-between gap-3">
                  <div className="flex items-start gap-3">
                    <div className={`p-2.5 rounded-xl border shrink-0 ${iconBg}`}>
                      {isCirujano || isOtro ? <Stethoscope size={18} /> : isAnest ? <Syringe size={18} /> : <Scissors size={18} />}
                    </div>

                    <div className="space-y-1">
                      <div className="flex items-center gap-1.5 flex-wrap">
                        <p className="text-xs font-bold text-[var(--foreground)]">{p.nombre_apellido}</p>
                        <span className={`text-[10px] font-bold px-2 py-0.5 rounded-full border ${badgeBg}`}>
                          {p.rol}
                        </span>
                        {!p.activo && (
                          <span className="text-[10px] font-bold px-2 py-0.5 rounded-full border bg-slate-200 dark:bg-slate-700 text-slate-600 dark:text-slate-300 border-slate-300 dark:border-slate-600">
                            Deshabilitado
                          </span>
                        )}
                      </div>

                      <p className="text-[11px] text-[var(--secondary)] font-mono flex items-center gap-1">
                        <Hash size={11} /> Matrícula: <strong className="text-[var(--foreground)]">{p.matricula || 'S/D'}</strong>
                      </p>

                      {p.geclisa_pre_id && (
                        <p className="text-[10px] text-blue-600 dark:text-blue-400 font-mono flex items-center gap-1">
                          <Building2 size={10} /> Geclisa ID: #{p.geclisa_pre_id}
                        </p>
                      )}

                      {p.rol === 'Cirujano' && (
                        <p className="text-[10px] flex items-center gap-1">
                          {p.usuario_perfil_id && p.geclisa_username && p.id_refeps && p.sexo && p.geclisa_pre_id ? (
                            <span className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-emerald-100 dark:bg-emerald-950/40 text-emerald-700 dark:text-emerald-300 font-semibold">
                              Ley 27.553 OK {p.geclisa_username ? `(@${p.geclisa_username})` : ''}
                            </span>
                          ) : (
                            <span className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-amber-100 dark:bg-amber-950/40 text-amber-700 dark:text-amber-300 font-medium">
                              PE incompleto ({[
                                !p.usuario_perfil_id && 'CRM',
                                !p.geclisa_username && 'Usr',
                                !p.id_refeps && 'REFEPS',
                                !p.sexo && 'Sexo',
                                !p.geclisa_pre_id && 'preId',
                              ].filter(Boolean).join(', ')})
                            </span>
                          )}
                        </p>
                      )}

                      {p.especialidad && (
                        <p className="text-[10px] text-[var(--secondary)] font-medium">
                          {p.especialidad}
                        </p>
                      )}

                      {p.telefono && (
                        <p className="text-[11px] text-[var(--secondary)] font-mono flex items-center gap-1">
                          <Phone size={11} /> {p.telefono}
                        </p>
                      )}
                    </div>
                  </div>

                  <div className="flex items-center gap-1.5 shrink-0">
                    <button
                      type="button"
                      role="switch"
                      aria-checked={p.activo}
                      disabled={togglingId === p.id}
                      onClick={() => handleToggleActivo(p)}
                      title={p.activo ? 'Visible en búsquedas (clic para deshabilitar)' : 'Oculto en búsquedas (clic para habilitar)'}
                      className={`relative inline-flex h-5 w-9 items-center rounded-full transition-colors ${
                        p.activo ? 'bg-emerald-500' : 'bg-slate-400 dark:bg-slate-600'
                      }`}
                    >
                      <span
                        className={`inline-block h-3.5 w-3.5 transform rounded-full bg-white transition-transform ${
                          p.activo ? 'translate-x-4' : 'translate-x-1'
                        }`}
                      />
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        setPrestadorEnEdicion(p)
                        setMostrandoFormulario(true)
                      }}
                      className="p-1.5 text-slate-400 hover:text-blue-600 hover:bg-blue-50 dark:hover:bg-blue-900/30 rounded-lg transition-colors"
                      title="Editar prestador y firma"
                    >
                      <Edit2 size={14} />
                    </button>
                    <button
                      type="button"
                      onClick={() => handleEliminarPrestador(p.id)}
                      className="p-1.5 text-slate-400 hover:text-red-500 hover:bg-red-50 dark:hover:bg-red-950/30 rounded-lg transition-colors"
                      title="Eliminar prestador"
                    >
                      <Trash2 size={14} />
                    </button>
                  </div>
                </div>

                {/* Footer de la Card: Estado de Firma Digital */}
                <div className="pt-2 border-t border-[var(--border)] flex items-center justify-between gap-2">
                  {p.firma_url ? (
                    <div className="flex items-center gap-2">
                      <div className="w-16 h-8 bg-white dark:bg-slate-900 rounded-lg border border-[var(--border)] flex items-center justify-center p-0.5 overflow-hidden shadow-inner">
                        <img src={p.firma_url} alt="Firma" loading="lazy" decoding="async" className="max-h-full max-w-full object-contain" />
                      </div>
                      <span className="text-[10px] font-bold text-emerald-600 dark:text-emerald-400 flex items-center gap-1">
                        <CheckCircle2 size={12} />
                        Firma Activa
                      </span>
                    </div>
                  ) : (
                    <span className="text-[10px] text-amber-600 dark:text-amber-400 font-medium flex items-center gap-1">
                      <AlertCircle size={12} />
                      Sin firma cargada
                    </span>
                  )}

                  <label className="cursor-pointer text-[10px] font-bold text-blue-600 dark:text-blue-400 hover:underline flex items-center gap-1">
                    {subiendoFirmaId === p.id ? (
                      <>
                        <Loader2 size={12} className="animate-spin" />
                        <span>Procesando...</span>
                      </>
                    ) : (
                      <>
                        <Upload size={11} />
                        <span>{p.firma_url ? 'Cambiar Firma' : 'Cargar Firma'}</span>
                      </>
                    )}
                    <input
                      type="file"
                      accept="image/png,image/jpeg,image/jpg,image/webp"
                      className="hidden"
                      disabled={subiendoFirmaId === p.id}
                      onChange={(e) => p.id && handleCargaFirmaDirecta(p.id, e)}
                    />
                  </label>
                </div>
              </div>
            )
          })}
        </div>
      )}

      {/* Modal de vista previa para Limpieza de Prestadores No Utilizados */}
      {modalLimpiezaAbierto && resumenLimpieza && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-sm p-4">
          <div className="bg-[var(--card)] border border-[var(--border)] rounded-2xl max-w-2xl w-full max-h-[85vh] flex flex-col shadow-2xl overflow-hidden">
            <div className="p-4 border-b border-[var(--border)] flex items-center justify-between gap-3">
              <div>
                <h3 className="text-sm font-bold text-[var(--foreground)]">
                  Limpieza de Prestadores No Utilizados (Vista Previa)
                </h3>
                <p className="text-[11px] text-[var(--secondary)]">
                  Evaluados: <strong>{resumenLimpieza.total_evaluados}</strong> • Con uso real: <strong>{resumenLimpieza.usados_count}</strong> • Instrumentadores protegidos: <strong>{resumenLimpieza.excluidos_instrumentador_count}</strong>
                </p>
              </div>
              <button
                type="button"
                onClick={() => setModalLimpiezaAbierto(false)}
                className="p-1.5 text-[var(--secondary)] hover:text-[var(--foreground)] rounded-lg"
              >
                <X size={16} />
              </button>
            </div>

            <div className="p-3 border-b border-[var(--border)] bg-slate-50 dark:bg-slate-900/40 flex items-center justify-between gap-2 text-xs">
              <span className="text-[var(--secondary)]">
                Candidatos a deshabilitar: <strong className="text-[var(--foreground)]">{resumenLimpieza.candidatos_deshabilitar.length}</strong> (seleccionados: <strong>{seleccionadosLimpieza.size}</strong>)
              </span>
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={() => setSeleccionadosLimpieza(new Set(resumenLimpieza.candidatos_deshabilitar.map((c) => c.id)))}
                  className="px-2.5 py-1 rounded-lg bg-blue-500/10 text-blue-600 dark:text-blue-400 font-bold hover:bg-blue-500/20"
                >
                  Seleccionar todos
                </button>
                <button
                  type="button"
                  onClick={() => setSeleccionadosLimpieza(new Set())}
                  className="px-2.5 py-1 rounded-lg bg-slate-200 dark:bg-slate-800 text-[var(--foreground)] font-bold hover:bg-slate-300 dark:hover:bg-slate-700"
                >
                  Deseleccionar todos
                </button>
              </div>
            </div>

            <div className="flex-1 overflow-y-auto p-3 space-y-1.5">
              {resumenLimpieza.candidatos_deshabilitar.length === 0 ? (
                <div className="p-6 text-center text-xs text-[var(--secondary)]">
                  No se detectaron prestadores sin uso pendientes de deshabilitar.
                </div>
              ) : (
                resumenLimpieza.candidatos_deshabilitar.map((c) => {
                  const checked = seleccionadosLimpieza.has(c.id)
                  return (
                    <label
                      key={c.id}
                      className="flex items-center justify-between gap-3 p-2.5 rounded-xl border border-[var(--border)] hover:bg-slate-50 dark:hover:bg-slate-800/40 cursor-pointer text-xs"
                    >
                      <div className="flex items-center gap-2.5 min-w-0">
                        <input
                          type="checkbox"
                          checked={checked}
                          onChange={(e) => {
                            const next = new Set(seleccionadosLimpieza)
                            if (e.target.checked) next.add(c.id)
                            else next.delete(c.id)
                            setSeleccionadosLimpieza(next)
                          }}
                          className="rounded border-slate-400 text-blue-600 focus:ring-blue-500"
                        />
                        <div className="min-w-0">
                          <p className="font-bold text-[var(--foreground)] truncate">{c.nombre_apellido}</p>
                          <p className="text-[10px] text-[var(--secondary)] font-mono">
                            {c.rol} • Mat: {c.matricula || 'S/D'} {c.geclisa_pre_id ? `• Geclisa #${c.geclisa_pre_id}` : ''}
                          </p>
                        </div>
                      </div>
                      <div className="flex items-center gap-1.5 shrink-0">
                        {c.posible_duplicado && (
                          <span className="px-2 py-0.5 rounded-full text-[10px] font-bold bg-amber-500/15 text-amber-600 dark:text-amber-300 border border-amber-500/30">
                            Posible duplicado
                          </span>
                        )}
                        {c.tiene_firma && (
                          <span className="px-2 py-0.5 rounded-full text-[10px] font-bold bg-blue-500/15 text-blue-600 dark:text-blue-300 border border-blue-500/30">
                            Tiene firma
                          </span>
                        )}
                      </div>
                    </label>
                  )
                })
              )}
            </div>

            <div className="p-4 border-t border-[var(--border)] flex items-center justify-end gap-2">
              <button
                type="button"
                onClick={() => setModalLimpiezaAbierto(false)}
                disabled={ejecutandoLimpieza}
                className="px-4 py-2 rounded-xl border border-[var(--border)] text-xs font-bold text-[var(--foreground)] hover:bg-slate-100 dark:hover:bg-slate-800"
              >
                Cancelar
              </button>
              <button
                type="button"
                onClick={handleConfirmarLimpieza}
                disabled={ejecutandoLimpieza || seleccionadosLimpieza.size === 0}
                className="px-4 py-2 rounded-xl bg-amber-600 hover:bg-amber-700 disabled:opacity-50 text-white text-xs font-bold flex items-center gap-1.5"
              >
                {ejecutandoLimpieza && <Loader2 size={14} className="animate-spin" />}
                <span>Deshabilitar ({seleccionadosLimpieza.size})</span>
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
