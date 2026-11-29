import type { Metadata } from 'next'
import { Outfit, Plus_Jakarta_Sans } from 'next/font/google'
import { AuthProvider } from '@/context/AuthContext'
import AppLayoutWrapper from '@/components/AppLayoutWrapper'
import WebVitalsReporter from '@/components/common/WebVitalsReporter'
import './globals.css'

const plusJakartaSans = Plus_Jakarta_Sans({
  subsets: ['latin'],
  weight: ['400', '500', '600', '700'],
  display: 'optional',
  variable: '--font-jakarta',
})

const outfit = Outfit({
  subsets: ['latin'],
  weight: ['400', '500', '600', '700'],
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
