/**
 * API client.
 *
 * Auth rides on an httpOnly cookie, so there is no token to read, store, or
 * attach here — `credentials: 'include'` tells fetch to send the cookie and
 * that is the whole of it. The token is not reachable from JavaScript by
 * design.
 */

const BASE = '/api/v1'

async function request(path, { method = 'GET', body } = {}) {
  const res = await fetch(`${BASE}${path}`, {
    method,
    headers: { 'Content-Type': 'application/json' },
    credentials: 'include', // send the auth cookie
    body: body ? JSON.stringify(body) : undefined,
  })

  if (res.status === 401) {
    const err = new Error('Your session has ended. Sign in again.')
    err.status = 401
    throw err
  }

  if (!res.ok) {
    let detail = `Request failed (${res.status})`
    try {
      const data = await res.json()
      if (data.detail) detail = data.detail
    } catch {
      // Not JSON. Keep the generic message.
    }
    const err = new Error(detail)
    err.status = res.status
    throw err
  }

  if (res.status === 204) return null
  return res.json()
}

export const api = {
  // Auth
  login: (username, password) =>
    request('/auth/login', { method: 'POST', body: { username, password } }),
  logout: () => request('/auth/logout', { method: 'POST' }),
  me: () => request('/auth/me'),

  // Dashboard
  dashboard: ({ days = 30, entity = 'tickets', team = '' } = {}) =>
    request(`/dashboard?days=${days}&entity=${entity}${team ? `&team=${team}` : ''}`),

  // Tickets
  tickets: (params = {}) => {
    const qs = new URLSearchParams(
      Object.entries(params).filter(([, v]) => v !== '' && v != null)
    ).toString()
    return request(`/tickets${qs ? `?${qs}` : ''}`)
  },
  ticketOptions: () => request('/tickets/options'),
  ticket: (id) => request(`/tickets/${id}`),
  createTicket: (data) => request('/tickets', { method: 'POST', body: data }),
  updateTicket: (id, data) =>
    request(`/tickets/${id}`, { method: 'PATCH', body: data }),
  addComment: (id, data) =>
    request(`/tickets/${id}/comments`, { method: 'POST', body: data }),
  sendTicket: (id, projectName) =>
    request(`/tickets/${id}/send`, { method: 'POST', body: { project_name: projectName } }),
  ssoStatus: () => request('/auth/sso/status'),
  mentionable: (ticketId, q) =>
    request(`/tickets/${ticketId}/mentionable?q=${encodeURIComponent(q)}`),
  editComment: (id, commentId, body) =>
    request(`/tickets/${id}/comments/${commentId}`, {
      method: 'PATCH',
      body: { body },
    }),
  deleteComment: (id, commentId) =>
    request(`/tickets/${id}/comments/${commentId}`, { method: 'DELETE' }),
  addCollaborator: (id, userId) =>
    request(`/tickets/${id}/collaborators?user_id=${userId}`, { method: 'POST' }),
  removeCollaborator: (id, userId) =>
    request(`/tickets/${id}/collaborators/${userId}`, { method: 'DELETE' }),

  // Tasks
  tasks: (params = {}) => {
    const qs = new URLSearchParams(
      Object.entries(params).filter(([, v]) => v !== '' && v != null)
    ).toString()
    return request(`/tasks${qs ? `?${qs}` : ''}`)
  },
  taskOptions: (params = {}) => {
    const qs = new URLSearchParams(
      Object.entries(params).filter(([, v]) => v !== '' && v != null)
    ).toString()
    return request(`/tasks/options${qs ? `?${qs}` : ''}`)
  },
  task: (id) => request(`/tasks/${id}`),
  createTask: (data) => request('/tasks', { method: 'POST', body: data }),
  updateTaskStatus: (id, status) =>
    request(`/tasks/${id}/status`, { method: 'PATCH', body: { status } }),
  addTaskComment: (id, data) =>
    request(`/tasks/${id}/comments`, { method: 'POST', body: data }),

  // Analysis
  analysis: ({ entity = 'tickets', view = 'status', days = '30', team = '' } = {}) =>
    request(
      `/analysis?entity=${entity}&view=${view}&days=${days}${team ? `&team=${team}` : ''}`
    ),

  // Admin
  admin: () => request('/admin'),
  adSync: () => request('/admin/ad-sync'),
  setUserRole: (userId, role) =>
    request(`/admin/users/${userId}/role`, { method: 'PATCH', body: { role } }),
  setUserTeam: (userId, team) =>
    request(`/admin/users/${userId}/team`, { method: 'PATCH', body: { team } }),
  resetUserPassword: (userId, password) =>
    request(`/admin/users/${userId}/password`, {
      method: 'PATCH',
      body: { password },
    }),
  updateSla: (rows) => request('/admin/sla', { method: 'PUT', body: { rows } }),
  addDepartment: (name) =>
    request('/admin/departments', { method: 'POST', body: { name } }),
  deleteDepartment: (id) =>
    request(`/admin/departments/${id}`, { method: 'DELETE' }),
  saveTeam: (id, name, name_he, notify_email) =>
    request('/admin/teams', { method: 'POST', body: { id, name, name_he, notify_email } }),
  saveTeamCategories: (teamId, categories) =>
    request(`/admin/team-categories/${encodeURIComponent(teamId)}`, {
      method: 'PUT',
      body: { categories },
    }),
  saveWebhook: (settings) => request('/admin/webhook', { method: 'PUT', body: settings }),
  saveTeamProjects: (teamId, projects) =>
    request(`/admin/team-projects/${encodeURIComponent(teamId)}`, {
      method: 'PUT',
      body: { projects },
    }),
  deleteTeam: (id) => request(`/admin/teams/${encodeURIComponent(id)}`, { method: 'DELETE' }),
  addRoom: (name, floor) =>
    request('/admin/rooms', { method: 'POST', body: { name, floor } }),
  deleteRoom: (id) => request(`/admin/rooms/${id}`, { method: 'DELETE' }),
  saveCategoryForm: (category, fields) =>
    request(`/admin/category-forms/${encodeURIComponent(category)}`, {
      method: 'PUT',
      body: { fields },
    }),
  deleteCategoryForm: (category) =>
    request(`/admin/category-forms/${encodeURIComponent(category)}`, { method: 'DELETE' }),

  // Attachments. Multipart, so it bypasses `request()` — that helper sets a
  // JSON content-type, and fetch has to set its own multipart boundary.
  uploadAttachment: async (ticketId, file) => {
    const form = new FormData()
    form.append('file', file)

    const res = await fetch(`${BASE}/tickets/${ticketId}/attachments`, {
      method: 'POST',
      credentials: 'include',
      body: form, // no Content-Type header: fetch fills in the boundary
    })

    if (!res.ok) {
      let detail = `Upload failed (${res.status})`
      try {
        const data = await res.json()
        if (data.detail) detail = data.detail
      } catch {
        // not JSON
      }
      throw new Error(detail)
    }

    return res.json()
  },
}
