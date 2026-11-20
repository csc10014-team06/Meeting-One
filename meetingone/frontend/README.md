# frontend

React + Vite + TypeScript, Tailwind (tokens + CSS từ `prototype/meetingone-v2.html`), TanStack Query, React Router, Radix.

- `npm run dev` → http://localhost:3000 (proxy `/api` → :8000). `VITE_MOCK=1 npm run dev`: chạy không cần backend (MSW + `data/samples`).
- `npm run gen:api` sau khi sửa `docs/openapi.yaml` (sinh `src/api/schema.d.ts`).
- `npm run typecheck`, `npm test`, `npm run build` (bản build được backend phục vụ ở :8000).

`src/`: `api/` (client, hooks, types sinh từ OpenAPI), `app/` (router, auth guard, shell), `player/` (một `<audio>` chung, phát bằng chứng),
`features/` (auth, meetings, review, tasks, profile), `ui/` (component theo tên khối trong Figma), `strings.vi.ts` (toàn bộ chữ trên giao diện).
