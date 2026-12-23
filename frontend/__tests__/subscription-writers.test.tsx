import React from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import SubscriptionsPage from "@/app/subscriptions/page";
import { SubscriptionForm } from "@/components/SubscriptionForm";
import { SubscriptionList } from "@/components/SubscriptionList";
import { UncertainWriteWarning } from "@/components/UncertainWriteWarning";
import { HttpWriteError, setProviderAccessMode, type ProviderItem } from "@/lib/api";
import {
  enqueuePreferenceRowSave,
  getPreferenceSnapshot,
  resetPreferenceEvents,
} from "@/lib/preferenceEvents";
import {
  REJECTS_BEFORE_MUTATION,
  resetSubscriptionWrites,
  writeSubscription,
} from "@/lib/subscriptionWrites";

vi.mock("next/link", () => ({
  default: ({ href, children }: { href: string; children: React.ReactNode }) =>
    React.createElement("a", { href }, children),
}));

function catalogue(country: string, overrides: Partial<ProviderItem> = {}): ProviderItem[] {
  return [
    {
      id: 1,
      slug: "aster",
      name: "Aster",
      category: "official",
      is_major: true,
      is_enabled: true,
      icon_name: "aster",
      is_subscribed: true,
      billing_country: country,
      plan_options: [
        { plan_id: "base", display_name: "Base", class: "base", billing_country: country, caveat: "" },
        { plan_id: "ads", display_name: "With ads", class: "paid_ads", billing_country: country, caveat: "" },
      ],
      channel_options: [],
      selection: { holding: "yes", plan_state: "selected", plan_id: "base", channels: [], revision: 1 },
      ...overrides,
    },
  ];
}

interface Reply {
  ok: boolean;
  status: number;
  json: () => Promise<unknown>;
}

const reply = (status: number, body: unknown = {}): Reply => ({
  ok: status < 400,
  status,
  json: async () => body,
});

/** The toggle endpoint's answer. */
const access = (mode: string) => ({
  provider: "aster",
  is_subscribed: mode !== "none",
  access_mode: mode,
});

const record = { id: 7, name: "Aster", provider: null, access_mode: "included" };

/** The NL card saves its current selection unchanged. */
const selection = { holding: "yes", plan_state: "selected", plan_id: "base", channels: [], revision: 1 };

const unreadable = (status: number): Reply => ({
  ok: true,
  status,
  json: async () => {
    throw new SyntaxError("Unexpected token");
  },
});

/** Catalogue reads answer at once; each write waits until the test settles it. */
function stubWrites(overrides: Partial<ProviderItem> = {}) {
  const writes: Array<{
    url: string;
    init: RequestInit;
    answer: (response: Reply) => Promise<void>;
    drop: () => Promise<void>;
  }> = [];
  vi.stubGlobal(
    "fetch",
    vi.fn((url: unknown, init?: RequestInit) => {
      const href = String(url);
      if (!init?.method) {
        const country = href.includes("billing_country=DE") ? "DE" : "NL";
        return Promise.resolve(reply(200, catalogue(country, overrides)));
      }
      const request: RequestInit = init;
      return new Promise<Reply>((resolve, reject) => {
        writes.push({
          url: href,
          init: request,
          answer: (response) => act(async () => resolve(response)),
          drop: () => act(async () => reject(new TypeError("Failed to fetch"))),
        });
      });
    }),
  );
  return writes;
}

const card = () =>
  screen
    .getAllByRole("button")
    .find((button) => button.hasAttribute("aria-pressed")) as HTMLButtonElement;
const saveButton = () =>
  screen.getByRole("button", { name: /save plan selection|saving/i }) as HTMLButtonElement;

async function renderPage() {
  const view = render(<SubscriptionsPage />);
  await screen.findByText("Aster");
  return view;
}

