import { useEffect, useMemo, useRef, useState } from "react";
import type { FormEvent } from "react";
import {
  ArrowDownToLine, ArrowUpRight, BadgeCheck, Camera, Check, ChevronDown, CircleAlert, Cpu,
  Eye, FileImage, Flame, Gauge, Info, MapPin, Mic, Paperclip, Pencil, Plus, Search,
  Sparkles, Square, Trash2, Upload, X,
} from "lucide-react";
import { api, ApiError, type AiTrace, type Expense, type ExpenseCategory, type ExpenseInput, type ExpensePatch, type MissingDetail, type Summary, type TaxSettings, type Trip, type Usage } from "./lib/api";
import { startRecording, type VoiceRecorder } from "./lib/voice";

const money = (value: number) => new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" }).format(value);
const today = new Date(Date.now() - new Date().getTimezoneOffset() * 60_000).toISOString().slice(0, 10);
const usd = (value: number) => value < 1 ? `$${value.toFixed(4)}` : money(value);
const traceLine = (trace: AiTrace) =>
  `${trace.model} · ${(trace.input_tokens + trace.output_tokens).toLocaleString()} tokens (${trace.reasoning_tokens.toLocaleString()} reasoning) · ${usd(trace.cost_usd)} · ${(trace.latency_ms / 1000).toFixed(1)}s`;
const UPLOAD_CONCURRENCY = 4;
const categoryLabels: Record<ExpenseCategory, string> = {
  meals: "Business meals", entertainment: "Entertainment", travel: "Travel", lodging: "Lodging",
  software: "Software", office: "Office", professional_services: "Professional services",
  advertising: "Advertising", utilities: "Utilities", vehicle: "Vehicle", other: "Other", personal: "Personal",
};
const categories = Object.keys(categoryLabels) as ExpenseCategory[];
const defaultSettings: TaxSettings = { federal_bracket: 22, self_employed: true, state_rate: 0 };
const emptySummary: Summary = {
  gross_expenses: 0, expense_deductible: 0, mileage_deduction: 0, deductible_total: 0,
  effective_rate: 0, estimated_tax_savings: 0, federal_savings: 0, state_savings: 0,
  self_employment_savings: 0, needs_attention: 0, receipt_count: 0, by_category: {}, years: [], warnings: [],
};

const demoExpenses: Expense[] = [
  { id: "sample-1", merchant: "Blue Ribbon Sushi", date: "2026-10-14", subtotal: 150, tax: 12.13, tip: null, total: 162.13, category: "meals", deductible_percent: 50, deductible_amount: 81.07, irc_rule: "§274(n)(1)", rule_label: "Business meals · 50%", rationale: "Business meals are generally limited to 50% under IRC §274(n)(1). Add the tip and business purpose to substantiate this receipt.", work: ["Lines: $150.00 subtotal + $0.00 surcharges + $12.13 tax + tip not marked = $162.13", "No printed total was extracted; using the itemized amount.", "Business meals · 50% under IRC §274(n)(1).", "Deductible = $162.13 × 50% = $81.07."], missing: [{ field: "tip", question: "Was a tip included on the receipt?" }, { field: "business_purpose", question: "What was the business purpose of this meal?" }, { field: "attendees", question: "Who attended this business meal?" }], business_purpose: "", attendees: [], tax_year: 2026, surcharges: [], printed_total: null, total_confirmed: false, source_name: null, source_kind: null, receipt_file_id: null, receipt_mime: null, file_hash: null, sample: true, possible_duplicate_of: null, created_at: "" },
  { id: "sample-2", merchant: "Figma, Inc.", date: "2026-09-02", subtotal: 180, tax: 0, tip: 0, total: 180, category: "software", deductible_percent: 100, deductible_amount: 180, irc_rule: "§162(a)", rule_label: "Software · 100%", rationale: "Ordinary and necessary software expense under IRC §162(a).", work: ["$180.00 subtotal + $0.00 tax = $180.00", "Software is an ordinary and necessary expense under IRC §162(a).", "Deductible = $180.00 × 100% = $180.00."], missing: [], business_purpose: "Product design subscription", attendees: [], tax_year: 2026, surcharges: [], printed_total: 180, total_confirmed: false, source_name: null, source_kind: null, receipt_file_id: null, receipt_mime: null, file_hash: null, sample: true, possible_duplicate_of: null, created_at: "" },
  { id: "sample-3", merchant: "Delta Air Lines", date: "2026-08-21", subtotal: 410, tax: 34, tip: 0, total: 444, category: "travel", deductible_percent: 100, deductible_amount: 444, irc_rule: "§162(a)(2)", rule_label: "Business travel · 100%", rationale: "Business airfare away from your tax home under IRC §162(a)(2).", work: ["$410.00 airfare + $34.00 tax = $444.00", "Business travel is deductible under IRC §162(a)(2).", "Deductible = $444.00 × 100% = $444.00."], missing: [], business_purpose: "Client site visit", attendees: [], tax_year: 2026, surcharges: [], printed_total: 444, total_confirmed: false, source_name: null, source_kind: null, receipt_file_id: null, receipt_mime: null, file_hash: null, sample: true, possible_duplicate_of: null, created_at: "" },
  { id: "sample-4", merchant: "Ritual Coffee", date: "2026-07-30", subtotal: 13.5, tax: 1.11, tip: 1, total: 15.61, category: "meals", deductible_percent: 50, deductible_amount: 7.81, irc_rule: "§274(n)(1)", rule_label: "Business meals · 50%", rationale: "Business meals are subject to the 50% limit under IRC §274(n)(1).", work: ["$13.50 subtotal + $1.11 tax + $1.00 tip = $15.61", "Business meals are limited to 50% under IRC §274(n)(1).", "Deductible = $15.61 × 50% = $7.81."], missing: [], business_purpose: "Quarterly planning with the product team", attendees: ["Morgan Lee"], tax_year: 2026, surcharges: [], printed_total: 15.61, total_confirmed: false, source_name: null, source_kind: null, receipt_file_id: null, receipt_mime: null, file_hash: null, sample: true, possible_duplicate_of: null, created_at: "" },
];

const editableFields = (expense: Expense): ExpenseInput => ({
  merchant: expense.merchant, date: expense.date, subtotal: expense.subtotal, tax: expense.tax,
  tip: expense.tip, category: expense.category, deductible_percent: expense.deductible_percent,
  rationale: expense.rationale, business_purpose: expense.business_purpose,
  attendees: expense.attendees, surcharges: expense.surcharges, printed_total: expense.printed_total,
});

