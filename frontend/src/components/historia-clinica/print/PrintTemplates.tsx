'use client'

import React from 'react'
import { 
  PacienteData, 
  HistoriaClinicaOftalmo, 
  ConsultaOftalmo, 
  RecetaAnteojos, 
  RecetaFarmacos, 
  PedidoEstudios 
} from '../types'
import { formatDateArg } from '@/lib/dateUtils'
import { calcDiagnosticoReceta } from '../catalogos'

export type PrintTipo =
  | 'ficha'
  | 'receta_anteojos'
  | 'receta_farmacos'
  | 'pedido_estudios'
  | 'indicaciones'
  | 'evolucion'
  | 'texto_editable'
  | 'resumen_hc'

interface PrintContainerProps {
  tipo: PrintTipo
  paciente: PacienteData
  historia?: HistoriaClinicaOftalmo
  consulta?: ConsultaOftalmo
  consultas?: ConsultaOftalmo[]
  recetaAnteojos?: RecetaAnteojos
  recetaFarmacos?: RecetaFarmacos
  pedidoEstudios?: PedidoEstudios
  indicacionesTexto?: { titulo: string; contenido: string }
  evolucionData?: { titulo: string; contenido: string }
  textoEditable?: { titulo: string; contenido: string }
  seccionesResumen?: Record<string, boolean>
}

