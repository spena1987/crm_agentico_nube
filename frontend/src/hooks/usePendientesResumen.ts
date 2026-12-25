'use client'

import { useCallback, useEffect, useRef, useState } from 'react'
import { pendientesMedicosApi, ResumenPendientes } from '@/lib/pendientesMedicosApi'

const EMPTY_RESUMEN: ResumenPendientes = {
  pendientes_medicos: 0,
  firmas_pendientes: 0,
  observados_recepcion: 0,
  devoluciones_pendientes: 0,
  demorados_count: 0,
  demorados_observados: 0,
  demorados_devoluciones: 0,
  total_badge: 0,
  puede_ver_pedidos: false,
  puede_ver_firmas: false,
  puede_crear: false,
  puede_ver_observados: false,
}

export function computeNextPollingDelayMs(): number {
  // 25s con jitter aleatorio (22s–28s) para evitar picos sincronizados
  return 22000 + Math.floor(Math.random() * 6000)
}

export function usePendientesResumen(enabled: boolean) {
  const [resumen, setResumen] = useState<ResumenPendientes>(EMPTY_RESUMEN)
  const [loading, setLoading] = useState(false)
  const timerRef = useRef<ReturnType<typeof setTimeout> | null>(null)
  const mountedRef = useRef(true)

  const clearScheduled = useCallback(() => {
    if (timerRef.current) {
      clearTimeout(timerRef.current)
      timerRef.current = null
    }
  }, [])

  const fetchResumen = useCallback(async () => {
    if (!enabled) return
    setLoading(true)
    try {
      const data = await pendientesMedicosApi.getResumen()
      if (mountedRef.current) setResumen(data)
    } catch {
      // Silencioso en polling de fondo; se reintentará en el próximo ciclo
    } finally {
      if (mountedRef.current) setLoading(false)
    }
  }, [enabled])

  const scheduleNext = useCallback(() => {
    clearScheduled()
    if (!enabled) return
    if (typeof document !== 'undefined' && document.visibilityState !== 'visible') return
    timerRef.current = setTimeout(async () => {
      await fetchResumen()
      scheduleNext()
    }, computeNextPollingDelayMs())
  }, [clearScheduled, enabled, fetchResumen])

  useEffect(() => {
    mountedRef.current = true
    if (!enabled) {
      clearScheduled()
      setResumen(EMPTY_RESUMEN)
      return
    }

    void fetchResumen().then(() => scheduleNext())

    const onVisibilityChange = () => {
      if (document.visibilityState === 'visible') {
        void fetchResumen().then(() => scheduleNext())
      } else {
        clearScheduled()
      }
    }

    document.addEventListener('visibilitychange', onVisibilityChange)
    return () => {
      mountedRef.current = false
      clearScheduled()
      document.removeEventListener('visibilitychange', onVisibilityChange)
    }
  }, [enabled, fetchResumen, scheduleNext, clearScheduled])

  const refreshResumen = useCallback(async () => {
    await fetchResumen()
    scheduleNext()
  }, [fetchResumen, scheduleNext])

  return { resumen, loading, refreshResumen }
}
