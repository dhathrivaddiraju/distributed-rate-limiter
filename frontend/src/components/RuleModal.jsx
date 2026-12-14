import React, { useState } from 'react'
import { X } from 'lucide-react'

export default function RuleModal({ open, tenant, onClose, onSubmit }) {
  const [endpointPattern, setEndpointPattern] = useState('*')
  const [algorithm, setAlgorithm] = useState('token_bucket')
  const [limit, setLimit] = useState(60)
  const [windowSeconds, setWindowSeconds] = useState(60)
  const [burstCapacity, setBurstCapacity] = useState(20)
  const [refillRate, setRefillRate] = useState(1.0)
  const [failureMode, setFailureMode] = useState('fail_open')
  const [error, setError] = useState('')
  const [saving, setSaving] = useState(false)

  if (!open || !tenant) return null

  async function handleSubmit(e) {
    e.preventDefault()
    setError('')
    setSaving(true)
    try {
      await onSubmit({
        tenant_id: tenant.id,
        endpoint_pattern: endpointPattern,
        algorithm,
        limit: Number(limit),
        window_seconds: Number(windowSeconds),
        burst_capacity: Number(burstCapacity),
        refill_rate: Number(refillRate),
        failure_mode: failureMode,
        is_enabled: true,
      })
      onClose()
    } catch (err) {
      setError(err.message)
    } finally {
      setSaving(false)
    }
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4">
      <div className="w-full max-w-lg rounded-xl border border-slate-800 bg-slate-900 p-5 shadow-2xl">
        <div className="flex items-center justify-between mb-4">
          <div>
            <h3 className="text-base font-semibold text-slate-100">Add Rate Limit Rule</h3>
            <p className="text-xs text-slate-400">Tenant: {tenant.name}</p>
          </div>
          <button onClick={onClose} className="text-slate-400 hover:text-slate-200">
            <X className="h-4 w-4" />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="space-y-3">
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-xs font-medium text-slate-400 mb-1">Endpoint Pattern</label>
              <input
                required
                value={endpointPattern}
                onChange={(e) => setEndpointPattern(e.target.value)}
                placeholder="* or /api/v1/gateway/infer"
                className="w-full rounded-lg bg-slate-950 border border-slate-800 px-3 py-2 text-xs text-slate-100"
              />
            </div>

            <div>
              <label className="block text-xs font-medium text-slate-400 mb-1">Algorithm</label>
              <select
                value={algorithm}
                onChange={(e) => setAlgorithm(e.target.value)}
                className="w-full rounded-lg bg-slate-950 border border-slate-800 px-3 py-2 text-xs text-slate-100"
              >
                <option value="token_bucket">Token Bucket (Burst + Refill)</option>
                <option value="sliding_window">Sliding Window (Strict ZSET)</option>
              </select>
            </div>
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-xs font-medium text-slate-400 mb-1">Quota Limit</label>
              <input
                type="number"
                min={1}
                value={limit}
                onChange={(e) => setLimit(e.target.value)}
                className="w-full rounded-lg bg-slate-950 border border-slate-800 px-3 py-2 text-xs text-slate-100"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-400 mb-1">Window (seconds)</label>
              <input
                type="number"
                min={1}
                value={windowSeconds}
                onChange={(e) => setWindowSeconds(e.target.value)}
                className="w-full rounded-lg bg-slate-950 border border-slate-800 px-3 py-2 text-xs text-slate-100"
              />
            </div>
          </div>

          {algorithm === 'token_bucket' && (
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="block text-xs font-medium text-slate-400 mb-1">Burst Capacity</label>
                <input
                  type="number"
                  min={1}
                  value={burstCapacity}
                  onChange={(e) => setBurstCapacity(e.target.value)}
                  className="w-full rounded-lg bg-slate-950 border border-slate-800 px-3 py-2 text-xs text-slate-100"
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-slate-400 mb-1">Refill Rate (tokens/s)</label>
                <input
                  type="number"
                  step="0.1"
                  min={0.01}
                  value={refillRate}
                  onChange={(e) => setRefillRate(e.target.value)}
                  className="w-full rounded-lg bg-slate-950 border border-slate-800 px-3 py-2 text-xs text-slate-100"
                />
              </div>
            </div>
          )}

          <div>
            <label className="block text-xs font-medium text-slate-400 mb-1">Redis Outage Failure Mode</label>
            <select
              value={failureMode}
              onChange={(e) => setFailureMode(e.target.value)}
              className="w-full rounded-lg bg-slate-950 border border-slate-800 px-3 py-2 text-xs text-slate-100"
            >
              <option value="fail_open">Fail-Open (Allow traffic if Redis is unreachable)</option>
              <option value="fail_closed">Fail-Closed (Reject traffic if Redis is unreachable)</option>
            </select>
          </div>

          {error && <p className="text-xs text-rose-400">{error}</p>}

          <div className="flex justify-end gap-2 pt-2">
            <button
              type="button"
              onClick={onClose}
              className="px-4 py-2 rounded-lg text-xs font-medium text-slate-300 hover:bg-slate-800"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={saving}
              className="px-4 py-2 rounded-lg text-xs font-medium bg-indigo-600 hover:bg-indigo-500 text-white disabled:opacity-50"
            >
              {saving ? 'Saving...' : 'Save Rule'}
            </button>
          </div>
        </form>
      </div>
    </div>
  )
}
