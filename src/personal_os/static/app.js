/**
 * Personal OS — Dashboard Application Logic
 * Vanilla JS, no frameworks, no build step required.
 */

'use strict';

// ---------------------------------------------------------------------------
// State
// ---------------------------------------------------------------------------
const state = {
  focusToday: null,
  nextAction: null,
  calendarConnected: false,
  loading: {
    focusToday: false,
    nextAction: false,
  },
  whyDrawerItem: null,
  refreshIntervalId: null,
};

// ---------------------------------------------------------------------------
// Utilities
// ---------------------------------------------------------------------------

function el(id) {
  return document.getElementById(id);
}

function fmt(dateStr) {
  if (!dateStr) return '—';
  const d = new Date(dateStr);
  return d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
}

function fmtDate(dateStr) {
  if (!dateStr) return '—';
  const d = new Date(dateStr);
  return d.toLocaleDateString([], { month: 'short', day: 'numeric' });
}

function severityIcon(severity) {
  switch (severity) {
    case 'high':   return '🔴';
    case 'medium': return '🟡';
    default:       return '⚪';
  }
}

function typeLabel(type) {
  const map = { task: 'Task', goal: 'Goal', commitment: 'Commitment' };
  return map[type] || type;
}

function typeCssClass(type) {
  return `type-${type}`;
}

function rankClass(rank) {
  if (rank === 1) return 'rank-1';
  if (rank === 2) return 'rank-2';
  if (rank === 3) return 'rank-3';
  return 'rank-other';
}

function showToast(message, type = 'info', durationMs = 4000) {
  const container = el('toast-container');
  const toast = document.createElement('div');
  toast.className = `toast toast-${type}`;

  const icon = type === 'success' ? '✓' : type === 'error' ? '✕' : 'ℹ';
  toast.innerHTML = `<span>${icon}</span><span>${message}</span>`;
  container.appendChild(toast);

  setTimeout(() => {
    toast.style.opacity = '0';
    toast.style.transition = 'opacity 0.3s ease';
    setTimeout(() => toast.remove(), 300);
  }, durationMs);
}

// ---------------------------------------------------------------------------
// API helpers
// ---------------------------------------------------------------------------
async function apiGet(path) {
  const res = await fetch(path, { credentials: 'include' });
  if (res.status === 401) {
    showLogin();
    return null;
  }
  if (!res.ok) {
    const data = await res.json().catch(() => ({}));
    throw new Error(data.message || `HTTP ${res.status}`);
  }
  const text = await res.text();
  return text ? JSON.parse(text) : null;
}

