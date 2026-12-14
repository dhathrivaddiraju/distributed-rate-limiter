import React, { useState } from 'react'
import { Bell, Plus, Trash2 } from 'lucide-react'
import { api } from '../api/client'
import BreachFeed from '../components/BreachFeed'

export default function BreachesAlerts({
  breaches,
  alertRules,
  alertEvents,
  tenants,
  onRefresh,
}) {
  const [name, setName] = useState('')
  const [tenantId, setTenantId] = useState('')
  const [threshold, setThreshold] = useState(15)
  const [windowMin, setWindowMin] = useState(5)
  const [webhookUrl, setWebhookUrl] = useState('')

  async function handleCreateAlertRule(e) {
    e.preventDefault()
    await api.createAlertRule({
      name,
      tenant_id: tenantId || null,
      block_threshold: Number(threshold),
      window_minutes: Number(windowMin),
      webhook_url: webhookUrl || null,
      is_enabled: true,
    })
    setName('')
    setWebhookUrl('')
    await onRefresh()
  }

  async function handleDeleteAlertRule(id) {
    await api.deleteAlertRule(id)
    await onRefresh()
  }

  return (
    <div className="space-y-6">
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-5">
          <h3 className="text-sm font-semibold text-slate-100 flex items-center gap-2 mb-3">
            <Bell className="h-4 w-4 text-amber-400" />
            Create Breach Alert Rule
          </h3>
          <form onSubmit={handleCreateAlertRule} className="space-y-3 text-xs">
            <div>
              <label className="block text-slate-400 mb-1">Rule Name</label>
              <input
                required
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="e.g. High 429 Surge Alert"
                className="w-full rounded-lg bg-slate-950 border border-slate-800 px-3 py-2 text-slate-100"
              />
            </div>

            <div>
              <label className="block text-slate-400 mb-1">Scope Tenant (optional)</label>
              <select
                value={tenantId}
                onChange={(e) => setTenantId(e.target.value)}
                className="w-full rounded-lg bg-slate-950 border border-slate-800 px-3 py-2 text-slate-100"
              >
                <option value="">All Tenants (Global)</option>
                {(tenants || []).map((t) => (
                  <option key={t.id} value={t.id}>
                    {t.name}
                  </option>
                ))}
              </select>
            </div>

            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="block text-slate-400 mb-1">Blocks Threshold (N)</label>
                <input
                  type="number"
                  min={1}
                  value={threshold}
                  onChange={(e) => setThreshold(e.target.value)}
                  className="w-full rounded-lg bg-slate-950 border border-slate-800 px-3 py-2 text-slate-100"
                />
              </div>
              <div>
                <label className="block text-slate-400 mb-1">Window (M min)</label>
                <input
                  type="number"
                  min={1}
                  value={windowMin}
                  onChange={(e) => setWindowMin(e.target.value)}
                  className="w-full rounded-lg bg-slate-950 border border-slate-800 px-3 py-2 text-slate-100"
                />
              </div>
            </div>

            <div>
              <label className="block text-slate-400 mb-1">Webhook URL (optional)</label>
              <input
                value={webhookUrl}
                onChange={(e) => setWebhookUrl(e.target.value)}
                placeholder="https://hooks.slack.com/services/..."
                className="w-full rounded-lg bg-slate-950 border border-slate-800 px-3 py-2 text-slate-100"
              />
            </div>

            <button
              type="submit"
              className="w-full inline-flex items-center justify-center gap-1.5 rounded-lg bg-indigo-600 hover:bg-indigo-500 px-3 py-2 font-medium text-white"
            >
              <Plus className="h-3.5 w-3.5" />
              Save Alert Rule
            </button>
          </form>
        </div>

        <div className="lg:col-span-2 rounded-xl border border-slate-800 bg-slate-900/70 p-5 space-y-4">
          <h3 className="text-sm font-semibold text-slate-100">Configured Alert Rules & History</h3>
          <div className="space-y-2">
            {(alertRules || []).map((r) => (
              <div
                key={r.id}
                className="flex items-center justify-between rounded-lg bg-slate-950/70 border border-slate-800 px-3.5 py-2.5 text-xs"
              >
                <div>
                  <span className="font-semibold text-slate-200">{r.name}</span>
                  <span className="ml-2 text-slate-400">
                    &ge; {r.block_threshold} blocks in {r.window_minutes}m
                  </span>
                  {r.webhook_url && (
                    <span className="ml-2 px-1.5 py-0.5 rounded bg-indigo-500/15 text-indigo-300 text-[10px]">
                      Webhook
                    </span>
                  )}
                </div>
                <button
                  onClick={() => handleDeleteAlertRule(r.id)}
                  className="text-rose-400 hover:text-rose-300"
                >
                  <Trash2 className="h-3.5 w-3.5" />
                </button>
              </div>
            ))}
          </div>

          <div className="pt-2 border-t border-slate-800">
            <h4 className="text-xs font-semibold text-slate-300 mb-2">Recent Alert Events</h4>
            {(!alertEvents || alertEvents.length === 0) ? (
              <p className="text-xs text-slate-500">No alerts triggered yet.</p>
            ) : (
              <div className="space-y-2 max-h-48 overflow-y-auto">
                {alertEvents.map((ev) => (
                  <div
                    key={ev.id}
                    className="flex items-center justify-between rounded-lg bg-slate-950 border border-slate-800 px-3 py-2 text-xs"
                  >
                    <div>
                      <span className="font-medium text-slate-200">{ev.tenant_name}</span>
                      <span className="ml-2 text-slate-400">{ev.message}</span>
                    </div>
                    <span
                      className={`px-2 py-0.5 rounded uppercase text-[10px] font-semibold ${
                        ev.status === 'active'
                          ? 'bg-rose-500/20 text-rose-300'
                          : ev.status === 'acknowledged'
                          ? 'bg-amber-500/20 text-amber-300'
                          : 'bg-emerald-500/20 text-emerald-300'
                      }`}
                    >
                      {ev.status}
                    </span>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      </div>

      <div>
        <h3 className="text-sm font-semibold text-slate-100 mb-3">
          Durable Breach Audit Log (PostgreSQL / SQLite)
        </h3>
        <BreachFeed breaches={breaches} />
      </div>
    </div>
  )
}
