import type {
  CuadroKey,
  HceAjustesGlobales,
  HceCatalogoItem,
  HceConfigMap,
} from './types'
import { DEFAULT_HCE_AJUSTES_GLOBALES, DEFAULT_ORDEN_MAESTRO } from './catalogos'

export type CuadroProcedencia = 'base' | 'categoria' | 'motivo' | 'custom'

export interface ResolvedMotivoResult {
  cuadros: CuadroKey[]
  procedencia: Partial<Record<CuadroKey, CuadroProcedencia>>
  esPostop: boolean
}

export interface ResolvedMotivosResult {
  cuadros: CuadroKey[]
  esPostop: boolean
}

export function normalizeLabel(text?: string | null): string {
  return String(text || '')
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .replace(/\s+/g, ' ')
    .trim()
    .toLowerCase()
}

function getEffectiveAjustes(ajustesHce?: Partial<HceAjustesGlobales> | null): HceAjustesGlobales {
  return {
    hce_cuadros_base: {
      orden_maestro:
        ajustesHce?.hce_cuadros_base?.orden_maestro?.length
          ? ajustesHce.hce_cuadros_base.orden_maestro
          : DEFAULT_ORDEN_MAESTRO,
      cuadros_basicos:
        ajustesHce?.hce_cuadros_base?.cuadros_basicos
          ? ajustesHce.hce_cuadros_base.cuadros_basicos
          : DEFAULT_HCE_AJUSTES_GLOBALES.hce_cuadros_base.cuadros_basicos,
    },
    hce_motivo_categorias: {
      categorias: ajustesHce?.hce_motivo_categorias?.categorias || {},
    },
    hce_cascada_clinica: {
      motivo_a_dx: ajustesHce?.hce_cascada_clinica?.motivo_a_dx || {},
      dx_a_conducta: ajustesHce?.hce_cascada_clinica?.dx_a_conducta || {},
    },
  }
}

export function sortByOrdenMaestro(keys: CuadroKey[], ordenMaestro: CuadroKey[]): CuadroKey[] {
  const rank = new Map<CuadroKey, number>()
  ordenMaestro.forEach((k, idx) => rank.set(k, idx))
  DEFAULT_ORDEN_MAESTRO.forEach((k, idx) => {
    if (!rank.has(k)) rank.set(k, ordenMaestro.length + idx)
  })
  const unique = Array.from(new Set<CuadroKey>(['motivo_observaciones', ...keys]))
  return unique.sort((a, b) => {
    if (a === 'motivo_observaciones') return -1
    if (b === 'motivo_observaciones') return 1
    return (rank.get(a) ?? 999) - (rank.get(b) ?? 999)
  })
}

function findCategoriaDelta(
  grupo: string | undefined,
  categoriasMap: HceAjustesGlobales['hce_motivo_categorias']['categorias']
) {
  if (!grupo) return undefined
  const normGrupo = normalizeLabel(grupo)
  for (const [k, delta] of Object.entries(categoriasMap || {})) {
    if (normalizeLabel(k) === normGrupo) return delta
  }
  return undefined
}

export function resolveCuadrosForMotivo(
  motivoItem: HceCatalogoItem,
  ajustesHce?: Partial<HceAjustesGlobales> | null
): ResolvedMotivoResult {
  const ajustes = getEffectiveAjustes(ajustesHce)
  const { orden_maestro, cuadros_basicos } = ajustes.hce_cuadros_base
  const catDelta = findCategoriaDelta(motivoItem.grupo, ajustes.hce_motivo_categorias.categorias)

  const procedencia: Partial<Record<CuadroKey, CuadroProcedencia>> = {
    motivo_observaciones: 'base',
  }

  const isLegacy = motivoItem.herencia_modo == null
  const legacyHasCustom = isLegacy && Array.isArray(motivoItem.cuadros_default) && motivoItem.cuadros_default.length > 0
  const effectiveMode = legacyHasCustom
    ? 'custom'
    : (motivoItem.herencia_modo || 'inherit')

  let resultSet = new Set<CuadroKey>(['motivo_observaciones'])

  if (effectiveMode === 'custom') {
    for (const k of motivoItem.cuadros_default || []) {
      if (k !== 'motivo_observaciones') {
        resultSet.add(k)
        procedencia[k] = 'custom'
      }
    }
  } else {
    // Base
    for (const k of cuadros_basicos) {
      if (k !== 'motivo_observaciones') {
        resultSet.add(k)
        procedencia[k] = 'base'
      }
    }
    // Categoría delta (precedencia de exclusión)
    if (catDelta) {
      for (const k of catDelta.cuadros_extra || []) {
        if (k !== 'motivo_observaciones') {
          resultSet.add(k)
          procedencia[k] = 'categoria'
        }
      }
      for (const k of catDelta.cuadros_excluir || []) {
        if (k !== 'motivo_observaciones') {
          resultSet.delete(k)
          delete procedencia[k]
        }
      }
    }
    // Motivo delta (modo extend)
    if (effectiveMode === 'extend') {
      for (const k of motivoItem.cuadros_extra || []) {
        if (k !== 'motivo_observaciones') {
          resultSet.add(k)
          procedencia[k] = 'motivo'
        }
      }
      for (const k of motivoItem.cuadros_excluir || []) {
        if (k !== 'motivo_observaciones') {
          resultSet.delete(k)
          delete procedencia[k]
        }
      }
    }
  }

  const cuadros = sortByOrdenMaestro(Array.from(resultSet), orden_maestro)
  const legacyPostop = isLegacy && normalizeLabel(motivoItem.label).includes('postop')
  const esPostop =
    cuadros.includes('datos_cirugia_postop') ||
    Boolean(catDelta?.es_postop) ||
    legacyPostop

  return { cuadros, procedencia, esPostop }
}

