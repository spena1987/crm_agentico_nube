import type { AmbientSegmentRecord, AmbientSessionMeta } from '@/types/ambientVoice'

export const AMBIENT_VOICE_DB_NAME = 'crm_ambient_voice_v1'
export const AMBIENT_VOICE_DB_VERSION = 1
export const STORE_SEGMENTS = 'segments'
export const STORE_SESSIONS = 'sessions'
export const AMBIENT_VOICE_TTL_MS = 2 * 60 * 60 * 1000 // 2 horas

let dbPromise: Promise<IDBDatabase> | null = null

function isIndexedDbAvailable(): boolean {
  return typeof window !== 'undefined' && typeof window.indexedDB !== 'undefined'
}

function openAmbientVoiceDb(): Promise<IDBDatabase> {
  if (!isIndexedDbAvailable()) {
    return Promise.reject(new Error('IndexedDB no disponible en este entorno.'))
  }
  if (dbPromise) return dbPromise

  dbPromise = new Promise<IDBDatabase>((resolve, reject) => {
    const req = window.indexedDB.open(AMBIENT_VOICE_DB_NAME, AMBIENT_VOICE_DB_VERSION)

    req.onupgradeneeded = () => {
      const db = req.result
      if (!db.objectStoreNames.contains(STORE_SEGMENTS)) {
        const segStore = db.createObjectStore(STORE_SEGMENTS, { keyPath: 'id' })
        segStore.createIndex('by_session', 'sessionId', { unique: false })
        segStore.createIndex('by_physician', 'physicianId', { unique: false })
      }
      if (!db.objectStoreNames.contains(STORE_SESSIONS)) {
        const sessStore = db.createObjectStore(STORE_SESSIONS, { keyPath: 'sessionId' })
        sessStore.createIndex('by_physician', 'physicianId', { unique: false })
      }
    }

    req.onsuccess = () => {
      const db = req.result
      db.onversionchange = () => {
        db.close()
        dbPromise = null
      }
      resolve(db)
    }

    req.onerror = () => {
      dbPromise = null
      reject(req.error || new Error('No se pudo abrir IndexedDB para grabación ambiental.'))
    }
  })

  return dbPromise
}

export function isQuotaExceededError(err: unknown): boolean {
  if (!err || typeof err !== 'object') return false
  const e = err as { name?: string; code?: number }
  return e.name === 'QuotaExceededError' || e.name === 'NS_ERROR_DOM_QUOTA_REACHED' || e.code === 22
}

export async function saveSessionMeta(meta: AmbientSessionMeta): Promise<void> {
  const db = await openAmbientVoiceDb()
  await new Promise<void>((resolve, reject) => {
    const tx = db.transaction(STORE_SESSIONS, 'readwrite')
    tx.objectStore(STORE_SESSIONS).put(meta)
    tx.oncomplete = () => resolve()
    tx.onerror = () => reject(tx.error || new Error('Error guardando sesión en IndexedDB.'))
    tx.onabort = () => reject(tx.error || new Error('Transacción abortada guardando sesión.'))
  })
}

export async function getSessionsByPhysician(physicianId: string): Promise<AmbientSessionMeta[]> {
  if (!isIndexedDbAvailable() || !physicianId) return []
  const db = await openAmbientVoiceDb()
  return new Promise<AmbientSessionMeta[]>((resolve, reject) => {
    const tx = db.transaction(STORE_SESSIONS, 'readonly')
    const idx = tx.objectStore(STORE_SESSIONS).index('by_physician')
    const req = idx.getAll(physicianId)
    req.onsuccess = () => resolve((req.result || []) as AmbientSessionMeta[])
    req.onerror = () => reject(req.error || new Error('Error leyendo sesiones en IndexedDB.'))
  })
}

export async function saveSegmentRecord(record: AmbientSegmentRecord): Promise<void> {
  const db = await openAmbientVoiceDb()
  await new Promise<void>((resolve, reject) => {
    const tx = db.transaction(STORE_SEGMENTS, 'readwrite')
    tx.objectStore(STORE_SEGMENTS).put(record)
    tx.oncomplete = () => resolve()
    tx.onerror = () => reject(tx.error || new Error('Error guardando segmento en IndexedDB.'))
    tx.onabort = () => reject(tx.error || new Error('Transacción abortada guardando segmento.'))
  })
}

