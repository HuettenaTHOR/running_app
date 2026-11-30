import { api, type Athlete } from './api';

const KEY = 'profile';

class AppState {
  athletes = $state<Athlete[]>([]);
  profileSlug = $state<string>(localStorage.getItem(KEY) ?? 'frederik');
  error = $state<string | null>(null);

  profile = $derived(this.athletes.find((a) => a.slug === this.profileSlug) ?? this.athletes[0]);

  async load() {
    try {
      this.athletes = await api.athletes();
    } catch (e) {
      this.error = (e as Error).message;
    }
  }

  setProfile(slug: string) {
    this.profileSlug = slug;
    localStorage.setItem(KEY, slug);
  }

  replaceAthlete(a: Athlete) {
    this.athletes = this.athletes.map((x) => (x.id === a.id ? a : x));
  }
}

export const app = new AppState();
