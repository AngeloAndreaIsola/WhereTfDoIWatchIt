"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import AmbiguousMatchCard from "@/components/AmbiguousMatchCard";
import {
  confirmPersonalList, matchPersonalList, previewPersonalList, undoPersonalList,
  type ListMatch, type ListPreview, type ListResult, type ListType,
} from "@/lib/api";

type Row = ListPreview["rows"][number] & {
  match?: ListMatch;
  selected?: number;
  checked?: boolean;
  result?: ListResult["status"];
};

const button = "rounded-lg bg-blue-700 px-3 py-2 font-semibold text-white disabled:opacity-50";
const input = "block w-full rounded border border-gray-400 bg-white p-2 dark:bg-gray-900";
const receiptKey = "personal-list-undo";
const messages: Record<string, string> = {
  invalid_group: "Send between one and ten titles at a time.",
  no_results: "Try another spelling or year.",
  no_exact_title: "The titles differ. Check the suggestions.",
  exact_title_type_collision: "A film and series share this title.",
  multiple_exact_titles: "Several titles match.",
  exact_title_year_conflict: "The year differs.",
  result_year_missing: "The year is missing from the result.",
  added: "Added to your watchlist.",
  already_there: "Already on your watchlist.",
  failed: "Couldn’t add this title. Try again later.",
  invalid_request: "We couldn’t read the request. Please try again.",
  unsupported_kind: "Use a plain text list of titles.",
  file_required: "Paste a list or choose a text file first.",
  file_too_large: "Your list is too large. Split it into files of 256 KiB or less.",
  invalid_utf8: "Save the file as UTF-8 text or paste the titles here.",
  forbidden_character: "The list contains hidden characters. Paste plain text instead.",
  physical_line_limit_exceeded: "Use up to 2,000 lines at a time.",
  line_codepoint_limit_exceeded: "Shorten each line to 512 characters or fewer.",
  unsupported_structured_input: "Use plain text with one title per line.",
  blank_title: "Enter a title here.",
  title_too_long: "Shorten this title to 200 characters or fewer.",
  url_only_unsupported: "Replace the link with a title.",
  invalid_row: "Check the title and use a year from 1870 to 2100.",
  invalid_content_type: "Choose films, series or both.",
  invalid_tmdb_id: "Please search again and choose a title.",
  invalid_receipt: "This import can’t be undone here. Remove its entries manually.",
  receipt_expired: "The seven days for undo have passed. Remove entries manually.",
  invalid_header: "The first row must be Title,Date.",
  malformed_csv: "Check the quotation marks in your CSV file.",
  forbidden_char: "Remove hidden characters from the CSV file.",
  invalid_column_count: "Use two columns. Put titles containing commas in double quotes.",
  row_limit: "Use up to 25,000 history rows per file.",
  field_limit: "Use up to 4,096 characters per CSV field.",
  too_many_dates: "Split the file so each title has at most 400 different dates.",
  invalid_dates: "Use 1 to 400 dates per title in YYYY-MM-DD format.",
  blank_date: "Missing date. Use YYYY-MM-DD.",
  invalid_iso_date: "This calendar date doesn’t exist.",
  date_unresolved: "Unclear date. Use YYYY-MM-DD.",
  limit_reached: "The daily limit was reached. Try again tomorrow.",
  lookup_failed: "The title search stopped. Try again later.",
};

function problem(error: unknown) {
  return (error instanceof Error && messages[error.message]) || "Something went wrong. Check your connection and try again.";
}

function originalText(file: File) {
  return new Promise<string>((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result));
    reader.onerror = () => reject(reader.error);
    reader.readAsText(file);
  });
}

// Match the parser's logical record numbers even for quoted multiline titles.
function historyLines(text: string) {
  const records = [];
  let start = 0, quoted = false;
  for (let i = 0; i < text.length; i++) {
    if (text[i] === '"') quoted = !quoted;
    if (!quoted && (text[i] === "\n" || text[i] === "\r")) {
      records.push(text.slice(start, i));
      if (text[i] === "\r" && text[i + 1] === "\n") i++;
      start = i + 1;
    }
  }
  records.push(text.slice(start));
  return records.slice(1);
}

function ImportResults({ rows }: { rows: Row[] }) {
  const added = rows.filter(r => r.result === "added").length;
  const existing = rows.filter(r => r.result === "already_there").length;
  const failed = rows.filter(r => r.result === "failed" || r.result === "limit_reached").length;
  if (!added && !existing && !failed) return null;
  if (rows[0]?.dates) return <p>Added: {added}. Already recorded: {existing}. Couldn’t add: {failed}.</p>;
  return <p>Added: {added}. Already on your watchlist: {existing}. Couldn’t add: {failed}.</p>;
}