export default function PrintContainer({
  tipo,
  paciente,
  consulta,
  consultas = [],
  recetaAnteojos,
  recetaFarmacos,
  pedidoEstudios,
  indicacionesTexto,
  textoEditable,
  seccionesResumen
}: PrintContainerProps) {
  const hcNum = paciente.nro_hc || (paciente.geclisa_ficha_id ? `#${paciente.geclisa_ficha_id}` : '—')
  const fechaHeader = consulta?.fecha ? formatDateArg(consulta.fecha) : new Date().toLocaleDateString('es-AR')
  const sortedResumen = [...consultas].sort((a, b) => (b.fecha || '').localeCompare(a.fecha || ''))
  const rxDxAuto = recetaAnteojos
    ? calcDiagnosticoReceta(
        recetaAnteojos.lejos?.od || { esf: recetaAnteojos.od_esfera, cil: recetaAnteojos.od_cilindro, add: recetaAnteojos.od_adicion },
        recetaAnteojos.lejos?.oi || { esf: recetaAnteojos.oi_esfera, cil: recetaAnteojos.oi_cilindro, add: recetaAnteojos.oi_adicion },
        recetaAnteojos.cerca?.od,
        recetaAnteojos.cerca?.oi
      )
    : ''

  return (
    <>
      <div id="historia-clinica-print-area" className="hidden print:block print:w-full bg-white text-black font-sans text-[11px] leading-snug">
        {/* Membrete institucional */}
        <div className="border-b-2 border-black pb-2 mb-2.5 flex items-center justify-between">
          <div className="flex items-center gap-2.5">
            <img
              src="/branding/centrovision_banner.png"
              alt="Centrovisión"
              className="h-8 w-auto object-contain"
            />
          </div>
          <div className="text-right text-[10px] text-gray-700">
            <div><strong>Fecha:</strong> {fechaHeader}</div>
            <div><strong>Historia Clínica:</strong> {hcNum}</div>
          </div>
        </div>

        {/* Recuadro de datos filiatorios */}
        <div className="border border-gray-400 rounded p-2 mb-3 bg-gray-50/50">
          <div className="grid grid-cols-3 gap-x-3 gap-y-1 text-[10.5px]">
            <div><strong>Paciente:</strong> {paciente.nombre}</div>
            <div><strong>DNI:</strong> {paciente.dni || '—'}</div>
            <div><strong>Historia Clínica:</strong> {hcNum}</div>
            <div><strong>Obra Social:</strong> {paciente.obra_social || 'Particular'}</div>
            <div><strong>Plan:</strong> {paciente.plan_cobertura || '—'}</div>
            <div><strong>Nro Afiliado:</strong> {paciente.nro_afiliado || '—'}</div>
          </div>
        </div>

        {/* 1. FICHA DE CONSULTA */}
        {tipo === 'ficha' && consulta && (
          <div className="space-y-2.5">
            <div className="text-center font-bold uppercase text-xs border-b pb-1">
              Evolución Clínica Oftalmológica
            </div>

            <div className="flex flex-wrap gap-4 text-[10.5px]">
              <div>
                <strong>Fecha de consulta:</strong> {consulta.fecha ? formatDateArg(consulta.fecha) : ''}
              </div>
              {consulta.motivo_consulta && (
                <div>
                  <strong>Motivo de consulta:</strong> {consulta.motivo_consulta}
                </div>
              )}
            </div>

          {/* Agudeza Visual y Refracción */}
          <div className="border rounded p-2 space-y-2">
            <div className="font-bold border-b pb-1">Examen Refractivo y Visual</div>
            <table className="w-full text-center border-collapse">
              <thead>
                <tr className="border-b bg-gray-100 font-bold">
                  <th>Ojo</th>
                  <th>AVSC</th>
                  <th>AVCC</th>
                  <th>Esfera</th>
                  <th>Cilindro</th>
                  <th>Eje</th>
                  <th>Adición</th>
                </tr>
              </thead>
              <tbody>
                <tr className="border-b">
                  <td className="font-bold">OD</td>
                  <td>{consulta.agudeza_visual?.od?.sc || '—'}</td>
                  <td>{consulta.agudeza_visual?.od?.cc || '—'}</td>
                  <td>{consulta.refraccion?.od?.esf || '—'}</td>
                  <td>{consulta.refraccion?.od?.cil || '—'}</td>
                  <td>{consulta.refraccion?.od?.eje || '—'}</td>
                  <td>{consulta.refraccion?.od?.add || '—'}</td>
                </tr>
                <tr>
                  <td className="font-bold">OI</td>
                  <td>{consulta.agudeza_visual?.oi?.sc || '—'}</td>
                  <td>{consulta.agudeza_visual?.oi?.cc || '—'}</td>
                  <td>{consulta.refraccion?.oi?.esf || '—'}</td>
                  <td>{consulta.refraccion?.oi?.cil || '—'}</td>
                  <td>{consulta.refraccion?.oi?.eje || '—'}</td>
                  <td>{consulta.refraccion?.oi?.add || '—'}</td>
                </tr>
              </tbody>
            </table>
          </div>

          {/* Biomicroscopía y PIO */}
          <div className="grid grid-cols-2 gap-3">
            <div className="border rounded p-2">
              <div className="font-bold border-b pb-1">Presión Intraocular (PIO)</div>
              <div className="pt-1">
                OD: {consulta.presion_intraocular?.od?.apl || consulta.presion_intraocular?.od?.aire || '—'} mmHg ·
                OI: {consulta.presion_intraocular?.oi?.apl || consulta.presion_intraocular?.oi?.aire || '—'} mmHg
              </div>
            </div>
            <div className="border rounded p-2">
              <div className="font-bold border-b pb-1">Biomicroscopía</div>
              <div className="pt-1">
                {consulta.biomicroscopia?.od ? `OD: ${consulta.biomicroscopia.od}` : ''}
                {consulta.biomicroscopia?.oi ? ` · OI: ${consulta.biomicroscopia.oi}` : ''}
              </div>
            </div>
          </div>

          {/* Diagnóstico y Conducta */}
          <div className="border rounded p-2 space-y-1">
            <div className="font-bold border-b pb-1">Diagnóstico y Plan</div>
            <div><strong>Diagnóstico:</strong> {consulta.conducta?.dx_presuntivo || '—'}</div>
            <div><strong>Conducta:</strong> {consulta.conducta?.plan_cx || '—'}</div>
            {consulta.indicaciones_texto && (
              <div><strong>Indicaciones:</strong> {consulta.indicaciones_texto}</div>
            )}
            {consulta.proximo_control && (
              <div><strong>Próximo control:</strong> {consulta.proximo_control}</div>
            )}
          </div>

          {/* Adendas / Enmiendas Foliadas (Ley 26.529 Art. 15) */}
          {consulta.enmiendas && consulta.enmiendas.length > 0 && (
            <div className="border border-gray-500 rounded p-2.5 space-y-2 bg-gray-50/40">
              <div className="font-black uppercase text-[11px] border-b border-gray-400 pb-1">
                ADENDAS / ENMIENDAS FOLIADAS (Ley 26.529 Art. 15)
              </div>
              <div className="space-y-2">
                {consulta.enmiendas.map((enm, idx) => (
                  <div key={enm.id || idx} className="border-b border-gray-200 last:border-b-0 pb-1.5 last:pb-0 text-[10.5px]">
                    <div className="flex items-center justify-between text-gray-700">
                      <span>
                        <strong>Folio #{idx + 1}</strong> · {enm.created_at ? new Date(enm.created_at).toLocaleString('es-AR') : ''}
                      </span>
                      <span>
                        <strong>Prof.:</strong> {enm.profesional_nombre || '—'}
                        {enm.profesional_matricula ? ` (M.P. ${enm.profesional_matricula})` : ''}
                      </span>
                    </div>
                    <div>
                      <strong>Motivo:</strong> {enm.motivo_enmienda}
                    </div>
                    <div className="whitespace-pre-wrap mt-0.5">
                      <strong>Adenda:</strong> {enm.texto_adenda}
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      )}

      {/* 2. RECETA DE ANTEOJOS */}
      {tipo === 'receta_anteojos' && recetaAnteojos && (
        <div className="space-y-6 pt-4">
          <div className="text-center font-black uppercase text-base border-b-2 pb-1">
            PRESCRIPCIÓN ÓPTICA DE ANTEOJOS
          </div>

          <div className="border-2 border-black rounded-lg p-4 space-y-4">
            <div>
              <div className="font-bold uppercase text-xs mb-1">Para Visión de Lejos:</div>
              <table className="w-full text-center border-collapse border border-black">
                <thead>
                  <tr className="bg-gray-100 border-b border-black">
                    <th className="p-1 border-r border-black">Ojo</th>
                    <th className="p-1 border-r border-black">Esfera</th>
                    <th className="p-1 border-r border-black">Cilindro</th>
                    <th className="p-1 border-r border-black">Eje</th>
                    <th className="p-1">DNP</th>
                  </tr>
                </thead>
                <tbody>
                  <tr className="border-b border-black">
                    <td className="p-1.5 font-bold border-r border-black">OD</td>
                    <td className="p-1.5 border-r border-black">{recetaAnteojos.lejos?.od?.esf || '—'}</td>
                    <td className="p-1.5 border-r border-black">{recetaAnteojos.lejos?.od?.cil || '—'}</td>
                    <td className="p-1.5 border-r border-black">{recetaAnteojos.lejos?.od?.eje || '—'}</td>
                    <td className="p-1.5">{recetaAnteojos.lejos?.od?.dnp || '—'}</td>
                  </tr>
                  <tr>
                    <td className="p-1.5 font-bold border-r border-black">OI</td>
                    <td className="p-1.5 border-r border-black">{recetaAnteojos.lejos?.oi?.esf || '—'}</td>
                    <td className="p-1.5 border-r border-black">{recetaAnteojos.lejos?.oi?.cil || '—'}</td>
                    <td className="p-1.5 border-r border-black">{recetaAnteojos.lejos?.oi?.eje || '—'}</td>
                    <td className="p-1.5">{recetaAnteojos.lejos?.oi?.dnp || '—'}</td>
                  </tr>
                </tbody>
              </table>
            </div>

            <div>
              <div className="font-bold uppercase text-xs mb-1">Para Visión de Cerca:</div>
              <table className="w-full text-center border-collapse border border-black">
                <thead>
                  <tr className="bg-gray-100 border-b border-black">
                    <th className="p-1 border-r border-black">Ojo</th>
                    <th className="p-1 border-r border-black">Esfera</th>
                    <th className="p-1 border-r border-black">Cilindro</th>
                    <th className="p-1 border-r border-black">Eje</th>
                    <th className="p-1">DNP</th>
                  </tr>
                </thead>
                <tbody>
                  <tr className="border-b border-black">
                    <td className="p-1.5 font-bold border-r border-black">OD</td>
                    <td className="p-1.5 border-r border-black">{recetaAnteojos.cerca?.od?.esf || '—'}</td>
                    <td className="p-1.5 border-r border-black">{recetaAnteojos.cerca?.od?.cil || '—'}</td>
                    <td className="p-1.5 border-r border-black">{recetaAnteojos.cerca?.od?.eje || '—'}</td>
                    <td className="p-1.5">{recetaAnteojos.cerca?.od?.dnp || '—'}</td>
                  </tr>
                  <tr>
                    <td className="p-1.5 font-bold border-r border-black">OI</td>
                    <td className="p-1.5 border-r border-black">{recetaAnteojos.cerca?.oi?.esf || '—'}</td>
                    <td className="p-1.5 border-r border-black">{recetaAnteojos.cerca?.oi?.cil || '—'}</td>
                    <td className="p-1.5 border-r border-black">{recetaAnteojos.cerca?.oi?.eje || '—'}</td>
                    <td className="p-1.5">{recetaAnteojos.cerca?.oi?.dnp || '—'}</td>
                  </tr>
                </tbody>
              </table>
            </div>

            <div className="pt-2 border-t border-black space-y-1 text-[10.5px]">
              {rxDxAuto && <div><strong>Diagnóstico:</strong> {rxDxAuto}</div>}
              <div><strong>Tipo de cristales:</strong> {recetaAnteojos.tipo_cristal}</div>
              <div><strong>Nota óptica:</strong> Medir centros</div>
              {recetaAnteojos.observaciones && (
                <div><strong>Indicaciones ópticas:</strong> {recetaAnteojos.observaciones}</div>
              )}
            </div>
          </div>
        </div>
      )}

      {/* 3. RECETA DE FÁRMACOS (Rp) */}
      {tipo === 'receta_farmacos' && recetaFarmacos && (
        <div className="space-y-6 pt-4">
          <div className="text-center font-black uppercase text-base border-b-2 pb-1">
            RECETA MÉDICA (Rp.)
          </div>

          <div className="border-2 border-black rounded-lg p-5 space-y-4 min-h-[300px]">
            {recetaFarmacos.diagnostico && (
              <div className="border-b pb-2">
                <strong>Diagnóstico:</strong> {recetaFarmacos.diagnostico}
              </div>
            )}

            <div className="space-y-4 text-sm font-serif">
              <div className="text-xl font-black italic">Rp.</div>
              {recetaFarmacos.items?.map((it, idx) => {
                const nombreFarmaco = it.farmaco || it.med || 'Medicamento'
                const posologiaTxt = it.posologia || it.pos || 'Según indicación'
                const ojoTxt = it.ojo || 'AO'
                return (
                  <div key={idx} className="pl-4 space-y-1">
                    <div className="font-bold text-base">
                      {idx + 1}. {nombreFarmaco} ({ojoTxt})
                    </div>
                    <div className="italic text-gray-700 pl-4">
                      Posología: {posologiaTxt}
                    </div>
                  </div>
                )
              })}
            </div>

            {recetaFarmacos.indicaciones_generales && (
              <div className="pt-4 border-t text-xs text-gray-600">
                <strong>Indicaciones:</strong> {recetaFarmacos.indicaciones_generales}
              </div>
            )}
          </div>
        </div>
      )}

      {/* 4. PEDIDO DE ESTUDIOS */}
      {tipo === 'pedido_estudios' && pedidoEstudios && (
        <div className="space-y-6 pt-4">
          <div className="text-center font-black uppercase text-base border-b-2 pb-1">
            SOLICITUD DE PRÁCTICAS Y ESTUDIOS COMPLEMENTARIOS
          </div>

          <div className="border-2 border-black rounded-lg p-5 space-y-4">
            <div className="grid grid-cols-2 gap-2 border-b pb-2">
              <div><strong>Diagnóstico:</strong> {pedidoEstudios.diagnostico || 'Evaluación oftalmológica'}</div>
              <div><strong>Ojo solicitado:</strong> {pedidoEstudios.ojo || 'AO'}</div>
            </div>

            <div>
              <div className="font-bold uppercase text-xs mb-2">Estudios a realizar:</div>
              <ul className="space-y-1.5 pl-4">
                {(pedidoEstudios.estudios || pedidoEstudios.items || [])?.map((est, i) => (
                  <li key={i} className="font-bold text-sm flex items-center gap-2">
                    <span className="w-3 h-3 border border-black inline-block" />
                    {est} ({pedidoEstudios.ojo || 'AO'})
                  </li>
                ))}
              </ul>
            </div>

            {pedidoEstudios.observaciones && (
              <div className="pt-2 border-t">
                <strong>Observaciones:</strong> {pedidoEstudios.observaciones}
              </div>
            )}
          </div>
        </div>
      )}

      {/* 5. HOJA DE INDICACIONES */}
      {tipo === 'indicaciones' && indicacionesTexto && (
        <div className="space-y-2.5 pt-1">
          <div className="text-center font-black uppercase text-sm border-b-2 pb-1">
            {indicacionesTexto.titulo}
          </div>
          <div className="border border-black rounded-lg p-3.5 whitespace-pre-wrap font-sans text-[11px] leading-relaxed">
            {indicacionesTexto.contenido}
          </div>
        </div>
      )}

      {/* 6. TEXTO LIBRE EDITABLE (Última consulta / Autorizar OCT) */}
      {tipo === 'texto_editable' && textoEditable && (
        <div className="space-y-2.5 pt-1">
          <div className="text-center font-black uppercase text-sm border-b-2 pb-1">
            {textoEditable.titulo}
          </div>
          <div className="border border-black rounded-lg p-3.5 whitespace-pre-wrap font-sans text-[11px] leading-relaxed">
            {textoEditable.contenido}
          </div>
        </div>
      )}

      {/* 7. RESUMEN HC CRONOLÓGICO */}
      {tipo === 'resumen_hc' && (
        <div className="space-y-2">
          <div className="text-center font-black uppercase text-sm border-b-2 pb-1">
            RESUMEN DE HISTORIA CLÍNICA
          </div>
          {sortedResumen.map(c => {
            const show = (k: string) => !seccionesResumen || seccionesResumen[k] !== false
            const motivos = (c.motivos_consulta?.length ? c.motivos_consulta : c.motivo_consulta ? [c.motivo_consulta] : []).join(', ')
            const fmtRx = (eye?: any) => {
              if (!eye || (!eye.esf && !eye.cil)) return ''
              return [eye.esf || '', eye.cil ? `${eye.cil}×${eye.eje || ''}°` : '', eye.add ? `Add ${eye.add}` : ''].filter(Boolean).join(' ')
            }
            const avStr = show('av')
              ? [
                  c.agudeza_visual?.od?.sc || c.agudeza_visual?.oi?.sc ? `SC OD:${c.agudeza_visual?.od?.sc || '—'} OI:${c.agudeza_visual?.oi?.sc || '—'}` : '',
                  c.agudeza_visual?.od?.cc || c.agudeza_visual?.oi?.cc ? `CC OD:${c.agudeza_visual?.od?.cc || '—'} OI:${c.agudeza_visual?.oi?.cc || '—'}` : ''
                ].filter(Boolean).join(' · ')
              : ''
            const rxOd = fmtRx(c.refraccion?.od)
            const rxOi = fmtRx(c.refraccion?.oi)
            const rxStr = show('rx') && (rxOd || rxOi) ? `OD ${rxOd || '—'} | OI ${rxOi || '—'}` : ''
            const armOd = c.arm_cicloplejia?.arm?.od
            const armOi = c.arm_cicloplejia?.arm?.oi
            const armStr = show('arm') && (armOd?.esf || armOd?.cil || armOi?.esf || armOi?.cil)
              ? `OD ${armOd?.esf || ''} ${armOd?.cil ? `${armOd.cil}×${armOd.eje || ''}°` : ''} | OI ${armOi?.esf || ''} ${armOi?.cil ? `${armOi.cil}×${armOi.eje || ''}°` : ''}`.trim()
              : ''
            const kStr = show('k') && (c.queratometria?.od?.k1 || c.queratometria?.oi?.k1)
              ? `OD ${c.queratometria?.od?.k1 || '—'}/${c.queratometria?.od?.k2 || '—'} | OI ${c.queratometria?.oi?.k1 || '—'}/${c.queratometria?.oi?.k2 || '—'}`
              : ''
            const pioStr = show('pio') && (c.presion_intraocular?.od?.aire || c.presion_intraocular?.od?.apl || c.presion_intraocular?.oi?.aire || c.presion_intraocular?.oi?.apl)
              ? `OD ${c.presion_intraocular?.od?.apl || c.presion_intraocular?.od?.aire || '—'} | OI ${c.presion_intraocular?.oi?.apl || c.presion_intraocular?.oi?.aire || '—'} mmHg`
              : ''
            const bmcStr = show('bmc') ? (c.biomicroscopia?.modo === 'sep' ? [c.biomicroscopia.od ? `OD:${c.biomicroscopia.od}` : '', c.biomicroscopia.oi ? `OI:${c.biomicroscopia.oi}` : ''].filter(Boolean).join(' | ') : (c.biomicroscopia?.od || '')) : ''
            const foStr = show('fo') ? (c.fondo_ojo?.modo === 'sep' ? [c.fondo_ojo.od ? `OD:${c.fondo_ojo.od}` : '', c.fondo_ojo.oi ? `OI:${c.fondo_ojo.oi}` : ''].filter(Boolean).join(' | ') : (c.fondo_ojo?.od || '')) : ''
            const obsStr = show('obs') ? (c.observaciones_consulta || '') : ''
            const dxStr = show('dx') ? (c.conducta?.dx_presuntivo || '') : ''
            const condStr = show('conducta') ? (c.conducta?.plan_cx2 ? `OD: ${c.conducta.plan_cx || ''} | OI: ${c.conducta.plan_cx2}` : (c.conducta?.plan_cx || '')) : ''

            const items: [string, string][] = [
              ['AV', avStr], ['Rx', rxStr], ['ARM', armStr], ['K', kStr], ['PIO', pioStr],
              ['BMC', bmcStr], ['FO', foStr], ['Obs', obsStr], ['Dx', dxStr], ['Conducta', condStr]
            ].filter(([, v]) => Boolean(v && v.trim())) as [string, string][]

            return (
              <div key={c.id} className="border border-gray-400 rounded p-2 break-inside-avoid">
                <div className="flex justify-between font-bold border-b border-gray-300 pb-0.5 mb-1 text-[10.5px]">
                  <span>{c.fecha ? formatDateArg(c.fecha) : ''} — {motivos || 'Consulta'}</span>
                </div>
                <div className="grid grid-cols-2 gap-x-3 gap-y-0.5 text-[10px]">
                  {items.map(([lbl, val]) => (
                    <div key={lbl}><strong>{lbl}:</strong> {val}</div>
                  ))}
                </div>
              </div>
            )
          })}
        </div>
      )}

      {/* Pie compacto informativo */}
      <div className="mt-6 pt-2 border-t border-gray-300 text-[9px] text-gray-600 text-center">
        Resumen informativo — no reemplaza copia certificada de HCE
      </div>
      </div>

      <style jsx global>{`
        @media print {
          body * {
            visibility: hidden !important;
          }
          #historia-clinica-print-area,
          #historia-clinica-print-area * {
            visibility: visible !important;
          }
          #historia-clinica-print-area {
            position: fixed !important;
            left: 0 !important;
            top: 0 !important;
            width: 100% !important;
            min-height: 100vh !important;
            margin: 0 !important;
            padding: 6mm 9mm !important;
            background: white !important;
            color: black !important;
            z-index: 999999 !important;
            display: block !important;
            -webkit-print-color-adjust: exact !important;
            print-color-adjust: exact !important;
          }
          @page {
            size: A5 landscape;
            margin: 8mm;
          }
        }
      `}</style>
    </>
  )
}


