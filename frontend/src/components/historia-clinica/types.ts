export interface PacienteData {
  id: string
  telefono?: string | null
  nombre: string
  email?: string | null
  geclisa_ficha_id?: number | null
  dni?: string | null
  nro_hc?: string | null
  obra_social?: string | null
  plan_cobertura?: string | null
  nro_afiliado?: string | null
  fecha_nacimiento?: string | null
  sexo?: string | null
  direccion?: string | null
  telefono_fijo?: string | null
  medico_cabecera?: string | null
}

export interface HistoriaClinicaOftalmo {
  id: string
  paciente_id: string
  antecedentes_oculares: string[]
  antecedentes_generales: string[]
  medicacion_habitual: string[]
  medicacion_otra?: string
  alergias?: string
  ocupacion?: string
  observaciones_permanentes?: string
  extra_catalogos?: Record<string, string[]>
}

export interface RefraccionOjo {
  esf?: string
  cil?: string
  eje?: string
  ee?: string | number
  add?: string
}

export interface RefraccionData {
  od: RefraccionOjo
  oi: RefraccionOjo
}

export interface AvOjo {
  sc?: string
  cc?: string
  est?: string
  csc?: string
  amb?: boolean
  dif?: boolean
}

export interface AgudezaVisualData {
  od?: AvOjo
  oi?: AvOjo
  ao?: AvOjo
  cerca_modo?: 'ao' | 'od_oi'
  cerca_od?: { sc?: string; cl?: string; cc?: string }
  cerca_oi?: { sc?: string; cl?: string; cc?: string }
  cerca_ao?: { sc?: string; cl?: string; cc?: string }
}

export interface QueratometriaOjo {
  k1?: string
  k2?: string
  ejec?: string
  cil?: string | number
  eje?: string
}

export interface QueratometriaData {
  od?: QueratometriaOjo
  oi?: QueratometriaOjo
}

export interface PioOjo {
  aire?: string
  apl?: string
  paq_aire?: string
  corr?: string
}

export interface PresionIntraocularData {
  od?: PioOjo
  oi?: PioOjo
  tto?: string
}

export interface SuperficieOcularData {
  modo?: 'ao' | 'sep'
  od?: { but?: string; tin?: string; mei?: string }
  oi?: { but?: string; tin?: string; mei?: string }
  blef?: string
  demodex?: string
  frota?: string
}

export interface BiomicroscopiaData {
  modo?: 'ao' | 'sep'
  od?: string
  oi?: string
  cat_od?: string
  cat_oi?: string
  dilata?: string
}

export interface FondoOjoData {
  modo?: 'ao' | 'sep'
  od?: string
  oi?: string
}

export interface ConductaData {
  modo_plan?: 'ao' | 'sep'
  dx_presuntivo?: string
  plan_cx?: string
  plan_cx2?: string
  plan_ojo?: string
  explico?: string[]
  valores_pasar?: string[]
}

export interface DatosPostopData {
  fecha_cx?: string
  dias_postop?: string
  cx_realizada?: string
  ojo?: 'OD' | 'OI' | 'AO'
  cirujano?: string
  complicaciones?: string[]
  complic_detalle?: string
  satisfaccion?: string
  sintomas?: string
  evolucion?: string
  comentario_paciente?: string
}

export type CuadroKey =
  | 'motivo_observaciones'
  | 'datos_cirugia_postop'
  | 'complicaciones_postop'
  | 'satisfaccion_postop'
  | 'agudeza_visual'
  | 'refraccion'
  | 'lentes_anteriores'
  | 'arm_cicloplejia'
  | 'queratometria'
  | 'presion_intraocular'
  | 'lentes_contacto'
  | 'examen_sensoriomotor'
  | 'superficie_ocular'
  | 'biomicroscopia'
  | 'fondo_ojo'
  | 'conducta'

