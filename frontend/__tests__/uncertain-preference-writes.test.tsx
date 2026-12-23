import { act, render, renderHook, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { UncertainWriteWarning } from "@/components/UncertainWriteWarning";
import {
  enqueuePreferenceRowSave,
  getPreferenceSnapshot,
  loadPreferenceValue,
  preferenceAckCount,
  resetPreferenceEvents,
  usePreferenceDraftOwner,
  usePreferenceValue,
} from "@/lib/preferenceEvents";
import { resetSubscriptionWrites, writeSubscription } from "@/lib/subscriptionWrites";
import { preferenceResponse } from "./helpers/preferenceResponse";

beforeEach(() => {
  resetPreferenceEvents();
  resetSubscriptionWrites();
});
afterEach(() => vi.unstubAllGlobals());

const flush = () => act(async () => { await new Promise((done) => setTimeout(done, 0)); });

/** Without `json`, a 200 answers as the serializer would for that write. */
function response(status = 200, json?: () => Promise<unknown>) {
  return { ok: status < 400, status, json };
}

/** Each PUT waits until the test answers or drops it. */
function stubPuts() {
  const puts: Array<{
    body: unknown;
    answer: (value: ReturnType<typeof response>) => Promise<void>;
    drop: (error: Error) => Promise<void>;
  }> = [];
  const fetchMock = vi.fn((_url: string, init?: RequestInit) =>
    new Promise((resolve, reject) => {
      const body = JSON.parse(String(init?.body));
      puts.push({
        body,
        answer: async (value) => {
          resolve({ ...value, json: value.json ?? (async () => preferenceResponse(body)) });
          await flush();
        },
        drop: async (error) => { reject(error); await flush(); },
      });
    }),
  );
  vi.stubGlobal("fetch", fetchMock);
  return puts;
}

function save(key: string, payload: Record<string, unknown>) {
  const queued = enqueuePreferenceRowSave(key, payload, `Failed to save ${key}`, payload);
  return queued;
}

describe("unknown preference row outcomes", () => {
  it.each([
    ["5xx", (put: ReturnType<typeof stubPuts>[number]) => put.answer(response(503))],
    ["408", (put: ReturnType<typeof stubPuts>[number]) => put.answer(response(408))],
    ["unproven 4xx", (put: ReturnType<typeof stubPuts>[number]) => put.answer(response(409))],
    ["lost response", (put: ReturnType<typeof stubPuts>[number]) => put.drop(new TypeError("Failed to fetch"))],
    ["abort", (put: ReturnType<typeof stubPuts>[number]) => put.drop(new DOMException("Aborted", "AbortError"))],
    ["unreadable 200", (put: ReturnType<typeof stubPuts>[number]) =>
      put.answer(response(200, async () => { throw new SyntaxError("bad JSON"); }))],
  ])("blocks queued and later row writes of every key after %s", async (_kind, fail) => {
    const puts = stubPuts();
    const first = save("current-country", { current_country: "FR" });
    const ranking = save("ranking", { ranking_preferences: { reset: true } });
    const language = save("viewer-language", { audio_languages: ["FR"] });
    await flush();

    await fail(puts[0]);

    expect((await first).status).toBe("failed");
    expect(await ranking).toMatchObject({ status: "failed", error: expect.stringMatching(/^Not sent/) });
    expect(await language).toMatchObject({ status: "failed", error: expect.stringMatching(/^Not sent/) });
    expect((await save("vpn", { vpn_enabled: true })).status).toBe("failed");
    expect(puts).toHaveLength(1);
    expect(getPreferenceSnapshot()).toMatchObject({ revision: 0, uncertain: "preferences" });
  });

  it("lets a validation rejection be corrected and retried by hand", async () => {
    const puts = stubPuts();
    const rejected = save("current-country", { current_country: "ZZ" });
    await flush();
    await puts[0].answer(response(400));
    expect((await rejected).status).toBe("failed");
    expect(puts).toHaveLength(1);
    expect(getPreferenceSnapshot().uncertain).toBeUndefined();

    const corrected = save("current-country", { current_country: "FR" });
    await flush();
    await puts[1].answer(response());
    expect((await corrected).status).toBe("saved");
    expect(getPreferenceSnapshot()).toEqual({ revision: 1, pending: false, failed: false });
  });

  it("is not released by a later successful read", async () => {
    const puts = stubPuts();
    void save("vpn", { vpn_enabled: true });
    await flush();
    await puts[0].drop(new TypeError("Failed to fetch"));

    act(() => loadPreferenceValue("vpn", true, preferenceAckCount("vpn")));
    expect((await save("vpn", { vpn_enabled: false })).status).toBe("failed");
    expect(puts).toHaveLength(1);
  });

  it("holds the queue while a request never answers", async () => {
    const puts = stubPuts();
    void save("vpn", { vpn_enabled: true });
    void save("ranking", { ranking_preferences: { reset: true } });
    await flush();

    expect(puts).toHaveLength(1);
    expect(getPreferenceSnapshot()).toMatchObject({ revision: 0, pending: true });
  });

  it("leaves independent subscription writes open", async () => {
    const puts = stubPuts();
    void save("vpn", { vpn_enabled: true });
    await flush();
    await puts[0].answer(response(500));

    const send = vi.fn(async () => "done");
    await expect(writeSubscription({ slug: "aster" }, send)).resolves.toBe("done");
    expect(send).toHaveBeenCalledTimes(1);
    expect(getPreferenceSnapshot().uncertain).toBe("preferences");
  });

  it("does not block preference writes after an unknown subscription outcome", async () => {
    const puts = stubPuts();
    await expect(
      writeSubscription({ slug: "aster" }, async () => { throw new TypeError("Failed to fetch"); }),
    ).rejects.toThrow("Failed to fetch");
    expect(getPreferenceSnapshot().uncertain).toBe("other");

    void save("vpn", { vpn_enabled: true });
    await flush();
    expect(puts).toHaveLength(1);
    await puts[0].answer(response());
  });
});

describe("what acknowledges a preference write", () => {
  const written = { current_country: "fr" };
  const full = preferenceResponse({ current_country: "FR" });
  const withoutVpn: Record<string, unknown> = { ...full };
  delete withoutVpn.vpn_enabled;

  it.each([
    ["an empty object", {}],
    ["an unrelated error object", { detail: "Service unavailable" }],
    ["only the written field", { current_country: "FR" }],
    ["a missing field", withoutVpn],
    ["a mistyped field", { ...full, audio_languages: "EN" }],
    ["a mistyped flag", { ...full, vpn_enabled: "false" }],
    ["an unnormalized written field", { ...full, current_country: "fr" }],
    ["an array", [full]],
    ["null", null],
  ])("treats a 200 with %s as unknown", async (_kind, body) => {
    const puts = stubPuts();
    const queued = enqueuePreferenceRowSave("current-country", written, "Failed", "fr");
    await flush();
    await puts[0].answer(response(200, async () => body));

    expect((await queued).status).toBe("failed");
    expect(getPreferenceSnapshot()).toMatchObject({ revision: 0, uncertain: "preferences" });
  });

  it.each([
    ["ranking", { ranking_preferences: { reset: true } }, { ranking_preferences: {} }],
    ["viewer rule", { language_rule: { type: "viewers", viewers: [] } }, { language_rule: {} }],
  ])("requires the written %s in its saved form", async (_kind, payload, malformed) => {
    const puts = stubPuts();
    const queued = enqueuePreferenceRowSave("draft", payload, "Failed");
    await flush();
    await puts[0].answer(response(200, async () => ({ ...full, ...malformed })));

    expect((await queued).status).toBe("failed");
    expect(getPreferenceSnapshot().uncertain).toBe("preferences");
  });

  it("applies the server's normalized value, not the requested one", async () => {
    const puts = stubPuts();
    const { result } = renderHook(() => usePreferenceValue<string>("current-country"));
    let queued!: ReturnType<typeof enqueuePreferenceRowSave>;
    act(() => {
      queued = enqueuePreferenceRowSave("current-country", written, "Failed", "fr");
    });
    await flush();
    await puts[0].answer(response(200, async () => full));

    expect((await queued).status).toBe("saved");
    expect(result.current).toEqual({ applied: "FR", error: null });
  });
});

describe("drafts discarded by unmounting", () => {
  function Owner() {
    usePreferenceDraftOwner("ranking");
    return null;
  }
  const view = (mounted: boolean) => (
    <>
      <UncertainWriteWarning />
      {mounted && <Owner />}
    </>
  );

  it("dismisses an ordinary failure with its draft", async () => {
    const puts = stubPuts();
    const { rerender } = render(view(true));
    void save("ranking", { ranking_preferences: {} });
    await flush();
    await puts[0].answer(response(400));
    expect(getPreferenceSnapshot().failed).toBe(true);

    rerender(view(false));
    expect(getPreferenceSnapshot().failed).toBe(false);
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("records an acknowledgement that arrives after unmount", async () => {
    const puts = stubPuts();
    const { rerender } = render(view(true));
    void save("ranking", { ranking_preferences: {} });
    await flush();
    rerender(view(false));
    // The serializer normalizes an empty ranking patch to its saved rule.
    await puts[0].answer(response(200, async () => preferenceResponse()));

    expect(getPreferenceSnapshot()).toEqual({ revision: 1, pending: false, failed: false });
  });

  it("keeps the warning and guard for an unknown outcome after unmount", async () => {
    const puts = stubPuts();
    const { rerender } = render(view(true));
    void save("ranking", { ranking_preferences: {} });
    await flush();
    rerender(view(false));
    await puts[0].answer(response(502));

    expect(getPreferenceSnapshot()).toMatchObject({ failed: false, uncertain: "preferences" });
    expect(screen.getByRole("alert")).toHaveTextContent("unknown outcome");
    expect((await save("vpn", { vpn_enabled: true })).status).toBe("failed");
    expect(puts).toHaveLength(1);
  });
});
