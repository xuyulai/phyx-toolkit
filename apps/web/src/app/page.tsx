"use client";
import React from "react";
import { useSession } from "@/shared/lib/session";
import { useT } from "@/shared/lib/i18n";
import { WorkspaceProvider } from "@/entities/workspace/model";
import { DataSourceWidget } from "@/widgets/data-source-widget/ui";
import { KevWidget } from "@/widgets/kev-widget/ui";
import { SchemeWidget } from "@/widgets/scheme-widget/ui";
import { ComparisonWidget } from "@/widgets/comparison-widget/ui";
import { LeadEquivalentWidget } from "@/widgets/lead-equivalent-widget/ui";
import { CostWidget } from "@/widgets/cost-widget/ui";
import { OptimizerWidget } from "@/widgets/optimizer-widget/ui";
import { ExportWidget } from "@/widgets/export-widget/ui";

export default function Page() {
  const sessionId = useSession();
  const { t } = useT();

  return (
    <WorkspaceProvider>
      <header className="border-b border-border bg-gradient-to-b from-card to-background px-6 py-6">
        <div className="mx-auto flex max-w-5xl flex-col gap-1">
          <h1 className="text-xl font-semibold tracking-tight">{t("app.title", "Phy-X Shielding Toolkit")}</h1>
          <p className="text-sm text-muted-foreground">{t("app.subtitle")}</p>
          <p className="mt-1 w-fit rounded-md bg-success/10 px-3 py-1 text-xs text-success">{t("server.security_note")}</p>
        </div>
      </header>
      <main className="mx-auto flex max-w-5xl flex-col gap-5 px-6 py-6">
        {!sessionId ? (
          <p className="text-sm text-muted-foreground">Connecting to backend...</p>
        ) : (
          <>
            <DataSourceWidget sessionId={sessionId} />
            <KevWidget sessionId={sessionId} />
            <SchemeWidget sessionId={sessionId} />
            <ComparisonWidget sessionId={sessionId} />
            <LeadEquivalentWidget sessionId={sessionId} />
            <CostWidget sessionId={sessionId} />
            <OptimizerWidget sessionId={sessionId} />
            <ExportWidget sessionId={sessionId} />
          </>
        )}
      </main>
      <footer className="mx-auto max-w-5xl px-6 pb-10 text-xs text-muted-foreground">
        Phy-X Shielding Toolkit &mdash; MIT License &mdash; see docs/roadmap.md
      </footer>
    </WorkspaceProvider>
  );
}