export type HceClaveCatalogo =
  | 'motivos'
  | 'diagnosticos_presuntivos'
  | 'conductas'
  | 'antOc'
  | 'antGr'
  | 'medic'
  | 'complic'
  | 'explico'
  | 'valores'
  | 'cirugias'
  | 'uso_lentes'
  | 'catarata'
  | 'alineacion'
  | 'estereopsis'
  | 'packs_estudios'

export type HceHerenciaModo = 'inherit' | 'extend' | 'custom'

export type HceAjusteClave =
  | 'hce_cuadros_base'
  | 'hce_motivo_categorias'
  | 'hce_cascada_clinica'

export interface HceCuadrosBaseConfig {
  orden_maestro: CuadroKey[]
  cuadros_basicos: CuadroKey[]
}

export interface HceMotivoCategoriaDelta {
  cuadros_extra: CuadroKey[]
  cuadros_excluir: CuadroKey[]
  es_postop: boolean
}

export interface HceMotivoCategoriasConfig {
  categorias: Record<string, HceMotivoCategoriaDelta>
}

export interface HceCascadaClinicaConfig {
  motivo_a_dx: Record<string, string[]>
  dx_a_conducta: Record<string, string[]>
}

export interface HceAjustesGlobales {
  hce_cuadros_base: HceCuadrosBaseConfig
  hce_motivo_categorias: HceMotivoCategoriasConfig
  hce_cascada_clinica: HceCascadaClinicaConfig
}

export type HceAjustesUpdatedAtMap = Record<HceAjusteClave, string | null>

export interface HceCatalogoItem {
  id: string
  label: string
  grupo?: string
  alerta?: boolean
  activo: boolean
  orden: number
  cuadros_default?: CuadroKey[]
  herencia_modo?: HceHerenciaModo
  cuadros_extra?: CuadroKey[]
  cuadros_excluir?: CuadroKey[]
  metadata?: Record<string, any>
}

export type HceConfigMap = Partial<Record<HceClaveCatalogo, {
  items: HceCatalogoItem[]
  updated_at?: string | null
}>>

export interface NotaInternaHce {
  id: string
  paciente_id: string
  consulta_id?: string | null
  profesional_user_id?: string | null
  profesional_nombre: string
  texto: string
  anula_nota_id?: string | null
  created_at: string
  legacy?: boolean
}

export interface ConsultaOftalmo {
  id: string
  historia_id?: string
  paciente_id: string
  tipo: 'consulta' | 'postop'
  fecha: string
  profesional_nombre?: string
  motivo_consulta?: string
  motivos_consulta?: string[]
  cuadros_activos?: CuadroKey[]
  derivado_por?: string
  ocupacion?: string
  observaciones_consulta?: string
  agudeza_visual?: AgudezaVisualData
  refraccion?: RefraccionData
  lentes_anteriores?: Record<string, any>
  estabilidad_refractiva?: string
  arm_cicloplejia?: Record<string, any>
  queratometria?: QueratometriaData
  presion_intraocular?: PresionIntraocularData
  lentes_contacto?: Record<string, any>
  examen_sensoriomotor?: Record<string, any>
  superficie_ocular?: SuperficieOcularData
  biomicroscopia?: BiomicroscopiaData
  fondo_ojo?: FondoOjoData
  conducta?: ConductaData
  datos_postop?: DatosPostopData
  indicaciones_texto?: string
  proximo_control?: string

  notas_internas?: string
  resumen_enviado_at?: string
  videos_enviados?: string[]
  sincronizado_geclisa_at?: string
  geclisa_sincronizado_en?: string
  geclisa_as_id?: number
  geclisa_hc_id?: number | null
  estado_legal?: 'DRAFT' | 'SIGNED' | 'AMENDED'
  profesional_user_id?: string | null
  profesional_matricula?: string | null
  signed_at?: string | null
  grace_until?: string | null
  signature_sha256?: string | null
  signature_version?: number
  geclisa_sync_status?: string | null
  enmiendas?: EnmiendaConsulta[]
  created_at?: string
  updated_at?: string
}

