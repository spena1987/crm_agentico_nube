'use client'

import React, { useEffect, useState } from 'react'
import {
  Check,
  CheckCircle2,
  AlertTriangle,
  AlertCircle,
  Loader2,
  RefreshCw,
  Search,
  ChevronLeft,
  ChevronRight,
  RotateCcw,
  Trash2,
  Download
} from 'lucide-react'
import { apiFetch } from '@/lib/api'

interface GeclisaTipo {
  te_id: number
  nombre: string
}

interface PreviewItem {
  ele_id: number
  ele_cod: string
  ele_nombre: string
  te_id: number
  clasificacion:
    | 'NUEVO_VALIDO'
    | 'NUEVO_PENDIENTE_DATOS'
    | 'NUEVO_CODIGO_INVALIDO'
    | 'EXISTE_SIN_CAMBIOS'
    | 'CAMBIO_EN_GECLISA'
    | 'DESCARTADO_IGNORADO'
  gtin_14_valido: string | null
  motivo_rechazo: string | null
  sugerencia_gtin: string | null
  local_id: string | null
  estado_validacion_local: string | null
  marca_sugerida: string | null
  familia_sugerida: string | null
  dioptria_sugerida: number | null
}

interface GeclisaCatalogImportPanelProps {
  modo: 'importar' | 'revision'
  onMostrarToast: (mensaje: string, tipo?: 'success' | 'error' | 'info') => void
  onCatalogoActualizado: () => void
}

const BADGE_CLASIFICACION: Record<PreviewItem['clasificacion'], { label: string; cls: string }> = {
  NUEVO_VALIDO: {
    label: 'Nuevo válido',
    cls: 'bg-emerald-500/15 text-emerald-700 dark:text-emerald-300 border-emerald-500/30'
  },
  NUEVO_PENDIENTE_DATOS: {
    label: 'Nuevo (faltan datos clínicos)',
    cls: 'bg-amber-500/15 text-amber-700 dark:text-amber-300 border-amber-500/30'
  },
  NUEVO_CODIGO_INVALIDO: {
    label: 'Código inválido (a revisión)',
    cls: 'bg-rose-500/15 text-rose-700 dark:text-rose-300 border-rose-500/30'
  },
  CAMBIO_EN_GECLISA: {
    label: 'Cambió en Geclisa',
    cls: 'bg-blue-500/15 text-blue-700 dark:text-blue-300 border-blue-500/30'
  },
  EXISTE_SIN_CAMBIOS: {
    label: 'Ya existe',
    cls: 'bg-slate-500/10 text-slate-600 dark:text-slate-300 border-slate-500/20'
  },
  DESCARTADO_IGNORADO: {
    label: 'Descartado',
    cls: 'bg-slate-500/10 text-slate-400 border-slate-500/20'
  }
}

