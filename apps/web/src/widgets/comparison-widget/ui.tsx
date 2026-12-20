"use client";
import React, { useEffect, useMemo, useState } from "react";
import { Card, CardContent, CardHeader, CardTitle, CardDescription } from "@/shared/ui/card";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/shared/ui/table";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/shared/ui/tabs";
import { useT } from "@/shared/lib/i18n";
import { api, type CompareResponse } from "@/shared/lib/api";
import { useWorkspace } from "@/entities/workspace/model";
import {
  CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from "recharts";

const PALETTE = ["#4f7cff", "#35c46a", "#e3b341", "#e5534b", "#a855f7", "#14b8a6", "#f97316", "#64748b"];

export function ComparisonWidget({ sessionId }: { sessionId: string }) {
  const { t } = useT();
  const { schemes, kevList, refreshKey } = useWorkspace();
  const [data, setData] = useState<CompareResponse | null>(null);

  useEffect(() => {
    if (!schemes.length) { setData(null); return; }
    api.compare(sessionId).then(setData).catch(() => setData(null));
  }, [sessionId, schemes, kevList, refreshKey]);

  // Recharts wants one row per energy, with one numeric field per scheme
  // (the "long -> wide" pivot of the backend's scheme-indexed response).
  const chartData = useMemo(() => {
    if (!data) return [];
    return data.kev_list.map((k) => {
      const row: Record<string, number | string> = { energy: k };
      data.schemes.forEach((s) => { row[s.label] = s.shielding[String(k)] ?? s.shielding[k] ?? 0; });
      return row;
    });
  }, [data]);

  // (mu/rho)eff (cm^2/g) per scheme, pivoted the same way, for the second
  // chart. (mu/rho)eff depends only on each layer's material ratio and
  // thickness ratio -- not on the scheme's total thickness -- so it is
  // the fairer "which scheme protects more per unit weight" comparison
  // (areal-density efficiency %/(kg/m^2) is the same idea per unit area
  // instead; still shown in the table/tab below).
  const muRhoChartData = useMemo(() => {
    if (!data) return [];
    return data.kev_list.map((k) => {
      const row: Record<string, number | string> = { energy: k };
      data.areal_efficiency.forEach((r) => {
        const d = r.by_energy[String(k)];
        row[r.label] = d?.mu_rho_eff_cm2_g ?? 0;
      });
      return row;
    });
  }, [data]);

  if (!schemes.length) {
    return (
      <Card>
        <CardHeader><CardTitle>{t("section.comparison", "Shielding comparison")}</CardTitle></CardHeader>
        <CardContent><p className="text-sm text-muted-foreground">Add a scheme in the Scheme builder section first.</p></CardContent>
      </Card>
    );
  }
  if (!data) return null;

  return (
    <Card>
      <CardHeader>
        <CardTitle>{t("section.comparison", "Shielding comparison")}</CardTitle>
        <CardDescription>Beer-Lambert multilayer shielding %, compared across schemes and energies.</CardDescription>
      </CardHeader>
      <CardContent>
        <div className="grid gap-6 lg:grid-cols-2">
          <div className="h-80 rounded-md border border-border p-3">
            <p className="mb-2 text-xs font-medium text-muted-foreground">Shielding % vs. energy (per scheme)</p>
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={chartData} margin={{ top: 4, right: 16, bottom: 8, left: 4 }}>
                <CartesianGrid strokeDasharray="3 3" opacity={0.3} />
                <XAxis dataKey="energy" tick={{ fontSize: 11 }} label={{ value: "keV", position: "insideBottomRight", offset: -4, fontSize: 11 }} />
                <YAxis tick={{ fontSize: 11 }} tickFormatter={(v: number) => `${v}%`} width={42} />
                <Tooltip formatter={(v: number) => `${v.toFixed(2)}%`} />
                <Legend wrapperStyle={{ fontSize: 11, paddingTop: 16 }} verticalAlign="bottom" />
                {data.schemes.map((s, i) => (
                  <Line key={s.id} type="monotone" dataKey={s.label} stroke={PALETTE[i % PALETTE.length]} strokeWidth={2} dot={{ r: 3 }} />
                ))}
              </LineChart>
            </ResponsiveContainer>
          </div>
          <div className="h-80 rounded-md border border-border p-3">
            <p className="mb-2 text-xs font-medium text-muted-foreground">{t("comparison.mu_rho_title", "(μ/ρ) trend analysis (cm²/g)")}</p>
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={muRhoChartData} margin={{ top: 4, right: 16, bottom: 8, left: 4 }}>
                <CartesianGrid strokeDasharray="3 3" opacity={0.3} />
                <XAxis dataKey="energy" tick={{ fontSize: 11 }} label={{ value: "keV", position: "insideBottomRight", offset: -4, fontSize: 11 }} />
                <YAxis tick={{ fontSize: 11 }} tickFormatter={(v: number) => v.toFixed(2)} width={46} />
                <Tooltip formatter={(v: number) => `${v.toFixed(3)} cm\u00b2/g`} />
                <Legend wrapperStyle={{ fontSize: 11, paddingTop: 16 }} verticalAlign="bottom" />
                {data.areal_efficiency.map((r, i) => (
                  <Line key={r.label} type="monotone" dataKey={r.label} stroke={PALETTE[i % PALETTE.length]} strokeWidth={2} dot={{ r: 3 }} />
                ))}
              </LineChart>
            </ResponsiveContainer>
          </div>
        </div>

        <Tabs defaultValue="shielding" className="mt-2">
          <TabsList>
            <TabsTrigger value="shielding">Shielding table</TabsTrigger>
            <TabsTrigger value="areal">{t("areal.title", "Areal-density efficiency")}</TabsTrigger>
          </TabsList>
          <TabsContent value="shielding">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>{t("table.scheme", "Scheme")}</TableHead>
                  <TableHead>mm</TableHead>
                  <TableHead>g/m&sup2;</TableHead>
                  {data.kev_list.map((k) => <TableHead key={k}>{k}keV</TableHead>)}
                </TableRow>
              </TableHeader>
              <TableBody>
                {data.schemes.map((s) => (
                  <TableRow key={s.id}>
                    <TableCell className="font-medium">{s.label}</TableCell>
                    <TableCell>{s.total_thickness_mm.toFixed(2)}</TableCell>
                    <TableCell>{s.sigma_g_m2?.toFixed(1) ?? "-"}</TableCell>
                    {data.kev_list.map((k) => <TableCell key={k}>{(s.shielding[String(k)] ?? 0).toFixed(2)}</TableCell>)}
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </TabsContent>
          <TabsContent value="areal">
            <p className="mb-2 text-xs text-muted-foreground">{t("areal.hint")}</p>
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>{t("table.scheme", "Scheme")}</TableHead>
                  <TableHead>&sigma; g/m&sup2;</TableHead>
                  {data.kev_list.map((k) => <TableHead key={k}>{k}keV</TableHead>)}
                </TableRow>
              </TableHeader>
              <TableBody>
                {data.areal_efficiency.map((row) => (
                  <TableRow key={row.label}>
                    <TableCell className="font-medium">{row.label}</TableCell>
                    <TableCell>{row.sigma_g_m2?.toFixed(1) ?? "-"}</TableCell>
                    {data.kev_list.map((k) => {
                      const d = row.by_energy[String(k)];
                      return (
                        <TableCell key={k}>
                          {d?.efficiency_pct_per_kg_m2?.toFixed(2) ?? "-"}
                          <div className="text-[10px] text-muted-foreground">(&mu;/&rho;)={d?.mu_rho_eff_cm2_g?.toFixed(3) ?? "-"}</div>
                        </TableCell>
                      );
                    })}
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </TabsContent>
        </Tabs>
      </CardContent>
    </Card>
  );
}