export function resolveCuadrosForMotivos(
  motivoLabels: string[],
  hceConfig?: HceConfigMap | null,
  ajustesHce?: Partial<HceAjustesGlobales> | null
): ResolvedMotivosResult {
  if (!motivoLabels || motivoLabels.length === 0) {
    return { cuadros: ['motivo_observaciones'], esPostop: false }
  }
  const ajustes = getEffectiveAjustes(ajustesHce)
  const { orden_maestro } = ajustes.hce_cuadros_base
  const activeMotivos = (hceConfig?.motivos?.items || []).filter(i => i.activo !== false)

  const unionSet = new Set<CuadroKey>(['motivo_observaciones'])
  let esPostop = false

  for (const label of motivoLabels) {
    const norm = normalizeLabel(label)
    if (!norm) continue
    const found = activeMotivos.find(it => normalizeLabel(it.label) === norm)
    if (!found) continue
    const res = resolveCuadrosForMotivo(found, ajustes)
    for (const k of res.cuadros) unionSet.add(k)
    if (res.esPostop) esPostop = true
  }

  const cuadros = sortByOrdenMaestro(Array.from(unionSet), orden_maestro)
  if (cuadros.includes('datos_cirugia_postop')) esPostop = true
  return { cuadros, esPostop }
}

function lookupNormalizedMap(
  key: string | undefined,
  mapping: Record<string, string[]>
): string[] {
  if (!key) return []
  const norm = normalizeLabel(key)
  for (const [k, vals] of Object.entries(mapping || {})) {
    if (normalizeLabel(k) === norm) return vals || []
  }
  return []
}

export function resolveSugerenciasDx(
  motivoLabels: string[],
  hceConfig?: HceConfigMap | null,
  ajustesHce?: Partial<HceAjustesGlobales> | null
): string[] {
  if (!motivoLabels || motivoLabels.length === 0) return []
  const ajustes = getEffectiveAjustes(ajustesHce)
  const activeMotivos = (hceConfig?.motivos?.items || []).filter(i => i.activo !== false)
  const out = new Set<string>()

  for (const label of motivoLabels) {
    const norm = normalizeLabel(label)
    const found = activeMotivos.find(it => normalizeLabel(it.label) === norm)
    if (!found?.grupo) continue
    for (const dxGroup of lookupNormalizedMap(found.grupo, ajustes.hce_cascada_clinica.motivo_a_dx)) {
      if (dxGroup && dxGroup.trim()) out.add(dxGroup.trim())
    }
  }
  return Array.from(out)
}

export function resolveSugerenciasConducta(
  dxLabel: string | undefined,
  motivoLabels: string[],
  hceConfig?: HceConfigMap | null,
  ajustesHce?: Partial<HceAjustesGlobales> | null
): string[] {
  const ajustes = getEffectiveAjustes(ajustesHce)
  const dxMap = ajustes.hce_cascada_clinica.dx_a_conducta
  const out = new Set<string>()

  if (dxLabel && dxLabel.trim()) {
    const normDx = normalizeLabel(dxLabel)
    const activeDx = (hceConfig?.diagnosticos_presuntivos?.items || []).filter(i => i.activo !== false)
    const foundDx = activeDx.find(it => normalizeLabel(it.label) === normDx)
    if (foundDx?.grupo) {
      for (const cGroup of lookupNormalizedMap(foundDx.grupo, dxMap)) {
        if (cGroup && cGroup.trim()) out.add(cGroup.trim())
      }
      if (out.size > 0) return Array.from(out)
    }
  }

  // Fallback cuando dxLabel está vacío o es texto libre sin coincidencia en catálogo
  const dxGroupsFromMotivo = resolveSugerenciasDx(motivoLabels, hceConfig, ajustes)
  for (const dxGrp of dxGroupsFromMotivo) {
    for (const cGroup of lookupNormalizedMap(dxGrp, dxMap)) {
      if (cGroup && cGroup.trim()) out.add(cGroup.trim())
    }
  }
  return Array.from(out)
}
