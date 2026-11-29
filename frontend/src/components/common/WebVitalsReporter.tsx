'use client'

import { useReportWebVitals } from 'next/web-vitals'

const THRESHOLDS: Record<string, number> = {
  LCP: 2500,
  INP: 200,
  CLS: 0.1,
}

export default function WebVitalsReporter() {
  useReportWebVitals((metric) => {
    if (typeof window === 'undefined') return

    const store = ((window as any).__CRM_WEB_VITALS__ =
      (window as any).__CRM_WEB_VITALS__ || {})
    store[metric.name] = {
      value: metric.value,
      rating: metric.rating,
      id: metric.id,
      path: window.location.pathname,
    }

    const limit = THRESHOLDS[metric.name]
    if (limit !== undefined && metric.value > limit) {
      console.warn(
        `[WebVitals] ${metric.name}=${metric.value.toFixed(metric.name === 'CLS' ? 3 : 0)} supera umbral (${limit}) en ${window.location.pathname}`
      )
    }
  })

  return null
}
