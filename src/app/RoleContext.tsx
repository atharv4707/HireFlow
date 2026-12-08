import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from 'react'
import { authService } from '../services/authService'
import type { AuthUser, UserRole } from '../types/ats'

type RoleContextValue = {
  role: UserRole | null
  user: AuthUser | null
  isLoading: boolean
  setSession: (user: AuthUser) => void
  logout: () => void
}

const RoleContext = createContext<RoleContextValue | null>(null)

function readStoredUser(): AuthUser | null {
  const saved = localStorage.getItem('hireflow-user')
  if (!saved) return null
  try {
    const user = JSON.parse(saved) as AuthUser
    if (
      typeof user.id === 'string'
      && typeof user.full_name === 'string'
      && typeof user.email === 'string'
      && ['admin', 'recruiter', 'interviewer', 'candidate'].includes(user.role)
    ) {
      return user
    }
  } catch {
    localStorage.removeItem('hireflow-user')
  }
  return null
}

export function RoleProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<AuthUser | null>(() =>
    localStorage.getItem('hireflow-access-token') ? readStoredUser() : null,
  )
  const [isLoading, setIsLoading] = useState(
    () => Boolean(localStorage.getItem('hireflow-access-token')),
  )

  useEffect(() => {
    if (!localStorage.getItem('hireflow-access-token')) {
      setIsLoading(false)
      return
    }
    let active = true
    authService.currentUser()
      .then(currentUser => {
        if (!active) return
        localStorage.setItem('hireflow-user', JSON.stringify(currentUser))
        setUser(currentUser)
      })
      .catch(() => {
        if (!active) return
        authService.clearSession()
        setUser(null)
      })
      .finally(() => {
        if (active) setIsLoading(false)
      })
    return () => {
      active = false
    }
  }, [])

  const value = useMemo<RoleContextValue>(() => ({
    role: user?.role ?? null,
    user,
    isLoading,
    setSession: nextUser => {
      localStorage.setItem('hireflow-user', JSON.stringify(nextUser))
      setUser(nextUser)
    },
    logout: () => {
      authService.clearSession()
      setUser(null)
    },
  }), [isLoading, user])

  return <RoleContext.Provider value={value}>{children}</RoleContext.Provider>
}

export function useRole() {
  const context = useContext(RoleContext)
  if (!context) throw new Error('useRole must be used inside RoleProvider')
  return context
}
