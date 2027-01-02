'use client'

import React, { useEffect, useState } from 'react'
import { AlertCircle, FolderDown, Loader2, Maximize2, Minimize2, X } from 'lucide-react'
import { BACKEND_URL, getAuthHeaders } from '@/lib/api'

export interface VisorArchivoTarget {
  as_id: number
  titulo?: string
}

interface ModalVisorPdfGeclisaProps {
  archivo: VisorArchivoTarget | null
  onClose: () => void
}

export default function ModalVisorPdfGeclisa({
  archivo,
  onClose,
}: ModalVisorPdfGeclisaProps) {
  const [pantallaCompleta, setPantallaCompleta] = useState(false)
  const [blobUrl, setBlobUrl] = useState<string | null>(null)
  const [mimeType, setMimeType] = useState<string>('')
  const [cargando, setCargando] = useState(false)
  const [errorMsg, setErrorMsg] = useState('')
  const [retrySeq, setRetrySeq] = useState(0)

  const asId = archivo?.as_id ?? null
  const displayTitle = archivo?.titulo || (asId ? `Estudio #${asId}` : 'Archivo')

  useEffect(() => {
    if (!asId) {
      setBlobUrl(null)
      setMimeType('')
      setErrorMsg('')
      setCargando(false)
      return
    }

    let cancelled = false
    let createdUrl: string | null = null
    const controller = new AbortController()

    setBlobUrl(null)
    setMimeType('')
    setErrorMsg('')
    setCargando(true)

    const cargar = async () => {
      try {
        const headers = await getAuthHeaders()
        const res = await fetch(`${BACKEND_URL}/api/geclisa/archivos/${asId}/ver`, {
          headers,
          signal: controller.signal,
        })
        if (res.status === 401) {
          throw new Error('Sesión expirada. Volvé a iniciar sesión e intentá nuevamente.')
        }
        if (!res.ok) {
          const errData = await res.json().catch(() => null)
          throw new Error(errData?.detail || `Error HTTP ${res.status} al obtener archivo`)
        }
        const blob = await res.blob()
        if (cancelled) return
        createdUrl = URL.createObjectURL(blob)
        setMimeType(blob.type || '')
        setBlobUrl(createdUrl)
      } catch (err: any) {
        if (cancelled || err?.name === 'AbortError') return
        setErrorMsg(err?.message || 'No se pudo cargar el archivo desde Geclisa.')
      } finally {
        if (!cancelled) {
          setCargando(false)
        }
      }
    }

    void cargar()

    return () => {
      cancelled = true
      controller.abort()
      if (createdUrl) {
        URL.revokeObjectURL(createdUrl)
      }
    }
  }, [asId, retrySeq])

  if (!archivo) return null

  const isImage = mimeType.startsWith('image/')

  return (
    <div className="fixed inset-0 z-[80] bg-black/70 backdrop-blur-sm flex items-center justify-center p-4">
      <div
        className={`bg-white rounded-xl shadow-2xl flex flex-col overflow-hidden ${
          pantallaCompleta ? 'w-full h-full' : 'w-full max-w-4xl h-[85vh]'
        }`}
      >
        <div className="flex items-center justify-between px-4 py-2.5 border-b bg-[#f7fafb]">
          <span className="font-bold text-xs truncate max-w-md text-[#16323f]">
            {displayTitle}
          </span>
          <div className="flex items-center gap-2">
            {blobUrl && (
              <a
                href={blobUrl}
                download={displayTitle || `archivo_${archivo.as_id}`}
                className="p-1 text-[#728a99] hover:text-[#0e7c86]"
                title="Descargar archivo"
              >
                <FolderDown className="w-4 h-4" />
              </a>
            )}
            <button
              type="button"
              onClick={() => setPantallaCompleta(prev => !prev)}
              className="p-1 text-[#728a99] hover:text-[#16323f]"
              title={pantallaCompleta ? 'Reducir' : 'Pantalla completa'}
            >
              {pantallaCompleta ? <Minimize2 className="w-4 h-4" /> : <Maximize2 className="w-4 h-4" />}
            </button>
            <button
              type="button"
              onClick={onClose}
              className="p-1 text-[#728a99] hover:text-[#16323f]"
              title="Cerrar visor"
            >
              <X className="w-5 h-5" />
            </button>
          </div>
        </div>

        <div className="flex-1 bg-gray-100 p-2 flex flex-col items-center justify-center overflow-auto">
          {cargando ? (
            <div className="flex flex-col items-center gap-3 text-[#728a99]">
              <Loader2 className="w-8 h-8 animate-spin text-[#0e7c86]" />
              <span className="text-xs font-semibold">
                Descargando archivo desde Geclisa...
              </span>
            </div>
          ) : errorMsg ? (
            <div className="flex flex-col items-center gap-3 text-red-600 p-6 text-center max-w-md bg-red-50 border border-red-200 rounded-lg">
              <AlertCircle className="w-8 h-8 text-red-500" />
              <span className="text-xs font-semibold">{errorMsg}</span>
              <button
                type="button"
                onClick={() => setRetrySeq(prev => prev + 1)}
                className="mt-2 px-3 py-1 bg-red-600 text-white rounded text-xs font-bold hover:bg-red-700"
              >
                Reintentar
              </button>
            </div>
          ) : blobUrl ? (
            isImage ? (
              <img
                src={blobUrl}
                alt={displayTitle}
                className="max-w-full max-h-full object-contain rounded border border-gray-300 bg-white"
              />
            ) : (
              <iframe
                src={blobUrl}
                className="w-full h-full rounded border border-gray-300 bg-white"
                title={displayTitle}
              />
            )
          ) : null}
        </div>
      </div>
    </div>
  )
}
