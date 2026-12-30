export type Vec3 = [number, number, number]

export interface EngineConfig {
  multiwfn_exe: string
  vmd_exe: string
  tachyon_exe: string
  g16w_dir: string
  formchk_exe: string
  formchk32_exe: string
  cubegen_exe: string
  nthreads: number
  runs_dir: string
  mcp_enabled: boolean
}

export interface EngineProbes {
  status?: string
  version?: string
  multiwfn_ok: boolean
  multiwfn_arch: string
  vmd_ok: boolean
  vmd_arch: string
  vmd_version: string | null
  vmd_renderer: string
  tachyon_external_ok: boolean
  formchk_ok: boolean
  formchk_arch: string
  formchk32_ok: boolean
  cubegen_ok: boolean
  cubegen_arch: string
}

export interface Atom {
  index: number
  element: string
  x: number
  y: number
  z: number
  color_hex: string
}

export interface Bond {
  a: number
  b: number
  length_ang: number
}

export interface MoleculeSummary {
  formula?: string | null
  atom_count?: number | null
  charge?: number | null
  multiplicity?: number | null
  basis_functions?: number | null
  total_energy_au?: number | null
  point_group?: string | null
  homo_index?: number | null
  homo_energy_au?: number | null
  lumo_index?: number | null
  lumo_energy_au?: number | null
  gap_ev?: number | null
}

export interface CameraPose {
  projection: 'orthographic'
  target: Vec3
  view_dir: Vec3
  up: Vec3
  ortho_height_angstrom: number
  aspect: number
}

export interface CameraBookmark {
  id: string
  label: string
  pose: CameraPose
}

export interface CameraState extends CameraPose {
  bookmarks: CameraBookmark[]
}

export interface OrbitalLayer {
  id: string
  type: 'orbital_isosurface'
  name: string
  visible: boolean
  orbital_selector: string
  orbital_index?: number | null
  cube_file: string
  isovalue: number
  positive_color: string
  negative_color: string
  opacity: number
  material: 'translucent' | 'glossy' | 'opaque' | 'glass'
  dual_sign?: boolean
}

export interface EspLayer {
  id: string
  type: 'esp_mapped_surface'
  name: string
  visible: boolean
  density_cube: string
  esp_cube: string
  extrema_pdb?: string | null
  density_isovalue: number
  colormap: 'RWB' | 'BWR' | 'BGR' | 'RdBu_r' | 'viridis' | 'coolwarm'
  color_range: [number, number]
  unit: 'kcal/mol' | 'a.u.' | 'eV'
  symmetric_lock: boolean
  opacity: number
  material: 'glossy' | 'translucent' | 'opaque' | 'ao_shiny'
  show_extrema: boolean
}

export interface DualCubeLayer {
  id: string
  type: 'dual_cube_isosurface'
  name: string
  visible: boolean
  cube_a: string
  cube_b: string
  label_a: string
  label_b: string
  isovalue: number
  color_a: string
  color_b: string
  opacity: number
  material: 'translucent' | 'glossy' | 'opaque' | 'glass'
  dual_sign?: boolean
}

export interface BcpPoint {
  cp_index: number
  cp_type?: string
  x: number
  y: number
  z: number
  rho_au?: number | null
  ellipticity?: number | null
}

export interface BcpOverlayLayer {
  id: string
  type: 'qtaim_bcp_overlay'
  name: string
  visible: boolean
  cps_pdb: string
  bcp_points: BcpPoint[]
  paths_pdb?: string | null
  bond_paths?: Vec3[][]
  show_paths?: boolean
  path_color?: string
  rcp_color?: string
  ccp_color?: string
  sphere_radius: number
  color: string
}

export type LayerSpec = OrbitalLayer | EspLayer | DualCubeLayer | BcpOverlayLayer

export interface GeometryMeasurement {
  id: string
  kind: 'distance' | 'angle' | 'dihedral'
  atom_indices: number[]
  label?: string | null
  color: string
}

export interface BondValueLabel {
  atom_a: number
  atom_b: number
  text: string
  color: string
}

