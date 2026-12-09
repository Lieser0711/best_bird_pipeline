"""Reusable geographic map components for the application."""

from html import escape

import folium
import geopandas as gpd
import pandas as pd
from branca.colormap import LinearColormap
from components.metric_config import HOTSPOT_METRICS

GERMANY_CENTER = (51.1657, 10.4515)
DEFAULT_ZOOM = 6
DEFAULT_TILES = "OpenStreetMap"

GRID_BORDER_COLOR = "#52735B"
GRID_FILL_COLOR = "#8CB89C"

SELECTED_GRID_COLOR = "#2563eb"

METRIC_COLORS = [
    "#f1f8e9",
    "#d9edc9",
    "#b3dca5",
    "#83c37c",
    "#4da362",
    "#287849",
    "#14532d",
]

NO_DATA_COLOR = "#d4d7d4"
INSUFFICIENT_ACTIVITY_COLOR = "#e8dcc5"


def create_base_map(
    center: tuple[float, float] = GERMANY_CENTER,
    zoom_start: int = DEFAULT_ZOOM,
) -> folium.Map:
    """Create a base map centered on Germany."""

    return folium.Map(
        location=center,
        zoom_start=zoom_start,
        tiles=DEFAULT_TILES,
        control_scale=True,
        prefer_canvas=True,
        min_zoom=5,
        max_zoom=13,
    )


def add_grid_layer(
    map_object: folium.Map,
    grids: gpd.GeoDataFrame,
    layer_name: str = "EEA reference grid",
) -> folium.Map:
    """Add EEA grid geometries with administrative tooltips."""

    prepared = prepare_grid_labels(grids)

    grid_data = prepared[
        [
            "grid_id",
            "district_label",
            "state_label",
            "municipality_label",
            "geometry",
        ]
    ].copy()

    folium.GeoJson(
        data=grid_data.to_json(),
        name=layer_name,
        style_function=lambda feature: {
            "fillColor": GRID_FILL_COLOR,
            "color": GRID_BORDER_COLOR,
            "weight": 0.5,
            "fillOpacity": 0.2,
        },
        highlight_function=lambda feature: {
            "weight": 2,
            "color": "#244936",
            "fillOpacity": 0.5,
        },
        tooltip=folium.GeoJsonTooltip(
            fields=[
                "district_label",
                "state_label",
                "municipality_label",
            ],
            aliases=[
                "District:",
                "Federal state:",
                "Main municipality:",
            ],
            sticky=False,
        ),
    ).add_to(map_object)

    return map_object


def prepare_grid_labels(
    grids: gpd.GeoDataFrame,
) -> gpd.GeoDataFrame:
    """Prepare human-readable administrative labels for map tooltips."""

    prepared = grids.copy()

    prepared["district_label"] = (
        prepared["district_type"].fillna("")
        + " "
        + prepared["district_name"].fillna("")
    ).str.strip()

    prepared["district_label"] = prepared["district_label"].replace(
        "", "Unassigned area"
    )

    prepared["state_label"] = prepared["state_name"].fillna("Not assigned")

    prepared["municipality_label"] = prepared["municipality_name"].fillna(
        "Not assigned"
    )

    for column in [
        "district_overlap_share",
        "municipality_overlap_share",
    ]:
        prepared[f"{column}_label"] = prepared[column].map(
            lambda value: f"{value:.1%}" if pd.notna(value) else "Not available"
        )

    return prepared


def fit_map_to_grids(
    map_object: folium.Map,
    grids: gpd.GeoDataFrame,
    padding: tuple[int, int] = (20, 20),
    max_zoom: int = 10,
) -> folium.Map:
    """Fit the map viewport to the supplied grid geometries."""

    if grids.empty:
        return map_object

    min_lon, min_lat, max_lon, max_lat = grids.total_bounds

    map_object.fit_bounds(
        [
            [min_lat, min_lon],
            [max_lat, max_lon],
        ],
        padding=padding,
        max_zoom=max_zoom,
    )

    return map_object


