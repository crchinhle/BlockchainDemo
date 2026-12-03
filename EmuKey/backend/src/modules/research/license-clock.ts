/** On-chain durations are anchored to the observed head; JWT clocks are unchanged. */
export function licenseClock(blockSeconds: number, hostMs: number, durationMs: number) {
  if (!Number.isSafeInteger(blockSeconds) || !Number.isFinite(hostMs) || !Number.isSafeInteger(durationMs) || durationMs < 1000)
    throw new Error('INVALID_LICENSE_DURATION');
  const expirySeconds = blockSeconds + Math.ceil(durationMs / 1000);
  return { policy: 'chain-head-duration-v1', blockSeconds, hostMs, durationMs,
    expirySeconds, skewMs: blockSeconds * 1000 - hostMs,
    warning: Math.abs(blockSeconds * 1000 - hostMs) > 30000 ? 'CHAIN_HOST_CLOCK_SKEW' : null };
}
export function assertLicenseSendTime(expirySeconds: number, latestBlockSeconds: number) {
  if (expirySeconds <= latestBlockSeconds) throw new Error('LICENSE_DURATION_ELAPSED_BEFORE_SEND');
}