async function apiPost(path, body) {
  const isForm = body instanceof FormData || typeof body === 'string';
  const res = await fetch(path, {
    method: 'POST',
    credentials: 'include',
    headers: isForm ? {} : { 'Content-Type': 'application/json' },
    body: isForm ? body : JSON.stringify(body),
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.detail || data.message || `HTTP ${res.status}`);
  return data;
}

// ---------------------------------------------------------------------------
// Auth
// ---------------------------------------------------------------------------
async function checkAuth() {
  try {
    const data = await fetch('/api/auth/status', { credentials: 'include' });
    const json = await data.json();
    return json.authenticated === true;
  } catch {
    return false;
  }
}

function showLogin() {
  el('login-screen').classList.remove('hidden');
  el('dashboard').classList.add('hidden');
  el('password-input').focus();
}

function showDashboard() {
  el('login-screen').classList.add('hidden');
  el('dashboard').classList.remove('hidden');
}

async function handleLogin(e) {
  e.preventDefault();
  const btn = el('login-btn');
  const password = el('password-input').value;
  const errEl = el('login-error');

  btn.disabled = true;
  btn.textContent = 'Signing in…';
  errEl.textContent = '';

  try {
    const form = new FormData();
    form.append('password', password);
    await apiPost('/api/auth/login', form);
    showDashboard();
    await loadDashboard();
  } catch (err) {
    errEl.textContent = err.message || 'Login failed. Please try again.';
  } finally {
    btn.disabled = false;
    btn.textContent = 'Sign In';
  }
}

async function handleLogout() {
  try {
    await apiPost('/api/auth/logout', new FormData());
  } finally {
    showLogin();
  }
}

// ---------------------------------------------------------------------------
// Clock
// ---------------------------------------------------------------------------
function updateClock() {
  const now = new Date();
  const dateStr = now.toLocaleDateString([], {
    weekday: 'long', month: 'long', day: 'numeric',
  });
  const timeStr = now.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
  const clockEl = el('header-clock');
  if (clockEl) clockEl.innerHTML = `<strong>${timeStr}</strong> · ${dateStr}`;
}

// ---------------------------------------------------------------------------
// Skeleton helpers
// ---------------------------------------------------------------------------
function renderSkeleton(count = 3) {
  return Array.from({ length: count }, () => `
    <div class="priority-item">
      <div class="skeleton skeleton-line lg" style="width:70%"></div>
      <div class="skeleton skeleton-line" style="width:90%;margin-top:8px"></div>
      <div class="skeleton skeleton-line sm" style="margin-top:6px"></div>
    </div>
  `).join('');
}

// ---------------------------------------------------------------------------
// Dashboard: Focus Today
// ---------------------------------------------------------------------------
async function loadFocusToday() {
  const listEl = el('priority-list');
  const risksEl = el('risk-list');
  const scheduleEl = el('schedule-list');
  const statsEl = el('stats-row');
  const degradedEl = el('degraded-banner');
  const refreshBtn = el('refresh-focus-btn');

  listEl.innerHTML = renderSkeleton(3);
  risksEl.innerHTML = renderSkeleton(2);
  scheduleEl.innerHTML = renderSkeleton(2);

  if (refreshBtn) refreshBtn.classList.add('spinning');
  state.loading.focusToday = true;

  try {
    const data = await apiGet('/api/recommendations/focus-today');
    if (!data) return;
    state.focusToday = data;

    // Degraded mode banner
    if (data.degraded && data.degraded_note) {
      degradedEl.textContent = `⚠ Degraded mode: ${data.degraded_note}`;
      degradedEl.classList.remove('hidden');
    } else {
      degradedEl.classList.add('hidden');
    }

    // Stats
    renderStats(data);

    // Priority items
    if (data.prioritized_items && data.prioritized_items.length > 0) {
      listEl.innerHTML = data.prioritized_items
        .slice(0, 5)
        .map((item, i) => renderPriorityItem(item, i + 1))
        .join('');
    } else {
      listEl.innerHTML = `<div class="empty-state">
        <div class="empty-state-icon">🎉</div>
        <div class="empty-state-text">No items to prioritize right now.<br>You're on top of everything!</div>
      </div>`;
    }

    // Risk items
    if (data.risk_items && data.risk_items.length > 0) {
      risksEl.innerHTML = data.risk_items.map(renderRiskItem).join('');
    } else {
      risksEl.innerHTML = `<div class="empty-state">
        <div class="empty-state-icon">✅</div>
        <div class="empty-state-text">No risks detected.</div>
      </div>`;
    }

    // Schedule
    if (data.schedule && data.schedule.length > 0) {
      scheduleEl.innerHTML = data.schedule.map(renderScheduleBlock).join('');
    } else {
      scheduleEl.innerHTML = `<div class="empty-state">
        <div class="empty-state-icon">📅</div>
        <div class="empty-state-text">No scheduled blocks for today.<br>Calendar may not be connected.</div>
      </div>`;
    }

    el('last-updated').textContent = `Updated ${new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}`;
  } catch (err) {
    listEl.innerHTML = `<div class="empty-state"><div class="empty-state-icon">⚡</div><div class="empty-state-text">Failed to load: ${err.message}</div></div>`;
    showToast(`Failed to load recommendations: ${err.message}`, 'error');
  } finally {
    state.loading.focusToday = false;
    if (refreshBtn) refreshBtn.classList.remove('spinning');
  }
}

function renderStats(data) {
  const statsEl = el('stats-row');
  if (!statsEl) return;
  const total = (data.prioritized_items || []).length;
  const risks = (data.risk_items || []).filter(r => r.severity === 'high').length;
  const scheduled = (data.schedule || []).length;
  const unscheduled = (data.unscheduled_items || []).length;

  statsEl.innerHTML = `
    <div class="stat-card">
      <div class="stat-value">${total}</div>
      <div class="stat-label">Prioritized</div>
    </div>
    <div class="stat-card">
      <div class="stat-value text-danger">${risks}</div>
      <div class="stat-label">High Risks</div>
    </div>
    <div class="stat-card">
      <div class="stat-value text-success">${scheduled}</div>
      <div class="stat-label">Scheduled</div>
    </div>
    <div class="stat-card">
      <div class="stat-value text-warning">${unscheduled}</div>
      <div class="stat-label">Unscheduled</div>
    </div>
  `;
}

function renderPriorityItem(item, rank) {
  const scorePercent = Math.round((item.final_score || 0) * 100);
  return `
    <div class="priority-item" onclick="openWhyDrawer(${JSON.stringify(JSON.stringify(item))})">
      <div class="priority-item-header">
        <div class="priority-rank ${rankClass(rank)}">${rank}</div>
        <div class="priority-item-title">${escapeHtml(item.title)}</div>
        <span class="priority-item-type ${typeCssClass(item.item_type)}">${typeLabel(item.item_type)}</span>
      </div>
      <div class="priority-item-rationale">${escapeHtml(item.rationale || '')}</div>
      <div class="priority-item-footer">
        <div class="priority-score-bar">
          <div class="priority-score-fill" style="width:${scorePercent}%"></div>
        </div>
        <button class="why-btn" onclick="event.stopPropagation(); openWhyDrawer(${JSON.stringify(JSON.stringify(item))})">
          Why? ›
        </button>
      </div>
    </div>
  `;
}

function renderRiskItem(item) {
  return `
    <div class="risk-item severity-${item.severity}">
      <span class="risk-severity-icon">${severityIcon(item.severity)}</span>
      <div class="risk-item-content">
        <div class="risk-item-title">${escapeHtml(item.title)}</div>
        <div class="risk-item-reason">${escapeHtml(item.reason || '')}</div>
      </div>
      <span class="severity-badge badge-${item.severity}">${item.severity}</span>
    </div>
  `;
}

function renderScheduleBlock(block) {
  return `
    <div class="schedule-block">
      <div class="schedule-block-dot"></div>
      <div class="schedule-block-time">${fmt(block.start_time)} – ${fmt(block.end_time)}</div>
      <div class="schedule-block-content">
        <div class="schedule-block-title">${escapeHtml(block.title)}</div>
        <div class="schedule-block-duration">${block.duration_minutes} min · ${typeLabel(block.item_type)}</div>
      </div>
    </div>
  `;
}

// ---------------------------------------------------------------------------
// Next Action
// ---------------------------------------------------------------------------
async function loadNextAction() {
  const el2 = el('next-action-content');
  el2.innerHTML = `<div class="skeleton skeleton-line lg" style="width:60%"></div>
    <div class="skeleton skeleton-line" style="width:85%;margin-top:12px"></div>`;

  try {
    const data = await apiGet('/api/recommendations/next-action');
    state.nextAction = data;

    if (!data) {
      el2.innerHTML = `<div class="next-action-label">⚡ What's Next</div>
        <div class="next-action-title" style="font-size:1rem;color:var(--text-secondary)">Nothing urgent. Take a breath.</div>`;
      return;
    }

    // ScheduleBlock has start_time; PriorityItem has rationale
    const isBlock = 'start_time' in data;
    if (isBlock) {
      el2.innerHTML = `
        <div class="next-action-label">⚡ Scheduled Now</div>
        <div class="next-action-title">${escapeHtml(data.title)}</div>
        <div class="next-action-meta">
          <span>🕐 ${fmt(data.start_time)} – ${fmt(data.end_time)}</span>
          <span>⏱ ${data.duration_minutes} min</span>
        </div>
      `;
    } else {
      el2.innerHTML = `
        <div class="next-action-label">⚡ Top Priority</div>
        <div class="next-action-title">${escapeHtml(data.title)}</div>
        <div class="next-action-meta">
          <span>${typeLabel(data.item_type)}</span>
          <span>Score: ${Math.round((data.final_score || 0) * 100)}%</span>
        </div>
      `;
    }
  } catch (err) {
    el2.innerHTML = `<div class="next-action-title" style="font-size:0.9rem;color:var(--text-muted)">Failed to load: ${err.message}</div>`;
  }
}

// ---------------------------------------------------------------------------
// Calendar Status
// ---------------------------------------------------------------------------
async function loadCalendarStatus() {
  const chip = el('calendar-chip');
  if (!chip) return;
  try {
    const data = await apiGet('/api/calendar/status');
    if (!data) return;
    if (data.connected) {
      chip.className = 'calendar-status-chip connected';
      chip.innerHTML = `<span class="status-dot"></span> Calendar`;
      chip.title = data.email ? `Connected: ${data.email}` : 'Calendar connected';
      chip.removeAttribute('href');
      chip.setAttribute('title', 'Click to disconnect');
      chip.onclick = async () => {
        if (confirm('Disconnect Google Calendar?')) {
          await fetch('/api/calendar/disconnect', { method: 'DELETE', credentials: 'include' });
          await loadCalendarStatus();
          showToast('Calendar disconnected.', 'info');
        }
      };
      state.calendarConnected = true;
    } else {
      chip.className = 'calendar-status-chip disconnected';
      chip.innerHTML = `<span class="status-dot"></span> Connect Calendar`;
      chip.setAttribute('href', '/api/calendar/authorize');
      chip.onclick = null;
      state.calendarConnected = false;
    }
  } catch {
    // silently fail
  }
}

// ---------------------------------------------------------------------------
// "Why?" Drawer
// ---------------------------------------------------------------------------
function openWhyDrawer(itemJson) {
  const item = JSON.parse(itemJson);
  state.whyDrawerItem = item;

  const overlay = el('why-overlay');
  const drawer = el('why-drawer');
  const body = el('why-drawer-body');

  const factors = item.reasoning_factors || [];

  body.innerHTML = `
    <div class="why-item-title">${escapeHtml(item.title)}</div>
    <div class="why-item-rationale">${escapeHtml(item.rationale || 'No rationale available.')}</div>
    ${factors.length > 0 ? `
      <div class="why-factors-heading">Scoring Breakdown</div>
      ${factors.map(f => `
        <div class="why-factor">
          <div class="why-factor-header">
            <span class="why-factor-name">${escapeHtml(f.name)}</span>
            <span class="why-factor-value">+${(f.contribution * 100).toFixed(1)}%</span>
          </div>
          <div class="why-factor-bar">
            <div class="why-factor-fill" style="width:${Math.round(f.value * 100)}%"></div>
          </div>
          <div class="why-factor-desc">${escapeHtml(f.description)}</div>
        </div>
      `).join('')}
    ` : '<div class="text-muted" style="font-size:0.82rem">No detailed scoring factors available.</div>'}
    <div style="margin-top:var(--space-6)">
      <div class="why-factors-heading">Final Score</div>
      <div style="font-size:1.5rem;font-weight:800;color:var(--color-accent-2)">
        ${Math.round((item.final_score || 0) * 100)}<span style="font-size:0.9rem;font-weight:400;color:var(--text-muted)">/ 100</span>
      </div>
    </div>
  `;

  overlay.classList.add('open');
  drawer.classList.add('open');
}

function closeWhyDrawer() {
  el('why-overlay').classList.remove('open');
  el('why-drawer').classList.remove('open');
}

// ---------------------------------------------------------------------------
// Escape HTML
// ---------------------------------------------------------------------------
function escapeHtml(str) {
  if (!str) return '';
  return str
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#039;');
}

// ---------------------------------------------------------------------------
// Load full dashboard
// ---------------------------------------------------------------------------
async function loadDashboard() {
  updateClock();
  setInterval(updateClock, 1000);
  await Promise.all([loadNextAction(), loadFocusToday(), loadCalendarStatus()]);

  // Auto-refresh every 5 minutes
  if (state.refreshIntervalId) clearInterval(state.refreshIntervalId);
  state.refreshIntervalId = setInterval(async () => {
    await loadFocusToday();
    await loadNextAction();
  }, 5 * 60 * 1000);
}

// ---------------------------------------------------------------------------
// Handle URL params (e.g. calendar=connected after OAuth callback)
// ---------------------------------------------------------------------------
function handleUrlParams() {
  const params = new URLSearchParams(window.location.search);
  if (params.get('calendar') === 'connected') {
    showToast('Google Calendar connected successfully! 🗓', 'success');
    window.history.replaceState({}, '', '/');
  }
}

// ---------------------------------------------------------------------------
// Init
// ---------------------------------------------------------------------------
document.addEventListener('DOMContentLoaded', async () => {
  // Bind login form
  el('login-form').addEventListener('submit', handleLogin);
  el('logout-btn').addEventListener('click', handleLogout);

  // Bind refresh button
  const refreshBtn = el('refresh-focus-btn');
  if (refreshBtn) {
    refreshBtn.addEventListener('click', async () => {
      await loadFocusToday();
      await loadNextAction();
      showToast('Refreshed.', 'success', 2000);
    });
  }

  // Bind Why drawer close
  el('why-overlay').addEventListener('click', closeWhyDrawer);
  el('why-drawer-close').addEventListener('click', closeWhyDrawer);

  // Handle keyboard escape
  document.addEventListener('keydown', e => {
    if (e.key === 'Escape') closeWhyDrawer();
  });

  // Check auth
  const authenticated = await checkAuth();
  if (authenticated) {
    showDashboard();
    handleUrlParams();
    await loadDashboard();
  } else {
    showLogin();
  }
});
