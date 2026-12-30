# WaveStudio V1.0 — Backend API, WebSocket & FastMCP Contract

- **Schema Version**: `1.0.0`
- **Bind Address**: `127.0.0.1:<port>` (default `18765`, loopback only)
- **Sidecar Architecture**: Single Python 3.12 process hosting FastAPI REST + WebSocket + FastMCP Streamable HTTP (`/mcp`, mounted inside FastAPI `lifespan`), plus optional `--stdio` headless mode.

---

## 1. Security & Common Conventions

1. **Authentication**: On startup, the Electron host passes a random 256-bit `WAVESTUDIO_TOKEN` environment variable (or backend generates one and writes it to the session config). Every `/api/v1/*`, `/ws`, and `/mcp` request must present `Authorization: Bearer <token>` (WebSocket also accepts `?token=<token>`).
2. **Host & CORS Guard**: Strict `Host` header whitelist (`127.0.0.1:<port>`, `localhost:<port>`) to block DNS rebinding. Never emit `Access-Control-Allow-Origin: *`; allow only the local Electron/dev origin.
3. **Subprocess Injection Safety**: Zero shell interpolation (`shell=False`). Windows `formchk.exe` strictly forbids any leading `-` argument and asserts `output != input`.
4. **Unified Error Envelope**:
   ```json
   {
     "error": {
       "code": "INVALID_INPUT | ENGINE_NOT_CONFIGURED | NON_ASCII_WARNING | FORMCHK_FAILED | MULTIWFN_TIMEOUT | VMD_RENDER_FAILED | TASK_NOT_FOUND | UNAUTHORIZED",
       "message": "Human-readable error description",
       "details": {}
     }
   }
   ```

---

## 2. Unified World-Space Camera Convention (`Å`, Right-Handed)

Every layer of WaveStudio (`project.schema.json`, Three.js viewport, VMD `camera_sync.py`, and Blender Handoff `scene_spec.json`) shares **one single orthographic camera representation** in molecular world coordinates (Å):

```json
{
  "projection": "orthographic",
  "target": [0.0, 0.0, 0.0],
  "view_dir": [0.4226, 0.7424, 0.5198],
  "up": [0.0, 0.5736, -0.8192],
  "ortho_height_angstrom": 9.8,
  "aspect": 1.0
}
```

- `view_dir`: unit vector pointing **from `target` toward the camera** (`+Z_cam`).
- `right = normalize(cross(up, view_dir))` (`+X_cam`).
- `ortho_up = cross(view_dir, right)` (`+Y_cam`, re-orthogonalized).
- **Three.js mapping**:
  - `camera = OrthographicCamera(-h*aspect/2, h*aspect/2, h/2, -h/2, near, far)`
  - `camera.position = target + view_dir * dist`
  - `camera.up = ortho_up`
  - `camera.lookAt(target)`
- **VMD mapping (`camera_sync.py`)**:
  - Explicitly override all 4 matrices to defeat VMD auto-centering:
    - `center_matrix`: translate `-target` to origin
    - `rotate_matrix`: rows `[right, ortho_up, view_dir]` (4×4 homogeneous)
    - `scale_matrix`: uniform `scale = 1.0 / ortho_height_angstrom` (empirically calibrated on VMD 2.0.0a7 WIN64 with `display height 2.0`: 4.0 Å span at `s = 0.2` renders to exactly 320.0 px / 400 px = 80.0%)
    - `global_matrix`: identity 4×4
  - `display projection Orthographic`, `display height 2.0`, `display resize <w> <h>`.
- **Auto-Framing Rule**: When a new molecule/isosurface loads, compute projected bounding-box extents in the camera basis and set `ortho_height_angstrom = max(extent_y, extent_x / aspect) * (1.0 + 2.0 * margin_ratio)` (default `margin_ratio = 0.14`) so atoms/hydrogens never touch canvas edges.

---

## 3. REST Endpoints (`/api/v1`)

