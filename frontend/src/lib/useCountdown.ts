import { useEffect, useState } from "react";

/**
 * Whole seconds left until `seconds` have passed since the component mounted, ticking every 250 ms.
 * Mount the component that calls this when the limit is hit (give it a `key` per error) so each
 * error gets its own countdown.
 */
export function useCountdown(seconds: number): number {
  const [endsAt] = useState(() => Date.now() + Math.ceil(seconds) * 1000);
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const id = setInterval(() => setNow(Date.now()), 250);
    return () => clearInterval(id);
  }, []);
  return Math.max(0, Math.ceil((endsAt - now) / 1000));
}
