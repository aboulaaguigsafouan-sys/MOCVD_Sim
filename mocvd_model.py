"""Transparent educational MOCVD batch, uniformity, and yield model."""

from dataclasses import dataclass
import math

import numpy as np


@dataclass(frozen=True)
class MaterialPreset:
    name: str
    family: str
    reference_temperature_c: float
    reference_growth_um_h: float
    activation_energy_j_mol: float
    reference_v_iii: float
    group_v_source: str
    al_efficiency: float
    in_efficiency: float
    substrates: tuple


MATERIALS = {
    "GaN": MaterialPreset(
        "GaN", "III-nitride", 1050, 1.0, 75_000, 1000, "NH3", 0.72, 0.58,
        ("Si", "Sapphire", "SiC"),
    ),
    "AlGaN": MaterialPreset(
        "AlGaN", "III-nitride alloy", 1050, 0.9, 78_000, 1200, "NH3", 0.72, 0.58,
        ("Si", "Sapphire", "SiC"),
    ),
    "InGaN": MaterialPreset(
        "InGaN", "III-nitride alloy", 780, 0.65, 68_000, 1500, "NH3", 0.66, 0.48,
        ("Sapphire", "Si"),
    ),
    "GaAs": MaterialPreset(
        "GaAs", "III-V", 650, 1.0, 65_000, 20, "AsH3",
        0.78, 0.62, ("GaAs", "Si"),
    ),
    "AlGaAs": MaterialPreset(
        "AlGaAs", "III-V alloy", 680, 0.85, 70_000, 25, "AsH3",
        0.78, 0.62, ("GaAs", "Si"),
    ),
}

STANDARD_WAFER_DIAMETERS_MM = (50, 75, 100, 150, 200)


@dataclass
class MOCVDParameters:
    material: str = "GaN"
    substrate: str = "Si"
    reactor: str = "Planetary"
    wafer_diameter_mm: int = 150
    wafer_count: int = 8
    carrier_gas: str = "H2"
    temperature_c: float = 1050.0
    pressure_torr: float = 100.0
    total_flow_slm: float = 20.0
    v_iii_ratio: float = 1000.0
    duration_min: float = 60.0
    rotation_rpm: float = 30.0
    al_feed_percent: float = 0.0
    in_feed_percent: float = 0.0
    dopant: str = "None"
    doping_log10_cm3: float = 17.0
    center_to_edge_delta_t_c: float = 5.0
    flow_edge_drop_percent: float = 3.0
    wafer_to_wafer_sigma_percent: float = 1.0
    defect_density_cm2: float = 0.1
    die_area_mm2: float = 10.0
    thickness_tolerance_percent: float = 5.0
    edge_exclusion_mm: float = 3.0
    ramp_rate_c_min: float = 100.0
    random_seed: int = 42


