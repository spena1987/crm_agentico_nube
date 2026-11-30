import type { Metadata } from 'next'
import localFont from 'next/font/local'
import { AuthProvider } from '@/context/AuthContext'
import AppLayoutWrapper from '@/components/AppLayoutWrapper'
import WebVitalsReporter from '@/components/common/WebVitalsReporter'
import './globals.css'

const plusJakartaSans = localFont({
  src: './fonts/plus-jakarta-sans-latin-wght-normal.woff2',
  weight: '400 700',
  display: 'optional',
  variable: '--font-jakarta',
})

const outfit = localFont({
  src: './fonts/outfit-latin-wght-normal.woff2',
  weight: '400 700',
  display: 'optional',
  variable: '--font-outfit',
})

export const metadata: Metadata = {
  title: 'CRM Clínico Nube',
  description: 'Gestión clínica inteligente con integración de agente de WhatsApp.',
}

export default function RootLayout({
  children,
}: {
  children: React.ReactNode
}) {
  return (
    <html lang="es" className={`${plusJakartaSans.variable} ${outfit.variable}`}>
      <body>
        <WebVitalsReporter />
        <AuthProvider>
          <AppLayoutWrapper>{children}</AppLayoutWrapper>
        </AuthProvider>
      </body>
    </html>
  )
}
