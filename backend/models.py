"""Pydantic v2 models matching schemas/project.schema.json and schemas/api_contract.md."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Annotated, Any, Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class MoleculeSummary(StrictModel):
    formula: str | None = None
    atom_count: int | None = Field(default=None, ge=1)
    charge: float | None = None
    multiplicity: int | None = Field(default=None, ge=1)
    basis_functions: int | None = Field(default=None, ge=1)
    total_energy_au: float | None = None
    point_group: str | None = None
    homo_index: int | None = Field(default=None, ge=1)
    homo_energy_au: float | None = None
    lumo_index: int | None = Field(default=None, ge=1)
    lumo_energy_au: float | None = None
    gap_ev: float | None = None


class SourceSpec(StrictModel):
    primary_file: str = Field(min_length=1)
    converted_fchk: str | None = None
    auxiliary_files: list[str] = Field(default_factory=list)
    non_ascii_warning: str | None = None
    molecule_summary: MoleculeSummary | None = None


class CameraPose(StrictModel):
    projection: Literal["orthographic"] = "orthographic"
    target: tuple[float, float, float] = (0.0, 0.0, 0.0)
    view_dir: tuple[float, float, float] = (0.35, 0.72, 0.60)
    up: tuple[float, float, float] = (0.0, 0.64, -0.77)
    ortho_height_angstrom: float = Field(default=10.0, gt=0)
    aspect: float = Field(default=1.0, gt=0)


class CameraBookmark(StrictModel):
    id: str = Field(min_length=1)
    label: str = Field(min_length=1)
    pose: CameraPose


class CameraState(CameraPose):
    bookmarks: list[CameraBookmark] = Field(default_factory=list)


class OrbitalLayer(StrictModel):
    id: str = Field(min_length=1)
    type: Literal["orbital_isosurface"] = "orbital_isosurface"
    name: str = Field(min_length=1)
    visible: bool = True
    orbital_selector: str = "h"
    orbital_index: int | None = Field(default=None, ge=1)
    cube_file: str = Field(min_length=1)
    isovalue: float = Field(default=0.04, gt=0, le=1.0)
    positive_color: str = Field(default="#2473D9", pattern=r"^#[0-9A-Fa-f]{6}$")
    negative_color: str = Field(default="#E66B1A", pattern=r"^#[0-9A-Fa-f]{6}$")
    opacity: float = Field(default=0.80, ge=0.05, le=1.0)
    material: Literal["translucent", "glossy", "opaque", "glass"] = "translucent"
    dual_sign: bool = True


class EspLayer(StrictModel):
    id: str = Field(min_length=1)
    type: Literal["esp_mapped_surface"] = "esp_mapped_surface"
    name: str = Field(min_length=1)
    visible: bool = True
    density_cube: str = Field(min_length=1)
    esp_cube: str = Field(min_length=1)
    extrema_pdb: str | None = None
    density_isovalue: float = Field(default=0.001, gt=0, le=2.0)
    colormap: Literal["RWB", "BWR", "BGR", "RdBu_r", "viridis", "coolwarm"] = "RWB"
    color_range: tuple[float, float] = (-18.83, 18.83)
    unit: Literal["kcal/mol", "a.u.", "eV"] = "kcal/mol"
    symmetric_lock: bool = True
    opacity: float = Field(default=0.68, ge=0.05, le=1.0)
    material: Literal["glossy", "translucent", "opaque", "ao_shiny"] = "glossy"
    show_extrema: bool = True


class DualCubeLayer(StrictModel):
    id: str = Field(min_length=1)
    type: Literal["dual_cube_isosurface"] = "dual_cube_isosurface"
    name: str = Field(min_length=1)
    visible: bool = True
    cube_a: str = Field(min_length=1)
    cube_b: str = Field(min_length=1)
    label_a: str = "Hole"
    label_b: str = "Electron"
    isovalue: float = Field(default=0.002, gt=0, le=1.0)
    color_a: str = Field(default="#2563EB", pattern=r"^#[0-9A-Fa-f]{6}$")
    color_b: str = Field(default="#10B981", pattern=r"^#[0-9A-Fa-f]{6}$")
    opacity: float = Field(default=0.78, ge=0.05, le=1.0)
    material: Literal["translucent", "glossy", "opaque", "glass"] = "translucent"


class BcpPoint(StrictModel):
    cp_index: int = Field(ge=1)
    cp_type: str = "(3,-1)"
    x: float
    y: float
    z: float
    rho_au: float | None = None
    ellipticity: float | None = None


class BcpOverlayLayer(StrictModel):
    id: str = Field(min_length=1)
    type: Literal["qtaim_bcp_overlay"] = "qtaim_bcp_overlay"
    name: str = Field(min_length=1)
    visible: bool = True
    cps_pdb: str = Field(min_length=1)
    bcp_points: list[BcpPoint] = Field(default_factory=list)
    paths_pdb: str | None = None
    bond_paths: list[list[tuple[float, float, float]]] = Field(default_factory=list)
    show_paths: bool = True
    path_color: str = Field(default="#F59E0B", pattern=r"^#[0-9A-Fa-f]{6}$")
    rcp_color: str = Field(default="#EAB308", pattern=r"^#[0-9A-Fa-f]{6}$")
    ccp_color: str = Field(default="#22C55E", pattern=r"^#[0-9A-Fa-f]{6}$")
    sphere_radius: float = Field(default=0.16, ge=0.05, le=0.5)
    color: str = Field(default="#F97316", pattern=r"^#[0-9A-Fa-f]{6}$")


LayerSpec = Annotated[
    OrbitalLayer | EspLayer | DualCubeLayer | BcpOverlayLayer,
    Field(discriminator="type"),
]


class GeometryMeasurement(StrictModel):
    id: str = Field(min_length=1)
    kind: Literal["distance", "angle", "dihedral"]
    atom_indices: list[int] = Field(min_length=2, max_length=4)
    label: str | None = None
    color: str = Field(default="#F59E0B", pattern=r"^#[0-9A-Fa-f]{6}$")


class BondValueLabel(StrictModel):
    atom_a: int = Field(ge=0)
    atom_b: int = Field(ge=0)
    text: str
    color: str = Field(default="#0284C7", pattern=r"^#[0-9A-Fa-f]{6}$")


class SceneSpec(StrictModel):
    molecule_style: Literal["cpk", "licorice", "ball_and_stick", "hidden"] = "cpk"
    atom_scale: float = Field(default=0.8, ge=0.1, le=2.5)
    bond_radius: float = Field(default=0.28, ge=0.02, le=0.8)
    hidden_atom_indices: list[int] = Field(default_factory=list)
    label_all_atoms: bool = False
    labeled_atom_indices: list[int] = Field(default_factory=list)
    label_format: Literal["element", "element_index"] = "element"
    label_hide_hydrogen: bool = False
    measurements: list[GeometryMeasurement] = Field(default_factory=list)
    atom_value_labels: dict[str, str] = Field(default_factory=dict)
    bond_value_labels: list[BondValueLabel] = Field(default_factory=list)
    layers: list[LayerSpec] = Field(default_factory=list)


class GradientSpec(StrictModel):
    type: Literal["linear", "radial"] = "linear"
    start_color: str = Field(default="#0F172A", pattern=r"^#[0-9A-Fa-f]{6}$")
    end_color: str = Field(default="#1E3252", pattern=r"^#[0-9A-Fa-f]{6}$")
    angle_deg: float = Field(default=180.0, ge=0.0, le=360.0)


class ImageBgSpec(StrictModel):
    path: str = Field(min_length=1)
    fit: Literal["cover", "contain", "stretch"] = "cover"
    blur_px: float = Field(default=0.0, ge=0.0, le=60.0)
    brightness: float = Field(default=1.0, ge=0.1, le=2.5)


class BackgroundSpec(StrictModel):
    mode: Literal["white", "transparent", "solid", "gradient", "image"] = "white"
    solid_color: str | None = Field(default=None, pattern=r"^#[0-9A-Fa-f]{6}$")
    gradient: GradientSpec | None = None
    image: ImageBgSpec | None = None


class ColorbarSpec(StrictModel):
    enabled: bool = False
    position: Literal["right", "bottom"] = "right"
    title: str = "ESP"
    unit: Literal["kcal/mol", "a.u.", "eV"] = "kcal/mol"
    ticks: int = Field(default=5, ge=3, le=9)
    text_color_mode: Literal["auto", "dark", "light"] = "auto"
    transparent_overlay: bool = True


class RenderSettings(StrictModel):
    engine: Literal["vmd_tachyon_internal", "vmd_tachyon_external"] = "vmd_tachyon_internal"
    width_px: int = Field(default=1200, ge=256, le=8192)
    height_px: int = Field(default=1200, ge=256, le=8192)
    dpi: Literal[300, 600] = 300
    aa_samples: int = Field(default=12, ge=1, le=32)
    ao_enabled: bool = True
    ao_samples: int = Field(default=12, ge=1, le=32)
    autocrop: bool = True
    padding_px: int = Field(default=40, ge=0, le=400)
    margin_ratio: float = Field(default=0.14, ge=0.02, le=0.4)
    output_format: Literal["png", "tiff"] = "png"


class Plot2DSettings(StrictModel):
    kind: Literal["uvvis", "ecd", "ir", "tdos", "nci_scatter", "cohp", "dos_cohp", "plane2d", "tdm", "ifct"] = "uvvis"
    journal_preset: Literal[
        "acs_single",
        "acs_double",
        "nature_single",
        "nature_double",
        "rsc_single",
        "rsc_double",
    ] = "acs_single"
    broadening: Literal["gaussian", "lorentzian"] = "gaussian"
    fwhm: float = Field(default=0.4, gt=0)
    x_unit: Literal["nm", "eV", "cm^-1", "a.u."] = "nm"
    x_range: tuple[float, float] | None = None
    invert_x: bool = False
    show_sticks: bool = True
    show_fill: bool = True
    show_homo_line: bool = False
    line_color: str = Field(default="#1F4E79", pattern=r"^#[0-9A-Fa-f]{6}$")
    stick_color: str = Field(default="#C0392B", pattern=r"^#[0-9A-Fa-f]{6}$")
    use_mathtext: Literal[True] = True
    annotate_peaks: bool = False
    max_peak_labels: int = Field(default=5, ge=1, le=12)
    exp_overlay_path: str | None = None
    exp_overlay_label: str = "Experimental"
    exp_overlay_color: str = Field(default="#111827", pattern=r"^#[0-9A-Fa-f]{6}$")
    exp_normalize: bool = True
    recompute_broadening: bool = False
    show_opdos: bool = False
    shift_to_fermi: bool = False
    pdos_labels: list[str] = Field(default_factory=list)
    d_band_center: float | None = None
    d_band_label: str | None = None
    icohp_ev: float | None = None
    cohp_curve_path: str | None = None
    cohp_line_path: str | None = None
    dos_view_mode: Literal["dos", "cohp", "dos_cohp"] = "dos"
    plane_func: str = "elf"
    plane_colormap: str = "jet"
    plane_show_contours: bool = True
    plane_show_atoms: bool = True
    plane_pdb_path: str | None = None
    matrix_labels: list[str] = Field(default_factory=list)
    matrix_subtitle: str | None = None


class RunRecord(StrictModel):
    run_id: str
    workflow_id: str
    output_dir: str
    status: Literal["queued", "running", "completed", "failed", "cancelled"]
    created_at: str = Field(default_factory=utc_now_iso)
    elapsed_sec: float | None = Field(default=None, ge=0)
    artifacts: dict[str, str] = Field(default_factory=dict)
    summary: dict[str, Any] = Field(default_factory=dict)
    citations_used: list[str] = Field(default_factory=list)


class BatchTemplate(StrictModel):
    lock_camera: bool = True
    lock_isovalue: bool = True
    lock_color_range: bool = True
    lock_background: bool = True
    lock_colorbar: bool = True


class ProjectState(StrictModel):
    schema_version: Literal["1.0.0"] = "1.0.0"
    project_id: str = Field(default_factory=lambda: f"proj_{uuid4().hex[:8]}")
    name: str = "Untitled WaveStudio Project"
    created_at: str = Field(default_factory=utc_now_iso)
    updated_at: str = Field(default_factory=utc_now_iso)
    source: SourceSpec = Field(default_factory=lambda: SourceSpec(primary_file="unloaded"))
    camera: CameraState = Field(default_factory=CameraState)
    scene: SceneSpec = Field(default_factory=SceneSpec)
    background: BackgroundSpec = Field(default_factory=BackgroundSpec)
    colorbar: ColorbarSpec = Field(default_factory=ColorbarSpec)
    render_settings: RenderSettings = Field(default_factory=RenderSettings)
    plot_2d: Plot2DSettings | None = None
    reaction_profile: "ReactionProfileRequest | None" = None
    runs: list[RunRecord] = Field(default_factory=list)
    batch_template: BatchTemplate = Field(default_factory=BatchTemplate)


# --- REST Request Models ---


class PathCheckRequest(BaseModel):
    path: str


class ConvertChkRequest(BaseModel):
    chk_path: str
    save_copy_beside_source: bool = False


class InspectRequest(BaseModel):
    file_path: str


class AnalysisTaskRequest(BaseModel):
    workflow_id: str
    input_file: str
    params: dict[str, Any] = Field(default_factory=dict)


class RenderTaskRequest(BaseModel):
    molecule_pdb: str | None = None
    scene: SceneSpec | None = None
    camera: CameraPose | None = None
    background: BackgroundSpec | None = None
    colorbar: ColorbarSpec | None = None
    render_settings: RenderSettings | None = None
    output_path: str | None = None


class BatchTaskRequest(BaseModel):
    input_files: list[str] = Field(min_length=1)
    workflow_id: str
    params: dict[str, Any] = Field(default_factory=dict)
    template_lock: BatchTemplate | None = None
    auto_render: bool = True
    camera: CameraPose | None = None
    background: BackgroundSpec | None = None
    colorbar: ColorbarSpec | None = None
    render_settings: RenderSettings | None = None
    output_dir: str | None = None


class FmoGridRequest(StrictModel):
    input_file: str = Field(min_length=1)
    selectors: list[str] = Field(default_factory=lambda: ["h-1", "h", "l", "l+1"], min_length=2, max_length=6)
    grid_quality: Literal[1, 2, 3] = 2
    isovalue: float = Field(default=0.04, gt=0, le=1.0)
    positive_color: str = Field(default="#2473D9", pattern=r"^#[0-9A-Fa-f]{6}$")
    negative_color: str = Field(default="#E66B1A", pattern=r"^#[0-9A-Fa-f]{6}$")
    opacity: float = Field(default=0.82, ge=0.05, le=1.0)
    material: Literal["translucent", "glossy", "opaque", "glass"] = "translucent"
    layout: Literal["2x2", "ladder"] = "2x2"
    camera: CameraPose | None = None
    background: BackgroundSpec | None = None
    render_settings: RenderSettings | None = None
    scene: SceneSpec | None = None
    output_path: str | None = None


class MeshIsosurfaceRequest(BaseModel):
    cube_path: str
    isovalue: float
    scalar_cube_path: str | None = None
    downsample: Literal[1, 2] = 1


class Plot2DRenderRequest(BaseModel):
    curve_path: str
    line_path: str | None = None
    plot_2d: Plot2DSettings = Field(default_factory=Plot2DSettings)
    title: str | None = None
    homo_energy: float | None = None
    format: Literal["svg", "pdf", "png"] = "svg"


class ExportTableRequest(BaseModel):
    rows: list[dict[str, Any]]
    columns: list[str] | None = None
    format: Literal["csv", "xlsx", "latex"] = "latex"
    caption: str = "WaveStudio Analysis Results"
    output_path: str | None = None


class ExportCitationsRequest(BaseModel):
    citation_keys: list[str]
    output_path: str | None = None


class ExportBlenderHandoffRequest(BaseModel):
    run_id: str
    reference_figure_path: str
    camera: CameraPose | None = None
    background: BackgroundSpec | None = None
    output_dir: str | None = None


class ProjectSaveRequest(BaseModel):
    path: str
    project: ProjectState | None = None


class ProjectLoadRequest(BaseModel):
    path: str


class ReactionPointInput(StrictModel):
    file_path: str | None = None
    label: str = ""
    manual_energy: float | None = None
    rot_x: float | None = Field(default=None, ge=-180.0, le=180.0)
    rot_y: float | None = Field(default=None, ge=-180.0, le=180.0)
    rot_z: float | None = Field(default=None, ge=-180.0, le=180.0)


class ReactionStepInput(StrictModel):
    kind: Literal["irc", "plateau"] = "plateau"
    reactant: ReactionPointInput = Field(default_factory=ReactionPointInput)
    ts: ReactionPointInput | None = None
    product: ReactionPointInput = Field(default_factory=ReactionPointInput)
    irc_file: str | None = None
    irc_reverse_file: str | None = None
    stitch_with_prev: bool = True
    energy_offset: float = 0.0


class ReactionPathwayInput(StrictModel):
    name: str = "Path A"
    color: str = Field(default="#1D4ED8", pattern=r"^#[0-9A-Fa-f]{6}$")
    line_style: Literal["solid", "dashed", "dashdot"] = "solid"
    steps: list[ReactionStepInput] = Field(min_length=1)


class ReactionProfileRequest(StrictModel):
    steps: list[ReactionStepInput] = Field(default_factory=list)
    pathways: list[ReactionPathwayInput] = Field(default_factory=list)
    energy_type: Literal["scf", "g", "zpe", "h"] = "scf"
    unit: Literal["kcal/mol", "eV"] = "kcal/mol"
    journal_preset: Literal[
        "acs_single",
        "acs_double",
        "nature_single",
        "nature_double",
        "rsc_single",
        "rsc_double",
    ] = "acs_double"
    structure_layout: Literal["strip_top", "inline"] = "strip_top"
    show_structures: bool = True
    show_barriers: bool = True
    show_ts_bond_lengths: bool = True
    title: str | None = None
    dpi: Literal[300, 600] = 300
    line_color: str = Field(default="#1D4ED8", pattern=r"^#[0-9A-Fa-f]{6}$")
    plateau_color: str = Field(default="#0F172A", pattern=r"^#[0-9A-Fa-f]{6}$")
    structure_renderer: Literal["python_fast", "vmd_raytrace"] = "python_fast"
    structure_rot_x: float = Field(default=0.0, ge=-180.0, le=180.0)
    structure_rot_y: float = Field(default=0.0, ge=-180.0, le=180.0)
    structure_rot_z: float = Field(default=0.0, ge=-180.0, le=180.0)


class IrcTrajectoryRequest(BaseModel):
    irc_file: str
    irc_reverse_file: str | None = None
    reactant_file: str | None = None
    product_file: str | None = None


class ExportIrcFrameRequest(BaseModel):
    elements: list[str]
    coords: list[list[float]]
    comment: str = ""
    output_path: str | None = None


class PanelItemInput(StrictModel):
    path: str = Field(min_length=1)
    label: str | None = None
    caption: str | None = None


class PanelComposeRequest(StrictModel):
    items: list[PanelItemInput] = Field(min_length=1, max_length=12)
    layout: Literal["1x2", "2x1", "2x2", "1x3", "3x1", "2x3", "3x2", "auto"] = "auto"
    journal_preset: Literal["acs_double", "nature_double", "rsc_double", "acs_single"] = "acs_double"
    label_style: Literal["(a)", "a", "A", "(A)", "none"] = "(a)"
    label_position: Literal["top_left_inside", "top_left_outside"] = "top_left_outside"
    dpi: Literal[300, 600] = 300
    padding_px: int = Field(default=28, ge=0, le=120)
    background_color: str = Field(default="#FFFFFF", pattern=r"^#[0-9A-Fa-f]{6}$")
    title: str | None = None


class StorageCleanupRequest(BaseModel):
    older_than_days: int = Field(default=7, ge=0, le=3650)
    clean_cubes_only: bool = True


ProjectState.model_rebuild()
