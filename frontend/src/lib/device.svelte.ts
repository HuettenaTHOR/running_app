// Einstellungen, die nur für dieses Gerät gelten: Farbschema und Installation als App.

export type ThemeChoice = 'system' | 'light' | 'dark';
const KEY = 'theme';
const dark = window.matchMedia('(prefers-color-scheme: dark)');
const standalone = window.matchMedia('(display-mode: standalone)');

// Muss zu --bg in app.css passen (Statusleiste der installierten App)
const BAR = { light: '#e9edef', dark: '#11171c' };

type InstallPrompt = Event & { prompt(): Promise<void>; userChoice: Promise<{ outcome: 'accepted' | 'dismissed' }> };

class Device {
  theme = $state<ThemeChoice>((localStorage.getItem(KEY) as ThemeChoice) ?? 'system');
  installPrompt = $state<InstallPrompt | null>(null);
  installed = $state(standalone.matches || (navigator as { standalone?: boolean }).standalone === true);
  readonly ios = /iphone|ipad|ipod/i.test(navigator.userAgent) || (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1);

  constructor() {
    this.apply();
    dark.addEventListener('change', () => this.apply());
    standalone.addEventListener('change', (e) => (this.installed = e.matches));
    window.addEventListener('beforeinstallprompt', (e) => {
      e.preventDefault(); // eigener Knopf in den Einstellungen statt Browser-Leiste
      this.installPrompt = e as InstallPrompt;
    });
    window.addEventListener('appinstalled', () => {
      this.installed = true;
      this.installPrompt = null;
    });
  }

  setTheme(t: ThemeChoice) {
    this.theme = t;
    if (t === 'system') localStorage.removeItem(KEY);
    else localStorage.setItem(KEY, t);
    this.apply();
  }

  private apply() {
    const mode = this.theme === 'system' ? (dark.matches ? 'dark' : 'light') : this.theme;
    document.documentElement.dataset.theme = mode;
    document.querySelector('meta[name="theme-color"]')?.setAttribute('content', BAR[mode]);
  }

  async install() {
    const p = this.installPrompt;
    if (!p) return;
    await p.prompt();
    const { outcome } = await p.userChoice;
    if (outcome === 'accepted') this.installed = true;
    this.installPrompt = null; // ein Prompt ist nur einmal verwendbar
  }
}

export const device = new Device();
