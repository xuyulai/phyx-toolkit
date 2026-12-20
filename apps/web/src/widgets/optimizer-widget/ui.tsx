"use client";
import React, { useEffect, useState } from "react";
import { Card, CardContent, CardHeader, CardTitle } from "@/shared/ui/card";
import { Input } from "@/shared/ui/input";
import { Label } from "@/shared/ui/label";
import { Button } from "@/shared/ui/button";
import { Badge } from "@/shared/ui/badge";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/shared/ui/select";
import { useT } from "@/shared/lib/i18n";
import { api, type OptimizeResult } from "@/shared/lib/api";
import { useWorkspace } from "@/entities/workspace/model";
import { X } from "lucide-react";
import { Bar, BarChart, CartesianGrid, Cell, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

const OPT_PALETTE = ["#4f7cff", "#35c46a", "#e3b341", "#e5534b", "#a855f7", "#14b8a6"];

/** Per-layer thickness bar chart for a solver result -- lets you see at a
 * glance which layer the solver "spent" thickness/cost on, which is easy
 * to miss in a plain number list once there are 3+ layers. */
function ThicknessChart({ r }: { r: OptimizeResult | null }) {
  if (!r || !r.ok || !r.thicknesses_mm) return null;
  const data = r.layer_coatings.map((c, i) => ({ layer: `${c} #${i + 1}`, mm: r.thicknesses_mm![i] }));
  return (
    <div className="h-40 w-full max-w-md">
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={data} margin={{ top: 4, right: 8, bottom: 0, left: -16 }}>
          <CartesianGrid strokeDasharray="3 3" opacity={0.3} />
          <XAxis dataKey="layer" tick={{ fontSize: 10 }} />
          <YAxis tick={{ fontSize: 10 }} unit="mm" />
          <Tooltip formatter={(v: number) => `${v.toFixed(3)} mm`} />
          <Bar dataKey="mm" radius={[3, 3, 0, 0]}>
            {data.map((_, i) => <Cell key={i} fill={OPT_PALETTE[i % OPT_PALETTE.length]} />)}
          </Bar>
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}

function ResultLine({ r }: { r: OptimizeResult | null }) {
  if (!r) return null;
  if (!r.ok) return <Badge variant="destructive">{r.message}</Badge>;
  const thk = r.layer_coatings.map((c, i) => `${c}=${r.thicknesses_mm?.[i]?.toFixed(3)}mm`).join(", ");
  const shield = r.achieved_shielding_pct
    ? Object.entries(r.achieved_shielding_pct).map(([e, v]) => `${e}keV=${v.toFixed(2)}%`).join(", ")
    : r.achieved_pct != null ? `${r.achieved_pct.toFixed(2)}%` : "";
  return (
    <div className="flex flex-col gap-2">
      <p className="text-sm">
        <span className="font-medium">{thk}</span>
        {shield && <> &middot; {shield}</>}
        {r.raw_material_cost_per_m2 != null && <> &middot; cost={r.raw_material_cost_per_m2.toFixed(2)}</>}
        {r.binding_constraints && r.binding_constraints.length > 0 && (
          <> &middot; <b>binding: {r.binding_constraints.join(", ")}</b></>
        )}
      </p>
      <ThicknessChart r={r} />
    </div>
  );
}

export function OptimizerWidget({ sessionId }: { sessionId: string }) {
  const { t } = useT();
  const { schemes } = useWorkspace();
  const [schemeId, setSchemeId] = useState<string>("");

  // If the selected scheme was removed elsewhere (③④), fall back to the
  // first remaining scheme rather than silently calling the solver with a
  // stale/now-nonexistent scheme id (which would 404 on the backend).
  useEffect(() => {
    if (schemeId && !schemes.some((s) => s.id === schemeId)) setSchemeId("");
  }, [schemes, schemeId]);

  const [bcEnergy, setBcEnergy] = useState("130");
  const [bcTarget, setBcTarget] = useState("85");
  const [bcResult, setBcResult] = useState<OptimizeResult | null>(null);

  const [singleMode, setSingleMode] = useState("minCostForTarget");
  const [singleEnergy, setSingleEnergy] = useState("130");
  const [singleTarget, setSingleTarget] = useState("90");
  const [singleBudget, setSingleBudget] = useState("500");
  const [singleMaxThk, setSingleMaxThk] = useState("");
  const [singleResult, setSingleResult] = useState<OptimizeResult | null>(null);

  const [reqs, setReqs] = useState([{ energy_kev: "80", target_pct: "90" }]);
  const [multiMaxThk, setMultiMaxThk] = useState("");
  const [multiResult, setMultiResult] = useState<OptimizeResult | null>(null);

  const activeScheme = schemeId || schemes[0]?.id || "";

  return (
    <Card>
      <CardHeader><CardTitle>{t("section.optimize", "Advanced solvers")}</CardTitle></CardHeader>
      <CardContent>
        <div className="flex items-center gap-2">
          <Label>{t("opt.scheme_select", "Select scheme")}</Label>
          <Select value={activeScheme} onValueChange={setSchemeId}>
            <SelectTrigger className="w-56"><SelectValue placeholder="-" /></SelectTrigger>
            <SelectContent>{schemes.map((s) => <SelectItem key={s.id} value={s.id}>{s.label}</SelectItem>)}</SelectContent>
          </Select>
        </div>

        <div className="rounded-md border border-border p-4">
          <p className="mb-2 text-sm font-semibold">{t("opt.backcalc.title")}</p>
          <div className="flex flex-wrap items-end gap-2">
            <div className="flex flex-col gap-1"><Label>{t("opt.energy")}</Label><Input className="w-24" value={bcEnergy} onChange={(e) => setBcEnergy(e.target.value)} /></div>
            <div className="flex flex-col gap-1"><Label>{t("opt.target_pct")}</Label><Input className="w-24" value={bcTarget} onChange={(e) => setBcTarget(e.target.value)} /></div>
            <Button disabled={!activeScheme} onClick={async () => setBcResult(await api.backcalc(sessionId, activeScheme, Number(bcEnergy), Number(bcTarget)))}>
              {t("opt.backcalc.run", "Solve")}
            </Button>
          </div>
          <ResultLine r={bcResult} />
        </div>

        <div className="rounded-md border border-border p-4">
          <p className="mb-2 text-sm font-semibold">{t("opt.single.title")}</p>
          <div className="flex flex-wrap items-end gap-2">
            <Select value={singleMode} onValueChange={setSingleMode}>
              <SelectTrigger className="w-64"><SelectValue /></SelectTrigger>
              <SelectContent>
                <SelectItem value="minCostForTarget">{t("opt.single.mode.minCost")}</SelectItem>
                <SelectItem value="maxShieldWithinBudget">{t("opt.single.mode.maxBudget")}</SelectItem>
                <SelectItem value="maxShieldWithinThicknessCap">{t("opt.single.mode.maxThickness")}</SelectItem>
              </SelectContent>
            </Select>
            <div className="flex flex-col gap-1"><Label>{t("opt.energy")}</Label><Input className="w-24" value={singleEnergy} onChange={(e) => setSingleEnergy(e.target.value)} /></div>
            <div className="flex flex-col gap-1"><Label>{t("opt.target_pct")}</Label><Input className="w-24" value={singleTarget} onChange={(e) => setSingleTarget(e.target.value)} /></div>
            <div className="flex flex-col gap-1"><Label>{t("opt.budget")}</Label><Input className="w-24" value={singleBudget} onChange={(e) => setSingleBudget(e.target.value)} /></div>
            <div className="flex flex-col gap-1"><Label>{t("opt.max_thickness")}</Label><Input className="w-24" value={singleMaxThk} onChange={(e) => setSingleMaxThk(e.target.value)} /></div>
            <Button
              disabled={!activeScheme}
              onClick={async () =>
                setSingleResult(
                  await api.optimizeSingle(sessionId, activeScheme, {
                    energy_kev: Number(singleEnergy), mode: singleMode,
                    target_pct: singleMode === "minCostForTarget" ? Number(singleTarget) : undefined,
                    budget_per_m2: singleMode === "maxShieldWithinBudget" ? Number(singleBudget) : undefined,
                    max_total_thickness_mm: singleMaxThk ? Number(singleMaxThk) : undefined,
                  })
                )
              }
            >
              {t("opt.single.run", "Solve")}
            </Button>
          </div>
          <ResultLine r={singleResult} />
        </div>

        <div className="rounded-md border border-border p-4">
          <p className="mb-2 text-sm font-semibold">{t("opt.multi.title")}</p>
          <div className="flex flex-col gap-2">
            {reqs.map((r, i) => (
              <div key={i} className="flex items-center gap-2">
                <Label>{t("opt.energy")}</Label>
                <Input className="w-24" value={r.energy_kev} onChange={(e) => setReqs((arr) => arr.map((x, j) => j === i ? { ...x, energy_kev: e.target.value } : x))} />
                <Label>{t("opt.target_pct")}</Label>
                <Input className="w-24" value={r.target_pct} onChange={(e) => setReqs((arr) => arr.map((x, j) => j === i ? { ...x, target_pct: e.target.value } : x))} />
                <Button variant="ghost" size="icon" onClick={() => setReqs((arr) => arr.filter((_, j) => j !== i))}><X className="h-4 w-4" /></Button>
              </div>
            ))}
            <div className="flex flex-wrap items-end gap-2">
              <Button variant="secondary" className="w-fit" onClick={() => setReqs((arr) => [...arr, { energy_kev: "100", target_pct: "80" }])}>
                {t("opt.multi.add_req")}
              </Button>
              <div className="flex flex-col gap-1"><Label>{t("opt.max_thickness")}</Label><Input className="w-24" value={multiMaxThk} onChange={(e) => setMultiMaxThk(e.target.value)} /></div>
              <Button
                disabled={!activeScheme}
                onClick={async () =>
                  setMultiResult(
                    await api.optimizeMulti(sessionId, activeScheme, {
                      requirements: reqs.map((r) => ({ energy_kev: Number(r.energy_kev), target_pct: Number(r.target_pct) })),
                      max_total_thickness_mm: multiMaxThk ? Number(multiMaxThk) : undefined,
                    })
                  )
                }
              >
                {t("opt.multi.run", "Solve")}
              </Button>
            </div>
          </div>
          <ResultLine r={multiResult} />
        </div>
      </CardContent>
    </Card>
  );
}
