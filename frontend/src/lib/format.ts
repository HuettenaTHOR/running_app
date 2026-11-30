export const WEEKDAYS = ['Mo', 'Di', 'Mi', 'Do', 'Fr', 'Sa', 'So'];

const pad = (n: number) => String(n).padStart(2, '0');

/** 7800 -> "2:10:00" */
export function formatDuration(totalS: number): string {
  const s = Math.round(totalS);
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  return h > 0 ? `${h}:${pad(m)}:${pad(s % 60)}` : `${m}:${pad(s % 60)}`;
}

/** "2:10:00" | "55:30" -> Sekunden, sonst null */
export function parseDuration(text: string): number | null {
  const parts = text.trim().split(':').map(Number);
  if (parts.length < 2 || parts.length > 3 || parts.some((p) => !Number.isInteger(p) || p < 0)) return null;
  const [h, m, s] = parts.length === 3 ? parts : [0, ...parts];
  if (m > 59 || s > 59) return null;
  return h * 3600 + m * 60 + s;
}

/** Sekunden pro km -> "6:10 /km" */
export function formatPace(secPerKm: number): string {
  const s = Math.round(secPerKm);
  return `${Math.floor(s / 60)}:${pad(s % 60)} /km`;
}

export function formatKm(m: number): string {
  return `${(m / 1000).toLocaleString('de-DE', { maximumFractionDigits: 3 })} km`;
}

export function formatDate(iso: string): string {
  return new Date(`${iso}T00:00:00`).toLocaleDateString('de-DE', {
    weekday: 'short',
    day: '2-digit',
    month: '2-digit',
    year: 'numeric',
  });
}

export function daysUntil(iso: string, today = new Date()): number {
  const start = new Date(today.getFullYear(), today.getMonth(), today.getDate());
  return Math.round((new Date(`${iso}T00:00:00`).getTime() - start.getTime()) / 86_400_000);
}

/** Ortszeit "2026-11-20T18:30:00" als Date (ohne Zeitzonen-Umrechnung) */
export function localDate(iso: string): Date {
  return new Date(iso.slice(0, 19));
}

/** ISO-Kalenderwoche */
export function isoWeek(d: Date): { year: number; week: number } {
  const t = new Date(Date.UTC(d.getFullYear(), d.getMonth(), d.getDate()));
  const day = t.getUTCDay() || 7;
  t.setUTCDate(t.getUTCDate() + 4 - day);
  const yearStart = Date.UTC(t.getUTCFullYear(), 0, 1);
  return { year: t.getUTCFullYear(), week: Math.ceil(((t.getTime() - yearStart) / 86_400_000 + 1) / 7) };
}

export function formatDateTime(iso: string): string {
  return new Date(iso).toLocaleString('de-DE', {
    day: '2-digit',
    month: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
  });
}

const SPORT_LABELS: Record<string, string> = {
  Run: 'Lauf',
  TrailRun: 'Trail',
  VirtualRun: 'Laufband',
  Ride: 'Rad',
  VirtualRide: 'Rolle',
  GravelRide: 'Gravel',
  MountainBikeRide: 'MTB',
  WeightTraining: 'Kraft',
  Workout: 'Training',
  Crossfit: 'Crossfit',
  Handball: 'Handball',
  Walk: 'Gehen',
  Hike: 'Wandern',
  Swim: 'Schwimmen',
  Yoga: 'Yoga',
};

export function sportLabel(type: string): string {
  return SPORT_LABELS[type] ?? type;
}

export function todayIso(): string {
  const d = new Date();
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

/** Kurzdatum "Di 02.12." */
export function formatShortDate(iso: string): string {
  return new Date(`${iso}T00:00:00`).toLocaleDateString('de-DE', { weekday: 'short', day: '2-digit', month: '2-digit' });
}

/** Sekunden pro km -> "5:05" */
export function paceText(sec: number): string {
  return `${Math.floor(sec / 60)}:${pad(Math.round(sec % 60))}`;
}

export const KIND_LABELS: Record<string, string> = {
  easy: 'Locker',
  long: 'Lang',
  intervals: 'Intervalle',
  tempo: 'Tempo',
  recovery: 'Regeneration',
  strides: 'Steigerungen',
  test: 'Test',
  race: 'Wettkampf',
};
