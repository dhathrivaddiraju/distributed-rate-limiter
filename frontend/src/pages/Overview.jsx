import React from 'react'
import { Activity, ShieldCheck, ShieldBan, Gauge, Users } from 'lucide-react'
import KpiCard from '../components/KpiCard'
import TrafficChart from '../components/TrafficChart'
import TopOffendersTable from '../components/TopOffendersTable'
import PlaygroundPanel from '../components/PlaygroundPanel'

export default function Overview({
  overview,
  timeseries,
  tenantMetrics,
  offenders,
  tenants,
  onRefresh,
}) {
  return (
    <div className="space-y-6">
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-4">
        <KpiCard
          title="Total Requests"
          value={(overview?.total_requests ?? 0).toLocaleString()}
          subtitle={`${overview?.active_tenants ?? 0} active tenants`}
          icon={Activity}
          tone="indigo"
        />
        <KpiCard
          title="Allowed (200)"
          value={(overview?.allowed_requests ?? 0).toLocaleString()}
          subtitle="Forwarded to upstream"
          icon={ShieldCheck}
          tone="emerald"
        />
        <KpiCard
          title="Blocked (429)"
          value={(overview?.blocked_requests ?? 0).toLocaleString()}
          subtitle={`${overview?.block_rate_pct ?? 0}% overall block rate`}
          icon={ShieldBan}
          tone="rose"
        />
        <KpiCard
          title="Limiter Overhead"
          value={`${overview?.p95_overhead_ms ?? 0} ms`}
          subtitle={`p95 (avg ${overview?.avg_overhead_ms ?? 0} ms)`}
          icon={Gauge}
          tone="cyan"
        />
        <KpiCard
          title="Redis Engine"
          value={overview?.redis_status === 'healthy' ? 'Healthy' : overview?.redis_status || 'Ready'}
          subtitle={`Fallback: ${overview?.default_failure_mode || 'fail_open'}`}
          icon={Users}
          tone={overview?.redis_status === 'healthy' ? 'emerald' : 'amber'}
        />
      </div>

      <PlaygroundPanel tenants={tenants} onAfterAction={onRefresh} />

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <div className="lg:col-span-2">
          <TrafficChart data={timeseries} />
        </div>
        <div>
          <TopOffendersTable offenders={offenders} />
        </div>
      </div>

      <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-5">
        <h3 className="text-sm font-semibold text-slate-100 mb-3">Per-Tenant Traffic Breakdown</h3>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-slate-800 text-slate-400">
              <tr>
                <th className="pb-2.5 font-medium">Tenant</th>
                <th className="pb-2.5 font-medium">Tier</th>
                <th className="pb-2.5 font-medium">Primary Algorithm</th>
                <th className="pb-2.5 font-medium text-right">Allowed</th>
                <th className="pb-2.5 font-medium text-right">Blocked</th>
                <th className="pb-2.5 font-medium text-right">Block %</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/70">
              {(tenantMetrics || []).map((row) => (
                <tr key={row.tenant_id} className="hover:bg-slate-800/30">
                  <td className="py-2.5 font-medium text-slate-200">{row.tenant_name}</td>
                  <td className="py-2.5 uppercase text-[10px] text-slate-400">{row.tier}</td>
                  <td className="py-2.5 font-mono text-cyan-300">{row.primary_algorithm}</td>
                  <td className="py-2.5 text-right text-emerald-400 tabular-nums">
                    {row.allowed.toLocaleString()}
                  </td>
                  <td className="py-2.5 text-right text-rose-400 tabular-nums">
                    {row.blocked.toLocaleString()}
                  </td>
                  <td className="py-2.5 text-right text-amber-300 tabular-nums">
                    {row.block_rate_pct}%
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  )
}