describe("subscription writers", () => {
  beforeEach(() => {
    resetPreferenceEvents();
    resetSubscriptionWrites();
    window.localStorage.removeItem("wtdw.billingCountry");
    vi.spyOn(console, "error").mockImplementation(() => {});
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it("sends one bodyless toggle while pending, and another only when pressed again", async () => {
    const writes = stubWrites();
    await renderPage();

    fireEvent.click(card());
    fireEvent.click(card());
    await waitFor(() => expect(writes).toHaveLength(1));
    expect(writes[0].url).toBe("/api/providers/aster/toggle/");
    expect(writes[0].init).toEqual({ method: "POST" });
    expect(card()).toBeDisabled();
    expect(screen.getByLabelText("Access mode for Aster")).toBeDisabled();
    expect(saveButton()).toBeDisabled();
    expect(getPreferenceSnapshot()).toMatchObject({ revision: 0, pending: true });

    await writes[0].answer(reply(200, access("none")));
    await waitFor(() => expect(card()).not.toBeDisabled());
    expect(getPreferenceSnapshot().revision).toBe(1);

    fireEvent.click(card());
    await waitFor(() => expect(writes).toHaveLength(2));
    await writes[1].answer(reply(200, access("included")));
    await waitFor(() => expect(getPreferenceSnapshot().revision).toBe(2));
  });

  it("serializes toggle, set and delete for one provider without skipping any", async () => {
    const writes = stubWrites();
    const toggle = () =>
      writeSubscription({ slug: "aster" }, async () => {
        await fetch("/api/providers/aster/toggle/", { method: "POST" });
      });
    const all = Promise.all([
      toggle(),
      toggle(),
      writeSubscription({ slug: "aster" }, () => setProviderAccessMode("aster", "addon")),
      writeSubscription({ slug: "aster" }, async () => {
        await fetch("/api/providers/aster/", { method: "DELETE" });
      }),
    ]);

    for (let index = 0; index < 4; index += 1) {
      await waitFor(() => expect(writes).toHaveLength(index + 1));
      await writes[index].answer(reply(200, access("addon")));
    }
    await all;

    expect(writes.map((w) => [w.init.method, w.url, w.init.body])).toEqual([
      ["POST", "/api/providers/aster/toggle/", undefined],
      ["POST", "/api/providers/aster/toggle/", undefined],
      ["POST", "/api/providers/aster/toggle/", JSON.stringify({ access_mode: "addon" })],
      ["DELETE", "/api/providers/aster/", undefined],
    ]);
    expect(getPreferenceSnapshot()).toMatchObject({ revision: 4, pending: false });
  });

  it("keeps each market's country and the current view across a late switch", async () => {
    const writes = stubWrites();
    await renderPage();

    fireEvent.click(saveButton());
    await waitFor(() => expect(writes).toHaveLength(1));
    fireEvent.change(screen.getByLabelText("Billing country"), { target: { value: "DE" } });
    await screen.findByLabelText("Plan for Aster in DE");
    // The other market is independent; the provider-wide toggle is not.
    expect(card()).toBeDisabled();
    expect(saveButton()).not.toBeDisabled();
    fireEvent.click(saveButton());
    expect(writes).toHaveLength(1);

    await writes[0].answer(reply(200, catalogue("NL")[0].selection));
    await waitFor(() => expect(writes).toHaveLength(2));
    await writes[1].answer(reply(200, catalogue("DE")[0].selection));

    expect(writes.map((w) => w.url)).toEqual([
      "/api/subscriptions/aster/markets/NL/",
      "/api/subscriptions/aster/markets/DE/",
    ]);
    await screen.findByLabelText("Plan for Aster in DE");
    expect(screen.queryByLabelText("Plan for Aster in NL")).toBeNull();
    await waitFor(() => expect(getPreferenceSnapshot().revision).toBe(2));
  });

  it("keeps the draft on a typed conflict without acknowledging or retrying", async () => {
    const writes = stubWrites();
    await renderPage();

    fireEvent.change(screen.getByLabelText("Plan for Aster in NL"), { target: { value: "ads" } });
    fireEvent.click(saveButton());
    await waitFor(() => expect(writes).toHaveLength(1));
    await writes[0].answer(
      reply(409, {
        code: "revision_conflict",
        selection: { ...catalogue("NL")[0].selection, revision: 5 },
      }),
    );

    expect(await screen.findByText(/not saved: this selection changed elsewhere/i)).toBeInTheDocument();
    expect(screen.getByLabelText("Plan for Aster in NL")).toHaveValue("ads");
    expect(saveButton()).not.toBeDisabled();
    expect(writes).toHaveLength(1);
    expect(getPreferenceSnapshot().revision).toBe(0);
  });

  it("leaves a definitely rejected write open to a new attempt", async () => {
    const writes = stubWrites();
    await renderPage();

    fireEvent.click(card());
    await waitFor(() => expect(writes).toHaveLength(1));
    // Unknown provider: the one error the bodyless toggle returns before writing.
    await writes[0].answer(reply(404));

    await waitFor(() => expect(card()).not.toBeDisabled());
    expect(screen.queryByRole("alert")).toBeNull();
    expect(getPreferenceSnapshot()).toMatchObject({ revision: 0, failed: true });
  });

  it.each([400, 401, 403, 409, 429])(
    "treats an unproven %i from the toggle as unknown",
    async (status) => {
      const writes = stubWrites();
      await renderPage();

      fireEvent.click(card());
      await waitFor(() => expect(writes).toHaveLength(1));
      await writes[0].answer(reply(status));

      expect(await screen.findByRole("alert")).toHaveTextContent("aster");
      expect(card()).toBeDisabled();
      expect(writes).toHaveLength(1);
    },
  );

  it.each(Object.entries(REJECTS_BEFORE_MUTATION))(
    "releases %s only for its proven rejections",
    async (_endpoint, rejects) => {
      const answer = (status: number) =>
        writeSubscription(
          { slug: "aster" },
          async () => {
            throw new HttpWriteError("refused", status);
          },
          rejects,
        ).catch(() => {});

      for (const status of rejects) {
        await answer(status);
        await expect(writeSubscription({ slug: "aster" }, async () => "sent")).resolves.toBe("sent");
      }
      await answer(422);
      await expect(writeSubscription({ slug: "aster" }, async () => "sent")).rejects.toThrow(
        /unknown outcome/,
      );
    },
  );

  it("treats a 409 without the typed market conflict as unknown", async () => {
    const writes = stubWrites();
    await renderPage();

    fireEvent.click(saveButton());
    await waitFor(() => expect(writes).toHaveLength(1));
    await writes[0].answer(reply(409, { error: "conflict" }));

    // The selector reports its own failed save beside the page's warning.
    expect(await screen.findByText(/Unconfirmed change for aster/)).toBeInTheDocument();
    expect(saveButton()).toBeDisabled();
  });

  it.each(["subscription", "preference"])(
    "shows both unknown outcomes when the %s one happens first",
    async (first) => {
      const writes = stubWrites();
      render(<UncertainWriteWarning />);
      await renderPage();

      const loseToggle = async () => {
        const sent = writes.length;
        fireEvent.click(card());
        await waitFor(() => expect(writes).toHaveLength(sent + 1));
        await writes[sent].drop();
      };
      const losePreference = async () => {
        const sent = writes.length;
        act(() => {
          void enqueuePreferenceRowSave("vpn", { vpn_enabled: true }, "Failed");
        });
        await waitFor(() => expect(writes).toHaveLength(sent + 1));
        await writes[sent].drop();
      };
      for (const lose of first === "subscription"
        ? [loseToggle, losePreference]
        : [losePreference, loseToggle]) {
        await lose();
      }

      const alerts = screen.getAllByRole("alert").map((alert) => alert.textContent);
      expect(alerts).toHaveLength(2);
      expect(alerts.join(" ")).toContain("Further preference changes are not sent");
      expect(alerts.join(" ")).toContain("Unconfirmed change for aster");
      expect(card()).toBeDisabled();
      expect(saveButton()).toBeDisabled();
    },
  );

  it.each(["5xx", "transport"])(
    "blocks the provider after an ambiguous %s failure, across remounts",
    async (kind) => {
      const writes = stubWrites();
      const view = await renderPage();

      fireEvent.click(card());
      await waitFor(() => expect(writes).toHaveLength(1));
      if (kind === "5xx") await writes[0].answer(reply(502));
      else await writes[0].drop();

      expect(await screen.findByRole("alert")).toHaveTextContent("aster");
      view.unmount();
      await renderPage();
      expect(card()).toBeDisabled();
      expect(screen.getByLabelText("Access mode for Aster")).toBeDisabled();
      expect(saveButton()).toBeDisabled();
      await expect(
        writeSubscription({ slug: "aster", country: "DE" }, () => fetch("/never", { method: "PUT" })),
      ).rejects.toThrow(/unknown outcome/);
      expect(writes).toHaveLength(1);
      expect(getPreferenceSnapshot().revision).toBe(0);
    },
  );

  it("acknowledges a successful write that lands after unmount", async () => {
    const writes = stubWrites();
    const view = await renderPage();

    fireEvent.click(card());
    await waitFor(() => expect(writes).toHaveLength(1));
    view.unmount();
    await writes[0].answer(reply(200, access("none")));

    await waitFor(() =>
      expect(getPreferenceSnapshot()).toMatchObject({ revision: 1, pending: false }),
    );
  });

  it("deletes a source only after confirmation", async () => {
    const writes = stubWrites({ is_major: false, category: "scraper" });
    const confirm = vi.fn().mockReturnValueOnce(false).mockReturnValue(true);
    vi.stubGlobal("confirm", confirm);
    await renderPage();

    fireEvent.click(screen.getByRole("button", { name: "Remove Aster" }));
    fireEvent.click(screen.getByRole("button", { name: "Remove Aster" }));
    await waitFor(() => expect(writes).toHaveLength(1));
    expect(confirm).toHaveBeenCalledTimes(2);
    expect(writes[0].url).toBe("/api/providers/aster/");
    expect(writes[0].init).toEqual({ method: "DELETE" });
    await writes[0].answer(reply(204));

    await waitFor(() => expect(getPreferenceSnapshot().revision).toBe(1));
  });

  it("runs the legacy form's callback only after an acknowledged POST", async () => {
    const writes = stubWrites();
    const onSuccess = vi.fn();
    render(<SubscriptionForm onSuccess={onSuccess} />);

    fireEvent.change(screen.getByPlaceholderText(/service name/i), { target: { value: " Aster " } });
    fireEvent.click(screen.getByRole("button", { name: "Add Subscription" }));
    await waitFor(() => expect(writes).toHaveLength(1));
    expect(writes[0].init.body).toBe(JSON.stringify({ name: "Aster" }));
    expect(onSuccess).not.toHaveBeenCalled();
    await writes[0].answer(reply(201, record));

    await waitFor(() => expect(onSuccess).toHaveBeenCalledTimes(1));
    expect(getPreferenceSnapshot().revision).toBe(1);
  });

  it.each([
    ["aStEr", { ...record, name: "Old subscription name", provider: { id: 1, slug: "aster-tv", name: "Aster" } }],
    ["ASTER-TV", { ...record, name: "Old subscription name", provider: { id: 1, slug: "aster-tv", name: "Aster" } }],
  ])("acknowledges a provider resolved by %s even with a historical stored name", async (requested, savedRecord) => {
    const writes = stubWrites();
    const onSuccess = vi.fn();
    render(<SubscriptionForm onSuccess={onSuccess} />);
    fireEvent.change(screen.getByPlaceholderText(/service name/i), { target: { value: requested } });
    fireEvent.click(screen.getByRole("button", { name: "Add Subscription" }));
    await waitFor(() => expect(writes).toHaveLength(1));
    await writes[0].answer(reply(201, savedRecord));
    await waitFor(() => expect(onSuccess).toHaveBeenCalledTimes(1));
    expect(getPreferenceSnapshot().revision).toBe(1);
  });

  async function expectUnconfirmed(writes: ReturnType<typeof stubWrites>) {
    expect(await screen.findByText(/Unconfirmed change for aster/)).toBeInTheDocument();
    expect(card()).toBeDisabled();
    expect(saveButton()).toBeDisabled();
    fireEvent.click(card());
    fireEvent.click(saveButton());
    expect(writes).toHaveLength(1);
    expect(getPreferenceSnapshot()).toMatchObject({ revision: 0, uncertain: "other" });
  }

  it.each([
    ["an empty body", reply(200)],
    ["an unreadable body", unreadable(200)],
    ["a null body", reply(200, null)],
    ["another provider", reply(200, { ...access("none"), provider: "other" })],
    ["a contradictory state", reply(200, { ...access("none"), is_subscribed: true })],
    ["a mode the flip cannot produce", reply(200, access("addon"))],
    ["the wrong status", reply(201, access("none"))],
  ])("does not acknowledge a toggle answered with %s", async (_name, response) => {
    const writes = stubWrites();
    await renderPage();

    fireEvent.click(card());
    await waitFor(() => expect(writes).toHaveLength(1));
    await writes[0].answer(response);

    await expectUnconfirmed(writes);
  });

  it.each([
    ["another mode", reply(200, access("free"))],
    ["a missing state", reply(200, { provider: "aster", access_mode: "addon" })],
    ["an unreadable body", unreadable(200)],
    ["the wrong status", reply(202, access("addon"))],
  ])("does not acknowledge an access mode answered with %s", async (_name, response) => {
    const writes = stubWrites();
    await renderPage();

    fireEvent.change(screen.getByLabelText("Access mode for Aster"), { target: { value: "addon" } });
    await waitFor(() => expect(writes).toHaveLength(1));
    await writes[0].answer(response);

    await expectUnconfirmed(writes);
  });

  it.each([
    ["an unreadable body", unreadable(200)],
    ["a null body", reply(200, null)],
    ["a missing revision", reply(200, { ...selection, revision: undefined })],
    ["malformed channels", reply(200, { ...selection, channels: [null] })],
    ["another holding", reply(200, { ...selection, holding: "no" })],
    ["another plan state", reply(200, { ...selection, plan_state: "unspecified" })],
    ["another plan", reply(200, { ...selection, plan_id: "ads" })],
    ["other channels", reply(200, { ...selection, channels: [{ package_id: "orbit", holding: "yes" }] })],
    ["an unrelated revision", reply(200, { ...selection, revision: 9 })],
    ["the wrong status", reply(201, selection)],
    ["a conflict without a selection", reply(409, { code: "revision_conflict" })],
    ["a partial conflict", reply(409, { code: "revision_conflict", selection: { revision: 5 } })],
    ["a same-revision conflict", reply(409, { code: "revision_conflict", selection })],
    ["an exact replay that must be acknowledged, not conflicted", reply(409, { code: "revision_conflict", selection: { ...selection, revision: 2 } })],
    ["a selected plan conflict without a plan ID", reply(409, { code: "revision_conflict", selection: { ...selection, plan_state: "selected", plan_id: null } })],
    ["a plan conflict without a held subscription", reply(409, { code: "revision_conflict", selection: { ...selection, holding: "no", plan_state: "selected", plan_id: "plan-a" } })],
    ["another conflict code", reply(409, { code: "other", selection })],
    ["a null error body", reply(409, null)],
  ])("does not settle a plan save answered with %s", async (_name, response) => {
    const writes = stubWrites();
    await renderPage();

    fireEvent.click(saveButton());
    await waitFor(() => expect(writes).toHaveLength(1));
    await writes[0].answer(response);

    await expectUnconfirmed(writes);
    expect(screen.queryByText(/saved\. no source refresh|not saved: this selection/i)).toBeNull();
  });

  it("does not acknowledge a source deletion answered with anything but 204", async () => {
    const writes = stubWrites({ is_major: false, category: "scraper" });
    vi.stubGlobal("confirm", vi.fn(() => true));
    await renderPage();

    fireEvent.click(screen.getByRole("button", { name: "Remove Aster" }));
    await waitFor(() => expect(writes).toHaveLength(1));
    await writes[0].answer(reply(200));

    await expectUnconfirmed(writes);
  });

  it.each([
    ["the wrong status", reply(200, record)],
    ["an empty record", reply(201)],
    ["an unrelated unlinked record", reply(201, { ...record, name: "Other service" })],
    ["an unrelated provider-backed record", reply(201, { ...record, provider: { id: 8, slug: "other", name: "Other service" } })],
    ["an insufficient provider identity", reply(201, { ...record, provider: { id: 1, slug: "aster" } })],
    ["an unreadable body", unreadable(201)],
  ])("does not run the legacy form's callback for %s", async (_name, response) => {
    const writes = stubWrites();
    const onSuccess = vi.fn();
    render(<SubscriptionForm onSuccess={onSuccess} />);

    fireEvent.change(screen.getByPlaceholderText(/service name/i), { target: { value: "Aster" } });
    fireEvent.click(screen.getByRole("button", { name: "Add Subscription" }));
    await waitFor(() => expect(writes).toHaveLength(1));
    await writes[0].answer(response);

    expect(await screen.findByText(/did not confirm/)).toBeInTheDocument();
    expect(onSuccess).not.toHaveBeenCalled();
    expect(getPreferenceSnapshot()).toMatchObject({ revision: 0, uncertain: "other" });
    await expect(writeSubscription({ slug: "aster" }, async () => "sent")).rejects.toThrow(
      /unknown outcome/,
    );
  });

  it("does not run the legacy list's callback for a DELETE answered 200", async () => {
    const writes = stubWrites();
    const onDeleteSuccess = vi.fn();
    render(
      <SubscriptionList
        subscriptions={[{ id: 7, name: "Aster" }]}
        onDeleteSuccess={onDeleteSuccess}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: "Remove" }));
    await waitFor(() => expect(writes).toHaveLength(1));
    await writes[0].answer(reply(200));

    expect(await screen.findByText("Failed to remove subscription (200)")).toBeInTheDocument();
    expect(onDeleteSuccess).not.toHaveBeenCalled();
    expect(getPreferenceSnapshot()).toMatchObject({ revision: 0, uncertain: "other" });
  });

  it("does not run the legacy list's callback for a failed DELETE", async () => {
    const writes = stubWrites();
    const onDeleteSuccess = vi.fn();
    render(
      <SubscriptionList
        subscriptions={[{ id: 7, name: "Aster" }]}
        onDeleteSuccess={onDeleteSuccess}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: "Remove" }));
    await waitFor(() => expect(writes).toHaveLength(1));
    expect(writes[0].url).toBe("/api/subscriptions/7/");
    await writes[0].answer(reply(403, { detail: "Not allowed" }));

    expect(await screen.findByText("Not allowed")).toBeInTheDocument();
    expect(onDeleteSuccess).not.toHaveBeenCalled();
    expect(getPreferenceSnapshot().revision).toBe(0);
  });
});
