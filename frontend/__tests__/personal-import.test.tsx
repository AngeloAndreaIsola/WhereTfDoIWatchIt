import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import PersonalImport from "@/components/watchlist/PersonalImport";

const request = vi.fn();
const response = (data: object, ok = true) => ({ ok, json: async () => data });
const reply = (data: object) => request.mockResolvedValueOnce(response(data));
const body = (index: number) => JSON.parse(request.mock.calls[index][1].body);
const click = (name: string) => fireEvent.click(screen.getByRole("button", { name }));
const paste = (value: string) => {
  fireEvent.change(screen.getByLabelText("Paste titles"), { target: { value } });
  click("Preview list");
};
const row = (n: number) => ({ row: n, lines: [n], title: `Copper Sky ${n}`, year: null });
const preview = (rows = [row(1)]) => ({ rows, rejected: [], duplicate_count: 0 });
const candidate = (n: number) => ({ title: row(n).title, tmdb_id: n, content_type: "movie", year: 2005 });
const found = (n: number) => ({ row: n, status: "found", candidates: [candidate(n)] });

async function find(results: object[], limit_reached = false) {
  const rows = results.map((_, i) => row(i + 1));
  reply(preview(rows));
  reply({ results, limit_reached });
  paste(rows.map(r => r.title).join("\n"));
  fireEvent.click(await screen.findByText("Find these titles"));
  await screen.findByRole("radio", { name: /Copper Sky 1.*Movie/i });
}

beforeEach(() => {
  vi.stubGlobal("fetch", request);
  render(<PersonalImport />);
});

afterEach(() => {
  cleanup();
  sessionStorage.clear();
  request.mockReset();
  vi.unstubAllGlobals();
});

it("imports only ticked titles", async () => {
  await find([found(1), found(2)]);
  fireEvent.click(screen.getByLabelText("Include Copper Sky 2"));
  reply({ results: [{ row: 1, status: "already_there" }], undo_receipt: null });
  click("Add 1 title to watchlist");
  await screen.findByText("Already on your watchlist.");
  expect(request.mock.calls[2][0]).toBe("/api/importers/personal/confirm/");
  expect(body(2)).toEqual({ kind: "list", items: [{ row: 1, tmdb_id: 1, content_type: "movie" }] });
});

it("shows dates before import", async () => {
  const dates = ["2014-01-03", "2014-02-04"];
  const csv = `Title,Date\nCopper Sky 1,${dates[0]}\nCopper Sky 1,${dates[1]}\nCopper Sky 2,${dates[0]}`;
  fireEvent.change(screen.getByLabelText("Look for"), { target: { value: "movie" } });
  fireEvent.click(screen.getByLabelText("Viewing history"));
  expect(screen.getByText(/Title,Date/)).toBeInTheDocument();
  expect(screen.getByText(/whole series/)).toBeInTheDocument();
  reply({ ...preview(), rows: [{ ...row(1), lines: [1, 2], dates }, { ...row(2), lines: [3], dates: [dates[0]] }] });
  fireEvent.change(screen.getByLabelText(/Choose a CSV file/), {
    target: { files: [new File([csv], "history.csv")] },
  });
  await screen.findByText(/2014-01-03, 2014-02-04/);
  expect(request.mock.calls[0][1].body.get("kind")).toBe("history");
  const series = { ...candidate(2), content_type: "series" };
  reply({ results: [found(1), { ...found(2), candidates: [series] }], limit_reached: false });
  click("Find these titles");
  expect(await screen.findByLabelText("Include Copper Sky 2")).not.toBeChecked();
  expect(body(1)).toEqual({ content_type: "all", rows: [row(1), row(2)].map(r => ({
    title: r.title, year: null, row: r.row,
  })) });
  fireEvent.click(screen.getByLabelText("Include Copper Sky 2"));
  reply({ results: [{ row: 1, status: "added" }, { row: 2, status: "already_there" }], undo_receipt: "first" });
  click("Mark 2 titles as watched");
  await screen.findByText("Marked as watched.");
  expect(body(2)).toEqual({ kind: "history", items: [
    { row: 1, tmdb_id: 1, content_type: "movie", dates },
    { row: 2, tmdb_id: 2, content_type: "series", dates: [dates[0]] },
  ] });
  expect(JSON.stringify(sessionStorage)).not.toContain("2014");
});

