import React from 'react'
import { ShieldAlert } from 'lucide-react'

export default function TopOffendersTable({ offenders }) {
  return (
    <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-5">
      <div className="flex items-center justify-between mb-4">
        <div>
          <h3 className="text-sm font-semibold text-slate-100 flex items-center gap-2">
            <ShieldAlert className="h-4 w-4 text-rose-400" />
            Top Offenders
          </h3>
          <p className="text-xs text-slate-400">Tenants ranked by rejected (HTTP 429) requests</p>
        </div>
      </div>

      {(!offenders || offenders.length === 0) ? (
        <div className="py-12 text-center text-sm text-slate-500">
          No rate-limit breaches recorded yet. Trigger a burst in the Traffic Playground to see live enforcement.
        </div>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead>
              <tr className="border-b border-slate-800 text-slate-400">
                <th className="pb-2.5 font-medium">Tenant</th>
                <th className="pb-2.5 font-medium">Tier</th>
                <th className="pb-2.5 font-medium text-right">Blocked</th>
                <th className="pb-2.5 font-medium text-right">Total</th>
                <th className="pb-2.5 font-medium text-right">Block Rate</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/70">
              {offenders.map((row) => (
                <tr key={row.tenant_id} className="hover:bg-slate-800/30">
                  <td className="py-2.5 font-medium text-slate-200">{row.tenant_name}</td>
                  <td className="py-2.5">
                    <span className="px-2 py-0.5 rounded bg-slate-800 text-slate-300 uppercase text-[10px]">
                      {row.tier}
                    </span>
                  </td>
                  <td className="py-2.5 text-right font-semibold text-rose-400 tabular-nums">
                    {row.blocked_requests.toLocaleString()}
                  </td>
                  <td className="py-2.5 text-right text-slate-300 tabular-nums">
                    {row.total_requests.toLocaleString()}
                  </td>
                  <td className="py-2.5 text-right tabular-nums">
                    <span className="text-amber-300 font-medium">{row.block_rate_pct}%</span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}
