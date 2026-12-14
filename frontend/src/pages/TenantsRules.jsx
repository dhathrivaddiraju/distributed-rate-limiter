import React, { useState } from 'react'
import { Copy, KeyRound, Plus, RefreshCw, Shield, Trash2 } from 'lucide-react'
import { api } from '../api/client'
import TenantModal from '../components/TenantModal'
import RuleModal from '../components/RuleModal'

export default function TenantsRules({ tenants, onRefresh }) {
  const [showTenantModal, setShowTenantModal] = useState(false)
  const [ruleTargetTenant, setRuleTargetTenant] = useState(null)
  const [copiedId, setCopiedId] = useState(null)

  async function handleCopy(id, key) {
    try {
      await navigator.clipboard.writeText(key)
      setCopiedId(id)
      setTimeout(() => setCopiedId(null), 1500)
    } catch {
      // ignore clipboard errors in non-HTTPS contexts
    }
  }

  async function handleCreateTenant(payload) {
    await api.createTenant(payload)
    await onRefresh()
  }

  async function handleRotateKey(id) {
    await api.rotateTenantKey(id)
    await onRefresh()
  }

  async function handleDeleteTenant(id) {
    await api.deleteTenant(id)
    await onRefresh()
  }

  async function handleCreateRule(payload) {
    await api.createRule(payload)
    await onRefresh()
  }

  async function handleToggleRule(rule) {
    await api.updateRule(rule.id, { is_enabled: !rule.is_enabled })
    await onRefresh()
  }

  async function handleDeleteRule(ruleId) {
    await api.deleteRule(ruleId)
    await onRefresh()
  }

  return (
    <div className="space-y-5">
      <div className="flex items-center justify-between">
        <div>
          <h2 className="text-base font-semibold text-slate-100">Tenants & Rate-Limit Rules</h2>
          <p className="text-xs text-slate-400">
            Configure per-tenant API keys, Token Bucket / Sliding Window algorithms, and outage behavior
          </p>
        </div>
        <button
          onClick={() => setShowTenantModal(true)}
          className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 hover:bg-indigo-500 px-3.5 py-2 text-xs font-medium text-white transition"
        >
          <Plus className="h-4 w-4" />
          New Tenant
        </button>
      </div>

      <div className="grid grid-cols-1 gap-4">
        {(tenants || []).map((t) => (
          <div
            key={t.id}
            className="rounded-xl border border-slate-800 bg-slate-900/70 p-5 space-y-4"
          >
            <div className="flex flex-col md:flex-row md:items-center justify-between gap-3">
              <div>
                <div className="flex items-center gap-2.5">
                  <h3 className="text-sm font-semibold text-slate-100">{t.name}</h3>
                  <span className="px-2 py-0.5 rounded bg-indigo-500/15 text-indigo-300 border border-indigo-500/30 uppercase text-[10px] font-semibold">
                    {t.tier}
                  </span>
                  <span
                    className={`px-2 py-0.5 rounded text-[10px] font-medium ${
                      t.is_active
                        ? 'bg-emerald-500/15 text-emerald-300'
                        : 'bg-rose-500/15 text-rose-300'
                    }`}
                  >
                    {t.is_active ? 'Active' : 'Suspended'}
                  </span>
                </div>

                <div className="mt-2 flex items-center gap-2 text-xs font-mono text-slate-400">
                  <KeyRound className="h-3.5 w-3.5 text-slate-500" />
                  <span className="bg-slate-950 border border-slate-800 px-2.5 py-1 rounded text-slate-300">
                    {t.api_key}
                  </span>
                  <button
                    onClick={() => handleCopy(t.id, t.api_key)}
                    className="text-slate-400 hover:text-slate-200 p-1"
                    title="Copy API key"
                  >
                    <Copy className="h-3.5 w-3.5" />
                  </button>
                  {copiedId === t.id && (
                    <span className="text-[11px] text-emerald-400">Copied!</span>
                  )}
                </div>
              </div>

              <div className="flex items-center gap-2">
                <button
                  onClick={() => setRuleTargetTenant(t)}
                  className="inline-flex items-center gap-1 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 px-3 py-1.5 text-xs text-slate-200"
                >
                  <Plus className="h-3.5 w-3.5" />
                  Add Rule
                </button>
                <button
                  onClick={() => handleRotateKey(t.id)}
                  className="inline-flex items-center gap-1 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 px-3 py-1.5 text-xs text-amber-300"
                  title="Rotate API Key"
                >
                  <RefreshCw className="h-3.5 w-3.5" />
                  Rotate Key
                </button>
                <button
                  onClick={() => handleDeleteTenant(t.id)}
                  className="inline-flex items-center gap-1 rounded-lg bg-rose-950/60 hover:bg-rose-900/60 border border-rose-800/50 px-2.5 py-1.5 text-xs text-rose-300"
                  title="Delete Tenant"
                >
                  <Trash2 className="h-3.5 w-3.5" />
                </button>
              </div>
            </div>

            {t.rules && t.rules.length > 0 ? (
              <div className="overflow-x-auto border-t border-slate-800 pt-3">
                <table className="w-full text-left text-xs">
                  <thead>
                    <tr className="text-slate-400">
                      <th className="pb-2 font-medium">Endpoint Pattern</th>
                      <th className="pb-2 font-medium">Algorithm</th>
                      <th className="pb-2 font-medium">Quota / Burst</th>
                      <th className="pb-2 font-medium">Refill</th>
                      <th className="pb-2 font-medium">Redis Failure Mode</th>
                      <th className="pb-2 font-medium text-right">Actions</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-800/60">
                    {t.rules.map((r) => (
                      <tr key={r.id}>
                        <td className="py-2 font-mono text-slate-200">{r.endpoint_pattern}</td>
                        <td className="py-2">
                          <span className="px-2 py-0.5 rounded bg-cyan-500/10 text-cyan-300 border border-cyan-500/20 font-mono text-[10px]">
                            {r.algorithm}
                          </span>
                        </td>
                        <td className="py-2 text-slate-300 font-mono">
                          {r.limit} / {r.window_seconds}s
                          {r.algorithm === 'token_bucket' && ` (burst ${r.burst_capacity})`}
                        </td>
                        <td className="py-2 text-slate-400 font-mono">
                          {r.algorithm === 'token_bucket' ? `${r.refill_rate}/s` : 'sliding'}
                        </td>
                        <td className="py-2">
                          <span
                            className={`px-2 py-0.5 rounded text-[10px] font-medium ${
                              r.failure_mode === 'fail_closed'
                                ? 'bg-amber-500/15 text-amber-300'
                                : 'bg-slate-800 text-slate-300'
                            }`}
                          >
                            {r.failure_mode}
                          </span>
                        </td>
                        <td className="py-2 text-right space-x-2">
                          <button
                            onClick={() => handleToggleRule(r)}
                            className={`px-2 py-0.5 rounded text-[11px] ${
                              r.is_enabled
                                ? 'bg-emerald-500/15 text-emerald-300'
                                : 'bg-slate-800 text-slate-400'
                            }`}
                          >
                            {r.is_enabled ? 'Enabled' : 'Disabled'}
                          </button>
                          <button
                            onClick={() => handleDeleteRule(r.id)}
                            className="text-rose-400 hover:text-rose-300 align-middle"
                          >
                            <Trash2 className="h-3.5 w-3.5 inline" />
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <div className="border-t border-slate-800 pt-3 text-xs text-slate-500 flex items-center gap-2">
                <Shield className="h-3.5 w-3.5" />
                No rules configured yet — traffic for this tenant is currently unmetered.
              </div>
            )}
          </div>
        ))}
      </div>

      <TenantModal
        open={showTenantModal}
        onClose={() => setShowTenantModal(false)}
        onSubmit={handleCreateTenant}
      />
      <RuleModal
        open={Boolean(ruleTargetTenant)}
        tenant={ruleTargetTenant}
        onClose={() => setRuleTargetTenant(null)}
        onSubmit={handleCreateRule}
      />
    </div>
  )
}
