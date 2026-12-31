/**
 * Committed-preference state shared by writers and by views that depend on the
 * server's saved preferences.
 *
 * `revision` moves only when the server acknowledges a save. A pending or
 * failed save never moves it, so dependent views do not treat an unsaved change
 * as applied. State is per browser tab and lives outside React, so it survives
 * component remounts.
 *
 * Every preference writer updates the same backend row, so once one row write
 * has an unknown outcome, no further row write is sent from this tab, whatever
 * its fields: the earlier request may still land. A successful read does not
 * prove it settled, so nothing releases this. The guard is in memory only: a
 * reload or another tab starts without it, and that is not proof of safety.
 */
import { useEffect, useSyncExternalStore } from "react";

export interface PreferenceSnapshot {
  revision: number;
  /** An edit is waiting to be sent, or a save is waiting for its answer. */
  pending: boolean;
  /** The latest settled save of at least one writer was not acknowledged. */
  failed: boolean;
  /**
   * Set once a write's outcome is unknown; never cleared. "preferences" also
   * means preference-row writes are no longer sent.
   */
  uncertain?: "preferences" | "other";
}

export type PreferenceSaveResult = {
  /** A newer save for the same key was queued, so this outcome is obsolete. */
  stale: boolean;
} & ({ status: "saved" | "skipped" } | { status: "failed"; error: string });

/** One writer's value, for writers that pass it to the queue. */
export interface PreferenceValue<T> {
  /** The newest requested value, while its save is unsettled. */
  intent?: T;
  /** The value to treat as saved. Superseded outcomes never change it. */
  applied?: T;
  /** Why the newest save failed. */
  error: string | null;
}

const INITIAL: PreferenceSnapshot = { revision: 0, pending: false, failed: false };
const NO_VALUE: PreferenceValue<never> = { error: null };

let snapshot = INITIAL;
let revision = 0;
let outstanding = 0;
let sequence = 0;
let tail: Promise<unknown> = Promise.resolve();
const latestByKey = new Map<string, number>();
const failedKeys = new Set<string>();
const draftKeys = new Set<string>();
const values = new Map<string, PreferenceValue<unknown>>();
/** The last value the server is known to hold, including superseded saves. */
const committed = new Map<string, unknown>();
const acks = new Map<string, number>();
const listeners = new Set<() => void>();
let uncertainty: PreferenceSnapshot["uncertain"];
/** Mounted holders of each draft group (the part of a key before ":"). */
const owners = new Map<string, number>();
/** Groups whose drafts were discarded because every holder unmounted. */
const discarded = new Set<string>();

const groupOf = (key: string) => key.split(":")[0];

function emit() {
  snapshot = {
    revision,
    pending: outstanding > 0 || draftKeys.size > 0,
    failed: failedKeys.size > 0,
    uncertain: uncertainty,
  };
  listeners.forEach((listener) => listener());
}

/**
 * Held by the component that shows a draft. When the last holder unmounts, the
 * draft is gone, so its ordinary failure is dismissed. Uncertainty is kept.
 */