export default function GeclisaCatalogImportPanel({
  modo,
  onMostrarToast,
  onCatalogoActualizado
}: GeclisaCatalogImportPanelProps) {
  // Importación por categoría
  const [tipos, setTipos] = useState<GeclisaTipo[]>([])
  const [teIdSeleccionado, setTeIdSeleccionado] = useState<number | null>(null)
  const [cargandoTipos, setCargandoTipos] = useState(false)
  const [busquedaPreview, setBusquedaPreview] = useState('')
  const [paginaPreview, setPaginaPreview] = useState(1)
  const [previewItems, setPreviewItems] = useState<PreviewItem[]>([])
  const [totalPreview, setTotalPreview] = useState(0)
  const [truncado, setTruncado] = useState(false)
  const [cargandoPreview, setCargandoPreview] = useState(false)
  const [seleccionados, setSeleccionados] = useState<Record<number, PreviewItem>>({})
  const [importando, setImportando] = useState(false)
  const [ultimoResumen, setUltimoResumen] = useState<any | null>(null)

  // Cola de revisión manual / datos clínicos
  const [estadoFiltro, setEstadoFiltro] = useState<'PENDIENTE_REVISION' | 'PENDIENTE_DATOS_CLINICOS' | 'DESCARTADO'>('PENDIENTE_REVISION')
  const [itemsCola, setItemsCola] = useState<any[]>([])
  const [totalCola, setTotalCola] = useState(0)
  const [cargandoCola, setCargandoCola] = useState(false)
  const [gtinEditado, setGtinEditado] = useState<Record<string, string>>({})
  const [procesandoId, setProcesandoId] = useState<string | null>(null)

  const pageSize = 50

  useEffect(() => {
    if (modo === 'importar' && tipos.length === 0) {
      cargarTipos()
    }
    if (modo === 'revision') {
      cargarCola()
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [modo, estadoFiltro])

  const cargarTipos = async () => {
    try {
      setCargandoTipos(true)
      const res = await apiFetch('/api/geclisa/elementos/tipos?solo_vigentes=true')
      const data = await res.json()
      if (!res.ok) throw new Error(data.detail || 'No se pudieron cargar las categorías de Geclisa.')
      const lista: GeclisaTipo[] = data.tipos || []
      setTipos(lista)
      if (lista.length > 0 && teIdSeleccionado === null) {
        const def = lista.find((t) => t.te_id === 12) || lista[0]
        setTeIdSeleccionado(def.te_id)
      }
    } catch (e: any) {
      onMostrarToast(e.message || 'Error consultando categorías de Geclisa.', 'error')
    } finally {
      setCargandoTipos(false)
    }
  }

  const ejecutarPreview = async (page = 1) => {
    if (!teIdSeleccionado) return
    try {
      setCargandoPreview(true)
      setUltimoResumen(null)
      const res = await apiFetch('/api/catalogo-maestro/geclisa-preview', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          te_id: teIdSeleccionado,
          search: busquedaPreview.trim() || undefined,
          page,
          page_size: pageSize
        })
      })
      const data = await res.json()
      if (!res.ok) throw new Error(data.detail || 'Error al previsualizar categoría.')
      setPreviewItems(data.items || [])
      setTotalPreview(data.total || 0)
      setPaginaPreview(data.page || page)
      setTruncado(Boolean(data.resultado_posiblemente_truncado))
    } catch (e: any) {
      onMostrarToast(e.message || 'Error en vista previa de Geclisa.', 'error')
    } finally {
      setCargandoPreview(false)
    }
  }

  const toggleItem = (it: PreviewItem) => {
    setSeleccionados((prev) => {
      const next = { ...prev }
      if (next[it.ele_id]) {
        delete next[it.ele_id]
      } else {
        next[it.ele_id] = it
      }
      return next
    })
  }

  const seleccionarImportablesPagina = () => {
    setSeleccionados((prev) => {
      const next = { ...prev }
      for (const it of previewItems) {
        if (
          it.clasificacion === 'NUEVO_VALIDO' ||
          it.clasificacion === 'NUEVO_PENDIENTE_DATOS' ||
          it.clasificacion === 'NUEVO_CODIGO_INVALIDO' ||
          it.clasificacion === 'CAMBIO_EN_GECLISA'
        ) {
          next[it.ele_id] = it
        }
      }
      return next
    })
  }

  const confirmarImportacion = async () => {
    const lista = Object.values(seleccionados)
    if (!teIdSeleccionado || lista.length === 0) return
    try {
      setImportando(true)
      const res = await apiFetch('/api/catalogo-maestro/geclisa-importar', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          te_id: teIdSeleccionado,
          items: lista.map((it) => ({
            ele_id: it.ele_id,
            ele_cod: it.ele_cod,
            ele_nombre: it.ele_nombre,
            marca: it.marca_sugerida || undefined,
            familia_nombre: it.familia_sugerida || undefined,
            dioptria: it.dioptria_sugerida ?? undefined
          }))
        })
      })
      const data = await res.json()
      if (!res.ok) throw new Error(data.detail || 'Error al importar ítems.')
      setUltimoResumen(data)
      setSeleccionados({})
      onMostrarToast(
        `Importación finalizada: ${data.importados || 0} válidos, ${data.pendiente_datos || 0} pendientes de datos, ${data.en_revision || 0} a revisión.`,
        data.errores?.length ? 'info' : 'success'
      )
      onCatalogoActualizado()
      await ejecutarPreview(paginaPreview)
    } catch (e: any) {
      onMostrarToast(e.message || 'Error al importar desde Geclisa.', 'error')
    } finally {
      setImportando(false)
    }
  }

  const cargarCola = async () => {
    try {
      setCargandoCola(true)
      const res = await apiFetch(
        `/api/catalogo-maestro?estado_validacion=${encodeURIComponent(estadoFiltro)}&limit=100&offset=0&solo_activos=false`
      )
      const data = await res.json()
      if (!res.ok) throw new Error(data.detail || 'No se pudo cargar la cola de revisión.')
      setItemsCola(data.items || [])
      setTotalCola(data.total || 0)
    } catch (e: any) {
      onMostrarToast(e.message || 'Error cargando cola de revisión.', 'error')
    } finally {
      setCargandoCola(false)
    }
  }

  const resolverItem = async (itemId: string, accion: 'CORREGIR_GTIN' | 'DESCARTAR' | 'REABRIR', gtin?: string) => {
    try {
      setProcesandoId(itemId)
      const res = await apiFetch(`/api/catalogo-maestro/${itemId}/resolver-revision`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ accion, gtin_14: gtin?.trim() || undefined })
      })
      const data = await res.json()
      if (!res.ok) throw new Error(data.detail || 'No se pudo actualizar el estado del ítem.')
      onMostrarToast(`Acción ${accion} aplicada correctamente.`, 'success')
      onCatalogoActualizado()
      await cargarCola()
    } catch (e: any) {
      onMostrarToast(e.message || 'Error resolviendo revisión.', 'error')
    } finally {
      setProcesandoId(null)
    }
  }

  if (modo === 'importar') {
    const cantSeleccionados = Object.keys(seleccionados).length
    const totalPaginas = Math.max(1, Math.ceil(totalPreview / pageSize))

    return (
      <div className="flex-1 flex flex-col overflow-hidden bg-[var(--card)]">
        {/* Barra de controles */}
        <div className="p-4 border-b border-[var(--border)] flex flex-wrap items-center gap-2.5 bg-slate-50/40 dark:bg-slate-900/40">
          <select
            value={teIdSeleccionado ?? ''}
            onChange={(e) => setTeIdSeleccionado(Number(e.target.value) || null)}
            disabled={cargandoTipos}
            className="px-3 py-2 rounded-xl border border-[var(--border)] bg-[var(--card)] text-xs font-bold text-[var(--foreground)] min-w-[210px]"
          >
            {tipos.length === 0 && <option value="">Cargando categorías...</option>}
            {tipos.map((t) => (
              <option key={t.te_id} value={t.te_id}>
                {t.nombre} (#{t.te_id})
              </option>
            ))}
          </select>

          <div className="relative flex-1 min-w-[180px]">
            <Search size={14} className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-400" />
            <input
              type="text"
              value={busquedaPreview}
              onChange={(e) => setBusquedaPreview(e.target.value)}
              onKeyDown={(e) => e.key === 'Enter' && ejecutarPreview(1)}
              placeholder="Filtrar por nombre o código..."
              className="w-full pl-9 pr-3 py-2 rounded-xl border border-[var(--border)] bg-[var(--card)] text-xs text-[var(--foreground)]"
            />
          </div>

          <button
            type="button"
            disabled={!teIdSeleccionado || cargandoPreview}
            onClick={() => ejecutarPreview(1)}
            className="px-3.5 py-2 rounded-xl bg-blue-600 hover:bg-blue-700 text-white text-xs font-bold flex items-center gap-1.5 disabled:opacity-50"
          >
            {cargandoPreview ? <Loader2 size={14} className="animate-spin" /> : <RefreshCw size={14} />}
            <span>Vista Previa</span>
          </button>

          <button
            type="button"
            disabled={previewItems.length === 0}
            onClick={seleccionarImportablesPagina}
            className="px-3 py-2 rounded-xl border border-[var(--border)] text-xs font-bold text-[var(--foreground)] hover:bg-slate-100 dark:hover:bg-slate-800 disabled:opacity-40"
          >
            Tildar nuevos/cambios
          </button>

          <button
            type="button"
            disabled={cantSeleccionados === 0 || importando}
            onClick={confirmarImportacion}
            className="px-4 py-2 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-black flex items-center gap-1.5 disabled:opacity-40"
          >
            {importando ? <Loader2 size={14} className="animate-spin" /> : <Download size={14} />}
            <span>Importar ({cantSeleccionados})</span>
          </button>
        </div>

        {truncado && (
          <div className="mx-4 mt-3 p-2.5 rounded-xl bg-amber-500/10 border border-amber-500/30 text-amber-700 dark:text-amber-300 text-xs flex items-center gap-2">
            <AlertTriangle size={14} />
            <span>La categoría podría estar truncada por el límite de respuesta de Geclisa.</span>
          </div>
        )}

        {ultimoResumen && (
          <div className="mx-4 mt-3 p-3 rounded-xl bg-emerald-500/10 border border-emerald-500/30 text-xs flex flex-wrap items-center gap-3 text-emerald-800 dark:text-emerald-200">
            <CheckCircle2 size={15} />
            <span><b>Válidos:</b> {ultimoResumen.importados}</span>
            <span><b>Actualizados:</b> {ultimoResumen.actualizados}</span>
            <span><b>Pend. datos clínicos:</b> {ultimoResumen.pendiente_datos}</span>
            <span><b>A revisión manual:</b> {ultimoResumen.en_revision}</span>
            <span><b>Errores:</b> {ultimoResumen.errores?.length || 0}</span>
          </div>
        )}

        {/* Tabla de vista previa */}
        <div className="flex-1 overflow-auto p-4">
          {previewItems.length === 0 ? (
            <div className="h-full flex items-center justify-center text-xs text-[var(--secondary)]">
              {cargandoPreview
                ? 'Consultando categoría en Geclisa...'
                : 'Seleccioná una categoría y presioná "Vista Previa" para ver los elementos y elegir cuáles importar.'}
            </div>
          ) : (
            <table className="w-full text-xs border-collapse">
              <thead>
                <tr className="border-b border-[var(--border)] text-left text-[11px] text-[var(--secondary)] uppercase">
                  <th className="py-2 pr-2 w-8"></th>
                  <th className="py-2 pr-3">Código (eleCod)</th>
                  <th className="py-2 pr-3">Descripción en Geclisa</th>
                  <th className="py-2 pr-3">Estado Diff</th>
                  <th className="py-2">Sugerencia / Notas</th>
                </tr>
              </thead>
              <tbody>
                {previewItems.map((it) => {
                  const badge = BADGE_CLASIFICACION[it.clasificacion]
                  const checked = Boolean(seleccionados[it.ele_id])
                  return (
                    <tr
                      key={it.ele_id}
                      onClick={() => toggleItem(it)}
                      className="border-b border-[var(--border)]/60 hover:bg-slate-50 dark:hover:bg-slate-800/40 cursor-pointer"
                    >
                      <td className="py-2 pr-2">
                        <input
                          type="checkbox"
                          checked={checked}
                          onChange={() => toggleItem(it)}
                          onClick={(e) => e.stopPropagation()}
                          className="rounded border-slate-300 text-blue-600"
                        />
                      </td>
                      <td className="py-2 pr-3 font-mono text-[11px] text-[var(--foreground)] whitespace-nowrap">
                        {it.ele_cod || <span className="text-slate-400 italic">sin código</span>}
                      </td>
                      <td className="py-2 pr-3 font-semibold text-[var(--foreground)]">{it.ele_nombre}</td>
                      <td className="py-2 pr-3 whitespace-nowrap">
                        <span className={`px-2 py-0.5 rounded-md border text-[10px] font-bold ${badge.cls}`}>
                          {badge.label}
                        </span>
                      </td>
                      <td className="py-2 text-[11px] text-[var(--secondary)]">
                        {it.sugerencia_gtin && (
                          <span className="text-amber-600 dark:text-amber-400 font-mono">
                            Sugerido: {it.sugerencia_gtin}
                          </span>
                        )}
                        {!it.sugerencia_gtin && it.motivo_rechazo && (
                          <span className="text-rose-600 dark:text-rose-400">{it.motivo_rechazo}</span>
                        )}
                        {!it.motivo_rechazo && it.marca_sugerida && (
                          <span>{it.marca_sugerida}{it.familia_sugerida ? ` · ${it.familia_sugerida}` : ''}</span>
                        )}
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          )}
        </div>

        {/* Paginación */}
        {totalPreview > pageSize && (
          <div className="px-4 py-2.5 border-t border-[var(--border)] flex items-center justify-between text-xs text-[var(--secondary)]">
            <span>{totalPreview} elementos en la categoría</span>
            <div className="flex items-center gap-2">
              <button
                type="button"
                disabled={paginaPreview <= 1 || cargandoPreview}
                onClick={() => ejecutarPreview(paginaPreview - 1)}
                className="p-1.5 rounded-lg border border-[var(--border)] disabled:opacity-40"
              >
                <ChevronLeft size={14} />
              </button>
              <span className="font-bold text-[var(--foreground)]">
                Página {paginaPreview} / {totalPaginas}
              </span>
              <button
                type="button"
                disabled={paginaPreview >= totalPaginas || cargandoPreview}
                onClick={() => ejecutarPreview(paginaPreview + 1)}
                className="p-1.5 rounded-lg border border-[var(--border)] disabled:opacity-40"
              >
                <ChevronRight size={14} />
              </button>
            </div>
          </div>
        )}
      </div>
    )
  }

  // Modo: Cola de Revisión Manual & Datos Clínicos Pendientes
  return (
    <div className="flex-1 flex flex-col overflow-hidden bg-[var(--card)]">
      <div className="p-4 border-b border-[var(--border)] flex flex-wrap items-center justify-between gap-2.5 bg-slate-50/40 dark:bg-slate-900/40">
        <div className="flex items-center gap-1.5 flex-wrap">
          {([
            ['PENDIENTE_REVISION', 'Revisión de GTIN'],
            ['PENDIENTE_DATOS_CLINICOS', 'Faltan Datos Clínicos'],
            ['DESCARTADO', 'Descartados']
          ] as const).map(([est, label]) => (
            <button
              key={est}
              type="button"
              onClick={() => setEstadoFiltro(est)}
              className={`px-3 py-1.5 rounded-xl text-xs font-bold border transition ${
                estadoFiltro === est
                  ? 'bg-slate-900 text-white dark:bg-white dark:text-slate-900 border-transparent'
                  : 'bg-[var(--card)] text-[var(--secondary)] border-[var(--border)] hover:text-[var(--foreground)]'
              }`}
            >
              {label}
            </button>
          ))}
        </div>

        <div className="flex items-center gap-2 text-xs text-[var(--secondary)]">
          <span>{totalCola} registros</span>
          <button
            type="button"
            onClick={cargarCola}
            disabled={cargandoCola}
            className="p-1.5 rounded-lg border border-[var(--border)] hover:bg-slate-100 dark:hover:bg-slate-800"
          >
            <RefreshCw size={14} className={cargandoCola ? 'animate-spin' : ''} />
          </button>
        </div>
      </div>

      <div className="flex-1 overflow-auto p-4">
        {itemsCola.length === 0 ? (
          <div className="h-full flex items-center justify-center text-xs text-[var(--secondary)]">
            {cargandoCola ? 'Cargando registros...' : 'No hay ítems en este estado.'}
          </div>
        ) : (
          <div className="space-y-2.5">
            {itemsCola.map((it) => {
              const valGtin = gtinEditado[it.id] ?? ''
              const ocupado = procesandoId === it.id
              return (
                <div
                  key={it.id}
                  className="p-3 rounded-2xl border border-[var(--border)] bg-slate-50/40 dark:bg-slate-900/30 flex flex-col sm:flex-row sm:items-center justify-between gap-3 text-xs"
                >
                  <div className="min-w-0 space-y-0.5">
                    <div className="flex items-center gap-2 flex-wrap">
                      <span className="font-bold text-[var(--foreground)] truncate">{it.nombre_producto}</span>
                      <span className="text-[10px] font-bold px-1.5 py-0.5 rounded bg-slate-200 dark:bg-slate-800 text-[var(--secondary)]">
                        {it.marca || 'Sin marca'}
                      </span>
                      {it.motivo_rechazo && (
                        <span className="text-[10px] font-bold px-1.5 py-0.5 rounded bg-rose-500/15 text-rose-600 dark:text-rose-400">
                          {it.motivo_rechazo}
                        </span>
                      )}
                    </div>
                    <div className="text-[11px] font-mono text-[var(--secondary)] flex flex-wrap gap-x-3">
                      <span>GTIN actual: {it.gtin_14 || 'N/D'}</span>
                      {it.codigo_raw && <span>Raw Geclisa: {it.codigo_raw}</span>}
                      {it.geclisa_ele_id && <span>eleId: {it.geclisa_ele_id}</span>}
                    </div>
                  </div>

                  <div className="flex items-center gap-2 flex-wrap shrink-0">
                    {estadoFiltro === 'PENDIENTE_REVISION' && (
                      <>
                        <input
                          type="text"
                          value={valGtin}
                          onChange={(e) => setGtinEditado((prev) => ({ ...prev, [it.id]: e.target.value }))}
                          placeholder="GTIN-14 válido"
                          className="px-2.5 py-1.5 rounded-lg border border-[var(--border)] bg-[var(--card)] font-mono text-[11px] w-40"
                        />
                        <button
                          type="button"
                          disabled={ocupado || !valGtin.trim()}
                          onClick={() => resolverItem(it.id, 'CORREGIR_GTIN', valGtin)}
                          className="px-2.5 py-1.5 rounded-lg bg-emerald-600 text-white text-[11px] font-bold flex items-center gap-1 disabled:opacity-40"
                        >
                          {ocupado ? <Loader2 size={12} className="animate-spin" /> : <Check size={12} />}
                          <span>Corregir</span>
                        </button>
                        <button
                          type="button"
                          disabled={ocupado}
                          onClick={() => resolverItem(it.id, 'DESCARTAR')}
                          className="px-2.5 py-1.5 rounded-lg bg-slate-200 dark:bg-slate-800 text-[var(--foreground)] text-[11px] font-bold flex items-center gap-1"
                        >
                          <Trash2 size={12} />
                          <span>Descartar</span>
                        </button>
                      </>
                    )}

                    {estadoFiltro === 'PENDIENTE_DATOS_CLINICOS' && (
                      <span className="text-[11px] text-amber-600 dark:text-amber-400 flex items-center gap-1">
                        <AlertCircle size={13} />
                        <span>Completá familia, dioptría y constante A desde la pestaña Catálogo Activo.</span>
                      </span>
                    )}

                    {estadoFiltro === 'DESCARTADO' && (
                      <button
                        type="button"
                        disabled={ocupado}
                        onClick={() => resolverItem(it.id, 'REABRIR')}
                        className="px-2.5 py-1.5 rounded-lg bg-blue-600 text-white text-[11px] font-bold flex items-center gap-1 disabled:opacity-40"
                      >
                        <RotateCcw size={12} />
                        <span>Reabrir</span>
                      </button>
                    )}
                  </div>
                </div>
              )
            })}
          </div>
        )}
      </div>
    </div>
  )
}
