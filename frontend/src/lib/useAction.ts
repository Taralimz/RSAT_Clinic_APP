"use client";

import { useState } from "react";

import { useToast } from "@/components/feedback";
import { ApiError } from "@/lib/api";

/** Runs a save, shows a toast with the result, and tells callers when it is busy.
 *  Rule errors from the API already carry a Thai message for staff. */
export function useAction() {
  const toast = useToast();
  const [busy, setBusy] = useState<string | null>(null);

  async function run<T>(key: string, work: () => Promise<T>, done?: string): Promise<T | undefined> {
    setBusy(key);
    try {
      const result = await work();
      if (done) toast(done);
      return result;
    } catch (e) {
      toast(e instanceof ApiError ? e.data?.detail ?? e.message : "บันทึกไม่สำเร็จ ลองอีกครั้ง", "error");
      return undefined;
    } finally {
      setBusy(null);
    }
  }

  return { run, busy, isBusy: (key: string) => busy === key };
}
