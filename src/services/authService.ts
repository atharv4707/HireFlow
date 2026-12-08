import { apiClient, clearAuthTokens, saveAuthTokens } from './apiClient'
import type { AuthResponse, AuthUser, CandidateDetail } from '../types/ats'

export interface CandidateRegistration {
  full_name: string
  email: string
  password: string
}

export const authService = {
  async login(email: string, password: string): Promise<AuthResponse> {
    const { data } = await apiClient.post<AuthResponse>('/auth/login', {
      email,
      password,
    })
    return data
  },

  async registerCandidate(
    publicSlug: string,
    payload: CandidateRegistration,
  ): Promise<AuthResponse> {
    const { data } = await apiClient.post<AuthResponse>(
      `/public/organizations/${encodeURIComponent(publicSlug)}/candidate-registration`,
      payload,
    )
    return data
  },

  async currentUser(): Promise<AuthUser> {
    const { data } = await apiClient.get<AuthUser>('/auth/me')
    return data
  },

  async saveSession(session: AuthResponse): Promise<AuthUser> {
    saveAuthTokens(session.access_token, session.refresh_token)
    localStorage.setItem('hireflow-user', JSON.stringify(session.user))
    return session.user
  },

  clearSession(): void {
    clearAuthTokens()
  },
}

export type CandidateProfile = CandidateDetail