function calculateLocalTotal(expense: Expense): number {
  const lines = expense.subtotal + expense.tax + expense.surcharges.reduce((sum, item) => sum + item.amount, 0);
  const calculated = lines + (expense.tip ?? 0);
  if (expense.total_confirmed && expense.printed_total !== null) return expense.printed_total;
  if (expense.printed_total === null) return calculated;
  if (Math.abs(expense.printed_total - calculated) <= 0.02) return expense.printed_total;
  if (expense.tip !== null && Math.abs(expense.printed_total - lines) <= 0.02) return expense.printed_total + expense.tip;
  return expense.printed_total;
}

function calculateMissing(expense: Expense): MissingDetail[] {
  return [
    ...(expense.category === "meals" && expense.tip === null ? [{ field: "tip", question: "Was a tip included on the receipt?" }] : []),
    ...(expense.category === "meals" && !expense.business_purpose.trim() ? [{ field: "business_purpose", question: "What was the business purpose of this meal?" }] : []),
    ...(expense.category === "meals" && !expense.attendees.length ? [{ field: "attendees", question: "Who attended this business meal?" }] : []),
    ...(expense.possible_duplicate_of ? [{ field: "possible_duplicate", question: "This may be a separate visit. Keep it or remove the duplicate." }] : []),
  ];
}

function rateForDate(date: string): { rate: number; note: string; warning: boolean } {
  const periods = [
    ["2024-01-01", "2024-12-31", 0.67, "2024 IRS standard mileage rate"],
    ["2025-01-01", "2025-12-31", 0.7, "2025 IRS standard mileage rate"],
    ["2026-01-01", "2026-06-30", 0.725, "2026 IRS rate, Jan–Jun"],
    ["2026-07-01", "2026-12-31", 0.76, "2026 IRS rate, Jul–Dec"],
  ] as const;
  const exact = periods.find(([start, end]) => date >= start && date <= end);
  if (exact) return { rate: exact[2], note: exact[3], warning: false };
  const nearest = date < "2024-01-01" ? periods[0] : periods[3];
  return { rate: nearest[2], note: `${nearest[3]} · nearest published rate; verify this trip date`, warning: true };
}

