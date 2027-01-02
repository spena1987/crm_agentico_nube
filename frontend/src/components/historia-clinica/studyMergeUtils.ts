import type { EstudioOftalmo } from '@/components/historia-clinica/types'
import type { StudyType } from '@/types/clinicalAi'

export interface ArchivoGeclisa {
  as_id: number
  fecha: string
  hora?: string
  titulo: string
  prestador?: string
  clase?: string
  formato?: string
  url?: string
  am_id?: number
}

export interface GeclisaStudyOption {
  as_id: number
  am_id?: number
  titulo: string
  fecha: string
  clase?: string
  formato?: string
}

export const STUDY_TYPE_OPTIONS: { value: StudyType; label: string }[] = [
  { value: 'auto', label: 'Auto-detectar' },
  { value: 'biometry', label: 'Biometría óptica (IOL Master)' },
  { value: 'pentacam', label: 'Pentacam' },
  { value: 'oct', label: 'OCT' },
  { value: 'specular_microscopy', label: 'Microscopía especular' },
  { value: 'other', label: 'Otro' },
]

export function isPdfFile(formato?: string | null, titulo?: string | null, url?: string | null): boolean {
  const fmt = (formato || '').toLowerCase()
  const tit = (titulo || '').toLowerCase()
  const u = (url || '').toLowerCase()
  if (fmt.includes('pdf') || tit.endsWith('.pdf') || u.includes('.pdf')) return true
  if (fmt && !fmt.includes('pdf')) return false
  if (/\.(png|jpe?g|webp|gif|bmp|tiff?)(\?.*)?$/i.test(tit || u)) return false
  return true
}

export function normalizeDateToIso(raw?: string | null): string {
  if (!raw) return ''
  const s = raw.trim()
  if (/^\d{4}-\d{2}-\d{2}/.test(s)) return s.slice(0, 10)
  const dmy = s.match(/^(\d{1,2})\/(\d{1,2})\/(\d{4})/)
  if (dmy) {
    const [, d, m, y] = dmy
    return `${y}-${m.padStart(2, '0')}-${d.padStart(2, '0')}`
  }
  return ''
}

export function getUniqueGeclisaFiles(
  estudios: EstudioOftalmo[],
  archivosGeclisa: ArchivoGeclisa[]
): ArchivoGeclisa[] {
  const existingAsIds = new Set<number>()
  for (const est of estudios || []) {
    if (est.geclisa_as_id != null) {
      const n = Number(est.geclisa_as_id)
      if (!Number.isNaN(n) && n > 0) existingAsIds.add(n)
    }
  }
  const seenGeclisa = new Set<number>()
  const unique: ArchivoGeclisa[] = []
  for (const arch of archivosGeclisa || []) {
    const n = Number(arch.as_id)
    if (Number.isNaN(n) || n <= 0) continue
    if (existingAsIds.has(n) || seenGeclisa.has(n)) continue
    seenGeclisa.add(n)
    unique.push({ ...arch, as_id: n })
  }
  return unique
}
