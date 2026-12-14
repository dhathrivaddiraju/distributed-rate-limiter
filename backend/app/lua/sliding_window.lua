-- Atomic Sliding Window Log Rate Limiter (Redis Server TIME + ZSET)
-- KEYS[1] = ratelimit:{tenant_id}:{endpoint}
-- ARGV[1] = limit (max requests allowed in window)
-- ARGV[2] = window_ms (window duration in milliseconds)
-- ARGV[3] = member_id (unique request nonce to prevent same-ms ZSET collisions)
-- Returns: { allowed (0|1), remaining (int), retry_after_ms (int), reset_after_ms (int) }

local key = KEYS[1]
local limit = tonumber(ARGV[1])
local window_ms = tonumber(ARGV[2])
local member_id = ARGV[3]

local t = redis.call("TIME")
local now_ms = tonumber(t[1]) * 1000 + math.floor(tonumber(t[2]) / 1000)
local window_start = now_ms - window_ms

-- Prune expired timestamps outside the sliding window
redis.call("ZREMRANGEBYSCORE", key, "-inf", window_start)

local count = redis.call("ZCARD", key)
local allowed = 0
local remaining = 0
local retry_after_ms = 0
local reset_after_ms = window_ms

if count < limit then
    redis.call("ZADD", key, now_ms, member_id)
    allowed = 1
    remaining = math.max(0, limit - (count + 1))
else
    allowed = 0
    remaining = 0
end

local oldest = redis.call("ZRANGE", key, 0, 0, "WITHSCORES")
if oldest ~= nil and #oldest >= 2 then
    local oldest_score = tonumber(oldest[2])
    local until_expiry = math.max(1, math.ceil((oldest_score + window_ms) - now_ms))
    reset_after_ms = until_expiry
    if allowed == 0 then
        retry_after_ms = until_expiry
    end
end

redis.call("PEXPIRE", key, math.max(1000, window_ms))

return { allowed, remaining, retry_after_ms, reset_after_ms }