export interface EnmiendaConsulta {
  id: string
  consulta_id: string
  paciente_id: string
  profesional_user_id?: string | null
  profesional_nombre: string
  profesional_matricula?: string | null
  motivo_enmienda: string
  texto_adenda: string
  signature_sha256: string
  created_at: string
}

export interface HceAuditLog {
  id: string
  entidad: string
  entidad_id?: string | null
  paciente_id: string
  usuario_id?: string | null
  usuario_nombre?: string | null
  accion: string
  ip_address?: string | null
  user_agent?: string | null
  detalles?: Record<string, any>
  created_at: string
}


export interface EstudioOftalmo {
  id: string
  paciente_id: string
  consulta_id?: string | null
  tipo?: string
  tipo_estudio?: string
  ojo: 'AO' | 'OD' | 'OI'
  fecha: string
  notas?: string
  informe?: string
  archivo_url?: string
  archivo_nombre?: string
  geclisa_as_id?: number | null
  geclisa_archivo_id?: number | null
  origen?: 'estudios_tecnicos' | 'hce'
  estado?: string
  tecnico_usuario_id?: string | null
  tecnico_nombre?: string | null
  mime_type?: string | null
  k_med?: string
  paquimetria?: string
  created_at?: string
}

export interface RecetaAnteojos {
  id: string
  paciente_id: string
  consulta_id?: string | null
  prescripcion_id?: string | null
  fecha: string
  tipo_lente?: string
  tipo_cristal?: string
  od_esfera?: string
  od_cilindro?: string
  od_eje?: string
  od_adicion?: string
  oi_esfera?: string
  oi_cilindro?: string
  oi_eje?: string
  oi_adicion?: string
  dnp?: string
  tratamiento?: string
  indicaciones_optico?: string
  observaciones?: string
  lejos?: {
    od?: { esf?: string; cil?: string; eje?: string; dnp?: string }
    oi?: { esf?: string; cil?: string; eje?: string; dnp?: string }
  }
  cerca?: {
    od?: { esf?: string; cil?: string; eje?: string; dnp?: string }
    oi?: { esf?: string; cil?: string; eje?: string; dnp?: string }
  }
  created_at?: string
}

export interface RecetaFarmacoItem {
  med?: string
  pos?: string
  farmaco?: string
  posologia?: string
  ojo?: string
}

export interface RecetaFarmacos {
  id: string
  paciente_id: string
  consulta_id?: string | null
  fecha: string
  diagnostico?: string
  items: RecetaFarmacoItem[]
  indicaciones_generales?: string
  created_at?: string
}

export interface EstudioMaestroItem {
  id: string
  nombre: string
  texto_default: string
  orden: number
  activo: boolean
  updated_at?: string | null
}

export interface EstudioPackItem {
  id: string
  prestador_usuario_id?: string | null
  nombre: string
  diagnostico_default: string
  observaciones_default: string
  estudios_ids: string[]
  estudios?: EstudioMaestroItem[]
  orden: number
  activo: boolean
  updated_at?: string | null
}

export interface EstudiosConfigEfectiva {
  estudios_maestro: EstudioMaestroItem[]
  packs_efectivos: EstudioPackItem[]
  origen_packs?: 'propios' | 'propios_vacio' | 'titular' | 'generales'
}

export interface PedidoEstudio {
  id: string
  paciente_id: string
  consulta_id?: string | null
  lote_id?: string
  fecha: string
  grupo_preset?: string
  titulo?: string
  items?: string[]
  estudios?: string[]
  ojo?: string
  diagnostico?: string
  observaciones?: string
  estudio_nombre?: string
  texto_estudio?: string
  profesional_nombre?: string
  profesional_matricula?: string
  whatsapp_status?: string | null
  whatsapp_enviado_en?: string | null
  whatsapp_telefono?: string | null
  whatsapp_error?: string | null
  geclisa_im_id?: number | null
  geclisa_sync_status?: string | null
  geclisa_sincronizado_en?: string | null
  geclisa_error?: string | null
  prescripcion_id?: string | null
  created_at?: string
}

