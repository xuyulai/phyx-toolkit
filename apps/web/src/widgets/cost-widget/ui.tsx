"use client";
import React, { useEffect, useState } from "react";
import { Card, CardContent, CardHeader, CardTitle, CardDescription } from "@/shared/ui/card";
import { Input } from "@/shared/ui/input";
import { Label } from "@/shared/ui/label";
import { Button } from "@/shared/ui/button";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/shared/ui/table";
import { Badge } from "@/shared/ui/badge";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/shared/ui/select";
import { useT } from "@/shared/lib/i18n";
import { api, type AuxMaterial, type CostSchemeResult } from "@/shared/lib/api";
import { useWorkspace } from "@/entities/workspace/model";
import { X } from "lucide-react";
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

type AuxRow = AuxMaterial & { key: number };

const COST_PALETTE: Record<string, string> = {
  raw_material_cost: "#4f7cff", processing_cost: "#35c46a", aux_cost: "#a855f7",
  shipping_cost: "#f97316", labor_cost: "#e3b341", fixed_fee: "#64748b",
};

/** Stacked bar chart showing how each scheme's total cost breaks down
 * into raw material / processing / aux / shipping / labor / fixed. */
function CostBreakdownChart({ results, title }: { results: CostSchemeResult[]; title: string }) {
  const data = results.filter((r) => r.ok).map((r) => ({
    label: r.label, raw_material_cost: r.raw_material_cost, processing_cost: r.processing_cost,
    aux_cost: r.aux_cost, shipping_cost: r.shipping_cost, labor_cost: r.labor_cost, fixed_fee: r.fixed_fee,
  }));
  if (!data.length) return null;
  const keys = Object.keys(COST_PALETTE);
  return (
    <div className="h-72 rounded-md border border-border p-3">
      <p className="mb-2 text-xs font-medium text-muted-foreground">{title}</p>
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={data} margin={{ top: 4, right: 16, bottom: 8, left: 4 }}>
          <CartesianGrid strokeDasharray="3 3" opacity={0.3} />
          <XAxis dataKey="label" tick={{ fontSize: 11 }} />
          <YAxis tick={{ fontSize: 11 }} width={48} />
          <Tooltip formatter={(v: number) => v.toFixed(2)} />
          <Legend wrapperStyle={{ fontSize: 10, paddingTop: 16 }} verticalAlign="bottom" />
          {keys.map((k) => (
            <Bar key={k} dataKey={k} stackId="cost" fill={COST_PALETTE[k]} />
          ))}
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}

/**
 * Rewritten per the 2026-12-19 cost-module refactor:
 *  - Production inputs are width/length/loss/processing-fee-per-kg/shipping-fee-per-kg/
 *    labor-fee-per-batch/fixed-fee. Total weight is NOT an input -- it's computed
 *    server-side from each scheme's own layer thicknesses (the exact same numbers
 *    shown in the shielding comparison's Shielding table) and shown as a read-only
 *    result per scheme.
 *  - The raw-material price table's "name" column auto-fills from the coatings'
 *    parsed composition (S1 = 0.87Bi + 0.13C2H3Cl -> Bi, C2H3Cl); only price is typed.
 *  - Auxiliary materials are exactly 3 fields: name, price, and a unit (per kg of the
 *    scheme's weight / per m^2 of production area / a flat per-batch amount).
 *  - Result-table headers are localized (zh/en) with units baked in, per the
 *    2026-12-19 feedback that they previously stayed hardcoded in English.
 */
export function CostWidget({ sessionId }: { sessionId: string }) {
  const { t, lang } = useT();
  const { schemes, refreshKey } = useWorkspace();
  const [prod, setProd] = useState({
    width_m: "1", length_m: "100", loss_pct: "0", processing_fee_per_kg: "0",
    shipping_fee_per_kg: "0", labor_fee_per_batch: "0", fixed_fee_per_batch: "0",
  });
  const [materials, setMaterials] = useState<string[]>([]);
  const [prices, setPrices] = useState<Record<string, string>>({});
  const [aux, setAux] = useState<AuxRow[]>([]);
  const [results, setResults] = useState<CostSchemeResult[] | null>(null);
  const [expanded, setExpanded] = useState<string | null>(null);

  useEffect(() => {
    api.costMaterials(sessionId).then((r) => {
      setMaterials(r.materials);
      setPrices((prev) => {
        const next = { ...prev };
        r.materials.forEach((m) => { if (!(m in next)) next[m] = ""; });
        return next;
      });
    });
  }, [sessionId, refreshKey]);

  async function compute() {
    const priceMap: Record<string, number> = {};
    Object.entries(prices).forEach(([k, v]) => { if (v) priceMap[k] = Number(v); });
    const auxList: AuxMaterial[] = aux.map(({ key, ...a }) => a);
    const production = Object.fromEntries(Object.entries(prod).map(([k, v]) => [k, Number(v) || 0]));
    const r = await api.computeCost(sessionId, priceMap, auxList, production);
    setResults(r.schemes);
  }

  const money = (v: number) => (lang === "zh" ? `\u00a5${v.toFixed(2)}` : v.toFixed(2));

  return (
    <Card>
      <CardHeader>
        <CardTitle>{t("cost.title", "Cost calculation")}</CardTitle>
        <CardDescription>
          Total weight per scheme is derived automatically from each layer&apos;s own thickness and density
          (same numbers as the Shielding table) &times; production width &times; length -- it is not an input.
        </CardDescription>
      </CardHeader>
      <CardContent>
        <p className="text-sm font-semibold">{t("cost.production_params", "Production parameters")}</p>
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4">
          {([
            ["width_m", "cost.width"], ["length_m", "cost.length"], ["loss_pct", "cost.loss"],
            ["processing_fee_per_kg", "cost.processing_fee"], ["shipping_fee_per_kg", "cost.shipping_fee"],
            ["labor_fee_per_batch", "cost.labor_fee"], ["fixed_fee_per_batch", "cost.fixed_fee"],
          ] as const).map(([key, label]) => (
            <div key={key} className="flex flex-col gap-1">
              <Label>{t(label)}</Label>
              <Input value={prod[key]} onChange={(e) => setProd((p) => ({ ...p, [key]: e.target.value }))} />
            </div>
          ))}
        </div>

        <p className="text-sm font-semibold">{t("cost.prices", "Raw material unit prices")}</p>
        {materials.length === 0 ? (
          <p className="text-xs text-muted-foreground">Upload a Phy-X workbook in the Data source section first -- material names are auto-filled from each coating&apos;s composition.</p>
        ) : (
          <div className="flex flex-col gap-2">
            {materials.map((m) => (
              <div key={m} className="flex items-center gap-2">
                <span className="w-32 text-sm font-medium">{m}</span>
                <Input
                  placeholder={lang === "zh" ? "元/kg" : "per kg"}
                  className="w-32"
                  value={prices[m] ?? ""}
                  onChange={(e) => setPrices((p) => ({ ...p, [m]: e.target.value }))}
                />
                <span className="text-xs text-muted-foreground">{lang === "zh" ? "元/kg" : "per kg"}</span>
              </div>
            ))}
          </div>
        )}

        <p className="text-sm font-semibold">{t("cost.aux", "Auxiliary materials")}</p>
        <div className="flex flex-col gap-2">
          {aux.map((a, i) => (
            <div key={a.key} className="flex flex-wrap items-center gap-2">
              <Input placeholder="name" className="w-32" value={a.name} onChange={(e) => setAux((arr) => arr.map((x, j) => j === i ? { ...x, name: e.target.value } : x))} />
              <Input placeholder="price" className="w-28" value={a.price} onChange={(e) => setAux((arr) => arr.map((x, j) => j === i ? { ...x, price: Number(e.target.value) || 0 } : x))} />
              <Select value={a.unit} onValueChange={(v) => setAux((arr) => arr.map((x, j) => j === i ? { ...x, unit: v as AuxRow["unit"] } : x))}>
                <SelectTrigger className="w-40"><SelectValue /></SelectTrigger>
                <SelectContent>
                  <SelectItem value="kg">per kg (scheme weight)</SelectItem>
                  <SelectItem value="m2">per m&sup2; (production area)</SelectItem>
                  <SelectItem value="batch">flat per batch</SelectItem>
                </SelectContent>
              </Select>
              <Button variant="ghost" size="icon" onClick={() => setAux((arr) => arr.filter((_, j) => j !== i))}><X className="h-4 w-4" /></Button>
            </div>
          ))}
          <Button variant="secondary" className="w-fit" onClick={() => setAux((arr) => [...arr, { key: Date.now(), name: "", price: 0, unit: "kg" }])}>
            {t("cost.add_aux")}
          </Button>
        </div>

        <Button onClick={compute} className="w-fit">{t("cost.compute", "Compute cost")}</Button>

        {results && (
          <>
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>{t("cost.table.scheme")}</TableHead>
                  <TableHead>{t("cost.table.weight")}</TableHead>
                  <TableHead>{t("cost.table.raw_material")}</TableHead>
                  <TableHead>{t("cost.table.processing")}</TableHead>
                  <TableHead>{t("cost.table.shipping")}</TableHead>
                  <TableHead>{t("cost.table.labor")}</TableHead>
                  <TableHead>{t("cost.table.fixed")}</TableHead>
                  <TableHead>{t("cost.table.total_batch")}</TableHead>
                  <TableHead>{t("cost.table.per_m2")}</TableHead>
                  <TableHead>{t("cost.table.per_kg")}</TableHead>
                  <TableHead>{t("cost.table.action")}</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {results.map((r) => (
                  <React.Fragment key={r.scheme_id}>
                    <TableRow>
                      <TableCell className="font-medium">{r.label}</TableCell>
                      {r.ok ? (
                        <>
                          <TableCell>{r.total_weight_kg.toFixed(2)}</TableCell>
                          <TableCell>{money(r.raw_material_cost)}</TableCell>
                          <TableCell>{money(r.processing_cost)}</TableCell>
                          <TableCell>{money(r.shipping_cost)}</TableCell>
                          <TableCell>{money(r.labor_cost)}</TableCell>
                          <TableCell>{money(r.fixed_fee)}</TableCell>
                          <TableCell className="font-semibold">{money(r.total_cost)}</TableCell>
                          <TableCell>{money(r.cost_per_m2)}</TableCell>
                          <TableCell>{money(r.cost_per_kg)}</TableCell>
                          <TableCell>
                            <Button variant="ghost" size="sm" onClick={() => setExpanded(expanded === r.scheme_id ? null : r.scheme_id)}>
                              {expanded === r.scheme_id ? "Hide" : "Layers"}
                            </Button>
                          </TableCell>
                        </>
                      ) : (
                        <TableCell colSpan={10}><Badge variant="destructive">missing price/density for: {r.missing_coatings.join(", ")}</Badge></TableCell>
                      )}
                    </TableRow>
                    {expanded === r.scheme_id && r.ok && (
                      <TableRow>
                        <TableCell colSpan={11} className="bg-muted/30">
                          <Table>
                            <TableHeader>
                              <TableRow><TableHead>Layer</TableHead><TableHead>mm</TableHead><TableHead>kg/m&sup2;</TableHead><TableHead>{t("cost.table.weight")}</TableHead><TableHead>{t("cost.table.raw_material")}</TableHead><TableHead>Materials</TableHead></TableRow>
                            </TableHeader>
                            <TableBody>
                              {r.layers.map((lc, i) => (
                                <TableRow key={i}>
                                  <TableCell>{lc.coating} #{i + 1}</TableCell>
                                  <TableCell>{lc.thickness_mm.toFixed(3)}</TableCell>
                                  <TableCell>{lc.sigma_kg_m2.toFixed(3)}</TableCell>
                                  <TableCell>{lc.weight_kg.toFixed(2)}</TableCell>
                                  <TableCell>{money(lc.raw_cost)}</TableCell>
                                  <TableCell className="whitespace-normal text-xs text-muted-foreground">
                                    {lc.materials.map((m) => `${m.formula} ${(m.weight_fraction * 100).toFixed(0)}% (${m.kg.toFixed(1)}kg, ${money(m.cost)})`).join("; ")}
                                  </TableCell>
                                </TableRow>
                              ))}
                            </TableBody>
                          </Table>
                        </TableCell>
                      </TableRow>
                    )}
                  </React.Fragment>
                ))}
              </TableBody>
            </Table>
            <CostBreakdownChart results={results} title={t("cost.breakdown_title", "Cost breakdown by scheme")} />
          </>
        )}
        {schemes.length === 0 && <p className="text-sm text-muted-foreground">Add a scheme in the Scheme builder section first.</p>}
      </CardContent>
    </Card>
  );
}