function App() {
  const [expenses, setExpenses] = useState<Expense[]>(demoExpenses);
  const [trips, setTrips] = useState<Trip[]>([]);
  const [summary, setSummary] = useState<Summary>(emptySummary);
  const [settings, setSettings] = useState<TaxSettings>(defaultSettings);
  const [apiConnected, setApiConnected] = useState(false);
  const [activeYear, setActiveYear] = useState("all");
  const [search, setSearch] = useState("");
  const [category, setCategory] = useState("all");
  const [needsAttention, setNeedsAttention] = useState(false);
  const [sortBy, setSortBy] = useState<"date" | "amount" | "deductible">("date");
  const [expanded, setExpanded] = useState<string | null>(null);
  const [editing, setEditing] = useState<Expense | null>(null);
  const [inlineId, setInlineId] = useState<string | null>(null);
  const [viewingReceipt, setViewingReceipt] = useState<Expense | null>(null);
  const [attachTarget, setAttachTarget] = useState<string | null>(null);
  const [toast, setToast] = useState("");
  const [taxSettings, setTaxSettings] = useState(false);
  const [isExtracting, setIsExtracting] = useState(false);
  const [queue, setQueue] = useState<{ total: number; done: number; failed: number; duplicates: number } | null>(null);
  const [usage, setUsage] = useState<Usage | null>(null);
  const [tripDate, setTripDate] = useState(today);
  const [tripMiles, setTripMiles] = useState("");
  const [tripPurpose, setTripPurpose] = useState("");
  const [tripOrigin, setTripOrigin] = useState("");
  const [tripDestination, setTripDestination] = useState("");
  const fileInput = useRef<HTMLInputElement>(null);
  const attachmentInput = useRef<HTMLInputElement>(null);
  const selectedRate = rateForDate(tripDate);

  const refresh = async () => {
    try {
      const [items, totals, tripsForYear, taxSettingsResult, rates] = await Promise.all([
        api.getExpenses(activeYear),
        api.summary(activeYear),
        api.getTrips(activeYear),
        api.getTaxSettings(),
        api.getRates(),
      ]);
      setExpenses(items);
      setSummary(totals);
      setTrips(tripsForYear);
      setSettings(taxSettingsResult);
      setTripDate((current) => current === today ? rates.today : current);
      setApiConnected(true);
      api.usage().then(setUsage).catch(() => setUsage(null));
    } catch {
      setApiConnected(false);
    }
  };

  useEffect(() => { void refresh(); }, [activeYear]);
  useEffect(() => {
    if (!toast) return;
    const timer = window.setTimeout(() => setToast(""), 4200);
    return () => window.clearTimeout(timer);
  }, [toast]);

  const rows = useMemo(() => expenses
    .filter((item) => activeYear === "all" || item.tax_year === Number(activeYear))
    .filter((item) => !needsAttention || item.missing.length > 0)
    .filter((item) => category === "all" || item.category === category)
    .filter((item) => item.merchant.toLowerCase().includes(search.toLowerCase()))
    .sort((a, b) => sortBy === "amount" ? b.total - a.total : sortBy === "deductible" ? b.deductible_amount - a.deductible_amount : b.date.localeCompare(a.date)),
  [expenses, activeYear, needsAttention, category, search, sortBy]);

  const localSummary = useMemo(() => {
    const entries = expenses.filter((item) => activeYear === "all" || item.tax_year === Number(activeYear));
    const yearTrips = trips.filter((trip) => activeYear === "all" || trip.tax_year === Number(activeYear));
    const gross = entries.reduce((sum, item) => sum + item.total, 0);
    const expenseDeductible = entries.reduce((sum, item) => sum + item.deductible_amount, 0);
    const mileageDeduction = yearTrips.reduce((sum, trip) => sum + trip.deduction, 0);
    const deductibleTotal = expenseDeductible + mileageDeduction;
    const byCategory = entries.reduce<Summary["by_category"]>((all, item) => {
      const current = all[item.category] ?? { count: 0, total: 0, deductible: 0 };
      all[item.category] = { count: current.count + 1, total: current.total + item.total, deductible: current.deductible + item.deductible_amount };
      return all;
    }, {});
    const federal = deductibleTotal * settings.federal_bracket / 100;
    const state = deductibleTotal * settings.state_rate / 100;
    const selfEmployment = settings.self_employed ? deductibleTotal * 0.9235 * 0.153 : 0;
    const warnings = yearTrips.length && entries.some((item) => item.category === "vehicle")
      ? ["Mileage trips and vehicle expenses coexist; check for overlapping deductions."]
      : [];
    return {
      ...emptySummary,
      gross_expenses: gross,
      expense_deductible: expenseDeductible,
      mileage_deduction: mileageDeduction,
      deductible_total: deductibleTotal,
      effective_rate: gross ? Math.round(expenseDeductible / gross * 1000) / 10 : 0,
      estimated_tax_savings: Math.round((federal + state + selfEmployment) * 100) / 100,
      federal_savings: federal,
      state_savings: state,
      self_employment_savings: selfEmployment,
      needs_attention: entries.filter((item) => item.missing.length > 0).length,
      receipt_count: entries.length,
      by_category: byCategory,
      years: [...new Set([...expenses.map((item) => item.tax_year), ...trips.map((trip) => trip.tax_year)])].sort((a, b) => b - a),
      warnings,
    };
  }, [expenses, trips, activeYear, settings]);
  const shownSummary = apiConnected ? summary : localSummary;

  const showError = (error: unknown) => setToast(error instanceof Error ? error.message : "Something went wrong. Please try again.");
  const persistPatch = async (item: Expense, patch: ExpensePatch, message: string) => {
    const local = {
      ...item,
      ...patch,
      ...(patch.total !== undefined ? { printed_total: patch.total, total_confirmed: true } : {}),
    };
    local.total = calculateLocalTotal(local);
    local.deductible_amount = Math.round(local.total * local.deductible_percent) / 100;
    local.missing = calculateMissing(local);
    setExpenses((current) => current.map((entry) => entry.id === item.id ? local : entry));
    setInlineId(null);
    setEditing(null);
    if (!apiConnected) {
      setToast(`${message} · local preview only; start the API to save permanently`);
      return;
    }
    try {
      const saved = await api.patchExpense(item.id, patch);
      setExpenses((current) => current.map((entry) => entry.id === item.id ? saved : entry));
      await refresh();
      setToast(message);
    } catch (error) {
      showError(error);
    }
  };

  const addSample = async (sample: Expense) => {
    const input = editableFields(sample);
    input.date = today;
    if (apiConnected) {
      try {
        const saved = await api.createExpense(input);
        setExpenses((current) => [saved, ...current]);
        await refresh();
        setToast(`${saved.merchant} added to your ledger`);
        return;
      } catch (error) {
        showError(error);
        return;
      }
    }
    const local = { ...sample, id: crypto.randomUUID(), date: today, tax_year: Number(today.slice(0, 4)) };
    setExpenses((current) => [local, ...current]);
    setToast(`${local.merchant} added · local preview only`);
  };

  const uploadReceipts = async (list?: FileList | File[] | null) => {
    const files = [...(list ?? [])];
    if (!files.length) return;
    if (fileInput.current) fileInput.current.value = "";
    setIsExtracting(true);
    const progress = { total: files.length, done: 0, failed: 0, duplicates: 0 };
    setQueue({ ...progress });
    let lastSaved: Expense | null = null;
    let lastError: unknown = null;
    let next = 0;
    const worker = async () => {
      while (next < files.length) {
        const file = files[next++];
        try {
          const saved = await api.extract(file);
          lastSaved = saved;
          setExpenses((current) => [saved, ...current]);
        } catch (error) {
          if (error instanceof ApiError && error.status === 409) progress.duplicates += 1;
          else { progress.failed += 1; lastError = error; }
        }
        progress.done += 1;
        setQueue({ ...progress });
      }
    };
    await Promise.all(Array.from({ length: Math.min(UPLOAD_CONCURRENCY, files.length) }, worker));
    await refresh();
    setIsExtracting(false);
    setQueue(null);
    const saved = progress.done - progress.failed - progress.duplicates;
    const single = files.length === 1;
    if (single && progress.duplicates) setToast("Already in your ledger — this exact receipt was not added again.");
    else if (single && lastError) showError(lastError);
    else if (single && lastSaved) setToast(`${(lastSaved as Expense).merchant} saved directly to your ledger`);
    else setToast(`${saved} of ${files.length} receipts read by Muse Ember${progress.duplicates ? ` · ${progress.duplicates} duplicate${progress.duplicates > 1 ? "s" : ""} skipped` : ""}${progress.failed ? ` · ${progress.failed} failed` : ""}`);
  };

  const applyVoiceNote = (saved: Expense) => {
    setExpenses((current) => current.map((entry) => entry.id === saved.id ? saved : entry));
    setInlineId(null);
    setExpanded(saved.id);
    void refresh();
    const note = saved.voice_notes?.[saved.voice_notes.length - 1];
    setToast(note?.applied.length ? `Heard you · updated ${note.applied.map((field) => field.replaceAll("_", " ")).join(", ")}` : "Voice memo saved · nothing new to apply");
  };

  const attachReceipt = async (file?: File) => {
    if (!file || !attachTarget) return;
    try {
      const saved = await api.attachReceipt(attachTarget, file);
      setExpenses((current) => current.map((item) => item.id === saved.id ? saved : item));
      setToast("Original receipt attached");
    } catch (error) {
      showError(error);
    } finally {
      setAttachTarget(null);
      if (attachmentInput.current) attachmentInput.current.value = "";
    }
  };

  const addTrip = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const miles = Number(tripMiles);
    if (!miles || !tripPurpose.trim()) return;
    const payload = {
      date: tripDate, miles, purpose: tripPurpose.trim(),
      from_place: tripOrigin.trim(), to_place: tripDestination.trim(),
    };
    try {
      const saved = await api.addTrip(payload);
      setTrips((current) => [saved, ...current]);
      await refresh();
      setToast(`Mileage added at ${money(saved.rate)}/mile (${money(saved.deduction)} deduction)`);
    } catch (error) {
      if (!(error instanceof TypeError)) {
        showError(error);
        return;
      }
      const rate = rateForDate(tripDate);
      const local: Trip = {
        id: crypto.randomUUID(), ...payload, rate: rate.rate, rate_note: rate.note,
        rate_warning: rate.warning, deduction: Math.round(miles * rate.rate * 100) / 100,
        tax_year: Number(tripDate.slice(0, 4)), created_at: new Date().toISOString(),
      };
      setTrips((current) => [local, ...current]);
      setToast(`Mileage logged at ${money(rate.rate)}/mile · local preview only`);
    }
    setTripMiles("");
    setTripPurpose("");
    setTripOrigin("");
    setTripDestination("");
  };

  const saveTaxSettings = async () => {
    try {
      const saved = await api.saveTaxSettings(settings);
      setSettings(saved);
      await refresh();
      setToast("Tax estimate settings saved");
    } catch (error) {
      if (!(error instanceof TypeError)) {
        showError(error);
        return;
      }
      setToast("Estimate updated · local preview only; start the API to save permanently");
    }
    setTaxSettings(false);
  };

  const deleteExpense = async (item: Expense, confirm = true) => {
    if (confirm && !window.confirm(`Remove ${item.merchant} from your ledger?`)) return;
    if (apiConnected) {
      try {
        await api.deleteExpense(item.id);
        await refresh();
      } catch (error) {
        showError(error);
        return;
      }
    } else {
      setExpenses((current) => current.filter((entry) => entry.id !== item.id));
    }
    setToast(`${item.merchant} removed from your ledger`);
  };

  const saveEdited = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!editing) return;
    const form = new FormData(event.currentTarget);
    const attendees = String(form.get("attendees") || "").split(",").map((person) => person.trim()).filter(Boolean);
    const surcharges = String(form.get("surcharges") || "")
      .split("\n")
      .map((line) => {
        const separator = line.lastIndexOf(",");
        return separator < 0 ? null : { label: line.slice(0, separator).trim(), amount: Number(line.slice(separator + 1)) };
      })
      .filter((item): item is { label: string; amount: number } => !!item && !!item.label && Number.isFinite(item.amount) && item.amount >= 0);
    const patch: ExpensePatch = {
      merchant: String(form.get("merchant") || "").trim(),
      date: String(form.get("date") || today),
      category: String(form.get("category") || "other") as ExpenseCategory,
      subtotal: Number(form.get("subtotal") || 0),
      tax: Number(form.get("tax") || 0),
      tip: form.get("tip") === "" ? null : Number(form.get("tip")),
      deductible_percent: Number(form.get("deductible_percent") || 0),
      total: Number(form.get("total") || 0),
      business_purpose: String(form.get("business_purpose") || ""),
      attendees,
      rationale: String(form.get("rationale") || ""),
      surcharges,
    };
    await persistPatch(editing, patch, "Expense updated");
  };

  const yearOptions = [...new Set([...shownSummary.years, Number(today.slice(0, 4))])].sort((a, b) => b - a);
  const exportQuery = activeYear === "all" ? "" : `?year=${activeYear}`;

  return (
    <div className="app-shell">
      <header className="topbar" data-testid="app-header">
        <div className="brand">
          <div className="brand-mark"><Flame size={25} strokeWidth={1.8} /></div>
          <div><p className="brand-name">Ember Ledger</p><p className="brand-caption">READ BY MUSE EMBER · USD</p></div>
        </div>
        <div className="header-right">
          <span className="tax-season"><span className="live-dot" /> TAX YEAR {today.slice(0, 4)} ACTIVE</span>
          <span className="receipt-count"><FileImage size={15} /> {expenses.length} receipts</span>
          {usage && <span className="receipt-count spend-chip" title={`${usage.calls} Muse Ember calls · ${(usage.input_tokens + usage.output_tokens).toLocaleString()} tokens · budget ${money(usage.budget_usd)}`} data-testid="muse-spend"><Cpu size={15} /> {usage.calls} Muse calls · {usd(usage.spent_usd)}</span>}
          <button className="header-upload" onClick={() => fileInput.current?.click()}><Plus size={16} /> Add receipt</button>
        </div>
      </header>

      <main className="main-content">
        <section className="intro">
          <div>
            <p className="eyebrow"><Sparkles size={13} /> YOUR BUSINESS, BEAUTIFULLY ACCOUNTED FOR</p>
            <h1>Snap it. We’ll do the tax math.</h1>
            <p className="intro-copy">Muse Ember reads the merchant, date, subtotal, tax, tip and category, applies the IRS rule, shows its work, and asks only for what’s missing.</p>
          </div>
          <div className="intro-stamp"><span>IRC §274</span><span>COMPLIANCE ENGINE</span><BadgeCheck size={18} /></div>
        </section>

        <section className="workspace-grid">
          <div className="intake-column">
            <div className={`dropzone ${isExtracting ? "is-scanning" : ""}`}
              onDragOver={(event) => event.preventDefault()}
              onDrop={(event) => { event.preventDefault(); void uploadReceipts(event.dataTransfer.files); }}
              onClick={() => fileInput.current?.click()}
              role="button" tabIndex={0} data-testid="receipt-dropzone"
              onKeyDown={(event) => { if (event.key === "Enter" || event.key === " ") fileInput.current?.click(); }}>
              <div className="drop-icon">{isExtracting ? <Sparkles size={22} /> : <Upload size={23} />}</div>
              <div className="drop-copy">
                <h2>{isExtracting ? (queue && queue.total > 1 ? `Muse Ember is reading ${queue.done} of ${queue.total}…` : "Muse Ember is reading your receipt…") : "Drop receipts or PDF invoices"}</h2>
                <p>{isExtracting ? "Extracting line items and applying the right tax rule" : "JPG, PNG, HEIC or PDF · drop a whole stack · saved straight to the ledger"}</p>
                {queue && queue.total > 1 && <div className="queue-track" aria-label="Batch progress"><span style={{ width: `${queue.done / queue.total * 100}%` }} /></div>}
              </div>
              <ArrowUpRight className="drop-arrow" size={18} />
            </div>
            <input ref={fileInput} data-testid="receipt-input" className="visually-hidden" type="file" multiple accept=".jpg,.jpeg,.png,.heic,.webp,.pdf,image/*,application/pdf" onChange={(event) => void uploadReceipts(event.target.files)} />
            <input ref={attachmentInput} className="visually-hidden" type="file" accept=".jpg,.jpeg,.png,.heic,.webp,.pdf,image/*,application/pdf" onChange={(event) => void attachReceipt(event.target.files?.[0])} />
            <div className="intake-actions">
              <button className="button button-primary" onClick={() => fileInput.current?.click()}><Camera size={17} /> Snap receipt</button>
              <button className="button button-outline" onClick={() => fileInput.current?.click()}><FileImage size={17} /> Choose file</button>
            </div>
            <div className="sample-area">
              <div className="sample-heading"><span>TRY A SAMPLE RECEIPT</span><span>ONE CLICK TO LEDGER</span></div>
              <div className="sample-buttons">
                {[
                  ["Blue Ribbon Sushi", "Meal · 50%"],
                  ["Figma, Inc.", "Software · 100%"],
                  ["Delta Air Lines", "Travel · 100%"],
                ].map(([label, hint]) => (
                  <button className="sample-chip" key={label} onClick={() => {
                    const match = demoExpenses.find((item) => item.merchant === label);
                    if (match) void addSample(match);
                  }}><Plus size={13} /><span>{label}</span><small>{hint}</small></button>
                ))}
              </div>
            </div>
            <form className="mileage-card" onSubmit={(event) => void addTrip(event)}>
              <div className="mileage-heading">
                <div className="mileage-icon"><MapPin size={17} /></div>
                <div><h3>Business mileage</h3><p>IRS standard rate by trip date, added to your running total.</p></div>
                <span className="rate-pill">{money(selectedRate.rate)}/mi</span>
              </div>
              {selectedRate.warning && <p className="rate-warning">{selectedRate.note}</p>}
              <div className="mileage-fields">
                <label>Date<input aria-label="Mileage date" type="date" value={tripDate} onChange={(event) => setTripDate(event.target.value)} /></label>
                <label>Miles<input aria-label="Miles" type="number" min="0.1" step="0.1" placeholder="0.0" value={tripMiles} onChange={(event) => setTripMiles(event.target.value)} required /></label>
                <label className="field-wide">Business purpose<input aria-label="Business purpose" placeholder="e.g. Site visit with client Acme" value={tripPurpose} onChange={(event) => setTripPurpose(event.target.value)} required /></label>
                <input aria-label="From" placeholder="From (optional)" value={tripOrigin} onChange={(event) => setTripOrigin(event.target.value)} />
                <input aria-label="To" placeholder="To (optional)" value={tripDestination} onChange={(event) => setTripDestination(event.target.value)} />
              </div>
              <div className="mileage-footer"><span>{selectedRate.note}</span><button type="submit" className="button button-small"><Plus size={15} /> Log trip</button></div>
              {trips.length > 0 && <div className="trip-list">{trips.map((trip) => (
                <div className="trip-row" key={trip.id}><div><strong>{trip.date}</strong><span>{trip.purpose}</span><small>{trip.from_place && trip.to_place ? `${trip.from_place} → ${trip.to_place} · ` : ""}{trip.miles} mi × {money(trip.rate)}</small></div><b>{money(trip.deduction)}</b><button type="button" className="icon-button delete-button" aria-label={`Delete mileage trip ${trip.date}`} onClick={async () => {
                  if (apiConnected) {
                    try { await api.deleteTrip(trip.id); await refresh(); } catch (error) { showError(error); }
                  } else setTrips((current) => current.filter((item) => item.id !== trip.id));
                }}><Trash2 size={14} /></button></div>
              ))}</div>}
            </form>
          </div>

          <div className="summary-column">
            <section className="summary-card">
              <div className="summary-top">
                <div>
                  <span className="metric-label">RUNNING TAX-TIME TOTAL</span>
                  <div className="deductible-total" data-testid="total-deductible-stat">{money(shownSummary.deductible_total)}</div>
                  <p className="gross-note">{money(shownSummary.deductible_total)} deductible of {money(shownSummary.gross_expenses)} receipt spend <span className="rate-note">({shownSummary.effective_rate}%)</span></p>
                </div>
                <div className="year-wrap"><label className="visually-hidden" htmlFor="year-filter">Tax year</label><select id="year-filter" value={activeYear} onChange={(event) => setActiveYear(event.target.value)}><option value="all">All years</option>{yearOptions.map((year) => <option key={year} value={year}>{year}</option>)}</select><ChevronDown size={14} /></div>
              </div>
              <div className="savings-panel">
                <div className="savings-icon"><Gauge size={17} /></div>
                <div><p className="savings-main">≈ {money(shownSummary.estimated_tax_savings)} less tax owed</p><p className="savings-detail">{money(shownSummary.federal_savings)} federal @ {settings.federal_bracket}%{settings.self_employed ? ` + ${money(shownSummary.self_employment_savings)} SE tax` : ""}{settings.state_rate ? ` + ${money(shownSummary.state_savings)} state` : ""}</p></div>
                <button className="bracket-button" onClick={() => setTaxSettings(!taxSettings)}>{settings.federal_bracket}% bracket <ChevronDown size={14} /></button>
              </div>
              {taxSettings && <div className="tax-settings">
                <div className="settings-grid"><label>Federal tax bracket<select value={settings.federal_bracket} onChange={(event) => setSettings({ ...settings, federal_bracket: Number(event.target.value) as TaxSettings["federal_bracket"] })}>{[10, 12, 22, 24, 32, 35, 37].map((rate) => <option key={rate} value={rate}>{rate}%</option>)}</select></label><label>State income tax %<input type="number" min="0" max="15" step="0.1" value={settings.state_rate} onChange={(event) => setSettings({ ...settings, state_rate: Number(event.target.value) })} /></label></div>
                <label className="check-label"><input type="checkbox" checked={settings.self_employed} onChange={(event) => setSettings({ ...settings, self_employed: event.target.checked })} /> Self-employed — estimate 15.3% SE tax on 92.35% of deduction</label>
                <button className="button button-small" onClick={() => void saveTaxSettings()}>Update estimate</button>
              </div>}
              <div className="export-row">
                <a href={`/api/expenses/audit-packet.zip${exportQuery}`}><ArrowDownToLine size={15} /> Audit packet (.zip)</a>
                <span className="export-divider" />
                <a href={`/api/expenses/export.csv${exportQuery}`}><ArrowDownToLine size={15} /> CSV only</a>
                <span className="accountant-note">for your accountant</span>
              </div>
            </section>

            <div className="summary-bottom">
              <section className="category-card">
                <div className="section-label"><span className="mini-leaf">✳</span> BY CATEGORY</div>
                {Object.keys(shownSummary.by_category).length === 0 ? <p className="empty-note">Your categories will appear here.</p> : Object.entries(shownSummary.by_category).sort((a, b) => b[1].total - a[1].total).map(([name, data]) => (
                  <div className="category-row" key={name}>
                    <div className="category-topline"><span>{categoryLabels[name as ExpenseCategory] ?? name} <small>· {data.count}</small></span><strong>{money(data.deductible)} <small>/ {money(data.total)}</small></strong></div>
                    <div className="progress-track"><span style={{ width: `${data.total ? Math.min(100, data.deductible / data.total * 100) : 0}%` }} /></div>
                  </div>
                ))}
              </section>
              <button className={`attention-card ${shownSummary.needs_attention ? "attention-active" : ""}`} onClick={() => setNeedsAttention(!needsAttention)} data-testid="missing-counter">
                <div className="attention-head"><CircleAlert size={18} /><span>NEEDS A DETAIL</span><span className="attention-arrow"><ArrowUpRight size={16} /></span></div>
                <strong>{shownSummary.needs_attention}</strong>
                <p>{shownSummary.needs_attention ? "Small details. Big peace of mind." : "Nothing missing. Audit-ready."}</p>
                <span className="receipt-total">{shownSummary.receipt_count} receipts in ledger</span>
              </button>
            </div>
            {shownSummary.warnings.map((warning) => <p className="summary-warning" key={warning}><CircleAlert size={14} /> {warning}</p>)}
          </div>
        </section>

        <section className="ledger-section">
          <div className="ledger-heading">
            <div><div className="ledger-title-line"><h2>Expense ledger</h2><span className="ledger-count">{rows.length}</span></div><p>{activeYear === "all" ? "All years" : `Tax year ${activeYear}`} · {sortBy === "date" ? "newest first" : `highest ${sortBy} first`}</p></div>
            <div className="ledger-controls">
              <label className="search-field"><Search size={16} /><input data-testid="merchant-search" aria-label="Search merchant" placeholder="Search merchant" value={search} onChange={(event) => setSearch(event.target.value)} />{search && <button aria-label="Clear search" onClick={() => setSearch("")}><X size={14} /></button>}</label>
              <select aria-label="Filter by category" className="category-filter" value={category} onChange={(event) => setCategory(event.target.value)}><option value="all">All categories</option>{categories.map((item) => <option key={item} value={item}>{categoryLabels[item]}</option>)}</select>
              <select aria-label="Sort expenses" className="sort-filter" value={sortBy} onChange={(event) => setSortBy(event.target.value as typeof sortBy)}><option value="date">Newest</option><option value="amount">Amount</option><option value="deductible">Deductible</option></select>
              <button className={`attention-filter ${needsAttention ? "selected" : ""}`} onClick={() => setNeedsAttention(!needsAttention)}><CircleAlert size={15} /> Needs a detail</button>
            </div>
          </div>
          <div className="ledger-list">
            {rows.map((item, index) => (
              <article className={`ledger-item ${item.missing.length ? "has-missing" : ""}`} key={item.id} data-testid={`ledger-row-${index + 1}`}>
                <div className="ledger-main-row">
                  <div className="expense-date"><span>{new Date(`${item.date}T12:00:00`).toLocaleDateString("en-US", { month: "short", day: "2-digit" })}</span><small>{item.tax_year}</small></div>
                  <div className="merchant-cell">
                    {item.receipt_file_id
                      ? <button className="receipt-thumbnail" aria-label={`View original receipt for ${item.merchant}`} onClick={() => setViewingReceipt(item)}>{item.receipt_mime?.startsWith("image/") && !item.receipt_mime.includes("heic") ? <img src={api.receiptUrl(item.id)} alt="" /> : <FileImage size={17} />}</button>
                      : <button className="merchant-icon attach-icon" aria-label={`Attach original receipt for ${item.merchant}`} onClick={() => { setAttachTarget(item.id); attachmentInput.current?.click(); }}><Paperclip size={16} /></button>}
                    <div className="merchant-info"><div className="merchant-name">{item.merchant}{item.sample && <span className="sample-tag">SAMPLE</span>}</div><div className="merchant-sub">{categoryLabels[item.category]}<span>·</span>{money(item.total)} <span className="detail-breakdown">({money(item.subtotal)} + tax {money(item.tax)}{item.surcharges.map((line) => ` + ${line.label} ${money(line.amount)}`).join("")}{item.tip !== null ? ` + tip ${money(item.tip)}` : ""})</span></div></div>
                  </div>
                  <div className="deductible-cell"><strong>{money(item.deductible_amount)}</strong><span className={`rule-pill ${item.deductible_percent < 100 ? "rule-meal" : ""}`}>{item.deductible_percent}% {item.irc_rule}</span></div>
                  {item.missing.length > 0 && <span className="missing-pill" data-testid="missing-flag-badge"><CircleAlert size={13} /> Needs detail</span>}
                  <div className="row-actions">
                    <button className="show-work" onClick={() => setExpanded(expanded === item.id ? null : item.id)} data-testid="shows-work-btn"><Info size={15} /> {expanded === item.id ? "Hide work" : "Show work"}</button>
                    {item.missing.length > 0 && <button className="complete-button" onClick={() => setInlineId(inlineId === item.id ? null : item.id)}><Plus size={14} /> Complete</button>}
                    <button className="icon-button" aria-label={`Edit ${item.merchant}`} onClick={() => setEditing(item)}><Pencil size={15} /></button>
                    <button className="icon-button delete-button" aria-label={`Delete ${item.merchant}`} onClick={() => void deleteExpense(item)}><Trash2 size={15} /></button>
                  </div>
                </div>
                {item.possible_duplicate_of && <div className="duplicate-notice"><CircleAlert size={14} /><span>Possible duplicate of {expenses.find((entry) => entry.id === item.possible_duplicate_of)?.merchant ?? "another expense"}.</span><button onClick={() => void persistPatch(item, { possible_duplicate_of: null }, "Kept as a separate visit")}>Separate visit — keep</button><button onClick={() => void deleteExpense(item, false)}>Remove this copy</button></div>}
                {inlineId === item.id && <InlineResolver expense={item} apiConnected={apiConnected} onVoice={applyVoiceNote} onError={showError} onSave={(patch) => void persistPatch(item, patch, "Missing details saved")} onCancel={() => setInlineId(null)} />}
                {expanded === item.id && <div className="work-panel">
                  <div className="work-rationale"><span className="metric-label">WHY THIS RULE</span><p>{item.rationale || item.rule_label}</p>{item.business_purpose && <small>Business purpose: {item.business_purpose}</small>}{item.attendees.length > 0 && <small>Attendees: {item.attendees.join(", ")}</small>}{item.missing.map((detail) => <small className="question-line" key={detail.field}><CircleAlert size={12} /> {detail.question}</small>)}</div>
                  <div className="work-math"><span className="metric-label">THE MATH</span>{item.work.map((step, stepIndex) => <p key={`${item.id}-work-${stepIndex}`}>{step}</p>)}{item.receipt_file_id && <button className="show-work" onClick={() => setViewingReceipt(item)}><Eye size={14} /> View original · {item.source_name}</button>}{item.ai_trace && <p className="trace-line"><Cpu size={12} /> Read by {traceLine(item.ai_trace)}</p>}</div>
                  {!!item.voice_notes?.length && <div className="voice-notes"><span className="metric-label">VOICE MEMOS</span>{item.voice_notes.map((note, noteIndex) => <div className="voice-note" key={`${item.id}-voice-${noteIndex}`}><p>“{note.transcript}”</p><small>{note.summary}{note.trace ? ` · ${traceLine(note.trace)}` : ""}</small></div>)}</div>}
                </div>}
              </article>
            ))}
            {rows.length === 0 && <div className="empty-ledger"><div><Search size={21} /></div><h3>No matching expenses</h3><p>Try a different search or clear your filters.</p><button className="button button-outline" onClick={() => { setSearch(""); setCategory("all"); setNeedsAttention(false); }}>Clear filters</button></div>}
          </div>
          <p className="disclaimer"><Info size={14} /> Estimates to help you prepare — confirm with your tax professional.</p>
        </section>

        <section className="legal-note"><span>MADE FOR THE DETAILS THAT MATTER</span><span>IRC §162 · §274(n) · §179</span></section>
      </main>
      {editing && <EditDialog expense={editing} onClose={() => setEditing(null)} onSubmit={saveEdited} />}
      {viewingReceipt && <ReceiptViewer expense={viewingReceipt} onClose={() => setViewingReceipt(null)} />}
      {toast && <div className="toast" role="status"><Check size={16} />{toast}<button aria-label="Dismiss notification" onClick={() => setToast("")}><X size={14} /></button></div>}
    </div>
  );
}

