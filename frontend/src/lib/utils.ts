import { type ClassValue, clsx } from "clsx";
import { twMerge } from "tailwind-merge";

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

export function formatDate(date: string | Date, tz?: string): string {
  return new Date(date).toLocaleString("en-US", {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    timeZone: tz || "UTC",
  });
}

export function formatDateFull(date: string | Date, tz?: string): string {
  return new Date(date).toLocaleString("en-US", {
    day: "2-digit",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    timeZone: tz || "UTC",
  });
}

export function formatRelative(date: string | Date, tz?: string): string {
  const d = new Date(date);
  const now = new Date();
  const diffMs = now.getTime() - d.getTime();
  const diffMins = Math.floor(diffMs / 60000);
  if (diffMins < 1) return "just now";
  if (diffMins < 60) return `${diffMins}m ago`;
  const diffHours = Math.floor(diffMins / 60);
  if (diffHours < 24) return `${diffHours}h ago`;
  const diffDays = Math.floor(diffHours / 24);
  if (diffDays < 7) return `${diffDays}d ago`;
  return formatDate(date, tz);
}

export function formatDuration(minutes: number | null | undefined): string {
  if (!minutes) return "—";
  if (minutes < 60) return `${minutes}m`;
  return `${Math.floor(minutes / 60)}h ${minutes % 60}m`;
}

export function severityColor(severity: string): string {
  switch (severity) {
    case "P1": return "text-red-400 bg-red-400/10 border-red-400/20";
    case "P2": return "text-orange-400 bg-orange-400/10 border-orange-400/20";
    case "P3": return "text-yellow-400 bg-yellow-400/10 border-yellow-400/20";
    case "P4": return "text-blue-400 bg-blue-400/10 border-blue-400/20";
    default: return "text-slate-400 bg-slate-400/10 border-slate-400/20";
  }
}

export function statusColor(status: string): string {
  switch (status) {
    case "OPEN": return "text-red-400 bg-red-400/10";
    case "INVESTIGATING": return "text-orange-400 bg-orange-400/10";
    case "RESOLVED": return "text-green-400 bg-green-400/10";
    case "FALSE_POSITIVE": return "text-slate-400 bg-slate-400/10";
    case "healthy": return "text-green-400 bg-green-400/10";
    case "warning": return "text-yellow-400 bg-yellow-400/10";
    case "critical": return "text-red-400 bg-red-400/10";
    default: return "text-slate-400 bg-slate-400/10";
  }
}
