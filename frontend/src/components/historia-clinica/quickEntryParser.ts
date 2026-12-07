import { ConsultaOftalmo, CuadroKey } from './types'

export interface QeChip {
  key: string
  label: string
  value: string
  assumed?: string
}

export interface QeParseResult {
  patch: Partial<ConsultaOftalmo>
  cuadrosActivados: CuadroKey[]
  chips: QeChip[]
  warnings: string[]
}

const deacc = (s: string) =>
  s.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase()

const fmtD = (x: string) => {
  const n = parseFloat(x)
  if (isNaN(n)) return x
  return (n > 0 ? '+' : n < 0 ? '-' : '') + Math.abs(n).toFixed(2)
}

const AV_ABBR: Record<string, string> = {
  'Cuenta dedos': 'CD',
  'Movimiento de manos': 'MM',
  'Percepción luminosa': 'PL',
  'No percibe luz': 'NPL',
  'No mejora': 'NM'
}

const QE_EYE: Record<string, 'od' | 'oi' | 'ao'> = {
  od: 'od', oi: 'oi', ao: 'ao', ou: 'ao',
  'ojo derecho': 'od', 'ojo izquierdo': 'oi', 'ambos ojos': 'ao',
  ambos: 'ao', bilateral: 'ao', derecho: 'od', izquierdo: 'oi'
}

const QE_MOD: Record<string, 'sc' | 'cc' | 'csc' | 'est'> = {
  sc: 'sc', 's/c': 'sc', 'sin correccion': 'sc',
  cc: 'cc', 'c/c': 'cc', 'con correccion': 'cc',
  csc: 'csc', 'con su correccion': 'csc',
  est: 'est', estenopeico: 'est', ph: 'est',
  avsc: 'sc', avcc: 'cc', avcsc: 'csc', avce: 'est'
}

const QE_AVW: Record<string, string> = {
  cd: 'Cuenta dedos', 'cuenta dedos': 'Cuenta dedos',
  mm: 'Movimiento de manos', 'movimiento de manos': 'Movimiento de manos',
  pl: 'Percepción luminosa', 'percepcion luminosa': 'Percepción luminosa',
  npl: 'No percibe luz', 'no percibe luz': 'No percibe luz',
  nm: 'No mejora', 'no mejora': 'No mejora'
}

const QE_TEXT_RULES: { re: RegExp; key: 'bmc' | 'fo' | 'dx' | 'ind' | 'mc' | 'obs' | 'prox' }[] = [
  { re: /^(?:bmc|biomicroscopia|lampara(?:\s+de\s+hendidura)?|segmento\s+anterior)\b/, key: 'bmc' },
  { re: /^(?:fo|fondo\s+de\s+ojos?|fondo|oftalmoscopia)\b/, key: 'fo' },
  { re: /^(?:dx|diagnosticos?|diag|impresion\s+diagnostica)\b/, key: 'dx' },
  { re: /^(?:ind|indicaciones?|indico|tto|tratamiento)\b/, key: 'ind' },
  { re: /^(?:mc|motivo(?:\s+de\s+consulta)?|consulta\s+por|viene\s+por)\b/, key: 'mc' },
  { re: /^(?:obs|observaciones?)\b/, key: 'obs' },
  { re: /^(?:proximo\s+control|proximo|prox|control\s+en|volver\s+en)\b/, key: 'prox' }
]

const QE_STOP = new Set(
  'de del el la los las y e con en a al es da mide valor valores tiene presenta ojo ojos un una que se le lo su sus mmhg um micras micrones dioptrias d grados esf esfera cil cilindro para muy o u ve lee tambien medida medidas toma tomo medimos dio dieron hoy actual'.split(' ')
)

const QE_RE = /ambos ojos|ojo derecho|ojo izquierdo|sin correccion|con su correccion|con correccion|cuenta dedos|movimientos? de manos?|no percibe luz|percepcion luminosa|no mejora|[sc]\/c|k[12]\b|j ?\d{1,2}\b|\d{1,2}\/\d{1,3}|[+-]?\d+(?:\.\d+)?|[+-]?\.\d+|[a-zñ]+|@/g

type EyeKind = 'od' | 'oi' | 'ao' | null
type MeasKind = 'av' | 'rx' | 'arm' | 'cic' | 'k' | 'pio' | 'paq' | 'add' | null

interface QeBuf {
  meas: MeasKind
  nums: { v: number; raw: string; ax: boolean }[]
  eye: EyeKind
  pmod: 'aire' | 'apl'
}

