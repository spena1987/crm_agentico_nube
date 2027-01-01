'use client'

import React, { useEffect, useState } from 'react'
import { usePathname, useRouter } from 'next/navigation'
import { useAuth } from '@/context/AuthContext'
import Navigation from '@/components/Navigation'
import IdleTimeoutManager from '@/components/auth/IdleTimeoutManager'
import ModuleRouteGuard from '@/components/auth/ModuleRouteGuard'
import { PermissionsProvider } from '@/context/PermissionsContext'
import { ChatInboxProvider } from '@/context/ChatInboxContext'
import { GlobalHceModalProvider } from '@/context/GlobalHceModalContext'
import { AmbientVoiceProvider } from '@/context/AmbientVoiceContext'
import { ClinicalAiProvider } from '@/context/ClinicalAiContext'
import AmbientRecordingBar from '@/components/AmbientRecordingBar'
import ClinicalAiFloatingBar from '@/components/ClinicalAiFloatingBar'
import UrgentSurgeryGlobalBanner from '@/components/notifications/UrgentSurgeryGlobalBanner'
import GlobalTopBar from '@/components/pendientes/GlobalTopBar'
import ModalCrearPedidoMedico from '@/components/pendientes/ModalCrearPedidoMedico'
import BandejaPendientesMedicosDrawer from '@/components/pendientes/BandejaPendientesMedicosDrawer'
import ClientErrorBoundary from '@/components/common/ClientErrorBoundary'
import { usePermissions } from '@/hooks/usePermissions'
import { usePendientesResumen } from '@/hooks/usePendientesResumen'
import { VistaPedidos } from '@/lib/pendientesMedicosApi'
import { isChunkLoadError, reportClientError, tryAutoRecoverChunkError } from '@/lib/clientErrorHandler'
import { Loader2 } from 'lucide-react'

function AuthenticatedShell({
  children,
  pathname,
  userEmail,
}: {
  children: React.ReactNode
  pathname: string | null
  userEmail?: string
}) {
  const { can, isAdmin, loading: permsLoading } = usePermissions()
  const [drawerOpen, setDrawerOpen] = useState(false)
  const [drawerInitialTab, setDrawerInitialTab] = useState<'pedidos' | 'firmas'>('pedidos')
  const [drawerInitialVista, setDrawerInitialVista] = useState<VistaPedidos | undefined>(undefined)
  const [createModalOpen, setCreateModalOpen] = useState(false)

  const canVerPedidos = isAdmin || can('pendientes-medicos', 'ver')
  const canCrear = isAdmin || can('pendientes-medicos', 'crear')
  const canResolver = isAdmin || can('pendientes-medicos', 'resolver')
  const canReasignar = isAdmin || can('pendientes-medicos', 'reasignar')
  const canVerTodos = isAdmin || can('pendientes-medicos', 'ver_todos')
  const canVerFirmas = isAdmin || can('prescripciones', 'ver')
  const showTopBar = !permsLoading && (canVerPedidos || canCrear || canVerFirmas)

  const { resumen, refreshResumen } = usePendientesResumen(showTopBar)

  const ambientVoiceEnabled = process.env.NEXT_PUBLIC_CLINICAL_VOICE_AI_ENABLED === 'true'
  const clinicalAiEnabled = process.env.NEXT_PUBLIC_CLINICAL_AI_ENABLED === 'true'

  return (
    <GlobalHceModalProvider>
      <ClinicalAiProvider enabled={clinicalAiEnabled}>
      <AmbientVoiceProvider enabled={ambientVoiceEnabled}>
        <div className="flex flex-col h-[100dvh] w-full max-w-full overflow-hidden bg-[var(--background)] min-w-0">
        <UrgentSurgeryGlobalBanner />
        <GlobalTopBar
          visible={showTopBar}
          resumen={resumen}
          canCrear={canCrear}
          canVerPedidos={canVerPedidos}
          canVerFirmas={canVerFirmas}
          onOpenNewPedido={() => setCreateModalOpen(true)}
          onOpenDrawer={(tab, vista) => {
            setDrawerInitialTab(tab)
            setDrawerInitialVista(vista)
            setDrawerOpen(true)
          }}
        />
        <div className="flex flex-1 w-full max-w-full overflow-hidden min-w-0 min-h-0">
          <IdleTimeoutManager />
          <Navigation />
          <main className="flex-1 flex flex-col min-w-0 min-h-0 h-full overflow-y-auto overflow-x-hidden relative panel-scroll">
            <ClientErrorBoundary pathname={pathname} userEmail={userEmail}>
              <ModuleRouteGuard>{children}</ModuleRouteGuard>
            </ClientErrorBoundary>
          </main>
        </div>

        <ModalCrearPedidoMedico
          isOpen={createModalOpen}
          onClose={() => setCreateModalOpen(false)}
          onCreated={() => void refreshResumen()}
        />

        <BandejaPendientesMedicosDrawer
          isOpen={drawerOpen}
          initialTab={drawerInitialTab}
          initialVista={drawerInitialVista}
          canVerPedidos={canVerPedidos}
          canVerFirmas={canVerFirmas}
          canCrear={canCrear}
          canResolver={canResolver}
          canReasignar={canReasignar}
          canVerTodos={canVerTodos}
          pendientesMedicosCount={resumen.pendientes_medicos}
          onClose={() => setDrawerOpen(false)}
          onDataChanged={() => void refreshResumen()}
        />
        {ambientVoiceEnabled && <AmbientRecordingBar />}
        {clinicalAiEnabled && <ClinicalAiFloatingBar />}
        </div>
      </AmbientVoiceProvider>
      </ClinicalAiProvider>
    </GlobalHceModalProvider>
  )
}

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
  const isPublicOpenPage =
    isLoginPage || isAuthEmergencyPage || isPublicConsentPage || isPublicSurveyPage || isLegalPage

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

  if (isPublicOpenPage) {
    return <>{children}</>
  }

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

  if (!user) {
    return null
  }

  return (
    <PermissionsProvider>
      <ChatInboxProvider>
        <AuthenticatedShell pathname={pathname} userEmail={user?.email}>
          {children}
        </AuthenticatedShell>
      </ChatInboxProvider>
    </PermissionsProvider>
  )
}
