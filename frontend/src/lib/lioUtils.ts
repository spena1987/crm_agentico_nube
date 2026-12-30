/**
 * Utilidades compartidas para normalización, formato y enlaces de Lente Intraocular (LIO).
 */

export interface CalculoLioUrlParams {
  busqueda?: string | null
  turno_id?: string | null
  asesoria_id?: string | null
  ojo?: string | null
}

/**
 * Convierte cualquier representación de dioptría ("+20.00 D", "20,5", "+ 20", 20)
 * a una cadena numérica válida para <input type="number"> (sin signo "+" inicial,
 * punto decimal y sin sufijo "D"). Devuelve "" si el valor es vacío o no numérico.
 */
export function normalizeDioptriaInput(value: string | number | null | undefined): string {
  if (value === null || value === undefined) return ''
  const raw = String(value).trim()
  if (!raw) return ''

  // Quitar sufijo D/d, espacios internos y reemplazar coma decimal por punto.
  const cleaned = raw
    .replace(/\s*[dD]\s*$/, '')
    .replace(/\s+/g, '')
    .replace(',', '.')
    .replace(/^\++/, '')

  if (!cleaned || cleaned === '-') return ''
  const num = Number(cleaned)
  if (!Number.isFinite(num)) return ''

  // Preservar representación decimal limpia sin notación científica ni "+" inicial.
  return cleaned
}

/**
 * Formatea una dioptría para lectura clínica humana con 2 decimales y un único
 * signo "+" para valores positivos (ej. 20 -> "+20.00 D", -2.5 -> "-2.50 D", 0 -> "0.00 D").
 * Devuelve "" si el valor es vacío o inválido.
 */
export function formatDioptriaDisplay(value: string | number | null | undefined): string {
  const normalized = normalizeDioptriaInput(value)
  if (!normalized) return ''
  const num = Number(normalized)
  if (!Number.isFinite(num)) return ''
  if (num === 0) return '0.00 D'
  const sign = num > 0 ? '+' : ''
  return `${sign}${num.toFixed(2)} D`
}

/**
 * Compara dos dioptrías de forma numérica tras normalizarlas
 * (ej. "20" == "+20.00 D", "" == null).
 */
export function dioptriasEqual(
  a: string | number | null | undefined,
  b: string | number | null | undefined
): boolean {
  const na = normalizeDioptriaInput(a)
  const nb = normalizeDioptriaInput(b)
  if (!na && !nb) return true
  if (!na || !nb) return false
  return Number(na) === Number(nb)
}

/**
 * Normaliza una cadena de ojo a "OD" | "OI" | "" para deep-links y comparaciones.
 */
export function normalizeOjoParam(ojo: string | null | undefined): 'OD' | 'OI' | '' {
  const upper = String(ojo || '').trim().toUpperCase()
  if (upper === 'OD' || upper === 'OI') return upper
  return ''
}

/**
 * Construye la URL hacia la Mesa de Cálculo de LIO preservando turno_id, asesoria_id y ojo.
 * Omite `busqueda` cuando está vacía.
 */
export function buildCalculoLioUrl(params: CalculoLioUrlParams): string {
  const sp = new URLSearchParams()
  const busqueda = String(params.busqueda || '').trim()
  const turnoId = String(params.turno_id || '').trim()
  const asesoriaId = String(params.asesoria_id || '').trim()
  const ojo = normalizeOjoParam(params.ojo)

  if (busqueda) sp.set('busqueda', busqueda)
  if (turnoId) sp.set('turno_id', turnoId)
  if (asesoriaId) sp.set('asesoria_id', asesoriaId)
  if (ojo) sp.set('ojo', ojo)

  const qs = sp.toString()
  return qs ? `/calculo-lio?${qs}` : '/calculo-lio'
}
