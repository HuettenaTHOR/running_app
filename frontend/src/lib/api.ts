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
  time: string; // HH:MM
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
