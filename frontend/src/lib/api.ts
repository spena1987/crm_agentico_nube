/**
 * Configuración centralizada de la URL del Backend (FastAPI / Railway)
 * y cliente HTTP autenticado con Bearer Token de Supabase Auth.
 */
import { supabase } from './supabase'

const rawBackendUrl = 
  process.env.NEXT_PUBLIC_BACKEND_URL || 
  process.env.NEXT_PUBLIC_API_URL || 
  (typeof window !== 'undefined' && window.location.hostname !== 'localhost' && window.location.hostname !== '127.0.0.1'
    ? 'https://crmagenticonube-production.up.railway.app'
    : '');


const formatUrl = (url: string) => {
  let clean = (url || '').trim()
  if (!clean) return '' // Permite que el cliente use rutas relativas /api/... manejadas por el proxy rewrites de Next.js
  if (!clean.startsWith('http://') && !clean.startsWith('https://')) {
    clean = `https://${clean}`
  }
  // Eliminar barras finales y sufijo /api accidental si el usuario lo incluyó en Vercel
  clean = clean.replace(/\/+$/, '')
  if (clean.endsWith('/api')) {
    clean = clean.slice(0, -4)
  }
  return clean
}

export const BACKEND_URL = formatUrl(rawBackendUrl);

let activeRefreshPromise: Promise<any> | null = null
let refreshFailedUntil = 0

async function refreshSessionDeduped(): Promise<any | null> {
  if (Date.now() < refreshFailedUntil) {
    return null
  }
  if (activeRefreshPromise) {
    return activeRefreshPromise
  }
  activeRefreshPromise = (async () => {
    try {
      const { data, error } = await supabase.auth.refreshSession()
      if (error || !data?.session) {
        refreshFailedUntil = Date.now() + 30000
        return null
      }
      refreshFailedUntil = 0
      return data.session
    } catch {
      refreshFailedUntil = Date.now() + 30000
      return null
    } finally {
      activeRefreshPromise = null
    }
  })()
  return activeRefreshPromise
}

/**
 * Obtiene los encabezados de autenticación con el JWT actual de la sesión de Supabase
 * o el token de acceso oficial del proyecto si no hay sesión individual iniciada.
 */
export async function getAuthHeaders(customHeaders: HeadersInit = {}): Promise<Record<string, string>> {
  const headers: Record<string, string> = {
    'Content-Type': 'application/json',
  }

  // Si customHeaders ya tiene propiedades, mezclarlas
  if (customHeaders instanceof Headers) {
    customHeaders.forEach((val, key) => { headers[key] = val })
  } else if (Array.isArray(customHeaders)) {
    customHeaders.forEach(([key, val]) => { headers[key] = val })
  } else if (typeof customHeaders === 'object' && customHeaders !== null) {
    Object.assign(headers, customHeaders)
  }

  try {
    let session = (await supabase.auth.getSession()).data.session
    // Proactivamente refrescar token de forma serializada si caduca en menos de 60 segundos
    if (session?.expires_at && session.expires_at * 1000 < Date.now() + 60000) {
      const refreshedSession = await refreshSessionDeduped()
      if (refreshedSession) {
        session = refreshedSession
      }
    }

    if (session?.access_token) {
      headers['Authorization'] = `Bearer ${session.access_token}`
    }
  } catch (err) {
    console.warn('No se pudo recuperar token de sesión para la petición API:', err)
  }

  return headers
}

export interface ApiFetchOptions extends RequestInit {
  timeoutMs?: number
  retryOnNetworkError?: boolean
}

/**
 * Wrapper de fetch que inyecta automáticamente la URL del backend, token Bearer,
 * timeout adaptativo configurable y reintento resiliente ante micro-cortes de red o 401.
 */