export function parseQuickEntry(raw: string): QeParseResult {
  const patch: Partial<ConsultaOftalmo> = {}
  const cuadros = new Set<CuadroKey>()
  const chips: QeChip[] = []
  const warnings: string[] = []

  const normalized = String(raw || '')
    .replace(/×/g, 'x')
    .replace(/(\d),(\d)/g, '$1.$2')
    .replace(/([+-])\s+(?=\d+(?:\.\d+)?(?![\d/]))/g, '$1')

  const clauses = normalized.split(/\n|;/).map(c => c.trim()).filter(Boolean)

  for (const src of clauses) {
    const low = deacc(src)
    const toks: { t: string; s: number; e: number }[] = []
    let m: RegExpExecArray | null
    QE_RE.lastIndex = 0
    while ((m = QE_RE.exec(low))) {
      toks.push({ t: m[0], s: m.index, e: m.index + m[0].length })
    }

    let eye: EyeKind = null
    let eyeFresh = false
    let meas: MeasKind = null
    let mod: 'sc' | 'cc' | 'csc' | 'est' | null = null
    let pmod: 'aire' | 'apl' = 'apl'
    let axisNext = false
    let buf: QeBuf | null = null

    const setAv = (e: 'od' | 'oi', md: 'sc' | 'cc' | 'csc' | 'est', val: string, assumed?: string) => {
      const shortVal = AV_ABBR[val] || val
      patch.agudeza_visual = patch.agudeza_visual || { od: {}, oi: {}, ao: {} }
      const eyeObj = { ...(patch.agudeza_visual[e] || {}) }
      eyeObj[md] = shortVal
      patch.agudeza_visual[e] = eyeObj
      cuadros.add('agudeza_visual')
      chips.push({ key: `av_${e}_${md}`, label: `AV ${md.toUpperCase()} ${e.toUpperCase()}`, value: val, assumed })
    }

    const flushBuf = () => {
      if (!buf || !buf.nums.length) { buf = null; return }
      const b = buf
      buf = null
      const N = b.nums
      const ms = b.meas

      if (ms === 'rx' || ms === 'arm' || ms === 'cic' || (!ms && N.length % 3 === 0 && N.some(n => /[+-.]/.test(n.raw)))) {
        const kind = ms || 'rx'
        const sets: typeof N[] = []
        let cur: typeof N = []
        for (const n of N) {
          cur.push(n)
          if (n.ax || cur.length === 3) { sets.push(cur); cur = [] }
        }
        if (cur.length) sets.push(cur)

        const eyes: ('od' | 'oi')[] = b.eye === 'ao'
          ? ['od', 'oi']
          : b.eye
          ? [b.eye]
          : sets.length >= 2
          ? ['od', 'oi']
          : []

        if (!eyes.length) {
          warnings.push(`${kind.toUpperCase()} ${N.map(n => n.raw).join(' ')} — falta indicar ojo (OD/OI)`)
          return
        }

        sets.forEach((st, idx) => {
          const targetEye = b.eye === 'ao' ? (idx === 0 ? 'od' : 'oi') : eyes[idx]
          if (!targetEye) return
          const ax = st.find(n => n.ax)
          const non = st.filter(n => !n.ax)
          const esf = non[0] ? fmtD(non[0].raw) : (ax ? '0.00' : undefined)
          const cil = non[1] ? fmtD(non[1].raw) : (ax && non[0] ? fmtD(non[0].raw) : undefined)
          const eje = ax ? String(Math.round(Math.abs(ax.v))) : st[2] ? String(Math.round(Math.abs(st[2].v))) : undefined

          const applyEye = (ee: 'od' | 'oi') => {
            if (kind === 'rx') {
              patch.refraccion = patch.refraccion || { od: {}, oi: {} }
              patch.refraccion[ee] = { ...(patch.refraccion[ee] || {}), ...(esf ? { esf } : {}), ...(cil ? { cil } : {}), ...(eje ? { eje } : {}) }
              cuadros.add('refraccion')
            } else {
              patch.arm_cicloplejia = patch.arm_cicloplejia || {}
              const key = `${kind}_${ee}`
              patch.arm_cicloplejia[key] = { ...(patch.arm_cicloplejia[key] || {}), ...(esf ? { esf } : {}), ...(cil ? { cil } : {}), ...(eje ? { eje } : {}) }
              cuadros.add('arm_cicloplejia')
            }
            chips.push({
              key: `${kind}_${targetEye}`,
              label: `${kind.toUpperCase()} ${ee.toUpperCase()}`,
              value: [esf, cil, eje ? `x ${eje}` : ''].filter(Boolean).join(' ')
            })
          }
          if (b.eye === 'ao' && sets.length === 1) {
            applyEye('od')
            applyEye('oi')
          } else {
            applyEye(targetEye)
          }
        })
        return
      }

      if (ms === 'k') {
        const groups: ['od' | 'oi', typeof N][] =
          N.length >= 6 ? [['od', N.slice(0, N.length / 2)], ['oi', N.slice(N.length / 2)]]
          : N.length === 4 && N.every(n => n.v >= 30 && n.v <= 65) ? [['od', N.slice(0, 2)], ['oi', N.slice(2)]]
          : b.eye && b.eye !== 'ao' ? [[b.eye, N]]
          : b.eye === 'ao' ? [['od', N], ['oi', N]]
          : []
        if (!groups.length) { warnings.push('Queratometría — falta indicar ojo (OD/OI)'); return }
        for (const [ee, G] of groups) {
          const ks = G.filter(n => !n.ax && n.v >= 30 && n.v <= 65)
          const axs = G.filter(n => n.ax || n.v < 30 || n.v > 65)
          if (ks.length < 2) continue
          const k1 = Math.min(ks[0].v, ks[1].v).toFixed(2)
          const k2 = Math.max(ks[0].v, ks[1].v).toFixed(2)
          const ejec = axs[0] ? String(Math.round(axs[0].v)) : undefined
          patch.queratometria = patch.queratometria || {}
          patch.queratometria[ee] = { ...(patch.queratometria[ee] || {}), k1, k2, ...(ejec ? { ejec } : {}) }
          cuadros.add('queratometria')
          chips.push({ key: `k_${ee}`, label: `K ${ee.toUpperCase()}`, value: `${k1} / ${k2}${ejec ? ` @ ${ejec}` : ''}` })
        }
        return
      }

      if (ms === 'pio' || ms === 'paq' || (!ms && N.every(n => n.v >= 300 && n.v <= 800))) {
        const isPaq = ms === 'paq' || (!ms && N.every(n => n.v >= 300 && n.v <= 800))
        const targetEyes: ('od' | 'oi')[] =
          N.length >= 2 && (!b.eye || b.eye === 'ao') ? ['od', 'oi']
          : b.eye === 'ao' ? ['od', 'oi']
          : b.eye ? [b.eye]
          : ['od', 'oi']

        targetEyes.forEach((ee, idx) => {
          const valObj = N[idx] || N[0]
          if (!valObj) return
          const valStr = String(Math.round(valObj.v))
          patch.presion_intraocular = patch.presion_intraocular || {}
          if (isPaq) {
            patch.presion_intraocular[ee] = { ...(patch.presion_intraocular[ee] || {}), paq_aire: valStr }
            chips.push({ key: `paq_${ee}`, label: `Paq ${ee.toUpperCase()}`, value: `${valStr} µm` })
          } else {
            const field = b.pmod === 'aire' ? 'aire' : 'apl'
            patch.presion_intraocular[ee] = { ...(patch.presion_intraocular[ee] || {}), [field]: valStr }
            chips.push({ key: `pio_${ee}`, label: `PIO ${b.pmod} ${ee.toUpperCase()}`, value: `${valStr} mmHg` })
          }
          cuadros.add('presion_intraocular')
        })
        return
      }

      if (ms === 'add') {
        const addVal = fmtD(N[0].raw)
        patch.refraccion = patch.refraccion || { od: {}, oi: {} }
        patch.refraccion.od = { ...(patch.refraccion.od || {}), add: addVal }
        patch.refraccion.oi = { ...(patch.refraccion.oi || {}), add: addVal }
        cuadros.add('refraccion')
        chips.push({ key: 'rx_add', label: 'Adición AO', value: addVal })
      }
    }

    for (let i = 0; i < toks.length; i++) {
      const tk = toks[i]
      const t = tk.t

      if (/^[a-zñ]/.test(t)) {
        const rest = low.slice(tk.s)
        const rule = QE_TEXT_RULES.find(r => r.re.test(rest))
        if (rule) {
          flushBuf()
          const matchedLen = rest.match(rule.re)![0].length
          const textVal = src.slice(tk.s + matchedLen).replace(/^[\s:,.-]+/, '').trim()
          if (textVal) {
            if (rule.key === 'bmc' || rule.key === 'fo') {
              const targetKey = rule.key === 'bmc' ? 'biomicroscopia' : 'fondo_ojo'
              const cuadroKey: CuadroKey = rule.key === 'bmc' ? 'biomicroscopia' : 'fondo_ojo'
              if (eye && eye !== 'ao') {
                patch[targetKey] = { ...(patch[targetKey] || {}), modo: 'sep', [eye]: textVal }
              } else {
                patch[targetKey] = { ...(patch[targetKey] || {}), modo: 'ao', od: textVal, oi: textVal }
              }
              cuadros.add(cuadroKey)
              chips.push({ key: rule.key, label: rule.key === 'bmc' ? 'Biomicroscopía' : 'Fondo de ojo', value: textVal })
            } else if (rule.key === 'dx') {
              patch.conducta = { ...(patch.conducta || {}), dx_presuntivo: textVal }
              cuadros.add('conducta')
              chips.push({ key: 'dx', label: 'Diagnóstico', value: textVal })
            } else if (rule.key === 'ind') {
              patch.indicaciones_texto = textVal
              cuadros.add('conducta')
              chips.push({ key: 'ind', label: 'Indicaciones', value: textVal })
            } else if (rule.key === 'mc') {
              patch.motivo_consulta = textVal
              patch.motivos_consulta = [textVal]
              cuadros.add('motivo_observaciones')
              chips.push({ key: 'mc', label: 'Motivo', value: textVal })
            } else if (rule.key === 'obs') {
              patch.observaciones_consulta = textVal
              cuadros.add('motivo_observaciones')
              chips.push({ key: 'obs', label: 'Observaciones', value: textVal })
            } else if (rule.key === 'prox') {
              patch.proximo_control = textVal
              cuadros.add('conducta')
              chips.push({ key: 'prox', label: 'Próximo control', value: textVal })
            }
          }
          break
        }
      }

      if (QE_EYE[t]) {
        flushBuf()
        eye = QE_EYE[t]
        eyeFresh = true
        continue
      }

      if (QE_MOD[t]) {
        mod = QE_MOD[t]
        if (t.startsWith('av')) meas = 'av'
        continue
      }

      if (['av', 'agudeza', 'vision'].includes(t)) { flushBuf(); meas = 'av'; continue }
      if (['rx', 'refraccion', 'ref', 'subjetiva', 'subj'].includes(t)) { flushBuf(); meas = 'rx'; continue }
      if (['arm', 'auto', 'autorrefractometro', 'autorefractometro'].includes(t)) { flushBuf(); meas = 'arm'; continue }
      if (['cic', 'ciclo', 'cicloplejia'].includes(t)) { flushBuf(); meas = 'cic'; continue }
      if (['k', 'ks', 'queratometria', 'querato', 'kerato'].includes(t) || /^k[12]$/.test(t)) { flushBuf(); meas = 'k'; continue }
      if (['pio', 'tension', 'presion', 'tonometria', 'tio'].includes(t)) { flushBuf(); meas = 'pio'; continue }
      if (['paq', 'paqui', 'paquimetria', 'cct'].includes(t)) { flushBuf(); meas = 'paq'; continue }
      if (['add', 'adicion', 'ad'].includes(t)) { flushBuf(); meas = 'add'; continue }
      if (['aire', 'nct', 'neumo'].includes(t)) { pmod = 'aire'; if (!meas) meas = 'pio'; continue }
      if (['apl', 'aplanacion', 'goldmann', 'gat'].includes(t)) { pmod = 'apl'; if (!meas) meas = 'pio'; continue }
      if (t === 'x' || t === 'eje' || t === 'por' || t === '@') { axisNext = true; continue }

      if (QE_AVW[t] && (!meas || meas === 'av')) {
        const targetEyes: ('od' | 'oi')[] = eye === 'ao' || !eye ? ['od', 'oi'] : [eye]
        const nextTok = toks[i + 1]?.t
        const finalMod = nextTok && QE_MOD[nextTok] ? QE_MOD[nextTok] : (mod || 'sc')
        if (nextTok && QE_MOD[nextTok]) i++
        targetEyes.forEach(ee => setAv(ee, finalMod, QE_AVW[t]))
        continue
      }

      if (/^\d{1,2}\/\d{1,3}$/.test(t)) {
        if (meas === 'pio' || meas === 'paq') {
          const [a, b] = t.split('/')
          buf = { meas, nums: [{ v: +a, raw: a, ax: false }, { v: +b, raw: b, ax: false }], eye, pmod }
          flushBuf()
          continue
        }
        const targetEyes: ('od' | 'oi')[] = eye === 'ao' || !eye ? ['od', 'oi'] : [eye]
        const nextTok = toks[i + 1]?.t
        const finalMod = nextTok && QE_MOD[nextTok] ? QE_MOD[nextTok] : (mod || 'sc')
        if (nextTok && QE_MOD[nextTok]) i++
        targetEyes.forEach(ee => setAv(ee, finalMod, t, !mod && !QE_MOD[nextTok || ''] ? 'sin corrección' : undefined))
        eyeFresh = false
        continue
      }

      if (/^[+-]?\d|^[+-]?\./.test(t)) {
        if (!buf || buf.meas !== meas) {
          flushBuf()
          buf = { meas, nums: [], eye, pmod }
        }
        const curBuf: QeBuf = buf
        curBuf.nums.push({ v: parseFloat(t), raw: t, ax: axisNext })
        axisNext = false
        continue
      }

      if (!QE_STOP.has(t) && !eyeFresh) {
        // token desconocido no bloqueante
      }
    }
    flushBuf()
  }

  return {
    patch,
    cuadrosActivados: Array.from(cuadros),
    chips,
    warnings
  }
}
