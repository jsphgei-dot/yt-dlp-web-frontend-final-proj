;(function () {
  async function apiFetch(url, options = {}) {
    const response = await fetch(url, {
      headers: {
        'Content-Type': 'application/json',
        ...(options.headers || {}),
      },
      ...options,
    })

    const data = await response.json().catch(() => null)
    if (!response.ok) {
      const message =
        (data && (data.detail || data.message)) ||
        `Request failed (status ${response.status}). Make sure the backend is running at http://localhost:8000.`
      throw new Error(message)
    }
    return data
  }

  function escapeHtml(value) {
    return String(value ?? '')
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;')
  }

  function formatDuration(seconds) {
    if (seconds === null || seconds === undefined || Number.isNaN(Number(seconds))) {
      return ''
    }
    const total = Math.max(0, Math.floor(Number(seconds)))
    const hours = Math.floor(total / 3600)
    const minutes = Math.floor((total % 3600) / 60)
    const secs = String(total % 60).padStart(2, '0')
    if (hours > 0) {
      return `${hours}:${String(minutes).padStart(2, '0')}:${secs}`
    }
    return `${minutes}:${secs}`
  }

  function formatBytes(bytes) {
    if (bytes === null || bytes === undefined || Number.isNaN(Number(bytes))) {
      return ''
    }
    const value = Number(bytes)
    if (value < 1024) return `${value} B`
    const units = ['KB', 'MB', 'GB', 'TB']
    let size = value / 1024
    let idx = 0
    while (size >= 1024 && idx < units.length - 1) {
      size /= 1024
      idx += 1
    }
    return `${size.toFixed(size >= 10 ? 1 : 2)} ${units[idx]}`
  }

  function formatSpeed(bytesPerSec) {
    if (!bytesPerSec || Number.isNaN(Number(bytesPerSec))) return ''
    return `${formatBytes(bytesPerSec)}/s`
  }

  function formatDate(isoString) {
    if (!isoString) return ''
    const date = new Date(isoString)
    if (Number.isNaN(date.getTime())) return ''
    return date.toLocaleString(undefined, {
      month: 'short',
      day: 'numeric',
      year: 'numeric',
      hour: 'numeric',
      minute: '2-digit',
    })
  }

  function getToastContainer() {
    let container = document.getElementById('toast-container')
    if (!container) {
      container = document.createElement('div')
      container.id = 'toast-container'
      container.className = 'toast-container'
      container.setAttribute('aria-live', 'polite')
      document.body.appendChild(container)
    }
    return container
  }

  function showToast(message, type = 'info', durationMs = 3400) {
    const container = getToastContainer()
    const toast = document.createElement('div')
    toast.className = `toast toast-${type}`
    toast.textContent = message
    container.appendChild(toast)

    window.setTimeout(() => {
      toast.remove()
    }, durationMs)
  }

  function updateQueueBadge(count) {
    const badge = document.getElementById('nav-queue-badge')
    if (!badge) return
    if (count > 0) {
      badge.textContent = String(count)
      badge.hidden = false
    } else {
      badge.hidden = true
    }
  }

  async function openHistoryFolder() {
    try {
      const result = await apiFetch('/api/history/open-folder', { method: 'POST' })
      showToast(`Opened history folder: ${result.folder}`, 'success')
    } catch (error) {
      showToast(error.message, 'error')
    }
  }

  function initTopbar() {
    const folderBtn = document.getElementById('open-history-folder-btn')
    if (folderBtn) {
      folderBtn.addEventListener('click', () => {
        openHistoryFolder()
      })
    }

    apiFetch('/api/queue')
      .then((state) => updateQueueBadge((state.items || []).length))
      .catch(() => {})
  }

  window.YtDlpApp = {
    apiFetch,
    escapeHtml,
    formatBytes,
    formatDate,
    formatDuration,
    formatSpeed,
    initTopbar,
    openHistoryFolder,
    showToast,
    updateQueueBadge,
  }
})()