def add_choropleth_layer(
    map_object: folium.Map,
    grids: gpd.GeoDataFrame,
    metrics: pd.DataFrame,
    metric_column: str,
    legend_title: str,
    vmin: float,
    vmax: float,
    tooltip_fields: dict[str, str] | None = None,
    percentage: bool = False,
    layer_name: str = "Observation metrics",
    min_active_days: int | None = None,
) -> folium.Map:
    """Add a metric-based choropleth layer to a Folium map."""

    prepared = prepare_grid_labels(grids)

    grid_data = prepared.merge(
        metrics,
        on="grid_id",
        how="left",
        validate="one_to_one",
    )

    grid_data["insufficient_activity"] = False

    if min_active_days is not None:
        grid_data["insufficient_activity"] = grid_data[
            "active_observation_days"
        ].notna() & (grid_data["active_observation_days"] < min_active_days)

    colormap = LinearColormap(
        colors=METRIC_COLORS,
        vmin=vmin,
        vmax=vmax,
        caption=legend_title,
    )

    def style_function(feature: dict) -> dict:
        properties = feature["properties"]

        value = properties.get(metric_column)

        if properties.get("insufficient_activity"):
            fill_color = INSUFFICIENT_ACTIVITY_COLOR

        elif value is None or pd.isna(value):
            fill_color = NO_DATA_COLOR

        else:
            fill_color = colormap(value)

        return {
            "fillColor": fill_color,
            "color": GRID_BORDER_COLOR,
            "weight": 0.3,
            "fillOpacity": 0.8,
        }

    def format_metric(value: float) -> str:
        if pd.isna(value):
            return "No data"

        if percentage:
            return f"{value:.1%}"

        return f"{value:.2f}"

    grid_data["metric_label"] = grid_data[metric_column].map(format_metric)

    fields = {
        "district_label": "District:",
        "state_label": "Federal state:",
        "municipality_label": "Main municipality:",
        "metric_label": f"{legend_title}:",
    }

    if tooltip_fields:
        fields.update(tooltip_fields)

    grid_data["data_status"] = "Available"

    grid_data.loc[
        grid_data[metric_column].isna(),
        "data_status",
    ] = "No metric value available"

    grid_data.loc[
        grid_data["insufficient_activity"],
        "data_status",
    ] = "Insufficient observation activity"

    fields["data_status"] = "Data status:"

    selected_columns = list(
        dict.fromkeys(
            [
                "grid_id",
                metric_column,
                "insufficient_activity",
                *fields.keys(),
                "geometry",
            ]
        )
    )

    folium.GeoJson(
        data=grid_data[selected_columns].to_json(na="null"),
        name=layer_name,
        style_function=style_function,
        highlight_function=lambda feature: {
            "weight": 2,
            "color": "#244936",
            "fillOpacity": 0.95,
        },
        tooltip=folium.GeoJsonTooltip(
            fields=list(fields.keys()),
            aliases=list(fields.values()),
            sticky=False,
        ),
    ).add_to(map_object)

    if percentage:
        legend = LinearColormap(
            colors=METRIC_COLORS,
            vmin=vmin * 100,
            vmax=vmax * 100,
            caption=f"{legend_title} (%)",
        )
        legend.add_to(map_object)
    else:
        colormap.add_to(map_object)

    return map_object


def calculate_color_scale_max(
    values: pd.Series,
    quantile: float = 0.95,
    percentage: bool = False,
) -> float:
    """Calculate a dynamic upper bound for a map color scale."""

    valid_values = values.dropna()
    positive_values = valid_values[valid_values > 0]

    if positive_values.empty:
        return 1.0

    if percentage:
        return float(positive_values.max())

    return max(
        float(positive_values.quantile(quantile)),
        1.0,
    )


def add_ranked_area_markers(
    map_object: folium.Map,
    ranking: pd.DataFrame,
    top_n: int = 5,
) -> folium.Map:
    """Add numbered markers for the highest-ranked grid cells."""

    for row in ranking.head(top_n).itertuples(index=False):
        if pd.isna(row.centroid_latitude) or pd.isna(row.centroid_longitude):
            continue

        district = row.district_name if pd.notna(row.district_name) else row.grid_id

        marker_html = f"""
            <div style="
                background-color: #244936;
                color: white;
                border: 2px solid white;
                border-radius: 50%;
                width: 30px;
                height: 30px;
                display: flex;
                align-items: center;
                justify-content: center;
                font-size: 13px;
                font-weight: bold;
                box-shadow: 0 1px 5px rgba(0,0,0,0.3);
            ">
                {row.rank}
            </div>
        """

        folium.Marker(
            location=[
                row.centroid_latitude,
                row.centroid_longitude,
            ],
            icon=folium.DivIcon(
                html=marker_html,
                icon_size=(30, 30),
                icon_anchor=(15, 15),
            ),
            tooltip=(
                f"#{row.rank} – {escape(str(district))}"
                f" | Detection frequency: "
                f"{row.detection_frequency:.1%}"
            ),
        ).add_to(map_object)

    return map_object


