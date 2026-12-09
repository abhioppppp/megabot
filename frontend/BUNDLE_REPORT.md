# Bundle size report

Measured with `npm run build` (Vite 8, gzip sizes as reported by Vite). Warn when the main JS chunk grows by more than 150 KB gzipped over the baseline.

| Stage | Main JS (raw) | Main JS (gzip) | Lazy chunks (gzip) | CSS (gzip) | Delta main JS (gzip) |
| --- | --- | --- | --- | --- | --- |
| Baseline (before UI reform) | 1,711 KB | 527.0 KB | none | 20.0 KB | 0 |
| Stage 1: foundation | 1,759.8 KB | 544.6 KB | UiKitPage 41.3 KB | 22.5 KB | +17.6 KB |
| Stage 2: app shell | 1,832.6 KB | 567.1 KB | UiKitPage 28.5 KB | 22.9 KB | +40.1 KB |
| Stage 3: chat experience | 1,856.0 KB | 573.8 KB | UiKitPage 27.6 KB | 23.5 KB | +46.8 KB |
| Stage 4: documents manager | 1,932.0 KB | 596.6 KB | UiKitPage 19.8 KB | 24.3 KB | +69.6 KB |
| Stage 5: settings and system status | 1,946.9 KB | 600.8 KB | UiKitPage 19.8 KB | 24.4 KB | +73.8 KB |
| Stage 6: accessibility, performance, tests | 598.6 KB | 190.3 KB | MarkdownRenderer 51.3 KB, rehype-highlight 53.4 KB, GraphTab 79.8 KB, BarChart 114.4 KB, virtual rows 11.3 KB, and smaller ones | 21.5 KB | -336.7 KB |

Stage 2 note: cmdk, the Radix dialog and dropdown menu, and `@mantine/hooks` moved from the UI kit chunk into the main chunk because the shell now uses them on every page, so the UI kit chunk shrank.

Stage 3 note: no new dependencies. The Radix hover card and the code highlighter were already installed; the main chunk grew 6.7 KB gzipped for the chat actions, source previews, welcome screen and error banners.

Stage 4 note: added `react-dropzone`. The Radix select, checkbox and tabs moved from the UI kit chunk into the main chunk because the documents manager uses them on a normal page, so the UI kit chunk shrank by 7.8 KB. The main chunk grew 22.8 KB gzipped this stage.

Stage 5 note: no new dependencies. The settings tabs, the models view and the sidebar system status popover added 4.2 KB gzipped to the main chunk. The old health dots component was removed.

Stage 6 note: added `@tanstack/react-virtual` and `@playwright/test` (dev only). No dependencies were removed: every remaining package is imported, and `shadcn` is a dev dependency. The main chunk fell from 600.8 KB to 190.3 KB gzipped because these now load lazily:

- routes: the documents, settings and login pages
- the trace panel and its React Flow graph
- the Recharts charts and the code highlighter, including its theme CSS
- the markdown renderer with citation previews, and the answer extras (source chips and charts); both are preloaded when the chat view mounts
- the virtual list code, needed only past 200 items
- the command palette, the shortcuts dialog and the documents sheet
- `motion`, which only the UI kit page uses

The primary Inter font is preloaded from the HTML.
