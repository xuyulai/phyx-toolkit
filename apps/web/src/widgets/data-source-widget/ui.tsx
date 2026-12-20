"use client";
import React, { useRef, useState } from "react";
import { Card, CardContent, CardHeader, CardTitle, CardDescription } from "@/shared/ui/card";
import { Button } from "@/shared/ui/button";
import { Badge } from "@/shared/ui/badge";
import { useT } from "@/shared/lib/i18n";
import { api } from "@/shared/lib/api";
import { useWorkspace } from "@/entities/workspace/model";

export function DataSourceWidget({ sessionId }: { sessionId: string }) {
  const { t } = useT();
  const { coatings, setCoatings } = useWorkspace();
  const fileRef = useRef<HTMLInputElement>(null);
  const [status, setStatus] = useState<{ kind: "idle" | "ok" | "error"; message: string }>({ kind: "idle", message: "" });

  async function handleUpload() {
    const file = fileRef.current?.files?.[0];
    if (!file) return;
    try {
      const r = await api.uploadPhyx(sessionId, file);
      setCoatings(r.coatings);
      setStatus({ kind: "ok", message: `${r.coatings.length} coatings loaded` });
    } catch (e) {
      setStatus({ kind: "error", message: (e as Error).message });
    }
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>{t("section.data_source", "Data source")}</CardTitle>
        <CardDescription>{t("data_source.upload_hint", "Upload a Phy-X/PSD exported Excel file (.xlsx)")}</CardDescription>
      </CardHeader>
      <CardContent>
        <div className="flex flex-wrap items-center gap-3">
          <input ref={fileRef} type="file" accept=".xlsx" className="text-sm" />
          <Button onClick={handleUpload}>{t("data_source.upload_hint", "Upload")}</Button>
          {status.kind !== "idle" && (
            <Badge variant={status.kind === "ok" ? "success" : "destructive"}>{status.message}</Badge>
          )}
        </div>
        {coatings.length > 0 && (
          <div className="flex flex-wrap gap-2">
            {coatings.map((c) => (
              <Badge key={c.name} variant="muted">
                {c.name} ({c.composition_label || "?"}, &rho;={c.density_g_cm3 ?? "?"})
              </Badge>
            ))}
          </div>
        )}
        {coatings.length === 0 && <p className="text-sm text-muted-foreground">{t("data_source.no_file")}</p>}
      </CardContent>
    </Card>
  );
}
