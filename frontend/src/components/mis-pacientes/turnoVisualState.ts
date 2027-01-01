import { TurnoDilatacionRecord, TurnoMisPacientes } from '@/lib/misPacientesApi'

export type AppointmentVisualClass =
  | 'appointment-atendido'
  | 'appointment-reservado'
  | 'appointment-chequeo'
  | 'appointment-sobreturno'
  | 'appointment-confirmado'
  | 'appointment-espera'
  | 'appointment-sesiones'
  | 'appointment-circuito'
  | 'appointment-sin-turno'
  | 'appointment-libre'
  | 'appointment-excepcion'
  | 'appointment-feriado'
  | 'appointment-default'

export interface TurnoVisualResult {
  className: string
  statusClass: AppointmentVisualClass
  statusLabel: string
  isNonPatientSlot: boolean
  hasInconsistencia: boolean
}

const STATUS_LABELS: Record<AppointmentVisualClass, string> = {
  'appointment-reservado': 'Reservado',
  'appointment-confirmado': 'Confirmado',
  'appointment-espera': 'En espera',
  'appointment-atendido': 'Finalizado',
  'appointment-sobreturno': 'Sobreturno',
  'appointment-sesiones': 'Sesiones',
  'appointment-circuito': 'Circuito',
  'appointment-chequeo': 'Circuito',
  'appointment-sin-turno': 'Sin turno',
  'appointment-libre': 'Libre',
  'appointment-excepcion': 'Excepción',
  'appointment-feriado': 'Feriado',
  'appointment-default': '',
}

export function isTurnoInconsistenciaConsultorio(e: TurnoMisPacientes): boolean {
  return Boolean(e.inconsistenciaConsConsultorio)
}

export function resolveTurnoVisualState(
  e: TurnoMisPacientes,
  selectedLibreKey?: string | null
): TurnoVisualResult {
  const patients = Array.isArray(e.patients) ? e.patients : []
  const status = (e.status || e.estado || e.estadoTurno || '').toString().trim()
  const hasInconsistencia = isTurnoInconsistenciaConsultorio(e)

  let statusClass: AppointmentVisualClass = 'appointment-default'

  if (e.atendido === true) {
    statusClass = 'appointment-atendido'
  } else if (status === 'sesiones' && patients.length === 1 && patients[0]?.atendido === true) {
    statusClass = 'appointment-atendido'
  } else if (status === 'assigned') {
    statusClass = 'appointment-reservado'
  } else if (e.tipoCro === 'C' && patients.length > 0) {
    if (patients.length === 1 && patients[0]?.atendido) {
      statusClass = 'appointment-atendido'
    } else {
      statusClass = 'appointment-chequeo'
    }
  } else {
    switch (status) {
      case 'sobreturno':
        statusClass = 'appointment-sobreturno'
        break
      case 'sesiones':
        if (patients.length === 1) {
          const subStatus = (patients[0]?.status || '').toString().trim()
          if (subStatus === 'confirmado') {
            statusClass = 'appointment-confirmado'
          } else if (subStatus === 'enespera' || subStatus === 'sinturno_enespera') {
            statusClass = 'appointment-espera'
          } else {
            statusClass = 'appointment-sesiones'
          }
        } else {
          statusClass = 'appointment-sesiones'
        }
        break
      case 'circuito':
        statusClass = 'appointment-circuito'
        break
      case 'confirmado':
        statusClass = 'appointment-confirmado'
        break
      case 'sinturno_enespera':
        statusClass = 'appointment-sin-turno'
        break
      case 'enespera':
        statusClass = 'appointment-espera'
        break
      case 'free':
        statusClass = 'appointment-libre'
        break
      case 'exception':
        statusClass = 'appointment-excepcion'
        break
      case 'feriado':
        statusClass = 'appointment-feriado'
        break
      default:
        statusClass = 'appointment-default'
        break
    }
  }

  const classes = ['appointment-item', statusClass]
  if (hasInconsistencia) {
    classes.push('appointment-inconsistencia-consultorio')
  }
  const slotKey = String(e.guid || e.id || e.turnoId || '')
  if (statusClass === 'appointment-libre' && selectedLibreKey && slotKey === selectedLibreKey) {
    classes.push('appointment-libre-selected')
  }

  const isNonPatientSlot =
    statusClass === 'appointment-libre' ||
    statusClass === 'appointment-excepcion' ||
    statusClass === 'appointment-feriado'

  return {
    className: classes.join(' '),
    statusClass,
    statusLabel: STATUS_LABELS[statusClass] || status,
    isNonPatientSlot,
    hasInconsistencia,
  }
}

