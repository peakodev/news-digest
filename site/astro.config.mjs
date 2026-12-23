import { defineConfig } from 'astro/config';

// Scripts and styles stay in files, so the content security policy can forbid inline ones.
export default defineConfig({
  output: 'static',
  build: { inlineStylesheets: 'never' },
  vite: { build: { assetsInlineLimit: 0 } },
});
