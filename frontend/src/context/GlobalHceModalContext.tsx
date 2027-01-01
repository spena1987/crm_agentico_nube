'use client'

import React, { createContext, useCallback, useContext, useRef, useState } from 'react'
import dynamic from 'next/dynamic'
import { Loader2, AlertCircle, X } from 'lucide-react'
import { supabase } from '@/lib/supabase'

const ModalHistoriaClinica = dynamic(() => import('@/components/ModalHistoriaClinica'), {
  ssr: false,
})

interface HcePacienteState {
  id: string
  nombre: string
  dni?: string | null
  geclisa_ficha_id?: number | null
  nro_hc?: string | null
  telefono?: string
  fecha_nacimiento?: string | null
  sexo?: string | null
  obra_social?: string | null
  plan_cobertura?: string | null
  nro_afiliado?: string | null
  direccion?: string | null
}

interface GlobalHceModalContextValue {
  openPatientHce: (pacienteId: string, onAfterClose?: () => void) => Promise<void>
  closePatientHce: () => void
  isOpen: boolean
}

const GlobalHceModalContext = createContext<GlobalHceModalContextValue>({
  openPatientHce: async () => {},
  closePatientHce: () => {},
  isOpen: false,
})

export function useGlobalHceModal() {
  return useContext(GlobalHceModalContext)
}

export function GlobalHceModalProvider({ children }: { children: React.ReactNode }) {
  const [paciente, setPaciente] = useState<HcePacienteState | null>(null)
  const [loading, setLoading] = useState(false)
  const [errorMsg, setErrorMsg] = useState<string | null>(null)
  const afterCloseRef = useRef<(() => void) | null>(null)

  const closePatientHce = useCallback(() => {
    setPaciente(null)
    setErrorMsg(null)
    const cb = afterCloseRef.current
    afterCloseRef.current = null
    if (cb) cb()
  }, [])

  const openPatientHce = useCallback(
    async (pacienteId: string, onAfterClose?: () => void) => {
      if (!pacienteId) return
      // Evitar apertura duplicada simultánea
      if (paciente?.id === pacienteId) return

      afterCloseRef.current = onAfterClose || null
      setLoading(true)
      setErrorMsg(null)
      try {
        const { data, error } = await (supabase as any)
          .from('pacientes')
          .select(
            'id, nombre, dni, geclisa_ficha_id, nro_hc, telefono, fecha_nacimiento, sexo, obra_social, plan_cobertura, nro_afiliado, direccion'
          )
          .eq('id', pacienteId)
          .limit(1)
          .single()

        if (error || !data) {
          setErrorMsg('No se pudo cargar la ficha del paciente para abrir la Historia Clínica.')
          return
        }

        setPaciente({
          id: data.id,
          nombre: data.nombre || 'Paciente',
          dni: data.dni,
          geclisa_ficha_id: data.geclisa_ficha_id,
          nro_hc: data.nro_hc,
          telefono: data.telefono || undefined,
          fecha_nacimiento: data.fecha_nacimiento,
          sexo: data.sexo,
          obra_social: data.obra_social,
          plan_cobertura: data.plan_cobertura,
          nro_afiliado: data.nro_afiliado,
          direccion: data.direccion,
        })
      } catch {
        setErrorMsg('Error inesperado consultando datos del paciente.')
      } finally {
        setLoading(false)
      }
    },
    [paciente?.id]
  )

  return (
    <GlobalHceModalContext.Provider
      value={{
        openPatientHce,
        closePatientHce,
        isOpen: Boolean(paciente),
      }}
    >
      {children}

      {loading && (
        <div className="fixed inset-0 z-[70] flex items-center justify-center bg-black/40 backdrop-blur-xs">
          <div className="bg-[var(--card)] border border-[var(--border)] rounded-2xl px-5 py-4 flex items-center gap-3 shadow-xl">
            <Loader2 size={18} className="animate-spin text-blue-600" />
            <span className="text-xs font-semibold text-[var(--foreground)]">
              Abriendo Historia Clínica...
            </span>
          </div>
        </div>
      )}

      {errorMsg && (
        <div className="fixed bottom-4 right-4 z-[70] max-w-sm bg-rose-50 dark:bg-rose-950/90 border border-rose-200 dark:border-rose-800 rounded-xl p-3 shadow-lg flex items-start gap-2.5 text-xs text-rose-700 dark:text-rose-200">
          <AlertCircle size={16} className="shrink-0 mt-0.5" />
          <span className="flex-1">{errorMsg}</span>
          <button
            type="button"
            onClick={() => setErrorMsg(null)}
            className="text-rose-500 hover:text-rose-700"
          >
            <X size={14} />
          </button>
        </div>
      )}

      {paciente && (
        <ModalHistoriaClinica
          isOpen={true}
          onClose={closePatientHce}
          paciente={paciente}
        />
      )}
    </GlobalHceModalContext.Provider>
  )
}
