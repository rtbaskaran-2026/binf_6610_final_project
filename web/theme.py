"""Colours and shared styling: mist blue and coral pink."""
MIST = "#2F5061"       # page
CARD = "#365A6C"       # cards
LINE = "#4A6D7E"       # borders, grid lines
INK = "#F6E3E3"        # main text
MUTED = "#B9CAD2"      # secondary text
CORAL = "#E57F84"      # accent
SLATE = "#8FA9B6"      # 0 min, neutral data
AMBER = "#F2C14E"      # lost sites, warnings

CONDITION_COLORS = {"dex_0min": SLATE, "dex_15min": CORAL}
STATUS_COLORS = {"gained": CORAL, "lost": AMBER, "unchanged": SLATE, "no_padj": LINE}

TABLE_STYLE = dict(
    style_table={"overflowX": "auto"},
    style_header={"backgroundColor": MIST, "color": INK, "fontWeight": 600, "border": f"1px solid {LINE}"},
    style_cell={"backgroundColor": CARD, "color": INK, "border": f"1px solid {LINE}", "fontFamily": "inherit",
                "fontSize": 13, "padding": "6px 10px", "textAlign": "left"},
    style_data_conditional=[{"if": {"state": "selected"}, "backgroundColor": LINE, "border": f"1px solid {CORAL}"}],
)


def style_figure(fig, height=360):
    fig.update_layout(
        height=height, margin=dict(l=48, r=20, t=30, b=44), legend_title_text="",
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        font=dict(family="Inter, system-ui, sans-serif", size=13, color=INK),
    )
    fig.update_xaxes(gridcolor=LINE, linecolor=LINE, zerolinecolor=LINE)
    fig.update_yaxes(gridcolor=LINE, linecolor=LINE, zerolinecolor=LINE)
    return fig