export type PedidoEstudios = PedidoEstudio


export interface EvolucionGeclisa {
  hc_id?: number
  fecha?: string
  fecha_hora?: string
  hora?: string
  prestador?: string
  especialidad?: string
  area?: string
  texto?: string
  nombre_plantilla?: string
  origen?: 'crm' | 'geclisa_escritorio'
  es_crm?: boolean
}

export interface HistoriaOftalmoPayload {
  success: boolean
  paciente: PacienteData
  historia: HistoriaClinicaOftalmo
  consultas: ConsultaOftalmo[]
  evoluciones_geclisa?: EvolucionGeclisa[]
  estudios: EstudioOftalmo[]
  recetas_anteojos: RecetaAnteojos[]
  recetas_farmacos: RecetaFarmacos[]
  pedidos_estudios: PedidoEstudio[]
}

export interface CirugiaCompletadaHce {
  turno_id: string
  fecha_cx: string
  ojo: string
  cx_realizada: string
  cirujano_nombre?: string
  estado?: string
}

export interface OverrideQuirofanoHce {
  activo?: boolean
  calculo_medico_original?: {
    modelo?: string | null
    dioptria?: string | number | null
    es_torico?: boolean
    torico_valor?: string | number | null
    torico_eje?: string | number | null
    lente_incision_grados?: string | number | null
    calculado_por?: string | null
    calculado_at?: string | null
  } | null
  lente_aplicado_quirofano?: {
    modelo?: string | null
    dioptria?: string | number | null
    es_torico?: boolean
    torico_valor?: string | number | null
    torico_eje?: string | number | null
    lente_incision_grados?: string | number | null
  } | null
  modificado_por?: string | null
  modificado_at?: string | null
  motivo?: string | null
}

export interface LioResumenOjoHce {
  lente_tipo?: string | null
  lente_dioptria?: string | number | null
  es_torico?: boolean
  lente_torico_valor?: string | number | null
  lente_torico_eje?: string | number | null
  lente_incision_grados?: string | number | null
  lio_calculado?: boolean
  estado_lio?: 'sellado' | 'borrador' | 'pendiente' | string
  lio_calculado_por?: string | null
  lio_calculado_at?: string | null
  lio_formula?: string | null
  lio_target_refractivo?: string | null
  override_quirofano?: OverrideQuirofanoHce | null
}

export interface TurnoQuirofanoHce extends LioResumenOjoHce {
  id: string
  paciente_id?: string
  asesoria_id?: string | null
  fecha_cirugia?: string | null
  hora_inicio?: string | null
  ojo?: string | null
  practica_nombre?: string | null
  cirujano_nombre?: string | null
  estado?: string | null
  consentimiento_estado?: string | null
  consentimiento_pdf_url?: string | null
  parte_quirurgico_pdf_url?: string | null
  lio_stock_reservado?: boolean
  asesorias_quirurgicas?: {
    id?: string
    practica_nombre?: string | null
    estado?: string | null
    fecha_definitiva_cirugia?: string | null
  } | null
}

export interface AsesoriaQuirofanoHce extends LioResumenOjoHce {
  id: string
  paciente_id?: string
  practica_nombre?: string | null
  ojo?: string | null
  cirujano_nombre?: string | null
  estado?: string | null
  fecha_definitiva_cirugia?: string | null
  created_at?: string | null
  lio_por_ojo?: Record<string, LioResumenOjoHce>
}

export interface QuirofanoPacienteHceResponse {
  success: boolean
  paciente_id: string
  turnos: TurnoQuirofanoHce[]
  asesorias_sin_turno: AsesoriaQuirofanoHce[]
  cirugias_completadas: CirugiaCompletadaHce[]
}