export function usePreferenceDraftOwner(group: string) {
  useEffect(() => {
    owners.set(group, (owners.get(group) ?? 0) + 1);
    discarded.delete(group);
    return () => {
      const remaining = (owners.get(group) ?? 1) - 1;
      owners.set(group, remaining);
      if (remaining > 0) return;
      discarded.add(group);
      failedKeys.forEach((key) => {
        if (groupOf(key) === group) failedKeys.delete(key);
      });
      emit();
    };
  }, [group]);
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

export function getPreferenceSnapshot(): PreferenceSnapshot {
  return snapshot;
}

export function useCommittedPreferences(): PreferenceSnapshot {
  return useSyncExternalStore(subscribe, getPreferenceSnapshot, () => INITIAL);
}

export function usePreferenceValue<T>(key: string): PreferenceValue<T> {
  return useSyncExternalStore(
    subscribe,
    () => (values.get(key) ?? NO_VALUE) as PreferenceValue<T>,
    () => NO_VALUE as PreferenceValue<T>,
  );
}

/** With a key, only saves that passed a value to the queue are counted. */
export function hasPendingPreferenceSave(key?: string): boolean {
  return key === undefined ? outstanding > 0 : values.get(key)?.intent !== undefined;
}

/** Resolves once every save queued so far has settled. */
export function settledPreferenceSaves(): Promise<unknown> {
  return tail;
}

/** Changes whenever a newer save for the key is queued. */
export function latestPreferenceSave(key: string): number {
  return latestByKey.get(key) ?? 0;
}

/** Changes whenever the server acknowledges a save for the key. */
export function preferenceAckCount(key: string): number {
  return acks.get(key) ?? 0;
}

/** Show an edit as pending before its (debounced) save is queued. */
export function markPreferenceDraft(key: string) {
  draftKeys.add(key);
  emit();
}

/** Record a value read from the server, unless a save was acknowledged since the read began. */
export function loadPreferenceValue<T>(key: string, value: T, acksAtRead: number) {
  if (preferenceAckCount(key) !== acksAtRead) return;
  committed.set(key, value);
  values.set(key, { ...(values.get(key) ?? NO_VALUE), applied: value });
  emit();
}

/** Drop a remembered value before reading it afresh. Unsettled saves are kept. */
export function forgetSettledPreference(key: string) {
  if (!values.has(key) || values.get(key)?.intent !== undefined) return;
  values.delete(key);
  committed.delete(key);
  emit();
}

/**
 * Send saves one at a time, in the order the user made them, so a delayed older
 * request can never land after a newer one. A save still waiting when a newer
 * one with the same key is queued is skipped; `send` must therefore carry the
 * complete value for its key. Writes that are not full values (toggles, deletes,
 * partial updates) must pass `coalesce: false` so every one is sent.
 *
 * A request that never answers holds the queue: sending past it could let the
 * older write land last.
 */
export function enqueuePreferenceSave(
  key: string,
  send: () => Promise<{ ok: boolean; status: number; uncertain?: boolean; value?: unknown }>,
  value?: unknown,
  { coalesce = true }: { coalesce?: boolean } = {},
): Promise<PreferenceSaveResult> {
  const id = ++sequence;
  latestByKey.set(key, id);
  draftKeys.delete(key);
  if (value !== undefined) values.set(key, { ...values.get(key), intent: value, error: null });
  outstanding += 1;
  const isStale = () => coalesce && latestByKey.get(key) !== id;

  const result = tail.then(async (): Promise<PreferenceSaveResult> => {
    try {
      if (isStale()) return { status: "skipped", stale: true };
      const response = await send();
      if (response.uncertain) uncertainty = uncertainty ?? "other";
      if (!response.ok) throw new Error(`Failed to save preferences (${response.status})`);
      // The server changed, even if a newer save is already waiting.
      revision += 1;
      failedKeys.delete(key);
      if (value !== undefined) {
        // The server's normalized value, when it returned one, is what it holds.
        const applied = response.value === undefined ? value : response.value;
        acks.set(key, preferenceAckCount(key) + 1);
        committed.set(key, applied);
        if (!isStale()) values.set(key, { applied, error: null });
      }
      return { status: "saved", stale: isStale() };
    } catch (error) {
      const message = error instanceof Error ? error.message : "Failed to save preferences";
      if (!discarded.has(groupOf(key))) failedKeys.add(key);
      if (value !== undefined && !isStale()) {
        const applied = committed.has(key) ? committed.get(key) : values.get(key)?.applied;
        values.set(key, { applied, error: message });
      }
      return { status: "failed", stale: isStale(), error: message };
    } finally {
      outstanding -= 1;
      emit();
    }
  });
  tail = result;
  emit();
  return result;
}

const isObject = (value: unknown): value is Record<string, unknown> =>
  typeof value === "object" && value !== null && !Array.isArray(value);
const isStringList = (value: unknown) =>
  Array.isArray(value) && value.every((item) => typeof item === "string");

/**
 * Whether a 200 body is `PreferenceSerializer`'s answer to this write: every
 * serializer field with its type, and the written fields in the form the server
 * normalizes them to. Values are not compared with the request.
 */
function isPreferenceResponse(
  data: unknown,
  payload: Record<string, unknown>,
): data is Record<string, unknown> {
  if (!isObject(data)) return false;
  const { current_country: country, language_rule: rule, ranking_preferences: ranking } = data;
  if (
    !isStringList(data.audio_languages) ||
    !isStringList(data.subtitle_languages) ||
    !isStringList(data.candidate_countries) ||
    !(country === null || typeof country === "string") ||
    !(rule === null || isObject(rule)) ||
    typeof data.vpn_enabled !== "boolean" ||
    !isObject(ranking)
  ) {
    return false;
  }
  if (
    "title_mode" in payload &&
    !(typeof data.title_mode === "string" && typeof data.title_locale === "string")
  ) {
    return false;
  }
  if (
    "current_country" in payload &&
    !(typeof country === "string" && (payload.current_country === "" ? country === "" : /^[A-Z]{2}$/.test(country)))
  ) {
    return false;
  }
  if (
    "language_rule" in payload &&
    !(
      isObject(rule) &&
      rule.type === "viewers" &&
      Array.isArray(rule.viewers) &&
      rule.viewers.every((viewer) => isObject(viewer) && isStringList(viewer.languages))
    )
  ) {
    return false;
  }
  return !(
    "ranking_preferences" in payload &&
    !(
      Number.isInteger(ranking.version) &&
      isStringList(ranking.source_priority) &&
      isStringList(ranking.provider_priority) &&
      typeof ranking.prefer_official === "boolean" &&
      typeof ranking.prefer_local === "boolean" &&
      typeof ranking.prefer_entitled === "boolean"
    )
  );
}

/**
 * Queue a write to the backend preference row. It counts as saved only on a 200
 * carrying the serializer's response. A 400 is the endpoint's validation rejection, raised
 * before the requested fields are saved, so the user may correct and retry.
 * Anything else after dispatch (no answer, abort, any other status, unreadable
 * body) is unknown and stops all later row writes. Nothing is retried.
 */
export function enqueuePreferenceRowSave(
  key: string,
  payload: Record<string, unknown>,
  failure: string,
  value?: unknown,
  onSaved?: (data: Record<string, unknown>) => void,
): Promise<PreferenceSaveResult> {
  return enqueuePreferenceSave(
    key,
    async () => {
      // Checked when the write's turn comes, so queued writes are refused too.
      if (uncertainty === "preferences") {
        throw new Error("Not sent: an earlier preference change has an unknown outcome and may still be applied.");
      }
      const body = JSON.stringify(payload);
      let rejected = false;
      try {
        const response = await fetch("/api/preferences/", {
          method: "PUT",
          headers: { "Content-Type": "application/json" },
          body,
        });
        rejected = response.status === 400;
        if (response.status !== 200) throw new Error(`${failure} (${response.status})`);
        const data: unknown = await response.json();
        if (!isPreferenceResponse(data, payload)) {
          throw new Error(`${failure} (unreadable answer)`);
        }
        onSaved?.(data);
        // A single-field write carries that field as its value.
        const fields = Object.keys(payload);
        return { ok: true, status: 200, value: fields.length === 1 ? data[fields[0]] : undefined };
      } catch (error) {
        if (!rejected) uncertainty = "preferences";
        throw error;
      }
    },
    value,
  );
}

/** Test isolation only. Callers must have settled their saves first. */
export function resetPreferenceEvents() {
  snapshot = INITIAL;
  revision = 0;
  outstanding = 0;
  tail = Promise.resolve();
  latestByKey.clear();
  failedKeys.clear();
  draftKeys.clear();
  values.clear();
  committed.clear();
  acks.clear();
  uncertainty = undefined;
  owners.clear();
  discarded.clear();
}