def add_data_status_legend(
    map_object: folium.Map,
    show_insufficient_activity: bool = False,
) -> folium.Map:
    """Add a legend explaining non-metric map colors."""

    activity_html = ""

    if show_insufficient_activity:
        activity_html = f"""
            <div style="margin-top: 6px;">
                <span style="
                    display: inline-block;
                    width: 14px;
                    height: 14px;
                    background: {INSUFFICIENT_ACTIVITY_COLOR};
                    border: 1px solid #999;
                    margin-right: 6px;
                "></span>
                Insufficient observation activity
            </div>
        """

    legend_html = f"""
        <div style="
            position: fixed;
            bottom: 35px;
            left: 15px;
            z-index: 9999;
            background-color: white;
            color: #333;
            padding: 10px 12px;
            border: 1px solid #ccc;
            border-radius: 5px;
            font-size: 11px;
            box-shadow: 0 1px 5px rgba(0,0,0,0.15);
        ">
            <div>
                <span style="
                    display: inline-block;
                    width: 14px;
                    height: 14px;
                    background: {NO_DATA_COLOR};
                    border: 1px solid #999;
                    margin-right: 6px;
                "></span>
                No metric value available
            </div>
            {activity_html}
        </div>
    """

    map_object.get_root().html.add_child(folium.Element(legend_html))

    return map_object


def add_selected_grid_layer(
    map_object: folium.Map,
    grids: gpd.GeoDataFrame,
    grid_id: str | None,
) -> folium.Map:
    """Highlight the currently selected grid cell."""

    if grid_id is None:
        return map_object

    selected_grid = grids.loc[
        grids["grid_id"] == grid_id,
        ["grid_id", "geometry"],
    ]

    if selected_grid.empty:
        return map_object

    folium.GeoJson(
        selected_grid.to_crs("EPSG:4326").to_json(),
        name="Selected area",
        style_function=lambda _: {
            "color": SELECTED_GRID_COLOR,
            "weight": 4,
            "fillOpacity": 0,
        },
        interactive=False,
    ).add_to(map_object)

    return map_object


def create_hotspot_map(
    grids: gpd.GeoDataFrame,
    metrics: pd.DataFrame,
    selected_metric: str,
    min_active_days: int,
) -> folium.Map:
    """Create a choropleth map of historical birdwatching hotspots."""

    metric_config = HOTSPOT_METRICS[selected_metric]

    # Determine eligible metric values for color scaling
    eligible_values = metrics.loc[
        metrics["active_observation_days"] >= min_active_days,
        selected_metric,
    ].dropna()

    # Determine color scale boundaries
    vmin = metric_config["vmin"]
    vmax = metric_config["vmax"]

    if vmax is None:
        vmax = (
            calculate_color_scale_max(eligible_values)
            if not eligible_values.empty
            else vmin + 1.0
        )

    # Prevent invalid or constant color scales
    if vmax <= vmin:
        vmax = vmin + 1.0

    # Additional grid information displayed on hover
    tooltip_fields = {
        "unique_species": "Total species richness",
        "avg_daily_species_richness": "Average daily richness",
        "max_daily_species_richness": "Maximum daily richness",
        "species_evenness": "Species evenness",
        "active_observation_days": "Active observation days",
        "total_observations": "Observation reports",
        "years_with_observations": "Years with observations",
    }

    # Avoid displaying the selected metric twice
    tooltip_fields.pop(selected_metric, None)

    # Create base map
    map_object = create_base_map()

    # Add hotspot metrics
    add_choropleth_layer(
        map_object=map_object,
        grids=grids,
        metrics=metrics,
        metric_column=selected_metric,
        legend_title=metric_config["label"],
        vmin=vmin,
        vmax=vmax,
        tooltip_fields=tooltip_fields,
        percentage=metric_config["percentage"],
        layer_name="Birdwatching hotspots",
        min_active_days=min_active_days,
    )

    add_data_status_legend(map_object)

    return map_object


def add_hotspot_markers(
    map_object: folium.Map,
    ranking: pd.DataFrame,
    selected_metric: str,
    top_n: int = 5,
) -> folium.Map:
    """Add numbered markers for the highest-ranked hotspots."""

    metric_label = HOTSPOT_METRICS[selected_metric]["label"]

    for _, hotspot in ranking.head(top_n).iterrows():
        rank = int(hotspot["rank"])

        district = (
            str(hotspot["district_name"])
            if pd.notna(hotspot["district_name"])
            else "Unassigned area"
        )

        metric_value = float(hotspot[selected_metric])

        marker_html = f"""
            <div style="
                background-color: #245B38;
                color: white;
                border: 2px solid white;
                border-radius: 50%;
                width: 30px;
                height: 30px;
                display: flex;
                align-items: center;
                justify-content: center;
                font-size: 14px;
                font-weight: bold;
                box-shadow: 0 1px 5px rgba(0,0,0,0.35);
            ">
                {rank}
            </div>
        """

        tooltip = (
            f"<b>#{rank} {escape(district)}</b><br>"
            f"{escape(metric_label)}: {metric_value:.2f}"
        )

        folium.Marker(
            location=[
                hotspot["centroid_latitude"],
                hotspot["centroid_longitude"],
            ],
            icon=folium.DivIcon(
                html=marker_html,
                icon_size=(30, 30),
                icon_anchor=(15, 15),
            ),
            tooltip=folium.Tooltip(tooltip),
        ).add_to(map_object)

    return map_object