export async function apiFetch(endpoint: string, options: ApiFetchOptions = {}): Promise<Response> {
  const fullUrl = endpoint.startsWith('http://') || endpoint.startsWith('https://')
    ? endpoint
    : `${BACKEND_URL}${endpoint.startsWith('/') ? '' : '/'}${endpoint}`

  const method = (options.method || 'GET').toUpperCase()
  const isIdempotent = method === 'GET' || method === 'HEAD'
  const isFormData = typeof FormData !== 'undefined' && options.body instanceof FormData
  // Dar 60s por defecto a envíos con FormData (archivos) y 15s a llamadas JSON livianas
  const timeoutMs = options.timeoutMs ?? (isFormData ? 60000 : 15000)
  // Por seguridad clínica y estándar HTTP (RFC 7230), solo reintentar automáticamente
  // métodos idempotentes (GET/HEAD) ante micro-cortes. Nunca reintentar mutaciones (POST/PUT/DELETE)
  // a menos que el llamador lo configure expresamente.
  const retryOnNetworkError = options.retryOnNetworkError ?? isIdempotent

  const baseHeaders: Record<string, string> = isFormData ? {} : { 'Content-Type': 'application/json' }
  const authHeaders = await getAuthHeaders(options.headers || baseHeaders)
  if (isFormData) {
    delete authHeaders['Content-Type'] // Dejar que el navegador configure el boundary multipart
  }

  const executeFetch = async (headers: Record<string, string>) => {
    const externalSignal = options.signal
    let timeoutController: AbortController | null = null
    let onExternalAbort: (() => void) | null = null
    let signal = externalSignal

    if (typeof AbortController !== 'undefined') {
      timeoutController = new AbortController()
      signal = timeoutController.signal
      if (externalSignal) {
        if (externalSignal.aborted) {
          timeoutController.abort()
        } else {
          onExternalAbort = () => timeoutController?.abort()
          externalSignal.addEventListener('abort', onExternalAbort, { once: true })
        }
      }
    }

    const timeoutId = timeoutController ? setTimeout(() => timeoutController?.abort(), timeoutMs) : null

    try {
      return await fetch(fullUrl, {
        ...options,
        signal,
        headers,
      })
    } finally {
      if (timeoutId) clearTimeout(timeoutId)
      if (externalSignal && onExternalAbort) {
        externalSignal.removeEventListener('abort', onExternalAbort)
      }
    }
  }

  let res: Response
  try {
    res = await executeFetch(authHeaders)
  } catch (err: any) {
    const isExternalAbort = Boolean(options.signal?.aborted)
    if (isExternalAbort) {
      throw err
    }
    const isAbort = err?.name === 'AbortError' || (typeof err?.message === 'string' && err.message.toLowerCase().includes('aborted'))
    // Nunca reintentar si el error fue un corte por timeout de AbortController ni en mutaciones
    if (retryOnNetworkError && !isAbort) {
      await new Promise(r => setTimeout(r, 800))
      const freshHeaders = await getAuthHeaders(options.headers || baseHeaders)
      if (isFormData) delete freshHeaders['Content-Type']
      res = await executeFetch(freshHeaders)
    } else {
      if (isAbort) {
        throw new Error(
          `La petición superó el tiempo máximo de espera (${Math.round(timeoutMs / 1000)}s). El servidor aún puede estar procesando el archivo en segundo plano; revise el historial antes de reintentar.`
        )
      }
      throw err
    }
  }

  // Si retorna 401, reintentar una sola vez tras renovar sesión de forma serializada
  // (excepto cuando el backend informa expiración/falta de sesión Geclisa del médico)
  if (res.status === 401) {
    let isGeclisaSessionError = false
    try {
      const cloned = await res.clone().json()
      const errCode = cloned?.detail?.code
      if (errCode === 'GECLISA_SESSION_REQUIRED' || errCode === 'GECLISA_SESSION_EXPIRED') {
        isGeclisaSessionError = true
      }
    } catch {
      // Ignorar si el cuerpo no es JSON
    }

    if (!isGeclisaSessionError) {
      try {
        const refreshedSession = await refreshSessionDeduped()
        if (refreshedSession?.access_token) {
          const retryHeaders = { ...authHeaders, Authorization: `Bearer ${refreshedSession.access_token}` }
          res = await executeFetch(retryHeaders)
        }
      } catch {
        // Si falla renovación, retornar respuesta 401 original
      }
    }
  }

  return res
}

// Interceptor global en entorno de navegador para inyectar automáticamente Bearer token
// en cualquier llamada fetch a /api/* o a BACKEND_URL
if (typeof window !== 'undefined' && !(window as any).__MEDCRM_FETCH_INTERCEPTOR__) {
  (window as any).__MEDCRM_FETCH_INTERCEPTOR__ = true
  const originalFetch = window.fetch

  window.fetch = async function (input: RequestInfo | URL, init?: RequestInit) {
    const url = typeof input === 'string' 
      ? input 
      : (input instanceof URL ? input.href : (input as Request).url || '')

    const isApiCall = url.startsWith('/api/') || (BACKEND_URL && url.startsWith(BACKEND_URL))
    const isPublic = url.includes('/api/consentimiento-publico') || url.includes('/api/encuestas-publico/') || url.includes('/static/')

    if (isApiCall && !isPublic) {
      try {
        let token: string | null = null
        try {
          let session = (await supabase.auth.getSession()).data.session
          if (session?.expires_at && session.expires_at * 1000 < Date.now() + 60000) {
            const refreshedSession = await refreshSessionDeduped()
            session = refreshedSession || session
          }
          token = session?.access_token || null
        } catch {
          // ignore
        }

        if (token) {
          const headers = new Headers(init?.headers || (input instanceof Request ? input.headers : {}))
          if (!headers.has('Authorization') && !headers.has('authorization')) {
            headers.set('Authorization', `Bearer ${token}`)
          }
          
          let res = await originalFetch(input, { ...init, headers })

          // Reintento resiliente ante 401 (token expirado durante la sesión, con mutex)
          if (res.status === 401) {
            try {
              const refreshedSession = await refreshSessionDeduped()
              if (refreshedSession?.access_token) {
                const retryHeaders = new Headers(headers)
                retryHeaders.set('Authorization', `Bearer ${refreshedSession.access_token}`)
                res = await originalFetch(input, { ...init, headers: retryHeaders })
              }
            } catch {
              // si falla refresco, devolver 401
            }
          }

          return res
        }
      } catch (err) {
        // Si hay error recuperando sesión, continuar con llamada original
      }
    }

    return originalFetch(input, init)
  }
}