function VoiceMemoButton({ expense, onDone, onError }: { expense: Expense; onDone: (saved: Expense) => void; onError: (error: unknown) => void }) {
  const [state, setState] = useState<"idle" | "recording" | "sending">("idle");
  const recorder = useRef<VoiceRecorder | null>(null);
  const upload = useRef<HTMLInputElement>(null);
  useEffect(() => () => recorder.current?.cancel(), []);
  const send = async (audio: Blob, name: string) => {
    setState("sending");
    try { onDone(await api.voiceNote(expense.id, audio, name)); } catch (error) { onError(error); } finally { setState("idle"); }
  };
  const toggle = async () => {
    if (state === "recording" && recorder.current) {
      const active = recorder.current;
      recorder.current = null;
      try { await send(await active.stop(), "memo.wav"); } catch (error) { onError(error); setState("idle"); }
      return;
    }
    try { recorder.current = await startRecording(); setState("recording"); } catch { upload.current?.click(); }
  };
  return <span className="voice-actions">
    <button type="button" className={`voice-button ${state}`} disabled={state === "sending"} onClick={() => void toggle()} data-testid="voice-memo-btn">
      {state === "recording" ? <><Square size={13} /> Stop &amp; send</> : state === "sending" ? <><Sparkles size={13} /> Muse Ember is listening…</> : <><Mic size={14} /> Say it instead</>}
    </button>
    {state === "idle" && <button type="button" className="voice-upload" onClick={() => upload.current?.click()}>or upload .wav/.mp3</button>}
    <input ref={upload} className="visually-hidden" type="file" accept=".wav,.mp3,audio/wav,audio/mpeg" data-testid="voice-memo-input" onChange={(event) => { const file = event.target.files?.[0]; event.target.value = ""; if (file) void send(file, file.name); }} />
  </span>;
}