def validate_parameters(params):
    """Raise ValueError with a user-facing explanation for invalid inputs."""
    if params.material not in MATERIALS:
        raise ValueError(f"Unknown material system: {params.material}")
    if params.substrate not in MATERIALS[params.material].substrates:
        raise ValueError(
            f"{params.substrate} is not a configured substrate for {params.material}."
        )
    if params.al_feed_percent and params.material not in ("AlGaN", "AlGaAs"):
        raise ValueError(f"{params.material} does not use an Al alloy feed in this preset.")
    if params.in_feed_percent and params.material != "InGaN":
        raise ValueError(f"{params.material} does not use an In alloy feed in this preset.")
    if params.reactor not in ("Planetary", "Showerhead"):
        raise ValueError("Reactor must be Planetary or Showerhead.")
    if params.carrier_gas not in ("H2", "N2"):
        raise ValueError("Carrier gas must be H2 or N2.")
    if params.wafer_diameter_mm not in STANDARD_WAFER_DIAMETERS_MM:
        raise ValueError("Choose a standard wafer diameter: 50, 75, 100, 150, or 200 mm.")
    if not 1 <= params.wafer_count <= 50:
        raise ValueError("Wafer batch size must be between 1 and 50.")
    ranges = (
        ("Temperature", params.temperature_c, 400, 1250, "°C"),
        ("Pressure", params.pressure_torr, 10, 760, "Torr"),
        ("Total flow", params.total_flow_slm, 1, 100, "slm"),
        ("V/III ratio", params.v_iii_ratio, 1, 10000, ""),
        ("Growth duration", params.duration_min, 1, 240, "min"),
        ("Rotation speed", params.rotation_rpm, 0, 120, "rpm"),
        ("Al precursor feed", params.al_feed_percent, 0, 100, "%"),
        ("In precursor feed", params.in_feed_percent, 0, 100, "%"),
        ("Doping concentration exponent", params.doping_log10_cm3, 14, 21, ""),
        ("Center-to-edge temperature drop", params.center_to_edge_delta_t_c, 0, 40, "°C"),
        ("Flow edge drop", params.flow_edge_drop_percent, 0, 30, "%"),
        ("Wafer-to-wafer variation", params.wafer_to_wafer_sigma_percent, 0, 10, "%"),
        ("Defect density", params.defect_density_cm2, 0, 100, "cm⁻²"),
        ("Die area", params.die_area_mm2, 0.01, 1000, "mm²"),
        ("Thickness tolerance", params.thickness_tolerance_percent, 0.1, 50, "%"),
        ("Edge exclusion", params.edge_exclusion_mm, 0, 20, "mm"),
        ("Temperature ramp rate", params.ramp_rate_c_min, 1, 250, "°C/min"),
    )
    for label, value, minimum, maximum, unit in ranges:
        if not math.isfinite(float(value)) or not minimum <= value <= maximum:
            raise ValueError(f"{label} must be between {minimum} and {maximum} {unit}.")
    if params.al_feed_percent + params.in_feed_percent > 100:
        raise ValueError("Al and In precursor feeds cannot add up to more than 100%.")
    if params.dopant not in ("None", "Si", "Mg", "C"):
        raise ValueError("Choose None, Si, Mg, or C as the dopant.")
    usable_radius = params.wafer_diameter_mm / 2 - params.edge_exclusion_mm
    if usable_radius <= 0:
        raise ValueError("Edge exclusion must be smaller than the wafer radius.")


def _temperature_response(temperature_c, preset):
    temperature_k = np.asarray(temperature_c, dtype=float) + 273.15
    reference_k = preset.reference_temperature_c + 273.15
    response = np.exp(
        -preset.activation_energy_j_mol / 8.314
        * (1.0 / temperature_k - 1.0 / reference_k)
    )
    return np.clip(response, 0.0, 2.5)


