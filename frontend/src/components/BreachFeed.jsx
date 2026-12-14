import React from 'react'

export default function BreachFeed({ breaches }) {
  if (!breaches || breaches.length === 0) {
    return (
      <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-6 text-center text-sm text-slate-500">
        No breach events logged yet.
      </div>
    )
  }

  return (
    <div className="rounded-xl border border-slate-800 bg-slate-900/70 overflow-hidden">
      <div className="overflow-x-auto">
        <table className="w-full text-left text-xs">
          <thead className="bg-slate-950/60 border-b border-slate-800 text-slate-400">
            <tr>
              <th className="px-4 py-3 font-medium">Timestamp</th>
              <th className="px-4 py-3 font-medium">Tenant</th>
              <th className="px-4 py-3 font-medium">Endpoint</th>
              <th className="px-4 py-3 font-medium">Algorithm</th>
              <th className="px-4 py-3 font-medium">Reason</th>
              <th className="px-4 py-3 font-medium text-right">Retry-After</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-800/70">
            {breaches.map((b) => (
              <tr key={b.id} className="hover:bg-slate-800/30">
                <td className="px-4 py-2.5 text-slate-400 font-mono whitespace-nowrap">
                  {new Date(b.timestamp).toLocaleTimeString()}
                </td>
                <td className="px-4 py-2.5 font-medium text-slate-200">
                  {b.tenant_name || b.tenant_id.slice(0, 8)}
                </td>
                <td className="px-4 py-2.5 font-mono text-slate-300">
                  <span className="text-indigo-400 mr-1.5">{b.method}</span>
                  {b.endpoint}
                </td>
                <td className="px-4 py-2.5">
                  <span className="px-2 py-0.5 rounded bg-slate-800 text-cyan-300 font-mono text-[10px]">
                    {b.algorithm}
                  </span>
                </td>
                <td className="px-4 py-2.5 text-rose-300">{b.reason}</td>
                <td className="px-4 py-2.5 text-right font-mono text-amber-300">
                  {b.retry_after.toFixed(2)}s
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  )
}
