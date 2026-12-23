"use client";

import { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import {
  enqueuePreferenceRowSave,
  forgetSettledPreference,
  hasPendingPreferenceSave,
  latestPreferenceSave,
  loadPreferenceValue,
  preferenceAckCount,
  settledPreferenceSaves,
  usePreferenceDraftOwner,
  usePreferenceValue,
} from "@/lib/preferenceEvents";

interface CurrentLocationContextValue {
  /** The saved country. Results are only ever computed for this one. */
  currentCountry: string;
  /** What the selector shows: the newest choice, even while it is being saved. */
  selectedCountry?: string;
  loading: boolean;
  error: string | null;
  setCurrentCountry: (country: string) => Promise<void>;
}

const CurrentLocationContext = createContext<CurrentLocationContextValue>({
  currentCountry: "",
  loading: true,
  error: null,
  setCurrentCountry: async () => {},
});

const KEY = "current-country";

function saveCountry(country: string) {
  return enqueuePreferenceRowSave(KEY, { current_country: country }, "Failed to save current location", country);
}

export function CurrentLocationProvider({ children }: { children: React.ReactNode }) {
  usePreferenceDraftOwner(KEY);
  const saved = usePreferenceValue<string>(KEY);
  const appliedAtMount = useRef(saved.applied);
  const [loaded, setLoaded] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    const acksAtStart = preferenceAckCount(KEY);
    // Keep an acknowledged country across this remount: an empty read may be stale.
    const hadAcknowledgedCountry = acksAtStart > 0 && Boolean(appliedAtMount.current);
    if (!hadAcknowledgedCountry) forgetSettledPreference(KEY);
    const savesAtStart = latestPreferenceSave(KEY);
    // A choice made while loading or detecting is newer than anything found here.
    const userChose = () => latestPreferenceSave(KEY) !== savesAtStart;

    async function load() {
      try {
        // After a remount, read only once an earlier country save has settled:
        // a read that overtakes it looks empty and detection would overwrite it.
        if (hasPendingPreferenceSave(KEY)) await settledPreferenceSaves();
        if (!active) return;
        const acksAtRead = preferenceAckCount(KEY);
        const preferencesResponse = await fetch("/api/preferences/");
        if (!preferencesResponse.ok) throw new Error(`Failed to load preferences (${preferencesResponse.status})`);
        const preferences = await preferencesResponse.json();
        const savedCountry = typeof preferences.current_country === "string" ? preferences.current_country.toUpperCase() : "";

        if (savedCountry) {
          if (active) loadPreferenceValue(KEY, savedCountry, acksAtRead);
          return;
        }
        // An unmounted load is obsolete: its successor does its own detection.
        if (!active || userChose() || hadAcknowledgedCountry || preferenceAckCount(KEY) !== acksAtStart) return;

        const geoResponse = await fetch("/api/geo/ip/");
        const geo = geoResponse.ok ? await geoResponse.json() : null;
        const detectedCountry = typeof geo?.country === "string" ? geo.country.toUpperCase() : "";
        if (!detectedCountry || !active || userChose()) return;

        await saveCountry(detectedCountry);
      } catch (error: unknown) {
        if (active && !userChose()) setLoadError(error instanceof Error ? error.message : "Failed to load current location");
      } finally {
        if (active) setLoaded(true);
      }
    }

    load();
    return () => { active = false; };
  }, []);

  const setCurrentCountry = useCallback(async (country: string) => {
    const result = await saveCountry(country.trim().toUpperCase());
    if (result.stale) return;
    if (result.status === "failed") throw new Error(result.error);
    setLoadError(null);
  }, []);

  const currentCountry = saved.applied ?? "";
  const selectedCountry = saved.intent ?? currentCountry;
  const loading = !currentCountry && (!loaded || saved.intent !== undefined);
  const error = saved.error ?? loadError;

  return (
    <CurrentLocationContext.Provider value={{ currentCountry, selectedCountry, loading, error, setCurrentCountry }}>
      {children}
    </CurrentLocationContext.Provider>
  );
}

export function useCurrentLocation() {
  return useContext(CurrentLocationContext);
}