| Method & Path | Purpose | Request / Response Notes |
| :--- | :--- | :--- |
| `GET /api/v1/health` | Sidecar liveness & engine versions | Returns `{ status, version, multiwfn_ok, vmd_ok, vmd_renderer, formchk_ok, cubegen_ok }` |
| `GET /api/v1/config` | Read BYOB engine paths & defaults | Reads/validates `config.json` (never bundles EXEs) |
| `PUT /api/v1/config` | Save & probe BYOB paths | Runs lightweight version/bitness checks and returns probe status per binary |
| `POST /api/v1/files/check-path` | Check path existence & non-ASCII warning | `{ path }` → `{ exists, ext, size_bytes, non_ascii_warning: string \| null }` |
| `POST /api/v1/files/convert-chk` | Silent `.chk → .fchk` conversion | `{ chk_path, save_copy_beside_source?: false }` → `{ fchk_path, arch_used, elapsed_sec, sha_unchanged }` |
| `POST /api/v1/files/inspect` | Inspect wavefunction metadata | `{ file_path }` → `{ formula, atom_count, charge, multiplicity, basis_functions, total_energy_au, point_group, homo_index, lumo_index, gap_ev, pdb_path, orbitals[] }` |
| `POST /api/v1/tasks/analysis` | Queue Multiwfn/cubegen analysis | `{ workflow_id, input_file, params }` → `202 { task_id, status: "queued" }` |
| `POST /api/v1/tasks/render` | Queue VMD `TachyonInternal` render + compositing | `{ scene, camera, background, colorbar, render_settings }` → `202 { task_id, status: "queued" }` |
| `POST /api/v1/tasks/batch` | Queue homologous series batch | `{ input_files[], workflow_id, params, template_lock }` → `202 { task_id, status: "queued" }` |
| `GET /api/v1/tasks/{task_id}` | Poll structured task status | Returns `{ task_id, status, progress, step, elapsed_sec, summary, artifacts, error }` (never dumps raw stdout) |
| `DELETE /api/v1/tasks/{task_id}` | Cancel task & kill process tree | Kills child PID tree cleanly via Windows process/job handle |
| `POST /api/v1/mesh/isosurface` | Extract Marching Cubes mesh (with LOD) | `{ cube_path, isovalue, scalar_cube_path?, downsample?: 1 \| 2 }` → binary **`WSM1`** stream (`application/octet-stream`) |
| `POST /api/v1/plot2d/render` | Render 2D Matplotlib figure (single source of truth) | `{ curve_path, line_path?, plot_2d, format: "svg" \| "pdf" \| "png" }` → image bytes (`image/svg+xml` etc.) |
| `POST /api/v1/export/table` | Export structured results table | `{ rows[], columns[], format: "csv" \| "xlsx" \| "latex" }` → `{ output_path, content_preview? }` |
| `POST /api/v1/export/citations` | Generate `citations.bib` | `{ citation_keys[] }` → `{ output_path, bibtex }` |
| `POST /api/v1/export/blender-handoff` | Export self-contained Blender AI kit | `{ run_id, reference_figure_path, camera, background, output_dir? }` → `{ handoff_dir, prompt_path, scene_spec_path, files[] }` |
| `GET /api/v1/projects/state` | Fetch active workspace state | Returns full `.mwproj`-compatible JSON |
| `POST /api/v1/projects/save` | Save `.mwproj` snapshot | `{ path, project }` → `{ path, saved: true }` |
| `POST /api/v1/projects/load` | Load `.mwproj` snapshot | `{ path }` → `{ project, missing_files[], non_ascii_warning }` |

---

## 4. Binary Mesh Wire Format (`WSM1`)

Used by `POST /api/v1/mesh/isosurface` for fast streaming into Three.js `BufferGeometry` + GLSL 1D LUT coloring (`0 ms` colorbar/colormap updates on GPU):

