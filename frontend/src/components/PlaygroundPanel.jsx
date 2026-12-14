import React, { useState } from 'react'
import { Play, Zap, Flame, Activity } from 'lucide-react'
import { api } from '../api/client'

export default function PlaygroundPanel({ tenants, onAfterAction }) {
  const [selectedKey, setSelectedKey] = useState(
    tenants?.[0]?.api_key || 'gk_demo_abuse_strict'
  )
  const [endpoint, setEndpoint] = useState('/api/v1/gateway/ping')
  const [probeResult, setProbeResult] = useState(null)
  const [simResult, setSimResult] = useState(null)
  const [busy, setBusy] = useState(false)

  const activeKey =
    tenants?.find((t) => t.api_key === selectedKey)?.api_key ||
    tenants?.[0]?.api_key ||
    selectedKey

  async function handleSingleProbe() {
    if (!activeKey) return
    setBusy(true)
    try {
      const res = await api.probeGateway(activeKey, endpoint)
      setProbeResult(res)
      if (onAfterAction) onAfterAction()
    } finally {
      setBusy(false)
    }
  }

  async function handleBurst(count) {
    if (!activeKey) return
    setBusy(true)
    try {
      const res = await api.simulateTraffic(activeKey, count, endpoint)
      setSimResult(res)
      if (onAfterAction) onAfterAction()
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-5">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 mb-4">
        <div>
          <h3 className="text-sm font-semibold text-slate-100 flex items-center gap-2">
            <Activity className="h-4 w-4 text-indigo-400" />
            Live Gateway Playground & Header Inspector
          </h3>
          <p className="text-xs text-slate-400">
            Send real requests through the FastAPI rate-limiting middleware and inspect X-RateLimit-* headers
          </p>
        </div>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-3 gap-3 mb-4">
        <div>
          <label className="block text-[11px] font-medium text-slate-400 mb-1">Tenant API Key</label>
          <select
            value={activeKey}
            onChange={(e) => setSelectedKey(e.target.value)}
            className="w-full rounded-lg bg-slate-950 border border-slate-800 px-3 py-2 text-xs text-slate-200 focus:outline-none focus:border-indigo-500"
          >
            {(tenants || []).map((t) => (
              <option key={t.id} value={t.api_key}>
                {t.name} ({t.tier})
              </option>
            ))}
          </select>
        </div>

        <div>
          <label className="block text-[11px] font-medium text-slate-400 mb-1">Gateway Endpoint</label>
          <select
            value={endpoint}
            onChange={(e) => setEndpoint(e.target.value)}
            className="w-full rounded-lg bg-slate-950 border border-slate-800 px-3 py-2 text-xs text-slate-200 focus:outline-none focus:border-indigo-500"
          >
            <option value="/api/v1/gateway/ping">GET /api/v1/gateway/ping</option>
            <option value="/api/v1/gateway/data">GET /api/v1/gateway/data</option>
            <option value="/api/v1/gateway/infer">POST /api/v1/gateway/infer</option>
          </select>
        </div>

        <div className="flex items-end gap-2">
          <button
            disabled={busy}
            onClick={handleSingleProbe}
            className="flex-1 inline-flex items-center justify-center gap-1.5 rounded-lg bg-indigo-600 hover:bg-indigo-500 disabled:opacity-50 px-3 py-2 text-xs font-medium text-white transition"
          >
            <Play className="h-3.5 w-3.5" />
            1 Req
          </button>
          <button
            disabled={busy}
            onClick={() => handleBurst(25)}
            className="flex-1 inline-flex items-center justify-center gap-1.5 rounded-lg bg-amber-600 hover:bg-amber-500 disabled:opacity-50 px-3 py-2 text-xs font-medium text-white transition"
          >
            <Zap className="h-3.5 w-3.5" />
            Burst 25
          </button>
          <button
            disabled={busy}
            onClick={() => handleBurst(80)}
            className="flex-1 inline-flex items-center justify-center gap-1.5 rounded-lg bg-rose-600 hover:bg-rose-500 disabled:opacity-50 px-3 py-2 text-xs font-medium text-white transition"
          >
            <Flame className="h-3.5 w-3.5" />
            Flood 80
          </button>
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-3">
        {probeResult && (
          <div className="rounded-lg bg-slate-950/90 border border-slate-800 p-3 text-xs">
            <div className="flex items-center justify-between mb-2">
              <span className="font-semibold text-slate-300">Single Probe Response</span>
              <span
                className={`px-2 py-0.5 rounded font-mono font-semibold ${
                  probeResult.status === 200
                    ? 'bg-emerald-500/20 text-emerald-300'
                    : 'bg-rose-500/20 text-rose-300'
                }`}
              >
                HTTP {probeResult.status}
              </span>
            </div>
            <div className="grid grid-cols-2 gap-x-4 gap-y-1 font-mono text-[11px] text-slate-400">
              <div>Limit: <span className="text-slate-200">{probeResult.headers.limit ?? '-'}</span></div>
              <div>Remaining: <span className="text-slate-200">{probeResult.headers.remaining ?? '-'}</span></div>
              <div>Algorithm: <span className="text-indigo-300">{probeResult.headers.algorithm ?? '-'}</span></div>
              <div>Overhead: <span className="text-cyan-300">{probeResult.headers.overheadMs ?? '-'} ms</span></div>
              <div>Status: <span className="text-slate-200">{probeResult.headers.statusLabel ?? '-'}</span></div>
              <div>Retry-After: <span className="text-rose-300">{probeResult.headers.retryAfter ?? '-'}</span></div>
            </div>
          </div>
        )}

        {simResult && (
          <div className="rounded-lg bg-slate-950/90 border border-slate-800 p-3 text-xs">
            <div className="flex items-center justify-between mb-2">
              <span className="font-semibold text-slate-300">Burst Simulation Result</span>
              <span className="text-[11px] text-slate-400 font-mono">{simResult.endpoint}</span>
            </div>
            <div className="flex items-center gap-4 font-mono text-xs">
              <div>Sent: <span className="text-slate-100 font-semibold">{simResult.sent}</span></div>
              <div>Allowed: <span className="text-emerald-400 font-semibold">{simResult.allowed}</span></div>
              <div>Blocked (429): <span className="text-rose-400 font-semibold">{simResult.blocked}</span></div>
            </div>
          </div>
        )}
      </div>
    </div>
  )
}
