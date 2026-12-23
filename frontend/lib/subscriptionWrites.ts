/**
 * Ordering and safety for subscription writes.
 *
 * Every write goes through the shared preference queue, one at a time and never
 * coalesced. A write whose outcome is unknown (no answer, or an error response
 * not proven to precede any change) may still be committed by the server, so
 * later writes to an overlapping resource are refused for the rest of this
 * tab's session. Nothing here releases that state:
 * without a server version contract the client cannot prove the request settled.
 */
import { useSyncExternalStore } from "react";
import { HttpWriteError, MarketSelectionConflictError } from "@/lib/api";
import { enqueuePreferenceSave } from "@/lib/preferenceEvents";

export interface SubscriptionScope {
  /** `null` when the provider is unknown (legacy writes): overlaps everything. */
  slug: string | null;
  /** Billing market of a market-scoped write; omitted when provider-wide. */
  country?: string;
}

export interface SubscriptionWrite extends SubscriptionScope {
  id: number;
  state: "pending" | "uncertain";
}

export class SubscriptionUncertainError extends Error {
  constructor() {
    super(
      "Not sent: an earlier change to this service has an unknown outcome and may still be applied.",
    );
    this.name = "SubscriptionUncertainError";
  }
}

const NONE: readonly SubscriptionWrite[] = [];

let writes = NONE;
let sequence = 0;
const listeners = new Set<() => void>();

function publish(next: readonly SubscriptionWrite[]) {
  writes = next;
  listeners.forEach((listener) => listener());
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

export function useSubscriptionWrites(): readonly SubscriptionWrite[] {
  return useSyncExternalStore(
    subscribe,
    () => writes,
    () => NONE,
  );
}

export function scopesOverlap(a: SubscriptionScope, b: SubscriptionScope): boolean {
  if (a.slug === null || b.slug === null) return true;
  if (a.slug !== b.slug) return false;
  return !a.country || !b.country || a.country === b.country;
}

/**
 * The statuses each endpoint returns only before it changes anything
 * (backend/tracker/views.py). Any other error response is an unknown outcome.
 */
export const REJECTS_BEFORE_MUTATION = {
  /** POST providers/<slug>/toggle/ without a body: unknown provider. */
  toggle: [404],
  /** The same with `access_mode`: unknown provider or invalid mode. */
  accessMode: [400, 404],
  /** PUT subscriptions/<slug>/markets/<country>/: validation (rolled back) or unknown provider. */
  marketSelection: [400, 404],
  /** DELETE providers/<slug>/: unknown provider, or a major one. */
  providerDelete: [400, 404],
  /** POST subscriptions/: serializer validation. */
  subscriptionCreate: [400],
  /** DELETE subscriptions/<id>/: unknown subscription. */
  subscriptionDelete: [404],
} as const;

/** The HTTP status of a definite rejection, or 0 when the outcome is unknown. */
function rejectedStatus(error: unknown, rejects: readonly number[]): number {
  // Only the typed revision conflict: the server compared and did not write.
  if (error instanceof MarketSelectionConflictError) return 409;
  if (!(error instanceof HttpWriteError)) return 0;
  return rejects.includes(error.status) ? error.status : 0;
}

/**
 * Run one write in order. Resolves only when the server acknowledged it, and
 * otherwise throws the request's own error. `send` must throw `HttpWriteError`
 * (or a typed conflict) for an error response. `rejects` lists the endpoint's
 * statuses that prove nothing changed; by default none does.
 */
export async function writeSubscription<T>(
  scope: SubscriptionScope,
  send: () => Promise<T>,
  rejects: readonly number[] = [],
): Promise<T> {
  const id = ++sequence;
  publish([...writes, { ...scope, id, state: "pending" }]);

  let value: T | undefined;
  let failure: unknown;
  let uncertain = false;
  const result = await enqueuePreferenceSave(
    `subscription:${scope.slug ?? "*"}:${scope.country ?? "*"}`,
    async () => {
      // Checked when the write's turn comes, so queued writes are refused too.
      if (writes.some((w) => w.state === "uncertain" && scopesOverlap(w, scope))) {
        failure = new SubscriptionUncertainError();
        return { ok: false, status: 0 };
      }
      try {
        value = await send();
        return { ok: true, status: 200 };
      } catch (error) {
        failure = error;
        const status = rejectedStatus(error, rejects);
        uncertain = status === 0;
        return { ok: false, status, uncertain };
      }
    },
    undefined,
    { coalesce: false },
  );

  publish(
    uncertain
      ? writes.map((w) => (w.id === id ? { ...w, state: "uncertain" as const } : w))
      : writes.filter((w) => w.id !== id),
  );
  if (result.status !== "saved") throw failure;
  return value as T;
}

/** Test isolation only. Callers must have settled their writes first. */
export function resetSubscriptionWrites() {
  publish(NONE);
}
