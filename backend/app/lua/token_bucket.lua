-- Atomic Token Bucket Rate Limiter (Redis Server TIME + Hash)
-- KEYS[1] = ratelimit:{tenant_id}:{endpoint}
-- ARGV[1] = burst_capacity (number)
-- ARGV[2] = refill_rate (tokens per second)
-- ARGV[3] = requested_tokens (default 1)
-- ARGV[4] = idle_ttl_seconds (integer)
-- Returns: { allowed (0|1), remaining (int), retry_after_ms (int), reset_after_ms (int) }

local key = KEYS[1]
local capacity = tonumber(ARGV[1])
local refill_rate = tonumber(ARGV[2])
local cost = tonumber(ARGV[3]) or 1
local ttl_sec = tonumber(ARGV[4]) or 300

local t = redis.call("TIME")
local now_ms = tonumber(t[1]) * 1000 + math.floor(tonumber(t[2]) / 1000)

local bucket = redis.call("HMGET", key, "tokens", "last_refill")
local tokens = tonumber(bucket[1])
local last_refill = tonumber(bucket[2])

if tokens == nil or last_refill == nil then
    tokens = capacity
    last_refill = now_ms
else
    local elapsed_ms = math.max(0, now_ms - last_refill)
    local refilled = (elapsed_ms / 1000.0) * refill_rate
    tokens = math.min(capacity, tokens + refilled)
    last_refill = now_ms
end

local allowed = 0
local retry_after_ms = 0

if tokens >= cost then
    tokens = tokens - cost
    allowed = 1
else
    local deficit = cost - tokens
    if refill_rate > 0 then
        retry_after_ms = math.max(1, math.ceil((deficit / refill_rate) * 1000.0))
    else
        retry_after_ms = ttl_sec * 1000
    end
end

-- Persist state with string formatting to preserve fractional tokens across Redis calls
redis.call("HSET", key, "tokens", string.format("%.6f", tokens), "last_refill", tostring(last_refill))
redis.call("EXPIRE", key, math.max(1, ttl_sec))

local remaining = math.max(0, math.floor(tokens))
local reset_after_ms = 0
if refill_rate > 0 and tokens < capacity then
    reset_after_ms = math.ceil(((capacity - tokens) / refill_rate) * 1000.0)
end

return { allowed, remaining, retry_after_ms, reset_after_ms }