export interface SceneSpec {
  molecule_style: 'cpk' | 'licorice' | 'ball_and_stick' | 'hidden'
  atom_scale: number
  bond_radius: number
  hidden_atom_indices: number[]
  label_all_atoms: boolean
  labeled_atom_indices: number[]
  label_format: 'element' | 'element_index'
  label_hide_hydrogen: boolean
  measurements: GeometryMeasurement[]
  atom_value_labels: Record<string, string>
  bond_value_labels: BondValueLabel[]
  layers: LayerSpec[]
}

export interface GradientSpec {
  type: 'linear' | 'radial'
  start_color: string
  end_color: string
  angle_deg: number
}

export interface ImageBgSpec {
  path: string
  fit: 'cover' | 'contain' | 'stretch'
  blur_px: number
  brightness: number
}

export interface BackgroundSpec {
  mode: 'white' | 'transparent' | 'solid' | 'gradient' | 'image'
  solid_color?: string | null
  gradient?: GradientSpec | null
  image?: ImageBgSpec | null
}

export interface ColorbarSpec {
  enabled: boolean
  position: 'right' | 'bottom'
  title: string
  unit: 'kcal/mol' | 'a.u.' | 'eV'
  ticks: number
  text_color_mode: 'auto' | 'dark' | 'light'
  transparent_overlay: boolean
}

export interface RenderSettings {
  engine: 'vmd_tachyon_internal' | 'vmd_tachyon_external'
  width_px: number
  height_px: number
  dpi: 300 | 600
  aa_samples: number
  ao_enabled: boolean
  ao_samples: number
  autocrop: boolean
  padding_px: number
  margin_ratio: number
  output_format: 'png' | 'tiff'
}

export interface Plot2DSettings {
  kind: 'uvvis' | 'ecd' | 'ir' | 'tdos' | 'nci_scatter' | 'cohp' | 'dos_cohp' | 'plane2d' | 'tdm' | 'ifct'
  journal_preset: 'acs_single' | 'acs_double' | 'nature_single' | 'nature_double' | 'rsc_single' | 'rsc_double'
  broadening: 'gaussian' | 'lorentzian'
  fwhm: number
  x_unit: 'nm' | 'eV' | 'cm^-1' | 'a.u.'
  x_range?: [number, number] | null
  invert_x: boolean
  show_sticks: boolean
  show_fill: boolean
  show_homo_line: boolean
  line_color: string
  stick_color: string
  use_mathtext: true
  annotate_peaks: boolean
  max_peak_labels: number
  exp_overlay_path?: string | null
  exp_overlay_label: string
  exp_overlay_color: string
  exp_normalize: boolean
  recompute_broadening: boolean
  show_opdos?: boolean
  shift_to_fermi?: boolean
  pdos_labels?: string[]
  d_band_center?: number | null
  d_band_label?: string | null
  icohp_ev?: number | null
  cohp_curve_path?: string | null
  cohp_line_path?: string | null
  dos_view_mode?: 'dos' | 'cohp' | 'dos_cohp'
  plane_func?: string
  plane_colormap?: string
  plane_show_contours?: boolean
  plane_show_atoms?: boolean
  plane_pdb_path?: string | null
  matrix_labels?: string[]
  matrix_subtitle?: string | null
}

export interface TaskEntry {
  task_id: string
  workflow_id: string
  status: 'queued' | 'running' | 'completed' | 'failed' | 'cancelled'
  progress: number
  step: string
  created_at: string
  elapsed_sec: number
  summary: Record<string, unknown>
  artifacts: Record<string, string>
  error?: string | null
}

export interface LogEntry {
  id: number
  ts: string
  task_id: string
  stream: 'stdout' | 'stderr' | 'info'
  line: string
}

export type ViewMode = '3d' | '2d' | 'compare'
export type WorkflowId =
  | 'module1_orbital'
  | 'module2_esp'
  | 'module3_igmh_nci'
  | 'module4_hole_electron'
  | 'module5_qtaim_charges'
  | 'module5_grid_diff'
  | 'module5_cdft'
  | 'module5_plane2d'
  | 'module6_uvvis'
  | 'module6_ecd'
  | 'module6_ir'
  | 'module6_tdos'
  | 'module7_reaction_profile'

