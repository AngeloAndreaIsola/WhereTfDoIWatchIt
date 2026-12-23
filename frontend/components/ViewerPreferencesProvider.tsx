"use client";

import { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import type { ViewersRuleNode } from "./ViewerLanguageBuilder";
import {
  enqueuePreferenceRowSave,
  hasPendingPreferenceSave,
  markPreferenceDraft,
  settledPreferenceSaves,
  usePreferenceDraftOwner,
} from "@/lib/preferenceEvents";

interface PreferencesData {
  audio_languages?: string[];
  subtitle_languages?: string[];
  language_rule?: ViewersRuleNode | unknown;
}

interface ViewerPreferencesContextValue {
  viewersRule: ViewersRuleNode;
  setViewersRule: (rule: ViewersRuleNode) => void;
  loading: boolean;
  error: string | null;
}

const DEFAULT_VIEWERS_RULE: ViewersRuleNode = {
  type: "viewers",
  viewers: [
    { name: "Andrea", languages: ["EN", "IT"] },
    { name: "Mayu", languages: ["JA"] },
  ],
};

const ViewerPreferencesContext = createContext<ViewerPreferencesContextValue>({
  viewersRule: DEFAULT_VIEWERS_RULE,
  setViewersRule: () => {},
  loading: false,
  error: null,
});

function isViewersRuleNode(value: unknown): value is ViewersRuleNode {
  return !!value && typeof value === "object" && (value as ViewersRuleNode).type === "viewers" && Array.isArray((value as ViewersRuleNode).viewers);
}

export function extractViewerLanguages(rule: ViewersRuleNode): string[] {
  const languages = new Set<string>();

  for (const viewer of rule.viewers) {
    for (const language of viewer.languages) {
      const normalized = language.trim().toUpperCase();
      if (normalized) languages.add(normalized);
    }
  }

  return Array.from(languages);
}

export function ViewerPreferencesProvider({ children }: { children: React.ReactNode }) {
  const [viewersRule, setViewersRuleState] = useState<ViewersRuleNode>(DEFAULT_VIEWERS_RULE);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  // The rule waiting to be saved. Only user edits set it: saving a default would
  // overwrite language fields the server holds independently of the rule.
  const [ruleToSave, setRuleToSave] = useState<ViewersRuleNode | null>(null);
  const userEdited = useRef(false);
  const unsentEdit = useRef<ViewersRuleNode | null>(null);
  usePreferenceDraftOwner("viewer-language");

  const saveRule = useCallback((rule: ViewersRuleNode) => {
    const languages = extractViewerLanguages(rule);
    let serverRule: unknown;
    void enqueuePreferenceRowSave(
      "viewer-language",
      { audio_languages: languages, subtitle_languages: languages, language_rule: rule },
      "Failed to save preferences",
      undefined,
      (data) => {
        serverRule = data.language_rule;
      },
    ).then((result) => {
      // An older outcome must not describe a newer edit.
      if (result.stale || unsentEdit.current) return;
      setError(result.status === "failed" ? result.error : null);
      if (isViewersRuleNode(serverRule)) setViewersRuleState(serverRule);
    });
  }, []);

  useEffect(() => {
    let active = true;

    const load = async () => {
      // After a remount, read only once earlier saves have settled.
      if (hasPendingPreferenceSave()) await settledPreferenceSaves();
      if (!active) return null;
      const response = await fetch("/api/preferences/");
      if (!response.ok) throw new Error(`Failed to load preferences (${response.status})`);
      return response.json() as Promise<PreferencesData>;
    };

    load()
      .then((data) => {
        // An edit made while loading is newer than what the server returned.
        if (!active || !data || userEdited.current) return;
        if (isViewersRuleNode(data.language_rule)) setViewersRuleState(data.language_rule);
      })
      .catch((loadError: unknown) => {
        if (active) setError(loadError instanceof Error ? loadError.message : "Failed to load preferences");
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    if (loading || !ruleToSave) return;

    const timeout = window.setTimeout(() => {
      unsentEdit.current = null;
      saveRule(ruleToSave);
    }, 500);

    return () => window.clearTimeout(timeout);
  }, [loading, ruleToSave, saveRule]);

  // Unmounting inside the debounce window must not drop the user's edit.
  useEffect(
    () => () => {
      const rule = unsentEdit.current;
      unsentEdit.current = null;
      if (rule) saveRule(rule);
    },
    [saveRule],
  );

  const setViewersRule = useCallback((rule: ViewersRuleNode) => {
    userEdited.current = true;
    unsentEdit.current = rule;
    setViewersRuleState(rule);
    setRuleToSave(rule);
    markPreferenceDraft("viewer-language");
  }, []);

  return (
    <ViewerPreferencesContext.Provider value={{ viewersRule, setViewersRule, loading, error }}>
      {children}
    </ViewerPreferencesContext.Provider>
  );
}

export function useViewerPreferences() {
  return useContext(ViewerPreferencesContext);
}
