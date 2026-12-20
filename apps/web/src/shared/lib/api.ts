/**
 * Typed client for the FastAPI backend. Every function here maps 1:1 to
 * a route in `phyx_shield/server/app.py`; see that file's module
 * docstring for the security boundary this UI relies on (the server
 * never returns the raw encrypted core dataset, only aggregate fit
 * statistics and whatever the current user uploaded in this session).
 */

export type Coating = { name: string; density_g_cm3: number | null; composition_label: string; energies_kev: number[] };
export type Scheme = { id: string; label: string };
export type SchemeShielding = { id: string; label: string; total_thickness_mm: number; sigma_g_m2: number | null; shielding: Record<string, number> };
export type ArealRow = { label: string; sigma_g_m2: number | null; by_energy: Record<string, { efficiency_pct_per_kg_m2: number | null; mu_rho_eff_cm2_g: number | null; sigma_for_90pct_g_m2: number | null }> };
export type CompareResponse = { kev_list: number[]; schemes: SchemeShielding[]; areal_efficiency: ArealRow[] };

export type Condition = { mode: "keV" | "kV" | "nuclide"; value: number | string; quality?: "医用宽谱" | "ISO窄谱"; energy_override?: number | null };
export type Prediction = {
  condition: Condition; scheme_id: string; scheme_label: string; family: string;
  energy_kev: number; energy_source: string; T: number; A: number; Pb_mm: number; u: number;
  ci_low: number; ci_high: number; cv: number | null; grade: "high" | "mid" | "low" | "ref" | "na";
  flags: string[]; note: string; components: Record<string, number>;
};
export type PredictResponse = { predictions: Prediction[]; model_sample_count: number };

export type ModelStatusGroup = { group: string; N: number; kind: string; r2: number | null; rmse: number | null; loo: number | null; E_eff: number | null; r_bar?: number; cv_pct?: number; why?: string };
export type ModelStatusResponse = { groups: ModelStatusGroup[]; total_samples: number; new_samples: number; core_dataset_status: string };

export type ImportRow = { row_number: number; status: "ok" | "warn" | "err"; messages: string[]; duplicate_of: string | null; record: Record<string, unknown> };
export type MaterialCost = { formula: string; weight_fraction: number; kg: number; cost: number };
export type LayerCost = { coating: string; thickness_mm: number; sigma_kg_m2: number; weight_kg: number; raw_cost: number; materials: MaterialCost[] };
export type CostSchemeResult = {
  scheme_id: string; label: string; ok: boolean; missing_coatings: string[];
  total_weight_kg: number; raw_material_cost: number; processing_cost: number; aux_cost: number;
  shipping_cost: number; labor_cost: number;
  fixed_fee: number; total_cost: number; cost_per_m2: number; cost_per_kg: number; layers: LayerCost[];
};
export type AuxMaterial = { name: string; price: number; unit: "kg" | "m2" | "batch" };
export type OptimizeResult = { ok: boolean; message: string; thicknesses_mm: number[] | null; achieved_shielding_pct?: Record<string, number>; achieved_pct?: number; scale?: number; raw_material_cost_per_m2?: number | null; binding_constraints?: string[]; layer_coatings: string[] };

const j = (body: unknown) => ({ method: "POST" as const, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
const f = (obj: Record<string, string | Blob | boolean>) => {
  const form = new FormData();
  Object.entries(obj).forEach(([k, v]) => form.append(k, v as string | Blob));
  return { method: "POST" as const, body: form };
};

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(path, init);
  if (!res.ok) throw new Error(`${res.status} ${path}: ${await res.text()}`);
  return res.json();
}

export const api = {
  newSession: () => call<{ session_id: string }>("/api/new-session"),
  status: () => call<{ core_dataset_configured: boolean }>("/api/status"),

  uploadPhyx: (sessionId: string, file: File) => call<{ coatings: Coating[] }>("/api/data-source/upload", f({ session_id: sessionId, file })),

  setKevList: (sessionId: string, kevs: string) => call<{ kev_list: number[] }>("/api/kev-list", f({ session_id: sessionId, kevs })),

  addScheme: (sessionId: string, text: string, label?: string) => call<Scheme>("/api/schemes/add", j({ session_id: sessionId, text, label })),
  removeScheme: (sessionId: string, schemeId: string) => call<{ ok: boolean }>("/api/schemes/remove", f({ session_id: sessionId, scheme_id: schemeId })),

  compare: (sessionId: string) => call<CompareResponse>(`/api/shielding/compare?session_id=${sessionId}`),

  predict: (sessionId: string, conditions: Condition[], params?: Record<string, number>) =>
    call<PredictResponse>("/api/lead/predict", j({ session_id: sessionId, conditions, params })),
  modelStatus: (sessionId: string) => call<ModelStatusResponse>(`/api/lead/model-status?session_id=${sessionId}`),
  importTemplateUrl: (lang: string) => `/api/lead/import/template?lang=${lang}`,
  importPreview: (sessionId: string, file: File) => call<{ rows: ImportRow[] }>("/api/lead/import/preview", f({ session_id: sessionId, file })),
  importConfirm: (sessionId: string, skipDuplicates = true) => call<{ added: number; total_new: number }>("/api/lead/import/confirm", f({ session_id: sessionId, skip_duplicates: skipDuplicates })),
  importExportUrl: (sessionId: string) => `/api/lead/import/export?session_id=${sessionId}`,
  importClear: (sessionId: string) => call<{ ok: boolean }>("/api/lead/import/clear", f({ session_id: sessionId })),

  costMaterials: (sessionId: string) => call<{ materials: string[] }>(`/api/cost/materials?session_id=${sessionId}`),
  computeCost: (sessionId: string, prices: Record<string, number>, aux: AuxMaterial[], production: Record<string, number>) =>
    call<{ schemes: CostSchemeResult[] }>("/api/cost/compute", j({ session_id: sessionId, prices, aux, production })),

  backcalc: (sessionId: string, schemeId: string, energyKev: number, targetPct: number) =>
    call<OptimizeResult>("/api/optimize/backcalc", j({ session_id: sessionId, scheme_id: schemeId, energy_kev: energyKev, target_pct: targetPct })),
  optimizeSingle: (sessionId: string, schemeId: string, body: Record<string, unknown>) =>
    call<OptimizeResult>("/api/optimize/single-energy", j({ session_id: sessionId, scheme_id: schemeId, ...body })),
  optimizeMulti: (sessionId: string, schemeId: string, body: Record<string, unknown>) =>
    call<OptimizeResult>("/api/optimize/multi-energy", j({ session_id: sessionId, scheme_id: schemeId, ...body })),

  exportReportUrl: (sessionId: string, lang: string) => `/api/report/export?session_id=${sessionId}&lang=${lang}`,
};
