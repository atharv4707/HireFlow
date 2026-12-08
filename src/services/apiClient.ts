import axios, {
  type InternalAxiosRequestConfig,
  type AxiosError,
} from 'axios'

export const apiClient = axios.create({
  baseURL: import.meta.env.VITE_API_URL || '/api/v1',
  timeout: 15_000,
  headers: { 'Content-Type': 'application/json' },
})

apiClient.interceptors.request.use((config) => {
  const token = localStorage.getItem('hireflow-access-token')
  if (token) config.headers.Authorization = `Bearer ${token}`
  return config
})

type RetryableConfig = InternalAxiosRequestConfig & { _retry?: boolean }

let refreshRequest: Promise<string | null> | null = null

apiClient.interceptors.response.use(
  response => response,
  async (error: AxiosError) => {
    const config = error.config as RetryableConfig | undefined
    const requestUrl = config?.url ?? ''
    const isAuthRequest = /\/auth\/(login|register|refresh)$/.test(requestUrl)
    if (
      error.response?.status !== 401
      || !config
      || config._retry
      || isAuthRequest
    ) {
      return Promise.reject(error)
    }

    const refreshToken = localStorage.getItem('hireflow-refresh-token')
    if (!refreshToken) {
      clearAuthTokens()
      return Promise.reject(error)
    }

    config._retry = true
    refreshRequest ??= axios
      .post<{ access_token: string; refresh_token: string }>(
        `${apiClient.defaults.baseURL}/auth/refresh`,
        { refresh_token: refreshToken },
        { timeout: apiClient.defaults.timeout },
      )
      .then(({ data }) => {
        saveAuthTokens(data.access_token, data.refresh_token)
        return data.access_token
      })
      .catch(() => {
        clearAuthTokens()
        return null
      })
      .finally(() => {
        refreshRequest = null
      })

    const token = await refreshRequest
    if (!token) return Promise.reject(error)
    config.headers.Authorization = `Bearer ${token}`
    return apiClient(config)
  },
)

export function saveAuthTokens(accessToken: string, refreshToken: string) {
  localStorage.setItem('hireflow-access-token', accessToken)
  localStorage.setItem('hireflow-refresh-token', refreshToken)
}

export function clearAuthTokens() {
  localStorage.removeItem('hireflow-access-token')
  localStorage.removeItem('hireflow-refresh-token')
  localStorage.removeItem('hireflow-user')
}

export function apiErrorMessage(error: unknown, fallback: string): string {
  if (axios.isAxiosError(error)) {
    const detail = error.response?.data?.detail
    if (typeof detail === 'string') return detail
    if (Array.isArray(detail)) {
      const messages = detail
        .map(item => {
          if (typeof item !== 'object' || item === null || !('msg' in item)) return null
          const location = 'loc' in item && Array.isArray(item.loc) ? item.loc.join('.') : ''
          return `${location ? `${location}: ` : ''}${String(item.msg)}`
        })
        .filter((message): message is string => message !== null)
      if (messages.length) return messages.join('; ')
    }
  }
  if (error instanceof Error) return error.message
  return fallback
}