it("requires a choice for unclear titles", async () => {
  await find([{ row: 1, status: "choose", candidates: [candidate(1), { ...candidate(1), content_type: "series" }] }]);
  expect(screen.getByLabelText("Include Copper Sky 1")).toBeDisabled();
  expect(screen.getByText("Add 0 titles to watchlist")).toBeDisabled();
  fireEvent.click(screen.getByRole("radio", { name: /TV series/ }));
  reply({ results: [{ row: 1, status: "added" }], undo_receipt: "first" });
  click("Add 1 title to watchlist");
  await screen.findByText("Added to your watchlist.");
  expect(body(2).items).toEqual([{ row: 1, tmdb_id: 1, content_type: "series" }]);
});

it("offers undo after import", async () => {
  await find([found(1)]);
  reply({ results: [{ row: 1, status: "added" }], undo_receipt: "first" });
  click("Add 1 title to watchlist");
  await screen.findByText("Undo this import");
  expect(JSON.stringify(sessionStorage)).not.toContain("Copper");
  cleanup();
  render(<PersonalImport />);
  reply({ removed_count: 1, kept_count: 0 });
  click("Undo last import");
  await screen.findByText("Removed 1. Left 0 unchanged.");
  expect(body(3)).toEqual({ undo_receipt: "first" });
});

it("keeps finished choices when the daily limit is reached", async () => {
  await find([found(1), { row: 2, status: "not_looked_up", reason: "limit_reached", candidates: [] }], true);
  expect(screen.getByRole("status")).toHaveTextContent("daily limit");
  expect(screen.getByText("Copy remaining titles")).toBeEnabled();
  expect(screen.getByText("Add 1 title to watchlist")).toBeEnabled();
  expect(request).toHaveBeenCalledTimes(2);
});

it("keeps the original line visible after a file preview", async () => {
  reply(preview());
  fireEvent.change(screen.getByLabelText(/choose a text file/), {
    target: { files: [new File(["1. Copper Sky 1"], "list.txt")] },
  });
  await screen.findByText("Line 1: 1. Copper Sky 1");
  expect(screen.getByLabelText("Title")).toHaveValue("Copper Sky 1");
  expect(request).toHaveBeenCalledTimes(1);
});

it("explains a refused file", async () => {
  request.mockResolvedValueOnce(response({ error: "invalid_utf8" }, false));
  fireEvent.change(screen.getByLabelText(/choose a text file/), {
    target: { files: [new File([new Uint8Array([255])], "list.txt")] },
  });
  await screen.findByText(/Save the file as UTF-8/);
  expect(screen.queryByText("Find these titles")).toBeNull();
});

it("a slow old answer never overwrites a newer one", async () => {
  let finish!: (data: unknown) => void;
  request.mockReturnValueOnce(new Promise(resolve => { finish = resolve; }));
  paste(row(1).title);
  reply(preview([row(2)]));
  paste(row(2).title);
  await screen.findByLabelText("Title");
  await act(async () => finish(response(preview())));
  expect(screen.getByLabelText("Title")).toHaveValue(row(2).title);
});

it("keeps earlier results after a group fails and undoes newest first after retry", async () => {
  const first = Array.from({ length: 10 }, (_, i) => i + 1);
  reply(preview([...first, 11].map(row)));
  reply({ results: first.map(found), limit_reached: false });
  reply({ results: [found(11)], limit_reached: false });
  paste([...first, 11].map(n => row(n).title).join("\n"));
  fireEvent.click(await screen.findByText("Find these titles"));
  const add = await screen.findByText("Add 11 titles to watchlist");
  expect(body(1).rows).toHaveLength(10);
  expect(body(2).rows).toHaveLength(1);
  reply({ results: first.map(row => ({ row, status: "added" })), undo_receipt: "first" });
  request.mockRejectedValueOnce(new Error("offline"));
  fireEvent.click(add);
  await screen.findByText(/Import stopped/);
  expect(screen.getAllByText("Added to your watchlist.")).toHaveLength(10);
  expect(JSON.stringify(sessionStorage)).toContain("first");
  reply({ results: [{ row: 11, status: "added" }], undo_receipt: "second" });
  click("Add 1 title to watchlist");
  await screen.findByText(/Import finished/);
  expect(body(5).items).toHaveLength(1);
  reply({ removed_count: 1, kept_count: 0 });
  reply({ removed_count: 10, kept_count: 0 });
  click("Undo this import");
  await screen.findByText("Removed 11. Left 0 unchanged.");
  expect([body(6), body(7)]).toEqual([{ undo_receipt: "second" }, { undo_receipt: "first" }]);
});