def simulate(params, time_samples=181, map_samples=41):
    """Run the deterministic educational process and return chart-ready arrays."""
    validate_parameters(params)
    preset = MATERIALS[params.material]
    rng = np.random.default_rng(int(params.random_seed))

    time_min = np.linspace(0.0, params.duration_min, time_samples)
    ramp_duration = max(
        (params.temperature_c - 25.0) / params.ramp_rate_c_min,
        0.01,
    )
    temperature_c = np.minimum(
        25.0 + params.ramp_rate_c_min * time_min,
        params.temperature_c,
    )
    pressure_torr = params.pressure_torr * (
        1.0 - np.exp(-time_min / max(0.08, min(ramp_duration / 5.0, 1.0)))
    )
    flow_response = (1.0 - math.exp(-params.total_flow_slm / 20.0)) / (
        1.0 - math.exp(-20.0 / 20.0)
    )
    pressure_scale = 0.9 + 0.1 * np.sqrt(
        np.maximum(pressure_torr, 0.0) / params.pressure_torr
    )
    ratio_response = np.clip(
        (params.v_iii_ratio / preset.reference_v_iii) ** 0.08,
        0.72,
        1.20,
    )
    rotation_response = 0.92 + 0.08 * min(params.rotation_rpm / 30.0, 1.0)
    carrier_transport_factor = 1.0 if params.carrier_gas == "H2" else 0.96
    growth_rate_um_h = (
        preset.reference_growth_um_h
        * _temperature_response(temperature_c, preset)
        * flow_response
        * pressure_scale
        * ratio_response
        * rotation_response
        * carrier_transport_factor
    )
    base_thickness_um = float(np.trapezoid(growth_rate_um_h, time_min / 60.0))

    radius_mm = params.wafer_diameter_mm / 2.0
    axis_mm = np.linspace(-radius_mm, radius_mm, map_samples)
    x_mm, y_mm = np.meshgrid(axis_mm, axis_mm)
    radius_fraction = np.sqrt(x_mm**2 + y_mm**2) / radius_mm
    edge_exclusion_fraction = params.edge_exclusion_mm / radius_mm
    valid = radius_fraction <= (1.0 - edge_exclusion_fraction)
    local_temperature = params.temperature_c - (
        params.center_to_edge_delta_t_c * radius_fraction**2
    )
    thermal_map = (
        _temperature_response(local_temperature, preset)
        / float(_temperature_response(params.temperature_c, preset))
    )
    flow_drop = params.flow_edge_drop_percent / 100.0
    flow_map = 1.0 - flow_drop * radius_fraction**2
    if params.reactor == "Showerhead":
        angle = np.arctan2(y_mm, x_mm)
        flow_map += 0.30 * flow_drop * radius_fraction**2 * np.cos(4.0 * angle)
    radial_map = thermal_map * flow_map
    radial_map[~valid] = np.nan
    within_wafer_map = base_thickness_um * radial_map
    within_sigma_pct = float(
        np.nanstd(within_wafer_map) / max(np.nanmean(within_wafer_map), 1e-12) * 100
    )

    wafer_offsets_pct = rng.normal(
        0.0,
        params.wafer_to_wafer_sigma_percent,
        params.wafer_count,
    )
    wafer_mean_thickness_um = (
        float(np.nanmean(within_wafer_map))
        * (1.0 + wafer_offsets_pct / 100.0)
    )
    batch_mean_thickness_um = float(np.mean(wafer_mean_thickness_um))
    total_sigma_pct = math.sqrt(
        within_sigma_pct**2 + params.wafer_to_wafer_sigma_percent**2
    )

    feed_ga = 100.0 - params.al_feed_percent - params.in_feed_percent
    weighted_feeds = {
        "Ga": feed_ga,
        "Al": params.al_feed_percent * preset.al_efficiency,
        "In": params.in_feed_percent * preset.in_efficiency,
    }
    weighted_total = sum(weighted_feeds.values())
    composition = {
        element: fraction / weighted_total * 100.0
        for element, fraction in weighted_feeds.items()
        if fraction > 0
    }
    if params.dopant == "None":
        dopant_concentration_cm3 = 0.0
    else:
        dopant_efficiency = np.clip(
            0.88 - max(params.temperature_c - 900.0, 0.0) * 0.00015,
            0.65,
            0.95,
        )
        dopant_concentration_cm3 = (
            10.0**params.doping_log10_cm3 * float(dopant_efficiency)
        )

    usable_radius_mm = radius_mm - params.edge_exclusion_mm
    usable_area_mm2 = math.pi * usable_radius_mm**2
    gross_die_per_wafer = max(
        0,
        int(usable_area_mm2 / params.die_area_mm2 * 0.90),
    )
    die_area_cm2 = params.die_area_mm2 / 100.0
    defect_pass_fraction = math.exp(
        -params.defect_density_cm2 * die_area_cm2
    )
    if total_sigma_pct <= 1e-12:
        thickness_pass_fraction = 1.0
    else:
        thickness_pass_fraction = math.erf(
            params.thickness_tolerance_percent
            / (math.sqrt(2.0) * total_sigma_pct)
        )
    estimated_yield_fraction = float(
        np.clip(defect_pass_fraction * thickness_pass_fraction, 0.0, 1.0)
    )
    estimated_good_die_per_wafer = int(
        round(gross_die_per_wafer * estimated_yield_fraction)
    )

    return {
        "time_min": time_min,
        "temperature_c": temperature_c,
        "pressure_torr": pressure_torr,
        "growth_rate_um_h": growth_rate_um_h,
        "within_wafer_map_um": within_wafer_map,
        "map_x_mm": x_mm,
        "map_y_mm": y_mm,
        "wafer_mean_thickness_um": wafer_mean_thickness_um,
        "wafer_offsets_percent": wafer_offsets_pct,
        "batch_mean_thickness_um": batch_mean_thickness_um,
        "within_wafer_sigma_percent": within_sigma_pct,
        "batch_sigma_percent": total_sigma_pct,
        "composition_percent": composition,
        "dopant_concentration_cm3": dopant_concentration_cm3,
        "gross_die_per_wafer": gross_die_per_wafer,
        "estimated_yield_percent": estimated_yield_fraction * 100.0,
        "estimated_good_die_per_wafer": estimated_good_die_per_wafer,
        "estimated_good_die_batch": estimated_good_die_per_wafer * params.wafer_count,
        "base_thickness_um": base_thickness_um,
        "batch_mean_thickness_um": batch_mean_thickness_um,
        "flow_response_factor": flow_response,
        "defect_pass_percent": defect_pass_fraction * 100.0,
        "thickness_pass_percent": thickness_pass_fraction * 100.0,
        "ramp_duration_min": ramp_duration,
        "substrate_area_cm2": math.pi * (radius_mm / 10.0) ** 2,
    }
