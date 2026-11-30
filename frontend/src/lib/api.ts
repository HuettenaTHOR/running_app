export type Athlete = {
  id: number;
  slug: string;
  name: string;
  constraints_text: string;
  hr_zone_bounds: number[] | null;
  strava_athlete_id: number | null;
};

export type Goal = {
  id: number;
  name: string;
  race_date: string; // YYYY-MM-DD
  distance_m: number;
  target_time_s: number;
  is_active: boolean;
};

export type Slot = {
  id?: number;
  weekday: number; // 0 = Montag
  is_long_run: boolean;
  athlete_id: number | null;
};

export type Preferences = {
  runs_per_week: number;
  zone_time_threshold_pct: number;
  distance_threshold_pct: number;
};

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  const res = await fetch(`/api${path}`, {
    method,
    headers: body === undefined ? undefined : { 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!res.ok) {
    let msg = `${res.status} ${res.statusText}`;
    try {
      const data = await res.json();
      if (typeof data.detail === 'string') msg = data.detail;
      else if (Array.isArray(data.detail)) msg = data.detail.map((d: { msg: string }) => d.msg).join('; ');
    } catch {
      /* keine JSON-Antwort */
    }
    throw new Error(msg);
  }
  return res.json() as Promise<T>;
}

export const api = {
  athletes: () => request<Athlete[]>('GET', '/athletes'),
  updateAthlete: (id: number, body: Partial<Athlete>) => request<Athlete>('PATCH', `/athletes/${id}`, body),
  goal: () => request<Goal | null>('GET', '/goal'),
  putGoal: (body: Omit<Goal, 'id' | 'is_active'>) => request<Goal>('PUT', '/goal', body),
  availability: () => request<Slot[]>('GET', '/availability'),
  putAvailability: (body: Slot[]) => request<Slot[]>('PUT', '/availability', body),
  preferences: () => request<Preferences>('GET', '/preferences'),
  putPreferences: (body: Preferences) => request<Preferences>('PUT', '/preferences', body),
};

export type StravaStatus = {
  athlete_id: number;
  configured: boolean;
  connected: boolean;
  activities: number;
  pending_details: number;
  last_sync_at: string | null;
  last_error: string | null;
  syncing: boolean;
};

export type Activity = {
  id: number;
  name: string;
  sport_type: string;
  start_date_local: string; // Ortszeit ohne Zeitzone
  distance_m: number;
  moving_time_s: number;
  elevation_gain_m: number;
  average_hr: number | null;
  is_run: boolean;
  zone_seconds: number[] | null;
  session_title: string | null;
};

export const strava = {
  status: () => request<StravaStatus[]>('GET', '/strava/status'),
  sync: () => request<{ started: boolean }>('POST', '/strava/sync'),
  connectUrl: (slug: string) => `/api/strava/${slug}/connect`,
  activities: (athleteId: number, before?: string) =>
    request<Activity[]>(
      'GET',
      `/activities?athlete_id=${athleteId}&limit=50${before ? `&before=${encodeURIComponent(before)}` : ''}`,
    ),
};

export type Step = { label: string; duration_min: number | null; distance_km: number | null; hr_zone: number | null };

export type ResultStatus = 'planned' | 'done' | 'partial' | 'missed' | 'skipped';

export type Result = {
  status: ResultStatus;
  manual: boolean;
  activity_id: number | null;
  distance_km: number | null;
  moving_time_s: number | null;
  average_hr: number | null;
  volume_pct: number | null;
  quality_pct: number | null;
  quality_label: string | null;
};

export type Target = {
  athlete_id: number;
  hr_min: number | null;
  hr_max: number | null;
  pace_fast_s_km: number | null;
  pace_slow_s_km: number | null;
  note: string;
  result: Result;
};

export type PlannedSession = {
  id: number;
  date: string;
  kind: string;
  title: string;
  description: string;
  distance_km: number | null;
  duration_min: number | null;
  hr_zone: number | null;
  steps: Step[];
  is_test: boolean;
  athlete_id: number | null; // null = gemeinsam
  targets: Target[];
};

export type Block = {
  id: number;
  idx: number;
  name: string;
  start_date: string;
  end_date: string;
  focus: string;
  objectives: string[];
  weekly_km_start: number | null;
  weekly_km_end: number | null;
  status: 'planned' | 'draft' | 'active';
  plan_notes: string | null;
  sessions: PlannedSession[];
  stats: BlockStats[];
};

export type BlockStats = { athlete_id: number; due: number; done: number; partial: number; missed: number; skipped: number };

export type Candidate = { id: number; name: string; start_date_local: string; distance_km: number; moving_time_s: number };

export type WeekSummary = {
  athlete_id: number;
  week_start: string;
  planned_km: number;
  run_km: number;
  extra_km: number;
  other_hours: number;
};

export type Job = { running: boolean; label: string | null; error: string | null; finished_at: string | null };

export type Plan = {
  macro: { id: number; created_at: string; summary: string } | null;
  blocks: Block[];
  job: Job;
};

export const plan = {
  get: () => request<Plan>('GET', '/plan'),
  createMacro: (feedback: string | null) => request<Job>('POST', '/plan/macro', { feedback }),
  generateBlock: (id: number, feedback: string | null) =>
    request<Job>('POST', `/plan/blocks/${id}/generate`, { feedback }),
  confirmBlock: (id: number) => request<Block>('POST', `/plan/blocks/${id}/confirm`),
  moveSession: (id: number, date: string) => request<{ ok: boolean }>('PATCH', `/plan/sessions/${id}`, { date }),
  setResult: (sessionId: number, athleteId: number, body: { activity_id?: number; skipped?: boolean }) =>
    request<{ ok: boolean }>('PUT', `/plan/sessions/${sessionId}/results/${athleteId}`, body),
  resetResult: (sessionId: number, athleteId: number) =>
    request<{ ok: boolean }>('DELETE', `/plan/sessions/${sessionId}/results/${athleteId}`),
  candidates: (sessionId: number, athleteId: number) =>
    request<Candidate[]>('GET', `/plan/sessions/${sessionId}/candidates/${athleteId}`),
  week: () => request<WeekSummary[]>('GET', '/plan/week'),
};

export type CalendarStatus = {
  configured: boolean;
  calendar_id_set: boolean;
  service_account_email: string | null;
  events: number;
  sessions: number;
  last_sync: string | null;
  last_error: string | null;
};

export const calendar = {
  status: () => request<CalendarStatus>('GET', '/calendar/status'),
  sync: () => request<{ started: boolean }>('POST', '/calendar/sync'),
};

export type PlanChangeView = { id: number; summary: string; preview: string[]; status: 'proposed' | 'applied' | 'rejected' | 'superseded' };

export type ChatMessage = {
  id: number;
  created_at: string;
  athlete_id: number | null;
  role: 'user' | 'assistant';
  content: string;
  change: PlanChangeView | null;
};

export const chat = {
  history: () => request<ChatMessage[]>('GET', '/chat'),
  send: (athleteId: number, text: string) => request<ChatMessage[]>('POST', '/chat', { athlete_id: athleteId, text }),
  apply: (id: number) => request<PlanChangeView>('POST', `/chat/changes/${id}/apply`),
  reject: (id: number) => request<PlanChangeView>('POST', `/chat/changes/${id}/reject`),
};

export type Progress = {
  goal: { name: string; distance_m: number; target_time_s: number } | null;
  weeks: string[];
  athletes: {
    athlete_id: number;
    tests: { date: string; predicted_s: number; source: string; basis: string }[];
    trend: { week_start: string; predicted_s: number; basis: string }[];
    zone_pace: Record<number, { week_start: string; pace_s_km: number; minutes: number }[]>;
  }[];
};

export const progress = {
  get: () => request<Progress>('GET', '/progress'),
};