function ReviewRow({ item, original, update, search }: {
  item: Row; original: string; update: (changes: Partial<Row>) => void; search: () => void;
}) {
  const { match, row, result } = item;
  const edit = (changes: Partial<Row>) => update({ match: undefined, selected: undefined, checked: false, result: undefined, ...changes });
  return (
    <fieldset className="min-w-0 space-y-2 border-t border-gray-300 py-3 dark:border-gray-600"
      disabled={result === "added" || result === "already_there"}>
      <legend className="max-w-full">Line {item.lines.join(", ")}: {original}</legend>
      {item.dates && <p>Watch dates: {item.dates.join(", ")}</p>}
      <div className="flex flex-wrap items-end gap-2">
        <label className="min-w-0 flex-1 basis-36">Title
          <input autoComplete="off" className={input} value={item.title} onChange={e => edit({ title: e.target.value })} />
        </label>
        <label>Year
          <input type="number" min="1870" max="2100" className={`${input} max-w-24`}
            value={item.year ?? ""} onChange={e => edit({ year: e.target.value ? Number(e.target.value) : null })} />
        </label>
        <button className={button} onClick={search}>Find this title</button>
      </div>
      <p className="font-semibold">
        {match?.status === "found" ? "Found" : match?.status === "choose" ? "Choose one" :
          match?.status === "not_found" ? "Not found" : "Not looked up yet"}
        {match && messages[match.reason] && `. ${messages[match.reason]}`}
      </p>
      {match?.candidates.map((candidate, index) => (
        <div key={`${candidate.content_type}-${candidate.tmdb_id}`}>
          <AmbiguousMatchCard candidate={candidate} name={`personal-${row}`}
            selected={item.selected === index}
            onSelect={() => update({ selected: index, checked: !item.dates || candidate.content_type !== "series", result: undefined })} />
          {candidate.in_watchlist && <span>Already on your watchlist. </span>}
          {candidate.is_watched && <span>Already watched.</span>}
        </div>
      ))}
      {!!match?.candidates.length && (
        <label className="block">
          <input type="checkbox" disabled={item.selected === undefined} checked={!!item.checked}
            onChange={e => update({ checked: e.target.checked })} /> Include {item.title}
        </label>
      )}
      {result && <p className="font-semibold">{item.dates && result === "added" ? "Marked as watched." :
        item.dates && result === "already_there" ? "Dates already recorded." : messages[result]}</p>}
    </fieldset>
  );
}