| Offset | Type | Field | Description |
| :--- | :--- | :--- | :--- |
| `0` | `4 bytes` | `magic` | ASCII `"WSM1"` |
| `4` | `uint32 LE` | `version` | `1` |
| `8` | `uint32 LE` | `flags` | Bit `0`: has `scalars` (`Float32[]`); Bit `1`: signed-pair indicator |
| `12` | `uint32 LE` | `vertex_count` | Number of vertices `V` |
| `16` | `uint32 LE` | `index_count` | Number of triangle indices `I` (`I % 3 == 0`) |
| `20` | `float32[6] LE` | `bbox` | `[xmin, ymin, zmin, xmax, ymax, zmax]` in Å |
| `44` | `float32[3*V] LE` | `positions` | World coordinates (Å), converted from Bohr & non-orthogonal cube axes |
| `44 + 12*V` | `float32[3*V] LE` | `normals` | Unit vertex normals |
| `44 + 24*V` | `uint32[I] LE` | `indices` | Triangle indices |
| `44 + 24*V + 4*I` | `float32[V] LE` | `scalars` *(optional)* | Present iff `flags & 1`; raw scalar values (e.g., ESP in a.u.) |

---

## 5. WebSocket Protocol (`/ws`)

All messages are JSON envelopes: `{ "type": "<event>", "ts": "<iso8601>", "payload": { ... } }`.

### Server → Client
- `task.progress`: `{ task_id, progress: 0..100, step }`
- `task.log`: `{ task_id, stream: "stdout" | "stderr", line }`
- `task.completed`: `{ task_id, workflow_id, summary, artifacts }`
- `task.failed`: `{ task_id, code, message }`
- `workspace.state_patch`: `{ source: "mcp" | "backend", patch }` (live sync when AI modifies camera/isovalue/colors/hidden atoms)
- `viewport.capture_request`: `{ request_id, width_px, height_px, format: "png" }` (used by MCP `capture_viewport_preview`)

### Client → Server
- `workspace.camera_changed`: `{ camera }`
- `workspace.selection_changed`: `{ atom_indices[], extrema_id? }`
- `viewport.capture_response`: `{ request_id, ok, mime_type: "image/png", data_base64, error? }`

---

## 6. FastMCP Contract (`127.0.0.1:<port>/mcp` & `--stdio`)

Mounted in the same FastAPI process with `session_manager` wired into FastAPI `lifespan`.

### Resource
- `wavestudio://workspace/active`: JSON snapshot of the active molecule summary, camera pose, visible layers, background, colorbar, and latest task summaries.

### Tools (10)
| Tool | Inputs | Return | Notes |
| :--- | :--- | :--- | :--- |
| `inspect_wavefunction` | `file_path: str` | Concise JSON metadata (no raw log dump) | Auto-triggers `.chk → .fchk` if needed |
| `convert_chk_to_fchk` | `chk_path: str, save_copy_beside_source: bool = false` | `{ fchk_path, arch_used, elapsed_sec }` | Strict 2-arg Windows G16W safety |
| `run_analysis` | `workflow_id: str, input_file: str, params: dict = {}` | `{ task_id, status: "queued" }` | Async; prevents MCP timeouts |
| `get_task_status` | `task_id: str` | `{ status, progress, summary, artifacts, error? }` | Structured summary only |
| `update_viewport` | `camera?: dict, layer_patch?: dict, background?: dict, colorbar?: dict, hidden_atom_indices?: list[int]` | `{ applied: true, active_state }` | Broadcasts `workspace.state_patch` via WS |
| `capture_viewport_preview` | `width_px: int = 800, height_px: int = 800` | `ImageContent` (PNG) | **Fast loop (< 100 ms)**: Three.js canvas snapshot for AI framing/occlusion checks |
| `render_publication_figure` | `output_path?: str, width_px?: int, height_px?: int, aa_samples?: int, preview_max_dim: int = 1024` | `[ImageContent, TextContent(json)]` | **Final raytrace**: VMD 2.0 `TachyonInternal` + Difference Matting + Colorbar + custom background |
| `render_2d_spectrum` | `run_id: str, plot_2d?: dict, format: "svg" \| "pdf" \| "png" = "svg"` | `{ output_path }` (or PNG `ImageContent` preview) | Matplotlib single source of truth |
| `export_table_and_citations` | `run_id: str, table_format: "latex" \| "csv" \| "xlsx" = "latex"` | `{ table_path, citations_path, latex_preview? }` | Booktabs LaTeX + `citations.bib` |
| `export_blender_handoff` | `run_id: str, reference_figure_path: str` | `{ handoff_dir, prompt_path, scene_spec_path }` | Generates self-contained Blender AI refinement kit |