/**
 * Clave deterministica para public.turnos_dilatacion.
 * No altera el `slotKey` local utilizado para seleccionar `appointment-libre`.
 */
export function buildDilatacionSlotKey(turno: Pick<TurnoMisPacientes, 'turnoId' | 'turId' | 'id' | 'meId'>): string | null {
  const tid = Number(turno.turnoId ?? turno.turId ?? turno.id ?? 0)
  if (Number.isFinite(tid) && tid > 0) return `turno:${tid}`
  const mid = Number(turno.meId ?? 0)
  if (Number.isFinite(mid) && mid > 0) return `me:${mid}`
  return null
}

function formatHourLocal(iso: string | null | undefined): string {
  if (!iso) return '—'
  const dt = new Date(iso)
  if (Number.isNaN(dt.getTime())) return '—'
  return dt.toLocaleTimeString('es-AR', { hour: '2-digit', minute: '2-digit', hour12: false })
}

export function calcElapsedMinutes(startIso: string | null | undefined, endMs: number): number | null {
  if (!startIso) return null
  const startMs = Date.parse(startIso)
  if (Number.isNaN(startMs)) return null
  return Math.floor(Math.max(0, endMs - startMs) / 60000)
}

export interface DilatacionVisualBadge {
  label: string
  tooltip: string
  badgeClass: string
  buttonClass: string
}

export function formatDilatacionBadge(
  record: TurnoDilatacionRecord | null | undefined,
  nowMs: number
): DilatacionVisualBadge | null {
  if (!record || !record.estado) return null

  const totalMin = calcElapsedMinutes(record.iniciado_at, nowMs)
  const startHour = formatHourLocal(record.iniciado_at)

  if (record.estado === 'DILATADO') {
    const dilatadoEndMs = record.dilatado_at ? Date.parse(record.dilatado_at) : nowMs
    const hastaDilatadoMin = calcElapsedMinutes(record.iniciado_at, dilatadoEndMs)
    const dilatadoHour = formatHourLocal(record.dilatado_at)
    const compact =
      hastaDilatadoMin !== null && totalMin !== null
        ? `Dilatado · ${hastaDilatadoMin}m/${totalMin}m`
        : 'Dilatado'
    return {
      label: compact,
      tooltip: `Dilatado a las ${dilatadoHour} (inicio ${startHour}). Tardó ${hastaDilatadoMin ?? '—'} min • Total transcurrido: ${totalMin ?? '—'} min`,
      badgeClass: 'dilatacion-badge-dilatado',
      buttonClass: 'dilatacion-btn-dilatado',
    }
  }

  if (record.estado === 'DILATAR_CON_CICLO') {
    return {
      label: totalMin !== null ? `Ciclo · ${totalMin}m` : 'Ciclo',
      tooltip: `Dilatar con ciclo iniciado a las ${startHour} (${totalMin ?? '—'} min transcurridos)`,
      badgeClass: 'dilatacion-badge-ciclo',
      buttonClass: 'dilatacion-btn-ciclo',
    }
  }

  return {
    label: totalMin !== null ? `Dilatando · ${totalMin}m` : 'Dilatando',
    tooltip: `Dilatando desde las ${startHour} (${totalMin ?? '—'} min transcurridos)`,
    badgeClass: 'dilatacion-badge-dilatando',
    buttonClass: 'dilatacion-btn-dilatando',
  }
}