function InlineResolver({ expense, apiConnected, onVoice, onError, onSave, onCancel }: { expense: Expense; apiConnected: boolean; onVoice: (saved: Expense) => void; onError: (error: unknown) => void; onSave: (patch: ExpensePatch) => void; onCancel: () => void }) {
  const [purpose, setPurpose] = useState(expense.business_purpose);
  const [tip, setTip] = useState(expense.tip === null ? "" : String(expense.tip));
  const [attendees, setAttendees] = useState(expense.attendees.join(", "));
  const [otherValues, setOtherValues] = useState<Record<string, string>>({});
  const [preset, setPreset] = useState("");
  const hasMissing = (field: string) => expense.missing.some((detail) => detail.field === field);
  const needsTotal = hasMissing("reconcile") || hasMissing("total");
  const save = () => {
    const patch: ExpensePatch = {
      ...(hasMissing("tip") ? { tip: tip === "" ? null : Number(tip) } : {}),
      ...(hasMissing("business_purpose") ? { business_purpose: purpose || preset } : {}),
      ...(hasMissing("attendees") ? { attendees: attendees.split(",").map((person) => person.trim()).filter(Boolean) } : {}),
      ...(needsTotal ? { total: Number(otherValues.total ?? expense.total) } : {}),
    };
    for (const detail of expense.missing) {
      const value = otherValues[detail.field];
      if (value === undefined) continue;
      if (detail.field === "merchant") patch.merchant = value.trim();
      if (detail.field === "date") patch.date = value;
      if (detail.field === "subtotal") patch.subtotal = Number(value);
      if (detail.field === "tax") patch.tax = Number(value);
    }
    onSave(patch);
  };
  return <div className="inline-resolver">
    <div className="resolver-heading"><div><span className="resolver-dot" /><strong>Finish this receipt</strong><small>Just the details that make it audit-ready.</small></div><button className="icon-button" aria-label="Close completion form" onClick={onCancel}><X size={16} /></button></div>
    <div className="resolver-fields">
      {hasMissing("tip") && <label>Tip amount<input type="number" min="0" step="0.01" value={tip} placeholder="0.00" onChange={(event) => setTip(event.target.value)} /></label>}
      {hasMissing("business_purpose") && <label className="resolver-purpose">Business purpose<input value={purpose || preset} placeholder="What was the business reason?" onChange={(event) => { setPurpose(event.target.value); setPreset(""); }} /></label>}
      {hasMissing("attendees") && <label>Attendees<input value={attendees} placeholder="Names, separated by commas" onChange={(event) => setAttendees(event.target.value)} /></label>}
      {needsTotal && <label>Confirm printed total<input type="number" min="0" step="0.01" value={otherValues.total ?? String(expense.total)} onChange={(event) => setOtherValues({ ...otherValues, total: event.target.value })} /></label>}
      {expense.missing.filter((detail) => !["tip", "business_purpose", "attendees", "reconcile", "total"].includes(detail.field)).map((detail) => <label key={detail.field}>{detail.field.replaceAll("_", " ")}<input type={detail.field === "date" ? "date" : "text"} aria-label={detail.question} placeholder={detail.question} value={otherValues[detail.field] ?? ""} onChange={(event) => setOtherValues({ ...otherValues, [detail.field]: event.target.value })} /></label>)}
    </div>
    {hasMissing("business_purpose") && <div className="preset-row"><span>Quick add</span>{["Client retention", "Quarterly planning", "Team offsite"].map((value) => <button key={value} onClick={() => { setPreset(value); setPurpose(""); }}>{value}</button>)}</div>}
    {apiConnected && <div className="voice-row"><span>Rather talk? Say who was there, why, and the tip — Muse Ember fills it in.</span><VoiceMemoButton expense={expense} onDone={onVoice} onError={onError} /></div>}
    <div className="resolver-footer"><span><Info size={13} /> Your deduction recalculates as you save.</span><button className="button button-primary button-small" onClick={save}><Check size={14} /> Save details</button></div>
  </div>;
}

