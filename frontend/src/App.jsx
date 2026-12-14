import React, { useCallback, useEffect, useState } from 'react'
import { Activity, AlertOctagon, Layers, Power, RotateCcw, Shield, Users } from 'lucide-react'
import { api } from './api/client'
import AlertBanner from './components/AlertBanner'
import Overview from './pages/Overview'
import TenantsRules from './pages/TenantsRules'
import BreachesAlerts from './pages/BreachesAlerts'
import Architecture from './pages/Architecture'

const TABS = [
  { id: 'overview', label: 'Live Telemetry', icon: Activity },
  { id: 'tenants', label: 'Tenants & Rules', icon: Users },
  { id: 'breaches', label: 'Breaches & Alerts', icon: AlertOctagon },
  { id: 'architecture', label: 'Architecture', icon: Layers },
]

export default function App() {
  const [tab, setTab] = useState('overview')
  const [overview, setOverview] = useState(null)
  const [timeseries, setTimeseries] = useState([])
  const [tenantMetrics, setTenantMetrics] = useState([])
  const [offenders, setOffenders] = useState([])
  const [tenants, setTenants] = useState([])
  const [breaches, setBreaches] = useState([])
  const [alertRules, setAlertRules] = useState([])
  const [alertEvents, setAlertEvents] = useState([])
  const [error, setError] = useState('')

  const refreshAll = useCallback(async () => {
    try {
      const [ov, ts, tm, off, ten, br, ar, ae] = await Promise.all([
        api.getOverview(),
        api.getTimeseries(24),
        api.getTenantMetrics(),
        api.getTopOffenders(10),
        api.getTenants(),
        api.getBreaches(40),
        api.getAlertRules(),
        api.getAlertEvents(),
      ])
      setOverview(ov)
      setTimeseries(ts)
      setTenantMetrics(tm)
      setOffenders(off)
      setTenants(ten)
      setBreaches(br)
      setAlertRules(ar)
      setAlertEvents(ae)
      setError('')
    } catch (err) {
      setError(err.message)
    }
  }, [])

  useEffect(() => {
    refreshAll()
    const timer = setInterval(refreshAll, 3000)

    let es
    try {
      es = new EventSource('/api/v1/metrics/stream')
      es.onmessage = (event) => {
        try {
          const msg = JSON.parse(event.data)
          if (msg.type === 'tick' && msg.data) {
            setTimeseries(msg.data.timeseries || [])
            setOverview((prev) =>
              prev
                ? {
                    ...prev,
                    allowed_requests: msg.data.allowed,
                    blocked_requests: msg.data.blocked,
                    total_requests: msg.data.total,
                    avg_overhead_ms: msg.data.avg_overhead_ms,
                    p95_overhead_ms: msg.data.p95_overhead_ms,
                    block_rate_pct:
                      msg.data.total > 0
                        ? Number(((msg.data.blocked / msg.data.total) * 100).toFixed(2))
                        : 0,
                  }
                : prev
            )
          } else if (msg.type === 'alert' || msg.type === 'breach') {
            refreshAll()
          }
        } catch {
          // ignore malformed SSE frame
        }
      }
    } catch {
      // fallback polling handles updates
    }

    return () => {
      clearInterval(timer)
      if (es) es.close()
    }
  }, [refreshAll])

  async function handleToggleLimiter() {
    if (!overview) return
    await api.toggleLimiter(!overview.limiter_enabled)
    await refreshAll()
  }

  async function handleReset() {
    await api.resetMetrics()
    await refreshAll()
  }

  async function handleAck(id) {
    await api.acknowledgeAlert(id)
    await refreshAll()
  }

  async function handleResolve(id) {
    await api.resolveAlert(id)
    await refreshAll()
  }

  const activeAlerts = (alertEvents || []).filter((a) => a.status === 'active')

  return (
    <div className="min-h-screen bg-canvas text-slate-100">
      <header className="border-b border-slate-800/80 bg-slate-950/80 backdrop-blur sticky top-0 z-30">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 py-3.5 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <div className="h-9 w-9 rounded-xl bg-indigo-600/20 border border-indigo-500/30 flex items-center justify-center">
              <Shield className="h-5 w-5 text-indigo-400" />
            </div>
            <div>
              <h1 className="text-base font-bold tracking-tight text-slate-100">
                Gatekeeper
              </h1>
              <p className="text-[11px] text-slate-400">
                Distributed Multi-Tenant API Rate Limiter (Redis Lua + FastAPI + Postgres)
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2">
            <button
              onClick={handleToggleLimiter}
              className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium border transition ${
                overview?.limiter_enabled !== false
                  ? 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30 hover:bg-emerald-500/25'
                  : 'bg-rose-500/15 text-rose-300 border-rose-500/30 hover:bg-rose-500/25'
              }`}
            >
              <Power className="h-3.5 w-3.5" />
              Limiter: {overview?.limiter_enabled !== false ? 'ON' : 'OFF'}
            </button>

            <button
              onClick={handleReset}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-200 transition"
            >
              <RotateCcw className="h-3.5 w-3.5" />
              Reset Counters
            </button>
          </div>
        </div>

        <div className="max-w-7xl mx-auto px-4 sm:px-6 flex gap-1 overflow-x-auto">
          {TABS.map((t) => {
            const Icon = t.icon
            const active = tab === t.id
            return (
              <button
                key={t.id}
                onClick={() => setTab(t.id)}
                className={`inline-flex items-center gap-1.5 px-3.5 py-2.5 text-xs font-medium border-b-2 transition whitespace-nowrap ${
                  active
                    ? 'border-indigo-500 text-indigo-400'
                    : 'border-transparent text-slate-400 hover:text-slate-200'
                }`}
              >
                <Icon className="h-3.5 w-3.5" />
                {t.label}
                {t.id === 'breaches' && activeAlerts.length > 0 && (
                  <span className="ml-1 px-1.5 py-0.2 rounded-full bg-rose-500 text-white text-[10px]">
                    {activeAlerts.length}
                  </span>
                )}
              </button>
            )
          })}
        </div>
      </header>

      <main className="max-w-7xl mx-auto px-4 sm:px-6 py-6">
        {error && (
          <div className="mb-4 rounded-lg border border-amber-500/30 bg-amber-950/30 px-4 py-2 text-xs text-amber-200">
            Backend connection note: {error}
          </div>
        )}

        <AlertBanner
          alerts={activeAlerts}
          onAcknowledge={handleAck}
          onResolve={handleResolve}
        />

        {tab === 'overview' && (
          <Overview
            overview={overview}
            timeseries={timeseries}
            tenantMetrics={tenantMetrics}
            offenders={offenders}
            tenants={tenants}
            onRefresh={refreshAll}
          />
        )}

        {tab === 'tenants' && (
          <TenantsRules tenants={tenants} onRefresh={refreshAll} />
        )}

        {tab === 'breaches' && (
          <BreachesAlerts
            breaches={breaches}
            alertRules={alertRules}
            alertEvents={alertEvents}
            tenants={tenants}
            onRefresh={refreshAll}
          />
        )}

        {tab === 'architecture' && <Architecture />}
      </main>
    </div>
  )
}
