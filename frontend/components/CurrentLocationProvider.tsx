"use client";

import { createContext, useCallback, useContext, useEffect, useState } from "react";
import {
  enqueuePreferenceRowSave,
  forgetSettledPreference,
  latestPreferenceSave,
  loadPreferenceValue,
  preferenceAckCount,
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
  const [loaded, setLoaded] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    forgetSettledPreference(KEY);
    const savesAtStart = latestPreferenceSave(KEY);
    // A choice made while loading or detecting is newer than anything found here.
    const userChose = () => latestPreferenceSave(KEY) !== savesAtStart;

    async function load() {
      try {
        const acksAtRead = preferenceAckCount(KEY);
        const preferencesResponse = await fetch("/api/preferences/");
        if (!preferencesResponse.ok) throw new Error(`Failed to load preferences (${preferencesResponse.status})`);
        const preferences = await preferencesResponse.json();
        const savedCountry = typeof preferences.current_country === "string" ? preferences.current_country.toUpperCase() : "";

        if (savedCountry) {
          if (active) loadPreferenceValue(KEY, savedCountry, acksAtRead);
          return;
        }
        if (userChose()) return;

        const geoResponse = await fetch("/api/geo/ip/");
        const geo = geoResponse.ok ? await geoResponse.json() : null;
        const detectedCountry = typeof geo?.country === "string" ? geo.country.toUpperCase() : "";
        if (!detectedCountry || userChose()) return;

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
