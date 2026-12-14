import React from 'react'
import { AlertTriangle, CheckCircle2, XCircle } from 'lucide-react'

export default function AlertBanner({ alerts, onAcknowledge, onResolve }) {
  if (!alerts || alerts.length === 0) return null

  return (
    <div className="space-y-2 mb-6">
      {alerts.slice(0, 3).map((alert) => (
        <div
          key={alert.id}
          className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 rounded-xl border border-rose-500/40 bg-rose-950/40 px-4 py-3 text-rose-100 shadow-lg shadow-rose-950/20"
        >
          <div className="flex items-start gap-3">
            <AlertTriangle className="h-5 w-5 text-rose-400 shrink-0 mt-0.5 animate-pulse" />
            <div>
              <div className="flex items-center gap-2 flex-wrap">
                <span className="text-xs font-semibold uppercase tracking-wider px-2 py-0.5 rounded bg-rose-500/20 text-rose-300 border border-rose-500/30">
                  Breach Alert
                </span>
                <span className="font-semibold text-sm">{alert.tenant_name}</span>
                <span className="text-xs text-rose-300/80">
                  {alert.blocks_observed} blocks (threshold {alert.threshold} / {alert.window_minutes}m)
                </span>
              </div>
              <p className="text-xs text-rose-200/80 mt-1">{alert.message}</p>
            </div>
          </div>

          <div className="flex items-center gap-2 shrink-0">
            <button
              onClick={() => onAcknowledge(alert.id)}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium bg-slate-800 hover:bg-slate-700 text-slate-200 border border-slate-700 transition"
            >
              <CheckCircle2 className="h-3.5 w-3.5 text-amber-400" />
              Acknowledge
            </button>
            <button
              onClick={() => onResolve(alert.id)}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium bg-rose-600/80 hover:bg-rose-600 text-white transition"
            >
              <XCircle className="h-3.5 w-3.5" />
              Resolve
            </button>
          </div>
        </div>
      ))}
    </div>
  )
}
