'use client'

import { useState, useEffect, useRef, useCallback } from 'react'
import { useRouter } from 'next/navigation'
import { useAuth } from '@/context/AuthContext'

interface SecurityConfig {
  inactividad_minutos: number
  aviso_segundos: number
  inactividad_habilitada: boolean
}

const LAST_ACTIVITY_KEY = 'crm_last_activity_at'

function readStoredLastActivity(): number | null {
  if (typeof window === 'undefined') return null
  try {
    const raw = window.localStorage.getItem(LAST_ACTIVITY_KEY)
    if (!raw) return null
    const parsed = Number(raw)
    return Number.isFinite(parsed) && parsed > 0 ? parsed : null
  } catch {
    return null
  }
}

function writeStoredLastActivity(timestamp: number): void {
  if (typeof window === 'undefined') return
  try {
    window.localStorage.setItem(LAST_ACTIVITY_KEY, String(timestamp))
  } catch {
    // ignore storage errors
  }
}

function clearStoredLastActivity(): void {
  if (typeof window === 'undefined') return
  try {
    window.localStorage.removeItem(LAST_ACTIVITY_KEY)
  } catch {
    // ignore storage errors
  }
}

export function useIdleTimeout() {
  const { user, signOut } = useAuth()
  const router = useRouter()

  const [config, setConfig] = useState<SecurityConfig>({
    inactividad_minutos: 20,
    aviso_segundos: 60,
    inactividad_habilitada: false,
  })
  const [configLoaded, setConfigLoaded] = useState(false)

  const [showWarning, setShowWarning] = useState(false)
  const [remainingSeconds, setRemainingSeconds] = useState(60)

  // Referencias para temporizadores
  const warningTimerRef = useRef<NodeJS.Timeout | null>(null)
  const countdownIntervalRef = useRef<NodeJS.Timeout | null>(null)
  const lastActivityRef = useRef<number>(Date.now())
  const broadcastChannelRef = useRef<BroadcastChannel | null>(null)
  const configChannelRef = useRef<BroadcastChannel | null>(null)

  // 1. Cargar configuración de seguridad desde la API
  const fetchConfig = useCallback(async () => {
    try {
      const res = await fetch('/api/settings/security')
      const data = await res.json()
      if (data.config) {
        setConfig({
          inactividad_minutos: Number(data.config.inactividad_minutos ?? 20),
          aviso_segundos: Number(data.config.aviso_segundos ?? 60),
          inactividad_habilitada: Boolean(data.config.inactividad_habilitada ?? false),
        })
      }
    } catch (err) {
      console.error('Error cargando configuración de seguridad:', err)
    } finally {
      setConfigLoaded(true)
    }
  }, [])

  useEffect(() => {
    fetchConfig()
  }, [fetchConfig])

  // 2. Manejar cierre de sesión por inactividad
  const handlePerformLogout = useCallback(async () => {
    // Limpiar temporizadores y marca de actividad persistida
    if (warningTimerRef.current) clearTimeout(warningTimerRef.current)
    if (countdownIntervalRef.current) clearInterval(countdownIntervalRef.current)
    clearStoredLastActivity()
    setShowWarning(false)

    try {
      await signOut()
      router.push('/login?reason=inactivity')
    } catch (err) {
      console.error('Error al cerrar sesión por inactividad:', err)
      router.push('/login?reason=inactivity')
    }
  }, [signOut, router])

  // 3. Iniciar la cuenta regresiva del modal de advertencia
  const startWarningCountdown = useCallback(() => {
    setShowWarning(true)
    const warningDuration = config.aviso_segundos || 60
    setRemainingSeconds(warningDuration)

    if (countdownIntervalRef.current) clearInterval(countdownIntervalRef.current)

    const startTime = Date.now()
    countdownIntervalRef.current = setInterval(() => {
      const elapsedSeconds = Math.floor((Date.now() - startTime) / 1000)
      const left = warningDuration - elapsedSeconds

      if (left <= 0) {
        if (countdownIntervalRef.current) clearInterval(countdownIntervalRef.current)
        handlePerformLogout()
      } else {
        setRemainingSeconds(left)
      }
    }, 500)
  }, [config.aviso_segundos, handlePerformLogout])

  // 4. Reiniciar ciclo de inactividad (reset timers)
  const resetTimer = useCallback(
    (syncWithOtherTabs = true, activityTimestamp?: number) => {
      if (!config.inactividad_habilitada || !user) return

      const now = activityTimestamp ?? Date.now()
      lastActivityRef.current = now
      writeStoredLastActivity(now)

      // Si el modal estaba abierto, cerrarlo y limpiar el intervalo
      setShowWarning(false)
      if (countdownIntervalRef.current) {
        clearInterval(countdownIntervalRef.current)
        countdownIntervalRef.current = null
      }
      if (warningTimerRef.current) {
        clearTimeout(warningTimerRef.current)
        warningTimerRef.current = null
      }

      // Tiempo antes de mostrar la advertencia = (inactividad_minutos * 60 - aviso_segundos) * 1000
      const totalIdleMs = config.inactividad_minutos * 60 * 1000
      const warningMs = config.aviso_segundos * 1000
      const elapsedMs = Math.max(0, Date.now() - now)
      const timeBeforeWarning = Math.max(5000, totalIdleMs - warningMs - elapsedMs)

      warningTimerRef.current = setTimeout(() => {
        startWarningCountdown()
      }, timeBeforeWarning)

      // Notificar a otras pestañas mediante BroadcastChannel
      if (syncWithOtherTabs && broadcastChannelRef.current) {
        broadcastChannelRef.current.postMessage({ type: 'ACTIVITY_PING', timestamp: now })
      }
    },
    [config, user, startWarningCountdown]
  )

  // 5. Inicializar listeners de actividad y canales de sincronización
  useEffect(() => {
    if (!user || !configLoaded || !config.inactividad_habilitada) {
      if (warningTimerRef.current) clearTimeout(warningTimerRef.current)
      if (countdownIntervalRef.current) clearInterval(countdownIntervalRef.current)
      setShowWarning(false)
      return
    }

    const totalMaxIdleMs = config.inactividad_minutos * 60 * 1000
    const storedLastActivity = readStoredLastActivity()
    if (storedLastActivity !== null && Date.now() - storedLastActivity >= totalMaxIdleMs) {
      // Al abrir Chrome o volver a la pestaña tras haber superado el límite, cerrar sesión de inmediato
      handlePerformLogout()
      return
    }

    // Canal para sincronizar actividad entre pestañas
    if (typeof window !== 'undefined' && 'BroadcastChannel' in window) {
      broadcastChannelRef.current = new BroadcastChannel('crm_idle_sync')
      broadcastChannelRef.current.onmessage = (event) => {
        if (event.data?.type === 'ACTIVITY_PING') {
          // Actividad registrada en otra pestaña, resetear localmente sin volver a emitir ping
          resetTimer(false, Number(event.data.timestamp) || Date.now())
        }
      }

      // Canal para escuchar cambios en los ajustes de seguridad
      configChannelRef.current = new BroadcastChannel('crm_security_config')
      configChannelRef.current.onmessage = (event) => {
        if (event.data?.type === 'CONFIG_UPDATED') {
          fetchConfig()
        }
      }
    }

    // Iniciar temporizador preservando la marca de actividad almacenada si aún no venció
    resetTimer(false, storedLastActivity ?? Date.now())

    // Eventos a escuchar para detectar actividad humana con throttle de 1s
    let lastThrottle = 0
    const handleUserActivity = () => {
      const now = Date.now()
      if (now - lastThrottle > 1000) {
        lastThrottle = now
        resetTimer(true, now)
      }
    }

    const events = ['mousemove', 'mousedown', 'keydown', 'touchstart', 'scroll', 'wheel']
    events.forEach((evt) => window.addEventListener(evt, handleUserActivity, { passive: true }))

    // Al volver a enfocar la ventana / pestaña
    const handleVisibilityChange = () => {
      if (document.visibilityState === 'visible') {
        const latestActivity = Math.max(lastActivityRef.current, readStoredLastActivity() ?? 0)
        const elapsedSinceLastActivity = Date.now() - latestActivity

        if (elapsedSinceLastActivity >= totalMaxIdleMs) {
          handlePerformLogout()
        } else {
          resetTimer(false, latestActivity)
        }
      }
    }
    document.addEventListener('visibilitychange', handleVisibilityChange)

    return () => {
      events.forEach((evt) => window.removeEventListener(evt, handleUserActivity))
      document.removeEventListener('visibilitychange', handleVisibilityChange)

      if (warningTimerRef.current) clearTimeout(warningTimerRef.current)
      if (countdownIntervalRef.current) clearInterval(countdownIntervalRef.current)

      if (broadcastChannelRef.current) {
        broadcastChannelRef.current.close()
        broadcastChannelRef.current = null
      }
      if (configChannelRef.current) {
        configChannelRef.current.close()
        configChannelRef.current = null
      }
    }
  }, [user, config, configLoaded, resetTimer, fetchConfig, handlePerformLogout])

  return {
    showWarning,
    remainingSeconds,
    totalWarningSeconds: config.aviso_segundos,
    continueSession: () => resetTimer(true),
    logoutNow: handlePerformLogout,
  }
}