export async function getSegmentsBySession(
  sessionId: string,
  physicianId: string
): Promise<AmbientSegmentRecord[]> {
  if (!isIndexedDbAvailable() || !sessionId) return []
  const db = await openAmbientVoiceDb()
  const rows = await new Promise<AmbientSegmentRecord[]>((resolve, reject) => {
    const tx = db.transaction(STORE_SEGMENTS, 'readonly')
    const idx = tx.objectStore(STORE_SEGMENTS).index('by_session')
    const req = idx.getAll(sessionId)
    req.onsuccess = () => resolve((req.result || []) as AmbientSegmentRecord[])
    req.onerror = () => reject(req.error || new Error('Error leyendo segmentos en IndexedDB.'))
  })
  return rows
    .filter((r) => r.physicianId === physicianId)
    .sort((a, b) => a.seq - b.seq)
}

export async function purgeSessionSegments(sessionId: string): Promise<void> {
  if (!isIndexedDbAvailable() || !sessionId) return
  const db = await openAmbientVoiceDb()
  await new Promise<void>((resolve, reject) => {
    const tx = db.transaction(STORE_SEGMENTS, 'readwrite')
    const store = tx.objectStore(STORE_SEGMENTS)
    const idx = store.index('by_session')
    const req = idx.getAllKeys(sessionId)
    req.onsuccess = () => {
      for (const key of req.result || []) {
        store.delete(key)
      }
    }
    tx.oncomplete = () => resolve()
    tx.onerror = () => reject(tx.error || new Error('Error eliminando segmentos de sesión.'))
  })
}

export async function purgeSession(sessionId: string): Promise<void> {
  if (!isIndexedDbAvailable() || !sessionId) return
  const db = await openAmbientVoiceDb()
  await new Promise<void>((resolve, reject) => {
    const tx = db.transaction([STORE_SEGMENTS, STORE_SESSIONS], 'readwrite')
    const segStore = tx.objectStore(STORE_SEGMENTS)
    const idx = segStore.index('by_session')
    const req = idx.getAllKeys(sessionId)
    req.onsuccess = () => {
      for (const key of req.result || []) {
        segStore.delete(key)
      }
    }
    tx.objectStore(STORE_SESSIONS).delete(sessionId)
    tx.oncomplete = () => resolve()
    tx.onerror = () => reject(tx.error || new Error('Error eliminando sesión en IndexedDB.'))
  })
}

export async function purgeByPhysicianId(physicianId: string): Promise<void> {
  if (!isIndexedDbAvailable() || !physicianId) return
  const db = await openAmbientVoiceDb()
  await new Promise<void>((resolve, reject) => {
    const tx = db.transaction([STORE_SEGMENTS, STORE_SESSIONS], 'readwrite')
    const segStore = tx.objectStore(STORE_SEGMENTS)
    const segIdx = segStore.index('by_physician')
    const segReq = segIdx.getAllKeys(physicianId)
    segReq.onsuccess = () => {
      for (const key of segReq.result || []) {
        segStore.delete(key)
      }
    }
    const sessStore = tx.objectStore(STORE_SESSIONS)
    const sessIdx = sessStore.index('by_physician')
    const sessReq = sessIdx.getAllKeys(physicianId)
    sessReq.onsuccess = () => {
      for (const key of sessReq.result || []) {
        sessStore.delete(key)
      }
    }
    tx.oncomplete = () => resolve()
    tx.onerror = () => reject(tx.error || new Error('Error purgando datos del médico en IndexedDB.'))
  })
}

export async function purgeAllAmbientVoiceData(): Promise<void> {
  if (!isIndexedDbAvailable()) return
  try {
    const db = await openAmbientVoiceDb()
    await new Promise<void>((resolve, reject) => {
      const tx = db.transaction([STORE_SEGMENTS, STORE_SESSIONS], 'readwrite')
      tx.objectStore(STORE_SEGMENTS).clear()
      tx.objectStore(STORE_SESSIONS).clear()
      tx.oncomplete = () => resolve()
      tx.onerror = () => reject(tx.error || new Error('Error purgando IndexedDB de voz ambiental.'))
    })
  } catch {
    // Silencioso en logout para no bloquear cierre de sesión
  }
}

export async function sweepExpiredSessions(nowMs: number = Date.now()): Promise<number> {
  if (!isIndexedDbAvailable()) return 0
  try {
    const db = await openAmbientVoiceDb()
    const expiredSessionIds = await new Promise<string[]>((resolve, reject) => {
      const tx = db.transaction(STORE_SESSIONS, 'readonly')
      const req = tx.objectStore(STORE_SESSIONS).getAll()
      req.onsuccess = () => {
        const all = (req.result || []) as AmbientSessionMeta[]
        const expired = all
          .filter((s) => nowMs - (s.createdAt || 0) > AMBIENT_VOICE_TTL_MS)
          .map((s) => s.sessionId)
        resolve(expired)
      }
      req.onerror = () => reject(req.error)
    })
    for (const sid of expiredSessionIds) {
      await purgeSession(sid)
    }
    return expiredSessionIds.length
  } catch {
    return 0
  }
}
