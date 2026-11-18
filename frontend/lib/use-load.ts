"use client";
import { useCallback, useEffect, useState } from "react";
import { errorText } from "./api";

export function useLoad<T>(loader: () => Promise<T>, deps: unknown[] = []) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  // eslint-disable-next-line react-hooks/exhaustive-deps
  const reload = useCallback(() => {
    setLoading(true);
    loader().then(setData).catch((e) => setError(errorText(e))).finally(() => setLoading(false));
  }, deps);

  useEffect(reload, [reload]);
  return { data, error, loading, reload };
}
