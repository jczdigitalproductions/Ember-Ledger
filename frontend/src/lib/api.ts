export type ExpenseCategory =
  | "meals"
  | "entertainment"
  | "travel"
  | "lodging"
  | "software"
  | "office"
  | "professional_services"
  | "advertising"
  | "utilities"
  | "vehicle"
  | "other"
  | "personal";

export interface MissingDetail {
  field: string;
  question: string;
}

export interface Surcharge {
  label: string;
  amount: number;
}

export interface AiTrace {
  response_id: string | null;
  model: string;
  prompt_id: string | null;
  reasoning_effort: string | null;
  input_tokens: number;
  output_tokens: number;
  reasoning_tokens: number;
  cost_usd: number;
  latency_ms: number;
  ts: string | null;
}

export interface VoiceNote {
  transcript: string;
  summary: string;
  applied: string[];
  trace: AiTrace | null;
}

export interface Usage {
  model: string;
  calls: number;
  successful_calls: number;
  input_tokens: number;
  output_tokens: number;
  reasoning_tokens: number;
  spent_usd: number;
  budget_usd: number;
  avg_cost_per_call_usd: number;
  p50_latency_ms: number;
  by_task: Record<string, { calls: number; cost_usd: number; tokens: number }>;
}

export interface Expense {
  id: string;
  merchant: string;
  date: string;
  subtotal: number;
  tax: number;
  tip: number | null;
  total: number;
  category: ExpenseCategory;
  deductible_percent: number;
  deductible_amount: number;
  irc_rule: string;
  rule_label: string;
  rationale: string;
  work: string[];
  missing: MissingDetail[];
  business_purpose: string;
  attendees: string[];
  tax_year: number;
  surcharges: Surcharge[];
  printed_total: number | null;
  total_confirmed: boolean;
  source_name: string | null;
  source_kind: "image" | "pdf" | null;
  receipt_file_id: string | null;
  receipt_mime: string | null;
  file_hash: string | null;
  sample: boolean;
  possible_duplicate_of: string | null;
  ai_trace?: AiTrace | null;
  voice_notes?: VoiceNote[];
  created_at: string;
}

export type ExpenseInput = Pick<
  Expense,
  | "merchant" | "date" | "subtotal" | "tax" | "tip" | "category"
  | "deductible_percent" | "rationale" | "business_purpose" | "attendees"
  | "surcharges" | "printed_total"
>;
export type ExpensePatch = Partial<ExpenseInput> & {
  total?: number;
  possible_duplicate_of?: string | null;
};

export interface Trip {
  id: string;
  date: string;
  miles: number;
  purpose: string;
  from_place: string;
  to_place: string;
  rate: number;
  rate_note: string;
  rate_warning: boolean;
  deduction: number;
  tax_year: number;
  created_at: string;
}

export type TripInput = Pick<Trip, "date" | "miles" | "purpose" | "from_place" | "to_place">;

export interface MileageRates {
  today: string;
  rates: Array<{ start: string; end: string; rate: number; note: string }>;
}

export interface TaxSettings {
  federal_bracket: 10 | 12 | 22 | 24 | 32 | 35 | 37;
  self_employed: boolean;
  state_rate: number;
}

export interface Summary {
  gross_expenses: number;
  expense_deductible: number;
  mileage_deduction: number;
  deductible_total: number;
  effective_rate: number;
  estimated_tax_savings: number;
  federal_savings: number;
  state_savings: number;
  self_employment_savings: number;
  needs_attention: number;
  receipt_count: number;
  by_category: Record<string, { count: number; total: number; deductible: number }>;
  years: number[];
  warnings: string[];
}

export class ApiError extends Error {
  readonly status: number;
  readonly body: unknown;

  constructor(
    message: string,
    status: number,
    body: unknown,
  ) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.body = body;
  }
}

const request = async <T,>(path: string, init?: RequestInit): Promise<T> => {
  const response = await fetch(`/api${path}`, {
    ...init,
    headers: {
      ...(init?.body && !(init.body instanceof FormData) ? { "Content-Type": "application/json" } : {}),
      ...init?.headers,
    },
  });
  if (!response.ok) {
    const body: unknown = await response.json().catch(() => null);
    const detail = typeof body === "object" && body !== null && "detail" in body
      ? (body as { detail: unknown }).detail
      : null;
    const message = typeof detail === "string"
      ? detail
      : typeof detail === "object" && detail !== null && "message" in detail
        ? String((detail as { message: unknown }).message)
        : `Request failed (${response.status})`;
    throw new ApiError(message, response.status, body);
  }
  if (response.status === 204) return undefined as T;
  return response.json() as Promise<T>;
};

const yearQuery = (year: string) => year === "all" ? "" : `?year=${encodeURIComponent(year)}`;

export const api = {
  getExpenses: (year = "all") => request<Expense[]>(`/expenses${yearQuery(year)}`),
  createExpense: (item: ExpenseInput) => request<Expense>("/expenses", { method: "POST", body: JSON.stringify(item) }),
  patchExpense: (id: string, patch: ExpensePatch) => request<Expense>(`/expenses/${encodeURIComponent(id)}`, { method: "PATCH", body: JSON.stringify(patch) }),
  deleteExpense: (id: string) => request<void>(`/expenses/${encodeURIComponent(id)}`, { method: "DELETE" }),
  extract: (file: File) => {
    const body = new FormData();
    body.append("file", file);
    return request<Expense>("/expenses/extract", { method: "POST", body });
  },
  attachReceipt: (id: string, file: File) => {
    const body = new FormData();
    body.append("file", file);
    return request<Expense>(`/expenses/${encodeURIComponent(id)}/receipt`, { method: "POST", body });
  },
  voiceNote: (id: string, file: Blob, filename = "memo.wav") => {
    const body = new FormData();
    body.append("file", file, filename);
    return request<Expense>(`/expenses/${encodeURIComponent(id)}/voice-note`, { method: "POST", body });
  },
  usage: () => request<Usage>("/usage?recent=0"),
  receiptUrl: (id: string, download = false) =>
    `/api/expenses/${encodeURIComponent(id)}/receipt${download ? "?download=true" : ""}`,
  addTrip: (trip: TripInput) => request<Trip>("/trips", { method: "POST", body: JSON.stringify(trip) }),
  getTrips: (year = "all") => request<Trip[]>(`/trips${yearQuery(year)}`),
  deleteTrip: (id: string) => request<void>(`/trips/${encodeURIComponent(id)}`, { method: "DELETE" }),
  getRates: () => request<MileageRates>("/trips/rates"),
  summary: (year = "all") => request<Summary>(`/expenses/summary${yearQuery(year)}`),
  getTaxSettings: () => request<TaxSettings>("/settings/tax"),
  saveTaxSettings: (settings: TaxSettings) =>
    request<TaxSettings>("/settings/tax", { method: "PUT", body: JSON.stringify(settings) }),
};
