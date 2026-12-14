export type OidcResponse = { state: string; iss?: string } & ({ code: string } | { error: string })

const adminPrefix = () => (window.Kline?.prefix || '/admin').replace(/\/+$/, '')
export const oidcCallbackPath = '/login/oidc/callback'

export function oidcRedirectUri() {
  return window.location.origin + adminPrefix() + oidcCallbackPath
}

export function startOidc() {
  window.location.assign(adminPrefix() + '/api/login/oidc/start')
}

// Read once, before Vue Router copies the callback URL into its own history.
export function readOidcResponse(): OidcResponse | null {
  if (window.location?.pathname !== adminPrefix() + oidcCallbackPath) return null
  const query = new URLSearchParams(window.location.search)
  window.history.replaceState(null, '', window.location.pathname)
  const state = query.get('state')
  const code = query.get('code')
  const error = query.get('error')
  if (!state || (code && error)) return null
  const iss = query.get('iss')
  const context = iss === null ? { state } : { state, iss }
  if (code) return { ...context, code }
  if (error) return { ...context, error }
  return null
}

// This is a public, same-origin exchange, not a request under the previous user's profile.
// Do not forward provider errors to the normal API message interceptor.
export async function exchangeOidcResponse(input: OidcResponse): Promise<string> {
  const controller = new AbortController()
  const timeout = setTimeout(() => controller.abort(), 30000)
  try {
    const response = await fetch(adminPrefix() + '/api/login/oidc/callback', {
      method: 'POST',
      credentials: 'same-origin',
      referrerPolicy: 'no-referrer',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(input),
      signal: controller.signal,
    })
    if (!response.ok) throw new Error('OIDC sign-in failed')
    const result = await response.json()
    if (result?.code !== 200 || typeof result.data?.token !== 'string' || !result.data.token.trim()) {
      throw new Error('OIDC sign-in failed')
    }
    return result.data.token
  } finally {
    clearTimeout(timeout)
  }
}
