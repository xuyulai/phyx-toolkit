"use client";
import React, { useState } from "react";
import { Card, CardContent, CardHeader, CardTitle, CardDescription } from "@/shared/ui/card";
import { Input } from "@/shared/ui/input";
import { Button } from "@/shared/ui/button";
import { Badge } from "@/shared/ui/badge";
import { useT } from "@/shared/lib/i18n";
import { api } from "@/shared/lib/api";
import { useWorkspace } from "@/entities/workspace/model";
import { X } from "lucide-react";

/** Combines the original tool's ③ scheme builder and ④ added-schemes list
 * into one widget -- they are tightly coupled (adding immediately shows
 * up in the chip list) so splitting them into separate FSD "features"
 * would only add indirection without real reuse value. */
export function SchemeWidget({ sessionId }: { sessionId: string }) {
  const { t } = useT();
  const { schemes, setSchemes, bumpRefresh } = useWorkspace();
  const [text, setText] = useState("");
  const [error, setError] = useState<string | null>(null);

  async function addScheme() {
    if (!text.trim()) return;
    try {
      const r = await api.addScheme(sessionId, text.trim());
      setSchemes((prev) => [...prev, r]);
      setText("");
      setError(null);
      bumpRefresh();
    } catch (e) {
      setError((e as Error).message);
    }
  }

  async function removeScheme(id: string) {
    await api.removeScheme(sessionId, id);
    setSchemes((prev) => prev.filter((s) => s.id !== id));
    bumpRefresh();
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>{t("section.scheme_builder", "Scheme builder")}</CardTitle>
        <CardDescription>{t("scheme.quick_input", "Quick input, e.g. S1(0.6)+S2(0.5); order = incidence order")}</CardDescription>
      </CardHeader>
      <CardContent>
        <div className="flex flex-wrap items-center gap-3">
          <Input
            value={text}
            onChange={(e) => setText(e.target.value)}
            placeholder="S1(0.6)+S2(0.5)+S1(0.4)"
            className="w-72"
            onKeyDown={(e) => e.key === "Enter" && addScheme()}
          />
          <Button onClick={addScheme}>{t("scheme.add", "Add to comparison")}</Button>
          {error && <Badge variant="destructive">{error}</Badge>}
        </div>
        <div className="flex flex-wrap gap-2">
          {schemes.length === 0 && <p className="text-sm text-muted-foreground">{t("section.schemes", "No schemes yet")}</p>}
          {schemes.map((s) => (
            <Badge key={s.id} variant="default" className="gap-1.5 pr-1">
              {s.label}
              <button onClick={() => removeScheme(s.id)} className="rounded-full p-0.5 hover:bg-primary-foreground/20">
                <X className="h-3 w-3" />
              </button>
            </Badge>
          ))}
        </div>
      </CardContent>
    </Card>
  );
}
