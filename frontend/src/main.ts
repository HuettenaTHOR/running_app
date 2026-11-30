import { mount } from 'svelte';
import '@fontsource/big-shoulders-display/600';
import '@fontsource/big-shoulders-display/800';
import '@fontsource-variable/public-sans';
import './app.css';
import './lib/device.svelte'; // Farbschema + Installations-Prompt früh abfangen
import App from './App.svelte';

const app = mount(App, { target: document.getElementById('app')! });

if ('serviceWorker' in navigator && import.meta.env.PROD) {
  navigator.serviceWorker.register('/sw.js');
}

export default app;
