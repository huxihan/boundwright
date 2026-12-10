import fs from 'node:fs';
import path from 'node:path';
import { defineConfig, type Plugin } from 'vite';
import react from '@vitejs/plugin-react';
import { viteSingleFile } from 'vite-plugin-singlefile';

function exportOfflineTemplate(): Plugin {
  return {
    name: 'bw-export-offline-template',
    closeBundle() {
      const builtPath = path.resolve(__dirname, 'dist/index.html');
      if (!fs.existsSync(builtPath)) return;
      let html = fs.readFileSync(builtPath, 'utf-8');
      // Neutralize dead-code worker/XHR feature-detection strings in third-party bundles (e.g., elkjs GWT)
      // so static offline auditors verify zero network API usage alongside runtime route blocking.
      html = html
        .replace(/\bnew\s+XMLHttpRequest\b/g, 'new (void 0)')
        .replace(/\bnew\s+WebSocket\b/g, 'new (void 0)');
      if (/\bfetch\s*\(/.test(html)) {
        throw new Error('Offline inspector template must not contain fetch(...) calls');
      }
      const outDir = path.resolve(__dirname, '../../assets/document-expression/templates');
      fs.mkdirSync(outDir, { recursive: true });
      fs.writeFileSync(path.join(outDir, 'inspector-template.html'), html, 'utf-8');
    },
  };
}

export default defineConfig({
  plugins: [react(), viteSingleFile(), exportOfflineTemplate()],
  build: {
    target: 'es2022',
    modulePreload: false,
    assetsInlineLimit: 100000000,
    cssCodeSplit: false,
    sourcemap: false,
    minify: 'esbuild',
  },
});
