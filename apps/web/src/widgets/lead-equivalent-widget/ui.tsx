"use client";
import React, { useEffect, useRef, useState } from "react";
import { Card, CardContent, CardHeader, CardTitle, CardDescription } from "@/shared/ui/card";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/shared/ui/table";
import { Button } from "@/shared/ui/button";
import { Input } from "@/shared/ui/input";
import { Badge, ConfidenceBadge } from "@/shared/ui/badge";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/shared/ui/select";
import { useT } from "@/shared/lib/i18n";
import { api, type Condition, type ImportRow, type ModelStatusResponse, type Prediction } from "@/shared/lib/api";
import { useWorkspace } from "@/entities/workspace/model";
import { X } from "lucide-react";
import { Bar, BarChart, CartesianGrid, ErrorBar, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

const PRED_PALETTE = ["#4f7cff", "#35c46a", "#e3b341", "#e5534b", "#a855f7", "#14b8a6"];

/** Grouped bar chart of predicted lead equivalent (mm) per scheme, one
 * bar series per condition, with an error bar showing +-u (1 sigma).
 * Makes it easy to see at a glance which scheme/condition combination
 * needs the most lead-equivalent protection, instead of scanning rows
 * in the table below. */
function PredictionChart({ predictions, title }: { predictions: Prediction[]; title: string }) {
  if (!predictions.length) return null;
  const condKey = (p: Prediction) => `${p.condition.mode}:${p.condition.value}`;
  const condLabels = Array.from(new Set(predictions.map(condKey)));
  const schemeLabels = Array.from(new Set(predictions.map((p) => p.scheme_label)));
  const data = schemeLabels.map((scheme) => {
    const row: Record<string, number | string> = { scheme };
    predictions.filter((p) => p.scheme_label === scheme).forEach((p) => {
      const k = condKey(p);
      row[k] = p.Pb_mm;
      row[`${k}__u`] = p.u;
    });
    return row;
  });
  return (
    <div className="h-72 rounded-md border border-border p-3">
      <p className="mb-2 text-xs font-medium text-muted-foreground">{title}</p>
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={data} margin={{ top: 4, right: 16, bottom: 8, left: 4 }}>
          <CartesianGrid strokeDasharray="3 3" opacity={0.3} />
          <XAxis dataKey="scheme" tick={{ fontSize: 11 }} />
          <YAxis tick={{ fontSize: 11 }} width={46} label={{ value: "mmPb", angle: -90, position: "insideLeft", fontSize: 11 }} />
          <Tooltip formatter={(v: number) => `${v.toFixed(4)} mmPb`} />
          <Legend wrapperStyle={{ fontSize: 11, paddingTop: 16 }} verticalAlign="bottom" />
          {condLabels.map((k, i) => (
            <Bar key={k} dataKey={k} name={k} fill={PRED_PALETTE[i % PRED_PALETTE.length]}>
              <ErrorBar dataKey={`${k}__u`} width={4} strokeWidth={1} stroke="#555" />
            </Bar>
          ))}
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}

export function LeadEquivalentWidget({ sessionId }: { sessionId: string }) {
  const { t, lang } = useT();
  const { schemes, bumpRefresh } = useWorkspace();
  const [conditions, setConditions] = useState<Condition[]>([{ mode: "keV", value: 100 }]);
  const [mode, setMode] = useState<Condition["mode"]>("keV");
  const [value, setValue] = useState("100");
  const [quality, setQuality] = useState<"医用宽谱" | "ISO窄谱">("医用宽谱");
  const [predictions, setPredictions] = useState<Prediction[]>([]);
  const [modelStatus, setModelStatus] = useState<ModelStatusResponse | null>(null);
  const [preview, setPreview] = useState<ImportRow[] | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);

  const refreshStatus = () => api.modelStatus(sessionId).then(setModelStatus);
  useEffect(() => { refreshStatus(); }, [sessionId]);

  function addCondition() {
    setConditions((prev) => [...prev, { mode, value: mode === "keV" || mode === "kV" ? Number(value) : value, quality }]);
  }
  async function predict() {
    const r = await api.predict(sessionId, conditions);
    setPredictions(r.predictions);
    refreshStatus();
  }
  async function previewImport() {
    const file = fileRef.current?.files?.[0];
    if (!file) return;
    const r = await api.importPreview(sessionId, file);
    setPreview(r.rows);
  }
  async function confirmImport() {
    await api.importConfirm(sessionId, true);
    setPreview(null);
    refreshStatus();
    bumpRefresh();
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>{t("section.lead_equivalent", "Lead-equivalent prediction")}</CardTitle>
        <CardDescription>{t("server.security_note")}</CardDescription>
      </CardHeader>
      <CardContent>
        <div className="flex flex-wrap items-end gap-2">
          <Select value={mode} onValueChange={(v) => setMode(v as Condition["mode"])}>
            <SelectTrigger className="w-40"><SelectValue /></SelectTrigger>
            <SelectContent>
              <SelectItem value="keV">{t("lead.mode.kev", "Monoenergetic keV")}</SelectItem>
              <SelectItem value="kV">{t("lead.mode.kv", "Tube voltage kV")}</SelectItem>
              <SelectItem value="nuclide">{t("lead.mode.nuclide", "Radionuclide")}</SelectItem>
            </SelectContent>
          </Select>
          {mode !== "nuclide" ? (
            <Input className="w-28" value={value} onChange={(e) => setValue(e.target.value)} />
          ) : (
            <Select value={value} onValueChange={setValue}>
              <SelectTrigger className="w-32"><SelectValue placeholder="241Am" /></SelectTrigger>
              <SelectContent>
                {["241Am", "109Cd", "137Cs", "60Co", "131I"].map((n) => <SelectItem key={n} value={n}>{n}</SelectItem>)}
              </SelectContent>
            </Select>
          )}
          {mode === "kV" && (
            <Select value={quality} onValueChange={(v) => setQuality(v as typeof quality)}>
              <SelectTrigger className="w-48"><SelectValue /></SelectTrigger>
              <SelectContent>
                <SelectItem value="医用宽谱">{t("lead.quality.wide", "Medical broad spectrum")}</SelectItem>
                <SelectItem value="ISO窄谱">{t("lead.quality.narrow", "ISO 4037 narrow spectrum")}</SelectItem>
              </SelectContent>
            </Select>
          )}
          <Button variant="secondary" onClick={addCondition}>+</Button>
          <Button onClick={predict}>{t("lead.results", "Predict")}</Button>
        </div>
        <div className="flex flex-wrap gap-2">
          {conditions.map((c, i) => (
            <Badge key={i} variant="muted" className="gap-1.5 pr-1">
              {c.mode}:{c.value}{c.mode === "kV" ? ` ${c.quality}` : ""}
              <button onClick={() => setConditions((prev) => prev.filter((_, j) => j !== i))} className="rounded-full p-0.5 hover:bg-foreground/10">
                <X className="h-3 w-3" />
              </button>
            </Badge>
          ))}
        </div>

        {predictions.length > 0 && <PredictionChart predictions={predictions} title={t("lead.chart_title", "Lead-equivalent prediction comparison")} />}
        {predictions.length > 0 && (
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Scheme</TableHead><TableHead>Condition</TableHead><TableHead>E (keV)</TableHead>
                <TableHead>Pb (mm)</TableHead><TableHead>CV</TableHead><TableHead>Confidence</TableHead><TableHead>Flags</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {predictions.map((p, i) => (
                <TableRow key={i}>
                  <TableCell>{p.scheme_label}</TableCell>
                  <TableCell>{p.condition.mode}:{p.condition.value}</TableCell>
                  <TableCell>{p.energy_kev?.toFixed(1)}</TableCell>
                  <TableCell className="font-medium">{p.Pb_mm?.toFixed(4)}</TableCell>
                  <TableCell>{p.cv != null ? `${(p.cv * 100).toFixed(1)}%` : "-"}</TableCell>
                  <TableCell><ConfidenceBadge grade={p.grade} /></TableCell>
                  <TableCell className="whitespace-normal text-xs text-muted-foreground">{p.flags.join("; ")}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
        {modelStatus && (
          <p className="text-xs text-muted-foreground">
            {modelStatus.groups.map((g) => `${g.group} N=${g.N}${g.r2 != null ? ` R²=${g.r2}` : ""}`).join(" | ")}
            {" "}| total={modelStatus.total_samples} (new={modelStatus.new_samples}, core={modelStatus.core_dataset_status})
          </p>
        )}

        <div className="rounded-md border border-border p-4">
          <p className="mb-2 text-sm font-semibold">{t("lead.import.title", "Import measured data")}</p>
          <div className="flex flex-wrap items-center gap-2">
            <a className="text-sm text-primary underline" href={api.importTemplateUrl(lang)}>{t("lead.import.blank_template")}</a>
            <input ref={fileRef} type="file" accept=".csv" className="text-sm" />
            <Button variant="secondary" onClick={previewImport}>Preview</Button>
            <Button onClick={confirmImport}>{t("lead.import.confirm", "Confirm import")}</Button>
            <a className="text-sm text-primary underline" href={api.importExportUrl(sessionId)}>{t("lead.import.export_new")}</a>
            <Button variant="destructive" onClick={async () => { await api.importClear(sessionId); refreshStatus(); }}>
              {t("lead.import.clear")}
            </Button>
          </div>
          {preview && (
            <Table>
              <TableHeader><TableRow><TableHead>#</TableHead><TableHead>Status</TableHead><TableHead>Messages</TableHead></TableRow></TableHeader>
              <TableBody>
                {preview.map((row) => (
                  <TableRow key={row.row_number}>
                    <TableCell>{row.row_number}</TableCell>
                    <TableCell><Badge variant={row.status === "err" ? "destructive" : row.status === "warn" ? "warning" : "success"}>{row.status}</Badge></TableCell>
                    <TableCell className="whitespace-normal text-xs text-muted-foreground">
                      {row.messages.join("; ")}{row.duplicate_of ? ` [${row.duplicate_of}]` : ""}
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </div>
      </CardContent>
    </Card>
  );
}