export interface ReactionPointInput {
  file_path?: string | null
  label: string
  manual_energy?: number | null
  rot_x?: number | null
  rot_y?: number | null
  rot_z?: number | null
}

export interface ReactionStepInput {
  kind: 'irc' | 'plateau'
  reactant: ReactionPointInput
  ts?: ReactionPointInput | null
  product: ReactionPointInput
  irc_file?: string | null
  irc_reverse_file?: string | null
  stitch_with_prev: boolean
  energy_offset: number
}

export interface ReactionPathwayInput {
  name: string
  color: string
  line_style: 'solid' | 'dashed' | 'dashdot'
  steps: ReactionStepInput[]
}

export interface ReactionProfileRequest {
  steps?: ReactionStepInput[]
  pathways?: ReactionPathwayInput[]
  energy_type: 'scf' | 'g' | 'zpe' | 'h'
  unit: 'kcal/mol' | 'eV'
  journal_preset: 'acs_single' | 'acs_double' | 'nature_single' | 'nature_double' | 'rsc_single' | 'rsc_double'
  structure_layout: 'strip_top' | 'inline'
  show_structures: boolean
  show_barriers: boolean
  show_ts_bond_lengths?: boolean
  title?: string | null
  dpi: 300 | 600
  line_color?: string
  plateau_color?: string
  structure_renderer?: 'python_fast' | 'vmd_raytrace'
  structure_rot_x?: number
  structure_rot_y?: number
  structure_rot_z?: number
}

export interface IrcTrajectoryFrame {
  index: number
  rxcoord: number
  energy_au: number
  rel_energy_kcal: number
  coords: Array<[number, number, number]>
  bonds: Bond[]
}

export interface IrcTrajectoryData {
  n_frames: number
  ts_index: number
  flipped: boolean
  elements: string[]
  atom_colors: string[]
  auto_camera: CameraPose
  frames: IrcTrajectoryFrame[]
}

export interface PanelItem {
  id: string
  path: string
  label?: string
  caption?: string
}

export interface PanelComposeRequest {
  items: Array<{ path: string; label?: string | null; caption?: string | null }>
  layout: '1x2' | '2x1' | '2x2' | '1x3' | '3x1' | '2x3' | '3x2' | 'auto'
  journal_preset: 'acs_double' | 'nature_double' | 'rsc_double' | 'acs_single'
  label_style: '(a)' | 'a' | 'A' | '(A)' | 'none'
  label_position: 'top_left_inside' | 'top_left_outside'
  dpi: 300 | 600
  padding_px: number
  background_color: string
  title?: string | null
}

export interface PanelComposeResult {
  run_id: string
  output_dir: string
  artifacts: { png: string; pdf: string; svg: string }
  rows: number
  cols: number
  count: number
}

export interface RunsStorageSummary {
  runs_dir: string
  total_bytes: number
  total_files: number
  run_folders: number
  temp_grid_bytes: number
  temp_grid_files: number
  final_artifact_bytes: number
  final_artifact_files: number
}

export interface ReactionProfileResult {
  run_id: string
  output_dir: string
  artifacts: { svg: string; pdf: string; png: string }
  columns: string[]
  rows: Array<Record<string, unknown>>
  warnings: string[]
  validation: Array<Record<string, unknown>>
  renderer_used?: string
}

export interface ProjectState {
  schema_version: '1.0.0'
  project_id: string
  name: string
  created_at: string
  updated_at: string
  source: {
    primary_file: string
    converted_fchk?: string | null
    auxiliary_files: string[]
    non_ascii_warning?: string | null
    molecule_summary?: MoleculeSummary | null
  }
  camera: CameraState
  scene: SceneSpec
  background: BackgroundSpec
  colorbar: ColorbarSpec
  render_settings: RenderSettings
  plot_2d?: Plot2DSettings | null
  reaction_profile?: ReactionProfileRequest | null
  runs: Array<{
    run_id: string
    workflow_id: string
    output_dir: string
    status: string
    created_at: string
    elapsed_sec?: number | null
    artifacts: Record<string, string>
    summary: Record<string, unknown>
    citations_used: string[]
  }>
}