function EditDialog({ expense, onClose, onSubmit }: { expense: Expense; onClose: () => void; onSubmit: (event: FormEvent<HTMLFormElement>) => void }) {
  const [selectedCategory, setSelectedCategory] = useState(expense.category);
  const [deductiblePercent, setDeductiblePercent] = useState(expense.deductible_percent);
  const categoryRate: Record<ExpenseCategory, number> = {
    meals: 50, entertainment: 0, personal: 0, travel: 100, lodging: 100,
    software: 100, office: 100, professional_services: 100, advertising: 100,
    utilities: 100, vehicle: 100, other: 100,
  };
  return <div className="modal-backdrop" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose(); }}>
    <form className="edit-dialog" onSubmit={onSubmit}>
      <div className="dialog-heading"><div><span className="metric-label">LEDGER ENTRY</span><h2>Edit expense</h2></div><button type="button" className="icon-button" aria-label="Close edit expense" onClick={onClose}><X size={18} /></button></div>
      <label>Merchant<input name="merchant" defaultValue={expense.merchant} required /></label>
      <div className="dialog-row"><label>Date<input name="date" type="date" defaultValue={expense.date} required /></label><label>Category<select name="category" value={selectedCategory} onChange={(event) => { const next = event.target.value as ExpenseCategory; setSelectedCategory(next); setDeductiblePercent(categoryRate[next]); }}>{categories.map((item) => <option key={item} value={item}>{categoryLabels[item]}</option>)}</select></label></div>
      <div className="dialog-row three-fields"><label>Subtotal<input name="subtotal" type="number" min="0" step="0.01" defaultValue={expense.subtotal} required /></label><label>Tax<input name="tax" type="number" min="0" step="0.01" defaultValue={expense.tax} /></label><label>Tip<input name="tip" type="number" min="0" step="0.01" defaultValue={expense.tip ?? ""} placeholder="Missing" /></label></div>
      <div className="dialog-row three-fields"><label>Deductible %<input name="deductible_percent" type="number" min="0" max="100" step="1" value={deductiblePercent} onChange={(event) => setDeductiblePercent(Number(event.target.value))} required /></label><label>Confirmed total<input name="total" type="number" min="0" step="0.01" defaultValue={expense.total} required /></label><label>Rule<input value={selectedCategory === expense.category ? expense.irc_rule : selectedCategory === "meals" ? "§274(n)(1)" : selectedCategory === "entertainment" ? "§274(a)(1)" : selectedCategory === "personal" ? "§262" : selectedCategory === "travel" || selectedCategory === "lodging" ? "§162(a)(2)" : "§162(a)"} readOnly /></label></div>
      <label>Business purpose<input name="business_purpose" defaultValue={expense.business_purpose} placeholder="e.g. Client planning lunch" /></label>
      <label>Attendees<input name="attendees" defaultValue={expense.attendees.join(", ")} placeholder="Names, separated by commas" /></label>
      <label>Surcharges <small>One per line: label, amount</small><textarea name="surcharges" rows={2} defaultValue={expense.surcharges.map((line) => `${line.label}, ${line.amount}`).join("\n")} /></label>
      <label>Why this rule<textarea name="rationale" rows={3} defaultValue={expense.rationale} /></label>
      <div className="dialog-actions"><button type="button" className="button button-outline" onClick={onClose}>Cancel</button><button type="submit" className="button button-primary"><Check size={15} /> Save changes</button></div>
    </form>
  </div>;
}

