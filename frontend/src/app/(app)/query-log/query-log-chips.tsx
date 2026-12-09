import { StatusChip, type StatusTone } from "@/components/app/status-chip";
import type { QueryLogRow } from "@/lib/types";

type Verdict = QueryLogRow["verdict"];
type Result = QueryLogRow["result"];

const VERDICT: Record<Verdict, { label: string; tone: StatusTone }> = {
  confirmed: { label: "Confirmed", tone: "success" },
  rejected: { label: "Rejected", tone: "danger" },
  no_answer: { label: "No answer", tone: "warning" },
  kpi_matched: { label: "KPI matched", tone: "info" },
};

const RESULT: Record<Result, { label: string; tone: StatusTone }> = {
  succeeded: { label: "Succeeded", tone: "success" },
  succeeded_after_retry: { label: "Succeeded after retry", tone: "warning" },
  failed: { label: "Failed", tone: "danger" },
};

export function VerdictChip({ verdict }: { verdict: Verdict }) {
  const item = VERDICT[verdict];
  return <StatusChip tone={item.tone}>{item.label}</StatusChip>;
}

export function ResultChip({ result }: { result: Result }) {
  const item = RESULT[result];
  return <StatusChip tone={item.tone}>{item.label}</StatusChip>;
}

export function answerLabel(verdict: Verdict): string {
  if (verdict === "confirmed") return "Confirmed";
  if (verdict === "rejected") return "Rejected";
  if (verdict === "kpi_matched") return "KPI matched";
  return "No answer yet";
}