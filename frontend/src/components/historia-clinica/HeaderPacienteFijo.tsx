'use client'

import React, { useMemo, useState, useRef, useEffect } from 'react'
import {
  User,
  Shield,
  AlertCircle,
  Phone,
  Calendar,
  CheckCircle,
  HeartPulse,
  Eye,
  Edit3,
  X,
  AlertTriangle,
  MapPin,
  CreditCard
} from 'lucide-react'
import { PacienteData, HistoriaClinicaOftalmo, HceConfigMap } from './types'
import TagSelectorPopover from './TagSelectorPopover'

const OCUPACION_MIRROR_TEXT_CLASSES =
  'col-start-1 row-start-1 w-full min-w-0 whitespace-pre-wrap break-words text-xs font-semibold leading-[1.35] max-h-[68px] p-0'

interface HeaderPacienteFijoProps {
  paciente: PacienteData
  historia: HistoriaClinicaOftalmo
  hceConfig?: HceConfigMap
  onUpdatePaciente: (fields: Partial<PacienteData>) => void
  onUpdateHistoria: (fields: Partial<HistoriaClinicaOftalmo>) => void
  guardando: boolean
  ultimoGuardado: string | null
  canEditFiliacion?: boolean
}

export default function HeaderPacienteFijo({
  paciente,
  historia,
  hceConfig,
  onUpdatePaciente,
  onUpdateHistoria,
  guardando,
  ultimoGuardado,
  canEditFiliacion = false
}: HeaderPacienteFijoProps) {
  const [modalEditarFiliacion, setModalEditarFiliacion] = useState(false)
  const [mostrarAlergias, setMostrarAlergias] = useState(false)

  const safeUpdatePaciente = (fields: Partial<PacienteData>) => {
    if (!canEditFiliacion) return
    onUpdatePaciente(fields)
  }

  const readOnlyInputClasses = !canEditFiliacion
    ? 'bg-[#f8fafc] text-[#526b7a] cursor-default focus:border-[#dde6ec]'
    : ''

  // Cálculo dinámico de edad
  const edadCalculada = useMemo(() => {
    if (!paciente.fecha_nacimiento) return ''
    const fn = new Date(paciente.fecha_nacimiento)
    if (isNaN(fn.getTime())) return ''
    const hoy = new Date()
    let edad = hoy.getFullYear() - fn.getFullYear()
    const m = hoy.getMonth() - fn.getMonth()
    if (m < 0 || (m === 0 && hoy.getDate() < fn.getDate())) {
      edad--
    }
    return edad >= 0 && edad < 125 ? `${edad}a` : ''
  }, [paciente.fecha_nacimiento])

  const handleAddExtraTag = (catKey: string, newTag: string) => {
    const currentExtra = historia.extra_catalogos || {}
    const list = currentExtra[catKey] || []
    if (!list.includes(newTag)) {
      const updatedList = [...list, newTag]
      onUpdateHistoria({
        extra_catalogos: {
          ...currentExtra,
          [catKey]: updatedList
        }
      })
    }
  }

  const tieneAlergias = !!historia.alergias?.trim()

  return (
    <div className="bg-white border-b border-[#dde6ec] shadow-sm z-30 flex-shrink-0 text-[#16323f]">
      {/* 1. RIBBON COMPACTO SUPERIOR (Filiación + Cobertura + Estado) */}
      <div className="px-3 py-1.5 flex flex-wrap items-center justify-between gap-2 border-b border-[#eef3f6] bg-[#f8fafc]">
        {/* Identidad del Paciente */}
        <div className="flex items-center gap-2 min-w-0">
          <div className="w-7 h-7 rounded-full bg-[#0e7c86]/10 text-[#0e7c86] flex items-center justify-center font-black text-xs flex-shrink-0">
            <User className="w-4 h-4" />
          </div>
          <div className="flex items-baseline gap-2 truncate">
            <h1 className="font-black text-sm text-[#16323f] tracking-tight truncate">
              {paciente.nombre || 'Paciente Sin Nombre'}
            </h1>
            <span className="text-xs font-bold text-[#0e7c86] bg-[#e4f3f4] px-1.5 py-0.5 rounded border border-[#c3e2e4]">
              {edadCalculada ? `${edadCalculada}` : '—'} {paciente.sexo ? `(${paciente.sexo})` : ''}
            </span>
            <span className="text-xs text-[#526b7a] font-medium hidden sm:inline">
              DNI: <strong className="text-[#16323f] font-bold">{paciente.dni || '—'}</strong>
            </span>
          </div>

          {paciente.geclisa_ficha_id && (
            <span className="text-[10px] font-bold px-1.5 py-0.5 rounded bg-[#e4f3f4] text-[#0e7c86] border border-[#c3e2e4] flex items-center gap-1" title="Ficha en sistema de escritorio Geclisa">
              <Eye className="w-3 h-3" />
              Ficha #{paciente.geclisa_ficha_id}
            </span>
          )}

          <button
            type="button"
            onClick={() => setModalEditarFiliacion(true)}
            className="text-[11px] font-bold text-[#0e7c86] hover:text-[#095f67] hover:bg-[#e4f3f4] px-1.5 py-0.5 rounded transition-colors inline-flex items-center gap-1"
            title={canEditFiliacion ? 'Editar datos demográficos y de cobertura' : 'Ver datos demográficos y de cobertura'}
          >
            {canEditFiliacion ? <Edit3 className="w-3 h-3" /> : <Eye className="w-3 h-3" />}
            <span className="hidden md:inline">{canEditFiliacion ? 'Editar Filiación' : 'Ver Filiación'}</span>
          </button>
        </div>

        {/* Cobertura + Teléfono + Guardado */}
        <div className="flex items-center gap-3 text-xs">
          {/* Obra Social y Plan */}
          <div className="hidden lg:flex items-center gap-1.5 text-xs text-[#526b7a]">
            <Shield className="w-3.5 h-3.5 text-[#0e7c86]" />
            <span className="font-bold text-[#16323f]">{paciente.obra_social || 'Particular'}</span>
            {paciente.plan_cobertura && (
              <span className="text-[11px] bg-white border border-[#dde6ec] px-1 rounded font-semibold text-[#728a99]">
                {paciente.plan_cobertura}
              </span>
            )}
            {paciente.nro_afiliado && (
              <span className="text-[11px] text-[#728a99]" title="Número de afiliado / credencial">
                (Af: {paciente.nro_afiliado})
              </span>
            )}
          </div>

          {/* Estado de Guardado */}
          <div className="text-[11px] font-medium text-[#728a99] flex items-center gap-1.5">
            {guardando ? (
              <>
                <span className="w-2 h-2 rounded-full bg-amber-400 animate-pulse" />
                <span className="text-amber-600 font-semibold">Guardando...</span>
              </>
            ) : ultimoGuardado ? (
              <>
                <CheckCircle className="w-3.5 h-3.5 text-[#1a7f4b]" />
                <span className="text-[#1a7f4b] font-semibold">Guardado {ultimoGuardado}</span>
              </>
            ) : null}
          </div>
        </div>
      </div>

      {/* 2. BARRA DE FACTORES DE RIESGO CLÍNICOS Y OBSERVACIONES FIJAS */}
      <div className="px-3 py-1.5 bg-[#fbfcfd] space-y-1.5 text-xs">
        <div className="flex items-start gap-2 flex-wrap">
          {/* Alergias (colapsado detrás de botón si no hay alergias) */}
          {tieneAlergias || mostrarAlergias ? (
            <div className={`min-h-[26px] flex items-center gap-1.5 px-2 py-0.5 rounded border transition-colors ${
              tieneAlergias
                ? 'bg-red-50 border-red-300 text-red-800'
                : 'bg-white border-[#dde6ec] text-[#526b7a]'
            }`}>
              <span className="text-[9px] uppercase font-black tracking-wider flex items-center gap-1 text-red-600">
                <AlertTriangle className="w-3 h-3" />
                Alergias:
              </span>
              <input
                type="text"
                autoFocus={mostrarAlergias && !tieneAlergias}
                placeholder="especificar alergia..."
                value={historia.alergias || ''}
                onChange={e => onUpdateHistoria({ alergias: e.target.value })}
                onBlur={() => {
                  if (!(historia.alergias || '').trim()) setMostrarAlergias(false)
                }}
                className={`bg-transparent outline-none font-bold text-xs w-28 sm:w-36 ${
                  tieneAlergias ? 'text-red-900 font-black' : 'text-[#728a99]'
                }`}
              />
            </div>
          ) : (
            <button
              type="button"
              onClick={() => setMostrarAlergias(true)}
              className="px-2 py-1 rounded border border-dashed border-red-200 bg-white hover:bg-red-50 text-red-700 text-[11px] font-bold flex items-center gap-1 transition-colors flex-shrink-0"
              title="Registrar alergia del paciente"
            >
              <AlertTriangle className="w-3 h-3" />
              + Agregar alergia
            </button>
          )}

          {/* Antecedentes Oculares */}
          <div className="flex-initial max-w-[280px]">
            <TagSelectorPopover
              catKey="antOc"
              configItems={hceConfig?.antOc?.items}
              values={historia.antecedentes_oculares || []}
              onChange={tags => onUpdateHistoria({ antecedentes_oculares: tags })}
              placeholder="antecedentes oculares..."
              label="Antec. Oculares"
              extraItems={historia.extra_catalogos?.['antOc'] || []}
              onAddExtra={tag => handleAddExtraTag('antOc', tag)}
            />
          </div>

          {/* Antecedentes Generales */}
          <div className="flex-initial max-w-[280px]">
            <TagSelectorPopover
              catKey="antGr"
              configItems={hceConfig?.antGr?.items}
              values={historia.antecedentes_generales || []}
              onChange={tags => onUpdateHistoria({ antecedentes_generales: tags })}
              placeholder="antec. generales..."
              label="Antec. Generales"
              extraItems={historia.extra_catalogos?.['antGr'] || []}
              onAddExtra={tag => handleAddExtraTag('antGr', tag)}
            />
          </div>

          {/* Medicación Habitual */}
          <div className="flex-initial max-w-[280px]">
            <TagSelectorPopover
              catKey="medic"
              configItems={hceConfig?.medic?.items}
              values={historia.medicacion_habitual || []}
              onChange={tags => onUpdateHistoria({ medicacion_habitual: tags })}
              placeholder="gotas / medicación..."
              label="Medicación"
              extraItems={historia.extra_catalogos?.['medic'] || []}
              onAddExtra={tag => handleAddExtraTag('medic', tag)}
            />
          </div>

          {/* Ocupación */}
          <div className="flex-1 min-w-[min(100%,380px)] min-h-[26px] flex items-start gap-1.5 px-2 py-1 rounded border border-[#dde6ec] focus-within:border-[#0e7c86] focus-within:ring-2 focus-within:ring-[#0e7c86]/25 bg-white transition-colors">
            <label
              htmlFor="hce-ocupacion"
              className="text-[9px] uppercase font-extrabold text-[#728a99] flex-shrink-0 leading-[1.35] pt-[2px] cursor-pointer"
            >
              Ocup.:
            </label>
            <div className="grid grid-cols-1 flex-1 min-w-0">
              <div
                aria-hidden="true"
                className={`${OCUPACION_MIRROR_TEXT_CLASSES} overflow-hidden invisible pointer-events-none`}
              >
                {(historia.ocupacion || '') + '\u200b'}
              </div>
              <textarea
                id="hce-ocupacion"
                rows={1}
                maxLength={200}
                enterKeyHint="done"
                placeholder="ocupación / hobbies..."
                value={historia.ocupacion || ''}
                onKeyDown={e => {
                  if (e.key === 'Enter' && !e.nativeEvent.isComposing) {
                    e.preventDefault()
                    e.currentTarget.blur()
                  }
                }}
                onChange={e => onUpdateHistoria({ ocupacion: e.target.value.replace(/\r?\n+/g, ' ') })}
                className={`${OCUPACION_MIRROR_TEXT_CLASSES} bg-transparent outline-none resize-none text-[#16323f] overflow-y-auto`}
              />
            </div>
          </div>
        </div>
      </div>

      {/* MODAL POPOVER PARA VER / EDITAR FILIACIÓN Y COBERTURA (Bajo demanda) */}
      {modalEditarFiliacion && (
        <div className="fixed inset-0 z-50 bg-black/50 backdrop-blur-xs flex items-center justify-center p-4">
          <div className="bg-white rounded-xl shadow-2xl border border-[#dde6ec] w-full max-w-2xl overflow-hidden text-[#16323f]">
            {/* Cabecera Modal */}
            <div className="flex items-center justify-between px-4 py-3 bg-[#f7fafb] border-b border-[#eef3f6]">
              <div className="flex items-center gap-2">
                {canEditFiliacion ? (
                  <Edit3 className="w-4 h-4 text-[#0e7c86]" />
                ) : (
                  <Eye className="w-4 h-4 text-[#0e7c86]" />
                )}
                <h2 className="font-extrabold text-sm text-[#16323f]">
                  {canEditFiliacion ? 'Editar Datos Filiatorios y Cobertura' : 'Datos Filiatorios y Cobertura'}
                </h2>
              </div>
              <button
                type="button"
                onClick={() => setModalEditarFiliacion(false)}
                className="text-[#9db0bc] hover:text-[#16323f] p-1 rounded"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            {/* Formulario */}
            <div className="p-4 space-y-3 text-xs">
              {!canEditFiliacion && (
                <div className="px-3 py-2 rounded-lg bg-[#f8fafc] border border-[#dde6ec] text-[11px] font-semibold text-[#526b7a]">
                  Modo solo lectura — requiere permiso &apos;Editar Datos Personales&apos; (Ajustes &gt; Roles).
                </div>
              )}

              <div className="grid grid-cols-1 sm:grid-cols-12 gap-3">
                <div className="sm:col-span-8">
                  <label className="text-[9px] uppercase font-bold text-[#728a99] block mb-0.5">Nombre y Apellido</label>
                  <input
                    type="text"
                    readOnly={!canEditFiliacion}
                    value={paciente.nombre || ''}
                    onChange={canEditFiliacion ? e => safeUpdatePaciente({ nombre: e.target.value }) : undefined}
                    className={`w-full border border-[#dde6ec] rounded px-2.5 py-1.5 font-bold text-xs focus:border-[#0e7c86] outline-none ${readOnlyInputClasses}`}
                  />
                </div>
                <div className="sm:col-span-4">
                  <label className="text-[9px] uppercase font-bold text-[#728a99] block mb-0.5">DNI</label>
                  <input
                    type="text"
                    readOnly={!canEditFiliacion}
                    value={paciente.dni || ''}
                    onChange={canEditFiliacion ? e => safeUpdatePaciente({ dni: e.target.value }) : undefined}
                    className={`w-full border border-[#dde6ec] rounded px-2.5 py-1.5 font-bold text-xs focus:border-[#0e7c86] outline-none ${readOnlyInputClasses}`}
                  />
                </div>

                <div className="sm:col-span-4">
                  <label className="text-[9px] uppercase font-bold text-[#728a99] block mb-0.5">Fecha Nacimiento</label>
                  {canEditFiliacion ? (
                    <input
                      type="date"
                      value={paciente.fecha_nacimiento || ''}
                      onChange={e => safeUpdatePaciente({ fecha_nacimiento: e.target.value })}
                      className="w-full border border-[#dde6ec] rounded px-2 py-1.5 text-xs focus:border-[#0e7c86] outline-none"
                    />
                  ) : (
                    <input
                      type="text"
                      readOnly
                      value={paciente.fecha_nacimiento || ''}
                      className={`w-full border border-[#dde6ec] rounded px-2 py-1.5 text-xs outline-none ${readOnlyInputClasses}`}
                    />
                  )}
                </div>
                <div className="sm:col-span-2">
                  <label className="text-[9px] uppercase font-bold text-[#728a99] block mb-0.5 text-center">Sexo</label>
                  <select
                    disabled={!canEditFiliacion}
                    value={paciente.sexo || ''}
                    onChange={canEditFiliacion ? e => safeUpdatePaciente({ sexo: e.target.value }) : undefined}
                    className={`w-full border border-[#dde6ec] rounded px-1.5 py-1.5 text-center font-bold text-xs focus:border-[#0e7c86] outline-none ${
                      canEditFiliacion ? 'bg-white cursor-pointer' : 'bg-[#f8fafc] text-[#526b7a] cursor-default'
                    }`}
                  >
                    <option value=""></option>
                    <option value="F">F</option>
                    <option value="M">M</option>
                    <option value="X">X</option>
                  </select>
                </div>
                <div className="sm:col-span-6">
                  <label className="text-[9px] uppercase font-bold text-[#728a99] block mb-0.5">Teléfono / Celular WhatsApp</label>
                  <input
                    type="text"
                    readOnly={!canEditFiliacion}
                    value={paciente.telefono || ''}
                    onChange={canEditFiliacion ? e => safeUpdatePaciente({ telefono: e.target.value }) : undefined}
                    className={`w-full border border-[#dde6ec] rounded px-2.5 py-1.5 text-xs font-semibold focus:border-[#0e7c86] outline-none ${readOnlyInputClasses}`}
                    placeholder="ej. 5492614703230"
                  />
                </div>

                <div className="sm:col-span-5">
                  <label className="text-[9px] uppercase font-bold text-[#728a99] block mb-0.5">Obra Social / Prepaga</label>
                  <input
                    type="text"
                    readOnly={!canEditFiliacion}
                    value={paciente.obra_social || ''}
                    onChange={canEditFiliacion ? e => safeUpdatePaciente({ obra_social: e.target.value }) : undefined}
                    className={`w-full border border-[#dde6ec] rounded px-2.5 py-1.5 text-xs font-semibold focus:border-[#0e7c86] outline-none ${readOnlyInputClasses}`}
                    placeholder="OSDE, SWISS MEDICAL..."
                  />
                </div>
                <div className="sm:col-span-3">
                  <label className="text-[9px] uppercase font-bold text-[#728a99] block mb-0.5">Plan</label>
                  <input
                    type="text"
                    readOnly={!canEditFiliacion}
                    value={paciente.plan_cobertura || ''}
                    onChange={canEditFiliacion ? e => safeUpdatePaciente({ plan_cobertura: e.target.value }) : undefined}
                    className={`w-full border border-[#dde6ec] rounded px-2.5 py-1.5 text-xs focus:border-[#0e7c86] outline-none ${readOnlyInputClasses}`}
                    placeholder="210, Obligatorio..."
                  />
                </div>
                <div className="sm:col-span-4">
                  <label className="text-[9px] uppercase font-bold text-[#728a99] block mb-0.5">N° Afiliado / Credencial</label>
                  <input
                    type="text"
                    readOnly={!canEditFiliacion}
                    value={paciente.nro_afiliado || ''}
                    onChange={canEditFiliacion ? e => safeUpdatePaciente({ nro_afiliado: e.target.value }) : undefined}
                    className={`w-full border border-[#dde6ec] rounded px-2.5 py-1.5 text-xs font-semibold focus:border-[#0e7c86] outline-none ${readOnlyInputClasses}`}
                    placeholder="N° credencial"
                  />
                </div>

                <div className="sm:col-span-6">
                  <label className="text-[9px] uppercase font-bold text-[#728a99] block mb-0.5">Domicilio / Dirección</label>
                  <input
                    type="text"
                    readOnly={!canEditFiliacion}
                    value={paciente.direccion || ''}
                    onChange={canEditFiliacion ? e => safeUpdatePaciente({ direccion: e.target.value }) : undefined}
                    className={`w-full border border-[#dde6ec] rounded px-2.5 py-1.5 text-xs focus:border-[#0e7c86] outline-none ${readOnlyInputClasses}`}
                    placeholder="Calle, número, localidad..."
                  />
                </div>
                <div className="sm:col-span-6">
                  <label className="text-[9px] uppercase font-bold text-[#728a99] block mb-0.5">Email</label>
                  <input
                    type="email"
                    readOnly={!canEditFiliacion}
                    value={paciente.email || ''}
                    onChange={canEditFiliacion ? e => safeUpdatePaciente({ email: e.target.value }) : undefined}
                    className={`w-full border border-[#dde6ec] rounded px-2.5 py-1.5 text-xs focus:border-[#0e7c86] outline-none ${readOnlyInputClasses}`}
                    placeholder="correo@ejemplo.com"
                  />
                </div>
              </div>
            </div>

            {/* Pie Modal */}
            <div className="px-4 py-2.5 bg-[#f7fafb] border-t border-[#eef3f6] flex justify-end">
              <button
                type="button"
                onClick={() => setModalEditarFiliacion(false)}
                className="px-4 py-1.5 bg-[#0e7c86] hover:bg-[#0a636b] text-white rounded-lg text-xs font-bold transition-colors"
              >
                {canEditFiliacion ? 'Listo / Cerrar' : 'Cerrar'}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
