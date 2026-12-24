import { defineConfig } from 'astro/config';

// Scripts and styles stay in files, so the content security policy can forbid inline ones.
export default defineConfig({
  output: 'static',
  // GitHub Pages serves the site from /<repository>/, an own domain from /.
  base: process.env.BASE_PATH || '/',
  build: { inlineStylesheets: 'never' },
  vite: { build: { assetsInlineLimit: 0 } },
});
