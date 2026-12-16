'use client'

import React, { useEffect, useState } from 'react'
import { KeyRound, Lock, LogOut, ShieldCheck, X, AlertCircle } from 'lucide-react'
import { prescripcionesApi, SesionGeclisaEstado } from '@/lib/prescripcionesApi'

interface ModalSesionGeclisaProps {
  isOpen: boolean
  onClose: () => void
  sesionEstado: SesionGeclisaEstado | null
  onSesionActualizada: (estado: SesionGeclisaEstado) => void
}

export default function ModalSesionGeclisa({
  isOpen,
  onClose,
  sesionEstado,
  onSesionActualizada,
}: ModalSesionGeclisaProps) {
  const [username, setUsername] = useState(sesionEstado?.geclisa_username || '')
  const [password, setPassword] = useState('')
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    if (sesionEstado?.geclisa_username && !username) {
      setUsername(sesionEstado.geclisa_username)
    }
  }, [sesionEstado?.geclisa_username, username])

  if (!isOpen) return null

  const handleLogin = async (e: React.FormEvent) => {
    e.preventDefault()
    setError(null)
    setLoading(true)
    try {
      const estado = await prescripcionesApi.loginSesionGeclisa(username.trim(), password)
      setPassword('')
      onSesionActualizada(estado)
      onClose()
    } catch (err: any) {
      setError(err?.message || 'No se pudo iniciar la sesión Geclisa.')
    } finally {
      setLoading(false)
    }
  }

  const handleLogout = async () => {
    setError(null)
    setLoading(true)
    try {
      const estado = await prescripcionesApi.logoutSesionGeclisa()
      onSesionActualizada(estado)
      onClose()
    } catch (err: any) {
      setError(err?.message || 'Error cerrando sesión Geclisa.')
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="fixed inset-0 z-[70] flex items-center justify-center bg-slate-900/50 p-4 backdrop-blur-xs">
      <div className="w-full max-w-md rounded-2xl border border-slate-200 bg-white shadow-xl">
        <div className="flex items-center justify-between border-b border-slate-100 px-5 py-4">
          <div className="flex items-center gap-2.5">
            <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-teal-50 text-teal-700">
              <KeyRound className="h-5 w-5" />
            </div>
            <div>
              <h3 className="text-sm font-bold text-slate-900">Sesión Geclisa del Médico</h3>
              <p className="text-xs text-slate-500">Autenticación por jornada • Sin guardado de clave</p>
            </div>
          </div>
          <button onClick={onClose} className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-100 hover:text-slate-700">
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="p-5 space-y-4">
          {sesionEstado?.activa ? (
            <div className="rounded-xl border border-emerald-200 bg-emerald-50 p-4 space-y-2">
              <div className="flex items-center gap-2 text-emerald-800 font-semibold text-sm">
                <ShieldCheck className="h-4 w-4" />
                Sesión Geclisa activa ({sesionEstado.geclisa_username})
              </div>
              {sesionEstado.expires_at && (
                <p className="text-xs text-emerald-700">
                  Vence: {new Date(sesionEstado.expires_at).toLocaleString('es-AR')}
                </p>
              )}
              <button
                type="button"
                onClick={handleLogout}
                disabled={loading}
                className="mt-2 inline-flex items-center gap-1.5 rounded-lg border border-red-200 bg-white px-3 py-1.5 text-xs font-semibold text-red-700 hover:bg-red-50 disabled:opacity-50"
              >
                <LogOut className="h-3.5 w-3.5" />
                Cerrar sesión Geclisa
              </button>
            </div>
          ) : (
            <form onSubmit={handleLogin} className="space-y-3.5">
              <p className="text-xs text-slate-600 leading-relaxed">
                Ingresá tus credenciales personales de Geclisa para operar Mis Pacientes y emitir prescripciones electrónicas durante tu jornada.
              </p>

              {error && (
                <div className="flex items-start gap-2 rounded-xl border border-red-200 bg-red-50 p-3 text-xs text-red-800">
                  <AlertCircle className="h-4 w-4 shrink-0 mt-0.5" />
                  <span>{error}</span>
                </div>
              )}

              <div>
                <label className="block text-xs font-semibold text-slate-700 mb-1">Usuario Geclisa</label>
                <input
                  type="text"
                  required
                  value={username}
                  onChange={(e) => setUsername(e.target.value)}
                  placeholder="Ej: jgomez"
                  className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm focus:border-teal-500 focus:outline-none"
                />
              </div>

              <div>
                <label className="block text-xs font-semibold text-slate-700 mb-1">Contraseña Geclisa</label>
                <div className="relative">
                  <Lock className="absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
                  <input
                    type="password"
                    required
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    placeholder="••••••••"
                    className="w-full rounded-xl border border-slate-200 pl-9 pr-3 py-2 text-sm focus:border-teal-500 focus:outline-none"
                  />
                </div>
              </div>

              <div className="flex justify-end gap-2 pt-2">
                <button
                  type="button"
                  onClick={onClose}
                  className="rounded-xl border border-slate-200 px-4 py-2 text-xs font-semibold text-slate-600 hover:bg-slate-50"
                >
                  Cancelar
                </button>
                <button
                  type="submit"
                  disabled={loading}
                  className="rounded-xl bg-teal-600 px-4 py-2 text-xs font-semibold text-white hover:bg-teal-700 disabled:opacity-50"
                >
                  {loading ? 'Validando...' : 'Activar Sesión'}
                </button>
              </div>
            </form>
          )}
        </div>
      </div>
    </div>
  )
}
