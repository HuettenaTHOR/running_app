import { plan as planApi, type Block, type Plan } from './api';
import { todayIso } from './format';

/** Gemeinsamer Plan-Zustand mit Polling, solange eine Planung läuft. */
class PlanStore {
  data = $state<Plan | null>(null);
  error = $state<string | null>(null);
  private timer: ReturnType<typeof setTimeout> | null = null;

  async load() {
    try {
      this.data = await planApi.get();
      this.error = null;
    } catch (e) {
      this.error = (e as Error).message;
    }
    if (this.timer) clearTimeout(this.timer);
    if (this.data?.job.running) this.timer = setTimeout(() => this.load(), 3000);
  }

  async run(fn: () => Promise<unknown>) {
    try {
      await fn();
    } catch (e) {
      this.error = (e as Error).message;
    }
    await this.load();
  }

  /** Block, in dem heute liegt */
  get current(): Block | undefined {
    const t = todayIso();
    return this.data?.blocks.find((b) => b.start_date <= t && t <= b.end_date);
  }

  get draft(): Block | undefined {
    return this.data?.blocks.find((b) => b.status === 'draft');
  }
}

export const planStore = new PlanStore();
