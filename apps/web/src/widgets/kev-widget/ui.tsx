"use client";
import React, { useState } from "react";
import { Card, CardContent, CardHeader, CardTitle } from "@/shared/ui/card";
import { Input } from "@/shared/ui/input";
import { Button } from "@/shared/ui/button";
import { Label } from "@/shared/ui/label";
import { useT } from "@/shared/lib/i18n";
import { api } from "@/shared/lib/api";
import { useWorkspace } from "@/entities/workspace/model";

export function KevWidget({ sessionId }: { sessionId: string }) {
  const { t } = useT();
  const { kevList, setKevList, bumpRefresh } = useWorkspace();
  const [text, setText] = useState(kevList.join(","));

  async function apply() {
    const r = await api.setKevList(sessionId, text);
    setKevList(r.kev_list);
    bumpRefresh();
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>{t("section.kev_points", "Energy points (keV)")}</CardTitle>
      </CardHeader>
      <CardContent>
        <div className="flex flex-wrap items-end gap-3">
          <div className="flex flex-col gap-1">
            <Label>{t("kev.label", "Energy points (comma separated)")}</Label>
            <Input value={text} onChange={(e) => setText(e.target.value)} className="w-80" />
          </div>
          <Button onClick={apply}>{t("kev.apply", "Apply")}</Button>
        </div>
      </CardContent>
    </Card>
  );
}
