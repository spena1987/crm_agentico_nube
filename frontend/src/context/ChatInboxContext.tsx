'use client'

import React, { createContext, useContext, useState, useRef, useEffect, useCallback } from 'react'
import { supabase } from '@/lib/supabase'
import { apiFetch } from '@/lib/api'
import { useAuth } from '@/context/AuthContext'
import {
  OperadorAsignado,
  Conversacion,
  Mensaje,
  WAStatus,
} from '@/components/chat/chatTypes'

export interface MetricasChat {
  mis_chats: number
  mis_no_leidos: number
  sin_asignar: number
  total_activas: number
  bot_activos: number
  archivados: number
}

export interface MessageCursor {
  created_at: string
  id: string
}

export type ChatTab = 'mis_chats' | 'sin_asignar' | 'todos' | 'bot' | 'archivados'

const MAX_CACHED_THREADS = 20
const MAX_MESSAGES_PER_THREAD = 200
const INITIAL_ACTIVAS_LIMIT = 100
const INITIAL_ARCHIVADAS_LIMIT = 20
const VISIBILITY_SYNC_THRESHOLD_MS = 15000

interface ChatInboxContextValue {
  conversaciones: Conversacion[]
  setConversaciones: React.Dispatch<React.SetStateAction<Conversacion[]>>
  metricasGlobales: MetricasChat | null
  setMetricasGlobales: React.Dispatch<React.SetStateAction<MetricasChat | null>>
  operadores: OperadorAsignado[]
  setOperadores: React.Dispatch<React.SetStateAction<OperadorAsignado[]>>
  cargandoOperadores: boolean
  cargandoConversaciones: boolean
  setCargandoConversaciones: React.Dispatch<React.SetStateAction<boolean>>
  selectedConvId: string | null
  setSelectedConvId: React.Dispatch<React.SetStateAction<string | null>>
  activeTab: ChatTab
  setActiveTab: React.Dispatch<React.SetStateAction<ChatTab>>
  filtroOperadorId: string
  setFiltroOperadorId: React.Dispatch<React.SetStateAction<string>>
  searchQuery: string
  setSearchQuery: React.Dispatch<React.SetStateAction<string>>
  searchResults: Conversacion[] | null
  setSearchResults: React.Dispatch<React.SetStateAction<Conversacion[] | null>>
  searchingServer: boolean
  draftsByConv: Record<string, string>
  setDraftForConv: (convId: string, text: string) => void
  waStatus: WAStatus | null
  setWaStatus: React.Dispatch<React.SetStateAction<WAStatus | null>>
  hasMoreActivas: boolean
  setHasMoreActivas: React.Dispatch<React.SetStateAction<boolean>>
  hasMoreArchivadas: boolean
  setHasMoreArchivadas: React.Dispatch<React.SetStateAction<boolean>>
  realtimeConnected: boolean
  messagesVersion: number
  messagesCacheRef: React.MutableRefObject<Record<string, Mensaje[]>>
  hasMoreMessagesByConv: Record<string, boolean>
  cursorByConvRef: React.MutableRefObject<Record<string, MessageCursor | null>>
  staleThreadsRef: React.MutableRefObject<Record<string, boolean>>
  getCachedMessages: (convId: string) => Mensaje[] | undefined
  setThreadMessages: (convId: string, msgs: Mensaje[], hasMore?: boolean, cursor?: MessageCursor | null) => void
  ensureInitialized: () => void
  fetchConversacionesBootstrap: (isBackground?: boolean) => Promise<void>
  syncIncremental: () => Promise<void>
  refreshMetricas: () => Promise<void>
  fetchWAStatus: () => Promise<void>
  loadMoreActivas: () => Promise<void>
  searchArchivedServerSide: (q: string) => Promise<void>
}

const ChatInboxContext = createContext<ChatInboxContextValue | undefined>(undefined)

