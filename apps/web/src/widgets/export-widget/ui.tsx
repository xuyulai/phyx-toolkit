"use client";
import React from "react";
import { Card, CardContent, CardHeader, CardTitle } from "@/shared/ui/card";
import { Button } from "@/shared/ui/button";
import { useT } from "@/shared/lib/i18n";
import { api } from "@/shared/lib/api";

export function ExportWidget({ sessionId }: { sessionId: string }) {
  const { t, lang } = useT();
  return (
    <Card>
      <CardHeader><CardTitle>{t("section.export", "Export report")}</CardTitle></CardHeader>
      <CardContent>
        <Button
          className="w-fit"
          onClick={() => { window.location.href = api.exportReportUrl(sessionId, lang); }}
        >
          {t("export.button", "Export Excel report (with charts)")}
        </Button>
        <p className="text-xs text-muted-foreground">
          Includes native line/bar charts, an auto-generated analysis-conclusions sheet, and only the
          measured data you added this session -- the server-side core dataset is never exported.
        </p>
      </CardContent>
    </Card>
  );
}
