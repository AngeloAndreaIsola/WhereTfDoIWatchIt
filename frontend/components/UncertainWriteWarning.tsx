"use client";

import { useCommittedPreferences } from "@/lib/preferenceEvents";

/** Stays for the life of the tab's state, apart from any draft's own error. */
export function UncertainWriteWarning() {
  const { uncertain } = useCommittedPreferences();
  if (!uncertain) return null;
  return (
    <p role="alert" className="bg-amber-100 px-4 py-2 text-center text-sm text-amber-900 dark:bg-amber-900/40 dark:text-amber-200">
      {uncertain === "preferences"
        ? "A preference change has an unknown outcome and may still be applied. Further preference changes are not sent from this tab. Reloading does not prove it has settled."
        : "A subscription change has an unknown outcome and may still be applied. Reloading does not prove it has settled."}
    </p>
  );
}