export function ChatInboxProvider({ children }: { children: React.ReactNode }) {
  const { user } = useAuth()
  const currentUserId = user?.id
  const currentUserIdRef = useRef<string | undefined>(currentUserId)
  currentUserIdRef.current = currentUserId

  const [conversaciones, setConversaciones] = useState<Conversacion[]>([])
  const conversacionesRef = useRef<Conversacion[]>([])
  conversacionesRef.current = conversaciones

  const [metricasGlobales, setMetricasGlobales] = useState<MetricasChat | null>(null)
  const [operadores, setOperadores] = useState<OperadorAsignado[]>([])
  const operadoresRef = useRef<OperadorAsignado[]>([])
  operadoresRef.current = operadores

  const [cargandoOperadores, setCargandoOperadores] = useState(false)
  const [cargandoConversaciones, setCargandoConversaciones] = useState(true)
  const [selectedConvId, setSelectedConvId] = useState<string | null>(null)
  const selectedConvIdRef = useRef<string | null>(selectedConvId)
  selectedConvIdRef.current = selectedConvId

  const [activeTab, setActiveTab] = useState<ChatTab>('mis_chats')
  const [filtroOperadorId, setFiltroOperadorId] = useState<string>('todos')
  const [searchQuery, setSearchQuery] = useState('')
  const [searchResults, setSearchResults] = useState<Conversacion[] | null>(null)
  const [searchingServer, setSearchingServer] = useState(false)
  const [draftsByConv, setDraftsByConv] = useState<Record<string, string>>({})
  const [waStatus, setWaStatus] = useState<WAStatus | null>(null)
  const [hasMoreActivas, setHasMoreActivas] = useState(false)
  const [hasMoreArchivadas, setHasMoreArchivadas] = useState(true)
  const [realtimeConnected, setRealtimeConnected] = useState(false)
  const [messagesVersion, setMessagesVersion] = useState(0)
  const realtimeConnectedRef = useRef(false)
  realtimeConnectedRef.current = realtimeConnected

  // Caché LRU acotada de mensajes
  const messagesCacheRef = useRef<Record<string, Mensaje[]>>({})
  const lruOrderRef = useRef<string[]>([])
  const [hasMoreMessagesByConv, setHasMoreMessagesByConv] = useState<Record<string, boolean>>({})
  const cursorByConvRef = useRef<Record<string, MessageCursor | null>>({})
  const staleThreadsRef = useRef<Record<string, boolean>>({})

  const initializedRef = useRef(false)
  const lastSyncAtRef = useRef<string | null>(null)
  const lastEventOrSyncMsRef = useRef<number>(0)
  const channelRef = useRef<ReturnType<typeof supabase.channel> | null>(null)
  const activasOffsetRef = useRef(0)

  const resolveOperadorAsignado = useCallback(
    (usuarioId?: string | null, fallback?: OperadorAsignado | null): OperadorAsignado | null => {
      if (!usuarioId) return null
      const found = operadoresRef.current.find((op) => op.id === usuarioId)
      return found || fallback || null
    },
    []
  )

  const touchLru = useCallback((convId: string) => {
    const order = lruOrderRef.current.filter((id) => id !== convId)
    order.push(convId)
    while (order.length > MAX_CACHED_THREADS) {
      const evicted = order.shift()
      if (evicted) {
        delete messagesCacheRef.current[evicted]
        delete cursorByConvRef.current[evicted]
        delete staleThreadsRef.current[evicted]
      }
    }
    lruOrderRef.current = order
  }, [])

  const getCachedMessages = useCallback(
    (convId: string) => {
      const msgs = messagesCacheRef.current[convId]
      if (msgs) touchLru(convId)
      return msgs
    },
    [touchLru]
  )

  const setThreadMessages = useCallback(
    (convId: string, msgs: Mensaje[], hasMore?: boolean, cursor?: MessageCursor | null) => {
      const trimmed =
        msgs.length > MAX_MESSAGES_PER_THREAD
          ? msgs.slice(msgs.length - MAX_MESSAGES_PER_THREAD)
          : msgs
      messagesCacheRef.current[convId] = trimmed
      delete staleThreadsRef.current[convId]
      touchLru(convId)
      if (typeof hasMore === 'boolean') {
        setHasMoreMessagesByConv((prev) => ({ ...prev, [convId]: hasMore }))
      }
      if (cursor !== undefined) {
        cursorByConvRef.current[convId] = cursor
      }
      setMessagesVersion((v) => v + 1)
    },
    [touchLru]
  )

  const setDraftForConv = useCallback((convId: string, text: string) => {
    setDraftsByConv((prev) => {
      if (!text) {
        if (!(convId in prev)) return prev
        const next = { ...prev }
        delete next[convId]
        return next
      }
      return { ...prev, [convId]: text }
    })
  }, [])

  const refreshMetricas = useCallback(async () => {
    try {
      const activeUserId = currentUserIdRef.current
      const metricsUrl = activeUserId
        ? `/api/conversaciones/metricas?usuario_id=${encodeURIComponent(activeUserId)}`
        : '/api/conversaciones/metricas'
      const resMetricas = await apiFetch(metricsUrl, { cache: 'no-store' })
      if (resMetricas.ok) {
        const mData = await resMetricas.json()
        if (mData && typeof mData.total_activas === 'number') {
          setMetricasGlobales(mData)
        }
      }
    } catch {}
  }, [])

  const fetchWAStatus = useCallback(async () => {
    try {
      const res = await apiFetch('/api/whatsapp/status')
      if (res.ok) {
        const data = await res.json()
        setWaStatus(data)
      }
    } catch {}
  }, [])

  const fetchOperadores = useCallback(async () => {
    try {
      setCargandoOperadores(true)
      const res = await apiFetch('/api/conversaciones/operadores-activos')
      if (res.ok) {
        const data = await res.json()
        if (Array.isArray(data)) {
          setOperadores(data)
        }
      }
    } catch (e) {
      console.error('Error al cargar operadores:', e)
    } finally {
      setCargandoOperadores(false)
    }
  }, [])

  const fetchConversacionesBootstrap = useCallback(async (isBackground = false) => {
    try {
      if (!isBackground && conversacionesRef.current.length === 0) {
        setCargandoConversaciones(true)
      }
      const activeUserId = currentUserIdRef.current
      const metricsUrl = activeUserId
        ? `/api/conversaciones/metricas?usuario_id=${encodeURIComponent(activeUserId)}`
        : '/api/conversaciones/metricas'

      const [resActivas, resArchivadas, resMetricas] = await Promise.all([
        apiFetch(`/api/conversaciones?incluir_archivadas=false&limit=${INITIAL_ACTIVAS_LIMIT}&offset=0`, { cache: 'no-store' }),
        apiFetch(`/api/conversaciones?solo_archivadas=true&limit=${INITIAL_ARCHIVADAS_LIMIT}&offset=0`, { cache: 'no-store' }),
        apiFetch(metricsUrl, { cache: 'no-store' }).catch(() => null),
      ])

      const activas: Conversacion[] = resActivas.ok ? ((await resActivas.json()) || []) : []
      const archivadas: Conversacion[] = resArchivadas.ok ? ((await resArchivadas.json()) || []) : []

      if (resActivas.ok && Array.isArray(activas)) {
        setHasMoreActivas(activas.length >= INITIAL_ACTIVAS_LIMIT)
        activasOffsetRef.current = activas.length
      }
      if (resArchivadas.ok && Array.isArray(archivadas)) {
        setHasMoreArchivadas(archivadas.length >= INITIAL_ARCHIVADAS_LIMIT)
      }

      const seen = new Set<string>()
      const merged: Conversacion[] = []
      for (const c of [...(Array.isArray(activas) ? activas : []), ...(Array.isArray(archivadas) ? archivadas : [])]) {
        if (c?.id && !seen.has(c.id)) {
          seen.add(c.id)
          merged.push(c)
        }
      }

      // Fallback acotado a Supabase si el backend no devolvió filas (p. ej. durante reinicio de Railway)
      if (merged.length === 0 && (!resActivas.ok || !resArchivadas.ok)) {
        const [{ data: fbActivas }, { data: fbArchivadas }] = await Promise.all([
          supabase
            .from('conversaciones')
            .select(
              'id, paciente_id, bot_disabled, archivada, agente_asignado_codigo, asignado_a_usuario_id, estado_gestion, ultimo_mensaje, ultimo_mensaje_at, updated_at, unread_count, metadata_json, pacientes(id, nombre, telefono, telefono_fijo, dni, nro_hc, geclisa_ficha_id, obra_social, plan_cobertura, etapa_clinica)'
            )
            .eq('archivada', false)
            .not('ultimo_mensaje', 'is', null)
            .order('ultimo_mensaje_at', { ascending: false, nullsFirst: false })
            .range(0, INITIAL_ACTIVAS_LIMIT - 1),
          supabase
            .from('conversaciones')
            .select(
              'id, paciente_id, bot_disabled, archivada, agente_asignado_codigo, asignado_a_usuario_id, estado_gestion, ultimo_mensaje, ultimo_mensaje_at, updated_at, unread_count, metadata_json, pacientes(id, nombre, telefono, telefono_fijo, dni, nro_hc, geclisa_ficha_id, obra_social, plan_cobertura, etapa_clinica)'
            )
            .eq('archivada', true)
            .not('ultimo_mensaje', 'is', null)
            .order('ultimo_mensaje_at', { ascending: false, nullsFirst: false })
            .range(0, INITIAL_ARCHIVADAS_LIMIT - 1),
        ])
        for (const c of [...((fbActivas as unknown as Conversacion[]) || []), ...((fbArchivadas as unknown as Conversacion[]) || [])]) {
          if (c?.id && !seen.has(c.id)) {
            seen.add(c.id)
            merged.push({
              ...c,
              asignado_a: resolveOperadorAsignado(c.asignado_a_usuario_id, c.asignado_a),
            })
          }
        }
      }

      if (merged.length > 0) {
        const activeId = selectedConvIdRef.current
        setConversaciones(merged.map((c) => (c.id === activeId ? { ...c, unread_count: 0 } : c)))
      }

      if (resMetricas && resMetricas.ok) {
        const mData = await resMetricas.json()
        if (mData && typeof mData.total_activas === 'number') {
          setMetricasGlobales(mData)
        }
      }

      lastSyncAtRef.current = new Date().toISOString()
      lastEventOrSyncMsRef.current = Date.now()
    } catch (e) {
      console.error('Error en bootstrap de conversaciones:', e)
    } finally {
      setCargandoConversaciones(false)
    }
  }, [])

  const loadMoreActivas = useCallback(async () => {
    try {
      const res = await apiFetch(
        `/api/conversaciones?incluir_archivadas=false&limit=${INITIAL_ACTIVAS_LIMIT}&offset=${activasOffsetRef.current}`,
        { cache: 'no-store' }
      )
      if (!res.ok) return
      const data: Conversacion[] = (await res.json()) || []
      setHasMoreActivas(data.length >= INITIAL_ACTIVAS_LIMIT)
      if (data.length > 0) {
        activasOffsetRef.current += data.length
        setConversaciones((prev) => {
          const map = new Map<string, Conversacion>()
          for (const c of prev) map.set(c.id, c)
          for (const c of data) {
            if (!map.has(c.id)) map.set(c.id, c)
          }
          return Array.from(map.values())
        })
      }
    } catch (e) {
      console.error('Error cargando más activas:', e)
    }
  }, [])

  const searchArchivedServerSide = useCallback(async (q: string) => {
    const clean = q.trim()
    if (clean.length < 2) {
      setSearchResults(null)
      return
    }
    try {
      setSearchingServer(true)
      const res = await apiFetch(
        `/api/conversaciones?solo_archivadas=true&limit=30&offset=0&q=${encodeURIComponent(clean)}`,
        { cache: 'no-store' }
      )
      if (res.ok) {
        const data = await res.json()
        setSearchResults(Array.isArray(data) ? data : [])
      }
    } catch (e) {
      console.error('Error buscando conversaciones en servidor:', e)
    } finally {
      setSearchingServer(false)
    }
  }, [])

  const syncIncremental = useCallback(async () => {
    const since = lastSyncAtRef.current
    if (!since) {
      await fetchConversacionesBootstrap(true)
      return
    }
    try {
      const res = await apiFetch(
        `/api/conversaciones?incluir_archivadas=true&limit=200&since=${encodeURIComponent(since)}`,
        { cache: 'no-store' }
      )
      if (res.ok) {
        const deltas: Conversacion[] = (await res.json()) || []
        if (Array.isArray(deltas) && deltas.length > 0) {
          const activeId = selectedConvIdRef.current
          for (const d of deltas) {
            const cachedMsgs = messagesCacheRef.current[d.id]
            if (cachedMsgs && cachedMsgs.length > 0) {
              const lastCachedAt = cachedMsgs[cachedMsgs.length - 1]?.created_at
              if (d.ultimo_mensaje_at && lastCachedAt && d.ultimo_mensaje_at > lastCachedAt) {
                staleThreadsRef.current[d.id] = true
              }
            }
          }
          setConversaciones((prev) => {
            const map = new Map<string, Conversacion>()
            for (const c of prev) map.set(c.id, c)
            for (const d of deltas) {
              const existing = map.get(d.id)
              map.set(d.id, {
                ...(existing || ({} as Conversacion)),
                ...d,
                unread_count: d.id === activeId ? 0 : d.unread_count,
              })
            }
            return Array.from(map.values()).sort(
              (a, b) =>
                new Date(b.ultimo_mensaje_at || b.updated_at).getTime() -
                new Date(a.ultimo_mensaje_at || a.updated_at).getTime()
            )
          })
          refreshMetricas()
        }
      }
      lastSyncAtRef.current = new Date().toISOString()
      lastEventOrSyncMsRef.current = Date.now()
    } catch (e) {
      console.warn('Error en sync incremental:', e)
    }
  }, [fetchConversacionesBootstrap, refreshMetricas])

  const startRealtimeSubscription = useCallback(() => {
    if (channelRef.current) return
    const channel = supabase
      .channel('chat-inbox-realtime')
      .on(
        'postgres_changes',
        { event: 'INSERT', schema: 'public', table: 'mensajes', filter: 'linea=eq.linea_1' },
        (payload) => {
          const newMsg = payload.new as Mensaje
          if (newMsg.linea === 'linea_2') return
          lastEventOrSyncMsRef.current = Date.now()
          const currentActive = selectedConvIdRef.current
          const cached = messagesCacheRef.current[newMsg.conversacion_id]
          if (cached) {
            const newKey =
              newMsg.metadata_json?.wamid || newMsg.metadata_json?.whatsapp_message_id
                ? `wa_${newMsg.metadata_json?.wamid || newMsg.metadata_json?.whatsapp_message_id}`
                : newMsg.id
            const alreadyExists = cached.some(
              (m) =>
                (m.metadata_json?.wamid || m.metadata_json?.whatsapp_message_id
                  ? `wa_${m.metadata_json?.wamid || m.metadata_json?.whatsapp_message_id}`
                  : m.id) === newKey
            )
            if (!alreadyExists) {
              const updated = [...cached.filter((m) => !m.id.startsWith('temp_')), newMsg]
              setThreadMessages(newMsg.conversacion_id, updated)
            }
          }
          if (newMsg.conversacion_id === currentActive && newMsg.emisor === 'paciente') {
            apiFetch(`/api/conversaciones/${currentActive}/leer`, { method: 'POST' }).catch(() => {})
          }
          setConversaciones((prevConvs) =>
            prevConvs
              .map((conv) => {
                if (conv.id === newMsg.conversacion_id) {
                  const isCurrentActive = conv.id === selectedConvIdRef.current
                  const unreadDelta = newMsg.emisor === 'paciente' && !isCurrentActive ? 1 : 0
                  return {
                    ...conv,
                    ultimo_mensaje: newMsg.contenido,
                    ultimo_mensaje_at: newMsg.created_at,
                    updated_at: newMsg.created_at,
                    unread_count: isCurrentActive ? 0 : (conv.unread_count || 0) + unreadDelta,
                  }
                }
                return conv
              })
              .sort(
                (a, b) =>
                  new Date(b.ultimo_mensaje_at || b.updated_at).getTime() -
                  new Date(a.ultimo_mensaje_at || a.updated_at).getTime()
              )
          )
        }
      )
      .on(
        'postgres_changes',
        { event: 'UPDATE', schema: 'public', table: 'mensajes', filter: 'linea=eq.linea_1' },
        (payload) => {
          const updatedMsg = payload.new as Mensaje
          if (updatedMsg.linea === 'linea_2') return
          lastEventOrSyncMsRef.current = Date.now()
          const cached = messagesCacheRef.current[updatedMsg.conversacion_id]
          if (cached) {
            const updated = cached.map((m) => (m.id === updatedMsg.id ? updatedMsg : m))
            setThreadMessages(updatedMsg.conversacion_id, updated)
          }
        }
      )
      .on(
        'postgres_changes',
        { event: 'UPDATE', schema: 'public', table: 'conversaciones' },
        (payload) => {
          const updatedConv = payload.new as Conversacion
          if (!updatedConv.ultimo_mensaje) return
          lastEventOrSyncMsRef.current = Date.now()
          let shouldRefreshMetrics = false
          setConversaciones((prevConvs) =>
            prevConvs.map((conv) => {
              if (conv.id === updatedConv.id) {
                const isCurrentActive = conv.id === selectedConvIdRef.current
                if (
                  conv.asignado_a_usuario_id !== updatedConv.asignado_a_usuario_id ||
                  conv.archivada !== updatedConv.archivada ||
                  conv.estado_gestion !== updatedConv.estado_gestion
                ) {
                  shouldRefreshMetrics = true
                }
                return {
                  ...conv,
                  bot_disabled: updatedConv.bot_disabled,
                  archivada: updatedConv.archivada,
                  asignado_a_usuario_id: updatedConv.asignado_a_usuario_id,
                  asignado_a: resolveOperadorAsignado(updatedConv.asignado_a_usuario_id, conv.asignado_a),
                  estado_gestion: updatedConv.estado_gestion,
                  metadata_json: updatedConv.metadata_json !== undefined ? updatedConv.metadata_json : conv.metadata_json,
                  ultimo_mensaje: updatedConv.ultimo_mensaje !== undefined ? updatedConv.ultimo_mensaje : conv.ultimo_mensaje,
                  ultimo_mensaje_at: updatedConv.ultimo_mensaje_at || conv.ultimo_mensaje_at,
                  updated_at: updatedConv.updated_at,
                  unread_count: isCurrentActive
                    ? 0
                    : updatedConv.unread_count !== undefined
                    ? updatedConv.unread_count
                    : conv.unread_count,
                }
              }
              return conv
            })
          )
          if (shouldRefreshMetrics) {
            refreshMetricas()
          }
        }
      )
      .subscribe((status) => {
        const isSub = status === 'SUBSCRIBED'
        setRealtimeConnected(isSub)
        if (isSub && lastSyncAtRef.current && Date.now() - lastEventOrSyncMsRef.current > VISIBILITY_SYNC_THRESHOLD_MS) {
          syncIncremental()
        }
      })
    channelRef.current = channel
  }, [refreshMetricas, resolveOperadorAsignado, setThreadMessages, syncIncremental])

  const resetAllState = useCallback(() => {
    if (channelRef.current) {
      supabase.removeChannel(channelRef.current)
      channelRef.current = null
    }
    initializedRef.current = false
    lastSyncAtRef.current = null
    lastEventOrSyncMsRef.current = 0
    activasOffsetRef.current = 0
    messagesCacheRef.current = {}
    lruOrderRef.current = []
    cursorByConvRef.current = {}
    staleThreadsRef.current = {}
    setConversaciones([])
    setMetricasGlobales(null)
    setOperadores([])
    setSelectedConvId(null)
    setSearchQuery('')
    setSearchResults(null)
    setDraftsByConv({})
    setHasMoreMessagesByConv({})
    setRealtimeConnected(false)
  }, [])

  const ensureInitialized = useCallback(() => {
    if (initializedRef.current || !currentUserIdRef.current) return
    initializedRef.current = true
    fetchConversacionesBootstrap()
    fetchOperadores()
    fetchWAStatus()
    startRealtimeSubscription()
  }, [fetchConversacionesBootstrap, fetchOperadores, fetchWAStatus, startRealtimeSubscription])

  // Limpiar estado ante cambio de usuario o cierre de sesión (incluyendo otras pestañas)
  useEffect(() => {
    if (!currentUserId) {
      resetAllState()
    }
  }, [currentUserId, resetAllState])

  useEffect(() => {
    const { data: authListener } = supabase.auth.onAuthStateChange((event, session) => {
      if (event === 'TOKEN_REFRESHED' && session?.access_token) {
        supabase.realtime.setAuth(session.access_token)
      } else if (event === 'SIGNED_OUT') {
        resetAllState()
      }
    })
    return () => {
      authListener?.subscription?.unsubscribe()
    }
  }, [resetAllState])

  // Sincronización incremental al volver a la pestaña tras >15s de inactividad o reconexión
  useEffect(() => {
    const onVisibilityChange = () => {
      if (!initializedRef.current || document.visibilityState !== 'visible') return
      const elapsed = Date.now() - lastEventOrSyncMsRef.current
      if (elapsed > VISIBILITY_SYNC_THRESHOLD_MS || !realtimeConnectedRef.current) {
        syncIncremental()
        fetchWAStatus()
      }
    }
    document.addEventListener('visibilitychange', onVisibilityChange)
    return () => document.removeEventListener('visibilitychange', onVisibilityChange)
  }, [fetchWAStatus, syncIncremental])

  useEffect(() => {
    return () => {
      if (channelRef.current) {
        supabase.removeChannel(channelRef.current)
        channelRef.current = null
      }
    }
  }, [])

  return (
    <ChatInboxContext.Provider
      value={{
        conversaciones,
        setConversaciones,
        metricasGlobales,
        setMetricasGlobales,
        operadores,
        setOperadores,
        cargandoOperadores,
        cargandoConversaciones,
        setCargandoConversaciones,
        selectedConvId,
        setSelectedConvId,
        activeTab,
        setActiveTab,
        filtroOperadorId,
        setFiltroOperadorId,
        searchQuery,
        setSearchQuery,
        searchResults,
        setSearchResults,
        searchingServer,
        draftsByConv,
        setDraftForConv,
        waStatus,
        setWaStatus,
        hasMoreActivas,
        setHasMoreActivas,
        hasMoreArchivadas,
        setHasMoreArchivadas,
        realtimeConnected,
        messagesVersion,
        messagesCacheRef,
        hasMoreMessagesByConv,
        cursorByConvRef,
        staleThreadsRef,
        getCachedMessages,
        setThreadMessages,
        ensureInitialized,
        fetchConversacionesBootstrap,
        syncIncremental,
        refreshMetricas,
        fetchWAStatus,
        loadMoreActivas,
        searchArchivedServerSide,
      }}
    >
      {children}
    </ChatInboxContext.Provider>
  )
}

export function useChatInbox() {
  const ctx = useContext(ChatInboxContext)
  if (!ctx) {
    throw new Error('useChatInbox debe usarse dentro de ChatInboxProvider')
  }
  return ctx
}
