"use client";
/**
 * Client-side session id, matching the backend's in-process Session
 * store (see server/app.py). Persisted in localStorage so a page reload
 * keeps the same scheme/condition state server-side.
 */
import { useEffect, useState } from "react";

const KEY = "phyx_session_id";

export function useSession() {
  const [sessionId, setSessionId] = useState<string | null>(null);

  useEffect(() => {
    const existing = typeof window !== "undefined" ? window.localStorage.getItem(KEY) : null;
    if (existing) {
      setSessionId(existing);
      return;
    }
    fetch("/api/new-session")
      .then((r) => r.json())
      .then((data) => {
        window.localStorage.setItem(KEY, data.session_id);
        setSessionId(data.session_id);
      });
  }, []);

  return sessionId;
}
