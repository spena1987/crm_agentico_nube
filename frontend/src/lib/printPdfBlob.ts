/**
 * Imprime un `Blob` PDF en un clic mediante un `<iframe>` oculto, difiriendo
 * la revocación del `blob:` URL hasta `afterprint` + timeout de seguridad (60 s).
 * Incluye fallback a `window.open` si el navegador o visor embebido impide imprimir desde iframe.
 */
export function printPdfBlob(blob: Blob): void {
  if (typeof window === 'undefined' || typeof document === 'undefined') return

  const url = URL.createObjectURL(blob)
  let cleaned = false

  const iframe = document.createElement('iframe')
  iframe.style.position = 'fixed'
  iframe.style.right = '0'
  iframe.style.bottom = '0'
  iframe.style.width = '0'
  iframe.style.height = '0'
  iframe.style.border = '0'
  iframe.style.opacity = '0'
  iframe.style.pointerEvents = 'none'
  iframe.setAttribute('aria-hidden', 'true')

  const cleanup = () => {
    if (cleaned) return
    cleaned = true
    window.removeEventListener('afterprint', cleanup)
    try {
      iframe.remove()
    } catch {
      // ignore
    }
    URL.revokeObjectURL(url)
  }

  window.addEventListener('afterprint', cleanup, { once: true })
  const safetyTimer = window.setTimeout(cleanup, 60000)

  iframe.onload = () => {
    try {
      const win = iframe.contentWindow
      if (!win) throw new Error('Iframe window unavailable')
      win.addEventListener?.('afterprint', () => {
        window.clearTimeout(safetyTimer)
        cleanup()
      }, { once: true })
      win.focus()
      win.print()
    } catch {
      window.open(url, '_blank', 'noopener,noreferrer')
    }
  }

  iframe.onerror = () => {
    window.open(url, '_blank', 'noopener,noreferrer')
  }

  iframe.src = url
  document.body.appendChild(iframe)
}
