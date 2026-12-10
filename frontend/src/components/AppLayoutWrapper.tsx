'use client'

import React, { useEffect } from 'react'
import { usePathname, useRouter } from 'next/navigation'
import { useAuth } from '@/context/AuthContext'
import Navigation from '@/components/Navigation'
import IdleTimeoutManager from '@/components/auth/IdleTimeoutManager'
import ModuleRouteGuard from '@/components/auth/ModuleRouteGuard'
import { PermissionsProvider } from '@/context/PermissionsContext'
import { ChatInboxProvider } from '@/context/ChatInboxContext'
import UrgentSurgeryGlobalBanner from '@/components/notifications/UrgentSurgeryGlobalBanner'
import ClientErrorBoundary from '@/components/common/ClientErrorBoundary'
import { isChunkLoadError, reportClientError, tryAutoRecoverChunkError } from '@/lib/clientErrorHandler'
import { Loader2 } from 'lucide-react'

export default function AppLayoutWrapper({
  children,
}: {
  children: React.ReactNode
}) {
  const { user, loading } = useAuth()
  const pathname = usePathname()
  const router = useRouter()

  const isLoginPage = pathname === '/login'
  const isAuthEmergencyPage = pathname?.startsWith('/auth/acceso-urgencia')
  const isPublicConsentPage = pathname?.startsWith('/consentimiento')
  const isPublicSurveyPage = pathname?.startsWith('/e/')
  const isLegalPage = 
    pathname === '/politica-privacidad' || 
    pathname === '/privacy-policy' || 
    pathname === '/terminos-condiciones' || 
    pathname === '/eliminacion-datos'
  const isPublicOpenPage = isLoginPage || isAuthEmergencyPage || isPublicConsentPage || isPublicSurveyPage || isLegalPage

  useEffect(() => {
    if (!loading && !user && !isPublicOpenPage) {
      router.push('/login')
    }
  }, [user, loading, isPublicOpenPage, router])

  // Recuperación automática ante ChunkLoadError tras despliegues nuevos en Vercel
  useEffect(() => {
    const handleWindowError = (event: ErrorEvent) => {
      const err = event.error || event.message
      if (isChunkLoadError(err)) {
        const recargando = tryAutoRecoverChunkError(err)
        reportClientError(err, {
          pathname: pathname || undefined,
          source: recargando ? 'window.error(auto-reload)' : 'window.error',
          userEmail: user?.email || undefined,
        })
      }
    }
    const handleUnhandledRejection = (event: PromiseRejectionEvent) => {
      if (isChunkLoadError(event.reason)) {
        const recargando = tryAutoRecoverChunkError(event.reason)
        reportClientError(event.reason, {
          pathname: pathname || undefined,
          source: recargando ? 'unhandledrejection(auto-reload)' : 'unhandledrejection',
          userEmail: user?.email || undefined,
        })
      }
    }
    window.addEventListener('error', handleWindowError)
    window.addEventListener('unhandledrejection', handleUnhandledRejection)
    return () => {
      window.removeEventListener('error', handleWindowError)
      window.removeEventListener('unhandledrejection', handleUnhandledRejection)
    }
  }, [pathname, user?.email])

  // Si estamos en una página pública, renderizamos sin navegación de CRM
  if (isPublicOpenPage) {
    return <>{children}</>
  }

  // Si aún está validando la sesión
  if (loading) {
    return (
      <div className="flex h-screen w-screen items-center justify-center bg-[var(--background)]">
        <div className="flex flex-col items-center gap-3">
          <Loader2 size={36} className="text-blue-600 animate-spin" />
          <p className="text-sm font-medium text-[var(--secondary)]">
            Comprobando autenticación...
          </p>
        </div>
      </div>
    )
  }

  // Si no está autenticado y aún no ha completado el push
  if (!user) {
    return null
  }

  // Usuario autenticado en el CRM con monitor de inactividad activo y banner global de urgencias
  return (
    <PermissionsProvider>
      <ChatInboxProvider>
        <div className="flex flex-col h-[100dvh] w-full max-w-full overflow-hidden bg-[var(--background)] min-w-0">
          <UrgentSurgeryGlobalBanner />
          <div className="flex flex-1 w-full max-w-full overflow-hidden min-w-0 min-h-0">
            <IdleTimeoutManager />
            <Navigation />
            <main className="flex-1 flex flex-col min-w-0 min-h-0 h-full overflow-y-auto overflow-x-hidden relative panel-scroll">
              <ClientErrorBoundary pathname={pathname} userEmail={user?.email}>
                <ModuleRouteGuard>
                  {children}
                </ModuleRouteGuard>
              </ClientErrorBoundary>
            </main>
          </div>
        </div>
      </ChatInboxProvider>
    </PermissionsProvider>
  )
}
