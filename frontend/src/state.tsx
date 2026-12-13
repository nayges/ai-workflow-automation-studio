/* eslint-disable react-refresh/only-export-components -- context module exports its provider and hooks together */
import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from 'react'
import { api, TOKEN_KEY, token } from './api'
import type { Me, Meta } from './types'

export type Theme = 'light' | 'dark'
const THEME_KEY = 'wfstudio_theme'

function applyTheme(t: Theme) {
  document.documentElement.classList.toggle('dark', t === 'dark')
  document.documentElement.style.colorScheme = t
}

interface AppState {
  meta: Meta | null; metaError: string; theme: Theme; setTheme: (t: Theme) => void
  me: Me | null; ready: boolean; signIn: (tok: string, me: Me) => void; signOut: () => void
}
const Ctx = createContext<AppState | null>(null)

export function AppProvider({ children }: { children: ReactNode }) {
  const [meta, setMeta] = useState<Meta | null>(null)
  const [metaError, setMetaError] = useState('')
  const [me, setMe] = useState<Me | null>(null)
  const [ready, setReady] = useState(false)
  const [theme, setThemeState] = useState<Theme>(() => (localStorage.getItem(THEME_KEY) === 'dark' ? 'dark' : 'light'))
  useEffect(() => { api.meta().then(setMeta).catch((e) => setMetaError(e.message)) }, [])
  useEffect(() => {
    if (!token()) { setReady(true); return }
    api.me().then(setMe).catch(() => setMe(null)).finally(() => setReady(true))
  }, [])
  useEffect(() => {
    const h = () => setMe(null)
    window.addEventListener('auth-expired', h)
    return () => window.removeEventListener('auth-expired', h)
  }, [])
  useEffect(() => { applyTheme(theme) }, [theme])
  const setTheme = useCallback((t: Theme) => { localStorage.setItem(THEME_KEY, t); setThemeState(t) }, [])
  const signIn = useCallback((tok: string, m: Me) => { sessionStorage.setItem(TOKEN_KEY, tok); setMe(m) }, [])
  const signOut = useCallback(() => { sessionStorage.removeItem(TOKEN_KEY); setMe(null) }, [])
  return <Ctx.Provider value={{ meta, metaError, theme, setTheme, me, ready, signIn, signOut }}>{children}</Ctx.Provider>
}

export function useApp() {
  const v = useContext(Ctx)
  if (!v) throw new Error('useApp outside provider')
  return v
}

export function useLoad<T>(fn: () => Promise<T>, deps: unknown[] = []) {
  const { me } = useApp()
  const [data, setData] = useState<T | null>(null)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(true)
  const [tick, setTick] = useState(0)
  useEffect(() => {
    let alive = true
    setLoading(true)
    setError('')
    fn().then((d) => { if (alive) setData(d) }).catch((e) => { if (alive) setError(e.message) }).finally(() => { if (alive) setLoading(false) })
    return () => { alive = false }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, tick, me?.id])
  return { data, error, loading, reload: () => setTick((t) => t + 1) }
}

export const can = (me: Me | null, ...roles: string[]) => !!me && roles.includes(me.role)
