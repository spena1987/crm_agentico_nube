'use client'

import React from 'react'
import { PacienteData, RecetaFarmacos } from '../types'
import CompositorRecetaElectronica from '../../prescripciones/CompositorRecetaElectronica'
import HistorialPrescripcionesPaciente from '../../prescripciones/HistorialPrescripcionesPaciente'
import { PrescripcionElectronica, SesionGeclisaEstado } from '@/lib/prescripcionesApi'

interface TabRecetasMedicamentosProps {
  paciente: PacienteData
  recetas: RecetaFarmacos[]
  consultaId?: string
  diagnosticoInicial?: string
  prescripciones?: PrescripcionElectronica[]
  sesionGeclisa?: SesionGeclisaEstado | null
  onSolicitarLoginGeclisa?: () => void
  onRefreshPrescripciones?: () => void
  onAddReceta?: (receta: Omit<RecetaFarmacos, 'id' | 'paciente_id'>) => Promise<void>
  onDeleteReceta?: (id: string) => Promise<void>
  onImprimirReceta?: (receta: RecetaFarmacos) => void
}

export default function TabRecetasMedicamentos({
  paciente,
  recetas,
  consultaId,
  diagnosticoInicial = '',
  prescripciones = [],
  sesionGeclisa = null,
  onSolicitarLoginGeclisa,
  onRefreshPrescripciones,
}: TabRecetasMedicamentosProps) {
  return (
    <div className="space-y-6">
      <CompositorRecetaElectronica
        pacienteId={paciente.id}
        pacienteDni={paciente.dni}
        pacienteTelefono={paciente.telefono}
        consultaId={consultaId}
        diagnosticoInicial={diagnosticoInicial}
        sesionGeclisa={sesionGeclisa}
        onSolicitarLoginGeclisa={() => onSolicitarLoginGeclisa && onSolicitarLoginGeclisa()}
        onEmitida={() => {
          if (onRefreshPrescripciones) onRefreshPrescripciones()
        }}
      />

      <div className="space-y-2">
        <h5 className="text-xs font-bold uppercase tracking-wider text-slate-600">
          Historial de Recetas de Medicamentos
        </h5>
        <HistorialPrescripcionesPaciente
          prescripciones={prescripciones}
          legacyRecetas={recetas}
          soloTipos={['receta']}
          onUpdated={() => onRefreshPrescripciones && onRefreshPrescripciones()}
          onSolicitarLoginGeclisa={() => onSolicitarLoginGeclisa && onSolicitarLoginGeclisa()}
        />
      </div>
    </div>
  )
}