export default function PersonalImport() {
  const [history, setHistory] = useState(false);
  const kind = history ? "history" : "list";
  const [text, setText] = useState("");
  const [type, setType] = useState<ListType>("all");
  const [preview, setPreview] = useState<ListPreview>();
  const [rows, setRows] = useState<Row[]>([]);
  const [status, setStatus] = useState("");
  const [busy, setBusy] = useState<"preview" | "match" | "save" | "undo">();
  const [receipts, setReceipts] = useState<string[][]>([]);
  const [storageFailed, setStorageFailed] = useState(false);
  const version = useRef(0);
  const currentImport = useRef(false);
  const writing = busy === "save" || busy === "undo";
  useEffect(() => {
    try {
      const saved = JSON.parse(sessionStorage.getItem(receiptKey) ?? "[]");
      if (Array.isArray(saved) && saved.every(group => Array.isArray(group) && group.length &&
        group.every(value => typeof value === "string"))) setReceipts(saved);
    } catch { setStorageFailed(true); }
    function invalidateRequests() { version.current += 1; }
    return invalidateRequests;
  }, []);

  function remember(next: string[][]) {
    setReceipts(next);
    try {
      sessionStorage.setItem(receiptKey, JSON.stringify(next));
    } catch { setStorageFailed(true); }
  }

  function reset() {
    version.current++;
    setRows([]);
    setPreview(undefined);
    setBusy(undefined);
    setStatus("");
    currentImport.current = false;
  }

  async function readList(file?: File) {
    reset();
    const id = version.current;
    const source = file ?? new File([text], "list.txt", { type: "text/plain" });
    if (source.size > (history ? 2048 : 256) * 1024) {
      return setStatus(history ? "Split your history into files of 2 MiB or less." : messages.file_too_large);
    }
    if (/\.zip$/i.test(source.name)) return setStatus(history ? messages.invalid_header : messages.unsupported_kind);
    setBusy("preview");
    setStatus("Reading your list…");
    try {
      const data = await previewPersonalList(source, kind);
      const original = file ? await originalText(file) : text;
      if (version.current !== id) return;
      setText(original);
      setPreview(data);
      setRows(data.rows);
      setStatus(`${data.rows.length} titles read. ${data.duplicate_count} repeats combined. ${data.rejected.length} lines skipped. Nothing looked up yet.`);
    } catch (error) {
      if (version.current === id) setStatus(problem(error));
    } finally {
      if (version.current === id) setBusy(undefined);
    }
  }
  const pending = rows.filter(item => !item.match || item.match.status === "not_looked_up");
  const choices = rows.flatMap(({ row, selected, checked, match, dates }) => {
    const candidate = selected !== undefined && match?.candidates[selected];
    return checked && candidate ? [{ row, tmdb_id: candidate.tmdb_id, content_type: candidate.content_type, dates }] : [];
  });

  async function search(targets: Row[]) {
    const id = ++version.current;
    setBusy("match");
    const batch = targets.slice(0, 200);
    try {
      for (let i = 0; i < batch.length; i += 10) {
        setStatus(`Looking up titles… ${i} of ${batch.length} done.`);
        const group = batch.slice(i, i + 10).map(({ row, title, year }) => ({ row, title, year }));
        const { results, limit_reached } = await matchPersonalList(group, history ? "all" : type);
        if (id !== version.current) return;
        setRows(old => old.map(item => {
          const match = results.find(m => m.row === item.row);
          if (!match) return item;
          const found = match.status === "found";
          const checked = found && !(history && match.candidates[0]?.content_type === "series");
          return { ...item, match, checked, selected: found ? 0 : undefined, result: undefined };
        }));
        if (limit_reached) return setStatus(messages.limit_reached);
        if (results.some(m => m.status === "not_looked_up")) return setStatus(messages.lookup_failed);
      }
      setStatus(`Checked ${batch.length}. Review your choices before adding titles.`);
    } catch (error) {
      if (id === version.current) setStatus(problem(error));
    } finally {
      if (id === version.current) setBusy(undefined);
    }
  }

  async function save() {
    const id = ++version.current;
    setBusy("save");
    const previous = currentImport.current ? receipts.slice(0, -1) : receipts;
    const group = currentImport.current ? [...receipts[receipts.length - 1]] : [];
    try {
      for (let i = 0; i < choices.length; i += 10) {
        setStatus(`Adding titles… ${i} of ${choices.length} checked.`);
        const { results, undo_receipt } = await confirmPersonalList(choices.slice(i, i + 10), kind);
        if (undo_receipt) {
          group.push(undo_receipt);
          remember([...previous, [...group]]);
          currentImport.current = true;
        }
        if (id !== version.current) return;
        setRows(old => old.map(item => {
          const result = results.find(r => r.row === item.row)?.status;
          return result ? { ...item, result, checked: result === "failed" || result === "limit_reached" } : item;
        }));
        if (results.some(r => r.status === "limit_reached")) return setStatus(messages.limit_reached);
      }
      setStatus("Import finished. Check the results below.");
    } catch (error) {
      setStatus(`Import stopped. ${problem(error)} Check your ${history ? "watched titles" : "watchlist"} before retrying.`);
    } finally { setBusy(undefined); }
  }

  async function undo() {
    version.current++;
    setBusy("undo");
    const previous = receipts.slice(0, -1);
    const remaining = [...receipts[receipts.length - 1]];
    let removed = 0, kept = 0;
    setStatus("Undoing import…");
    try {
      while (remaining.length) {
        const result = await undoPersonalList(remaining[remaining.length - 1]);
        removed += result.removed_count;
        kept += result.kept_count;
        remaining.pop();
        remember(remaining.length ? [...previous, [...remaining]] : previous);
      }
      if (currentImport.current) reset();
      setStatus(`Removed ${removed}. Left ${kept} unchanged.`);
    } catch (error) {
      if (error instanceof Error && ["invalid_receipt", "receipt_expired"].includes(error.message)) {
        remaining.pop();
        remember(remaining.length ? [...previous, remaining] : previous);
        if (!remaining.length) currentImport.current = false;
      }
      setStatus(`Undo stopped. Removed ${removed}. Left ${kept} unchanged. ${problem(error)}`);
    } finally { setBusy(undefined); }
  }

  async function copyPending() {
    const id = version.current;
    try {
      const remaining = pending.flatMap(({ title, year, dates }) => {
        const name = year === null ? title : `${title} (${year})`;
        return dates ? dates.map(day => `"${name.replaceAll('"', '""')}",${day}`) : [name];
      });
      if (history) remaining.unshift("Title,Date");
      await navigator.clipboard.writeText(remaining.join("\n"));
      if (id === version.current) setStatus("Remaining titles copied.");
    } catch {
      if (id === version.current) setStatus("Copying was blocked. Select and copy the lines by hand.");
    }
  }

  const lines = useMemo(() => history ? historyLines(text) : text.split(/\r?\n/), [history, text]);
  const count = `${choices.length} ${choices.length === 1 ? "title" : "titles"}`;
  return (
    <section className="min-w-0 space-y-3 rounded-xl border border-gray-200 bg-white p-4 text-sm text-gray-900 [overflow-wrap:anywhere] dark:border-gray-700 dark:bg-gray-800 dark:text-gray-100">
      <h3 className="text-lg font-semibold">Paste a list or add a file</h3>
      <fieldset disabled={writing} className="min-w-0 space-y-3">
        <label><input type="checkbox" checked={history} onChange={e => {
          reset(); setText(""); setHistory(e.target.checked);
        }} /> Viewing history</label>
        {history ? <>
          <p>Use a UTF-8 CSV with the header Title,Date and dates in YYYY-MM-DD format. Rows without a clear date are skipped. Your watchlist stays unchanged.</p>
          <p>Series start unticked. Watching one episode doesn’t mean you watched the whole series. Tick a series only to mark it all as watched.</p>
        </> : <>
          <p>One title per line, with an optional year in brackets: Copper Sky (2004). Only titles you choose go on your watchlist.</p>
          <label className="block">Paste titles
            <textarea className={input} rows={4} autoComplete="off" value={text}
              onChange={e => { reset(); setText(e.target.value); }} />
          </label>
        </>}
        <label className="block">{history ? "Choose a CSV file (up to 2 MiB)" : "Or choose a text file (up to 256 KiB)"}
          <input type="file" accept={history ? ".csv,text/csv" : ".txt,text/plain"} className="block w-full py-2"
            onChange={e => {
              const file = e.target.files?.[0];
              e.target.value = "";
              if (file) { setText(""); void readList(file); }
            }} />
        </label>
        {!history && <>
          <label className="block">Look for
            <select className={input} value={type} onChange={e => {
              reset(); setType(e.target.value as ListType);
            }}>
              <option value="all">Films and series</option>
              <option value="movie">Films</option>
              <option value="series">Series</option>
            </select>
          </label>
          <button className={button} disabled={!text.trim()} onClick={() => readList()}>Preview list</button>
        </>}
      </fieldset>
      <div role="status">
        {status}
        <ImportResults rows={rows} />
      </div>
      {busy === "match" && (
        <button className={button} onClick={() => {
          version.current++;
          setBusy(undefined);
          setStatus("Search stopped. Finished results are ready to review.");
        }}>Stop searching</button>
      )}
      {storageFailed && <p>Undo may be lost if you reload this page.</p>}
      {!!receipts.length && (
        <div className="space-y-2">
          <p>Undo is available for seven days in this tab. Closing the tab loses it.</p>
          <button className={button} disabled={!!busy} onClick={undo}>
            {currentImport.current ? "Undo this import" : "Undo last import"}
          </button>
        </div>
      )}
      {preview?.rejected.map(({ line, reason }) => (
        <p key={line}>Line {line}: {lines[line - 1]} — {messages[reason]}</p>
      ))}
      {!!rows.length && (
        <fieldset className="min-w-0 space-y-3" disabled={!!busy}>
          {!!pending.length && (
            <div className="space-y-2">
              <p>TMDb sees the titles you look up. {pending.length} remaining, up to 200 per search.</p>
              <div className="flex flex-wrap gap-2">
                <button className={button} onClick={() => search(pending)}>Find these titles</button>
                <button className={button} onClick={copyPending}>Copy remaining titles</button>
              </div>
            </div>
          )}
          <div className="max-h-[65vh] space-y-3 overflow-y-auto p-1">
            {rows.map(item => (
              <ReviewRow key={item.row} item={item} original={lines[item.lines[0] - 1]}
                search={() => search([item])}
                update={changes => setRows(old => old.map(r => r.row === item.row ? { ...r, ...changes } : r))} />
            ))}
          </div>
          <button className={button} disabled={!choices.length} onClick={save}>
            {history ? `Mark ${count} as watched` : `Add ${count} to watchlist`}
          </button>
        </fieldset>
      )}
    </section>
  );
}
