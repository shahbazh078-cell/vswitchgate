// All API calls go through here. The URLs are relative, so the browser always talks to
// the same address the page came from (Vite on the laptop, Nginx on VM1).
import { session } from './session'

export class ApiError extends Error {
  constructor(status, error) {
    super(error?.message || 'Something went wrong')
    this.status = status
    this.code = error?.code
    this.details = Array.isArray(error?.details) ? error.details : []
  }
}

async function call(method, path, body) {
  let response
  try {
    response = await fetch('/api/v1' + path, {
      method,
      headers: body === undefined ? {} : { 'Content-Type': 'application/json' },
      body: body === undefined ? undefined : JSON.stringify(body),
    })
  } catch {
    throw new ApiError(0, { message: 'Can not reach the server. Check that it is running.' })
  }

  // every answer from our backend looks like { success, data, error }
  const json = await response.json().catch(() => null)
  if (json === null) {
    throw new ApiError(response.status, { message: `The backend did not answer (HTTP ${response.status}).` })
  }
  if (!json.success) {
    // the cookie expired while the page was open, so App.vue will show the login page
    if (response.status === 401) session.user = null
    throw new ApiError(response.status, json.error)
  }
  return json.data
}

export const api = {
  get: (path) => call('GET', path),
  post: (path, body) => call('POST', path, body),
  put: (path, body) => call('PUT', path, body),
  patch: (path, body) => call('PATCH', path, body),
  delete: (path) => call('DELETE', path),
}
