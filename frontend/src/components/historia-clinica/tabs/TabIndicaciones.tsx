'use client'

import React from 'react'
import { ConsultaOftalmo, PacienteData } from '../types'
import CompositorIndicacionCertificado from '../../prescripciones/CompositorIndicacionCertificado'
import HistorialPrescripcionesPaciente from '../../prescripciones/HistorialPrescripcionesPaciente'
import { PrescripcionElectronica, SesionGeclisaEstado } from '@/lib/prescripcionesApi'

interface TabIndicacionesProps {
  paciente: PacienteData
  consultaId?: string
  consultaActiva?: ConsultaOftalmo
  prescripciones?: PrescripcionElectronica[]
  legacyIndicaciones?: any[]
  sesionGeclisa?: SesionGeclisaEstado | null
  onSolicitarLoginGeclisa?: () => void
  onRefreshPrescripciones?: () => void
  onImprimirTexto?: (titulo: string, texto: string) => void
}

export default function TabIndicaciones({
  paciente,
  consultaId,
  consultaActiva,
  prescripciones = [],
  legacyIndicaciones = [],
  sesionGeclisa = null,
  onSolicitarLoginGeclisa,
  onRefreshPrescripciones,
}: TabIndicacionesProps) {
  return (
    <div className="space-y-6">
      <CompositorIndicacionCertificado
        pacienteId={paciente.id}
        pacienteDni={paciente.dni}
        pacienteTelefono={paciente.telefono}
        consultaId={consultaId}
        indicacionesEvolucion={consultaActiva?.indicaciones_texto || null}
        sesionGeclisa={sesionGeclisa}
        onSolicitarLoginGeclisa={() => onSolicitarLoginGeclisa && onSolicitarLoginGeclisa()}
        onEmitida={() => {
          if (onRefreshPrescripciones) onRefreshPrescripciones()
        }}
      />

      <div className="space-y-2">
        <h5 className="text-xs font-bold uppercase tracking-wider text-slate-600">
          Historial de Indicaciones y Certificados
        </h5>
        <HistorialPrescripcionesPaciente
          prescripciones={prescripciones}
          legacyIndicaciones={legacyIndicaciones}
          soloTipos={['indicacion', 'certificado']}
          onUpdated={() => onRefreshPrescripciones && onRefreshPrescripciones()}
          onSolicitarLoginGeclisa={() => onSolicitarLoginGeclisa && onSolicitarLoginGeclisa()}
        />
      </div>
    </div>
  )
}
