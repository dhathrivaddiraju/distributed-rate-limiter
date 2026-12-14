import React from 'react'
import { Cpu, Database, Lock, Shield } from 'lucide-react'

export default function Architecture() {
  return (
    <div className="grid grid-cols-1 md:grid-cols-2 gap-5 text-xs">
      <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-5 space-y-2">
        <h3 className="text-sm font-semibold text-slate-100 flex items-center gap-2">
          <Cpu className="h-4 w-4 text-indigo-400" />
          Token Bucket (Redis Hash + Lua)
        </h3>
        <p className="text-slate-400 leading-relaxed">
          Stores <code className="text-slate-200">tokens</code> and{' '}
          <code className="text-slate-200">last_refill</code> in a Redis hash keyed as{' '}
          <code className="text-cyan-300">ratelimit:tb:&#123;tenant_id&#125;:&#123;endpoint&#125;</code>.
          Uses Redis server <code className="text-slate-200">TIME</code> inside an atomic{' '}
          <code className="text-slate-200">EVALSHA</code> Lua script so multi-instance API pods never
          suffer clock skew or check-then-update race conditions.
        </p>
      </div>

      <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-5 space-y-2">
        <h3 className="text-sm font-semibold text-slate-100 flex items-center gap-2">
          <Shield className="h-4 w-4 text-cyan-400" />
          Sliding Window Log (Redis ZSET + Lua)
        </h3>
        <p className="text-slate-400 leading-relaxed">
          Maintains a sorted set scored by millisecond timestamp with unique per-request nonces.
          Atomically runs <code className="text-slate-200">ZREMRANGEBYSCORE</code>,{' '}
          <code className="text-slate-200">ZCARD</code>, and{' '}
          <code className="text-slate-200">ZADD</code> in a single Redis round trip to eliminate
          fixed-window boundary spikes.
        </p>
      </div>

      <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-5 space-y-2">
        <h3 className="text-sm font-semibold text-slate-100 flex items-center gap-2">
          <Database className="h-4 w-4 text-emerald-400" />
          Two-Tier Rule Cache & Batched Audit Log
        </h3>
        <p className="text-slate-400 leading-relaxed">
          Middleware resolves tenant rules from an L1 in-memory TTL cache and L2 Redis JSON cache
          (with instant invalidation on CRUD updates), keeping PostgreSQL completely off the hot
          request path. Blocked 429 events are buffered in a non-blocking async batch queue.
        </p>
      </div>

      <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-5 space-y-2">
        <h3 className="text-sm font-semibold text-slate-100 flex items-center gap-2">
          <Lock className="h-4 w-4 text-amber-400" />
          Circuit Breaker & Failure Mode Policy
        </h3>
        <p className="text-slate-400 leading-relaxed">
          Defaults to <code className="text-emerald-300">fail_open</code> so temporary Redis
          disruptions do not cause a total API outage, while allowing per-rule{' '}
          <code className="text-amber-300">fail_closed</code> overrides on sensitive LLM or billing
          endpoints. A circuit breaker trips after 3 errors to keep fallback latency under 1ms.
        </p>
      </div>
    </div>
  )
}