function ReceiptViewer({ expense, onClose }: { expense: Expense; onClose: () => void }) {
  const url = api.receiptUrl(expense.id);
  const image = expense.receipt_mime?.startsWith("image/") && !expense.receipt_mime.includes("heic") && !expense.receipt_mime.includes("heif");
  const pdf = expense.receipt_mime === "application/pdf";
  return <div className="modal-backdrop receipt-backdrop" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose(); }}>
    <section className="receipt-dialog" role="dialog" aria-modal="true" aria-label={`Original receipt for ${expense.merchant}`}>
      <div className="receipt-dialog-heading"><div><span className="metric-label">ORIGINAL RECEIPT</span><h2>{expense.merchant}</h2><p>{expense.source_name}</p></div><button className="icon-button" aria-label="Close receipt" onClick={onClose}><X size={18} /></button></div>
      <div className="receipt-viewer">{image ? <img src={url} alt={`Receipt from ${expense.merchant}`} /> : pdf ? <iframe title={`PDF receipt from ${expense.merchant}`} src={url} /> : <div className="receipt-fallback"><FileImage size={35} /><p>This file format may not preview in your browser.</p></div>}</div>
      <div className="receipt-dialog-actions"><a className="button button-outline" href={api.receiptUrl(expense.id, true)}><ArrowDownToLine size={15} /> Download original</a><button className="button button-primary" onClick={onClose}>Done</button></div>
    </section>
  </div>;
}

export default App;
