import re

from PyQt6.QtGui import QColor, QPalette

try:
    from frontend.preferences import is_dark, is_rtl
except Exception:  # pragma: no cover
    def is_dark():
        return False

    def is_rtl():
        return False


DARK = is_dark()
RTL = is_rtl()


# Colours follow the blue / white look of the app. The theme is chosen
# once when the program starts (Settings > Appearance), so these are
# plain constants that every window can import.

if DARK:

    PRIMARY = "#2563EB"
    PRIMARY_DARK = "#1D4ED8"
    PRIMARY_SOFT = "#1E3A8A"
    PRIMARY_BORDER = "#1D4ED8"
    PRIMARY_TEXT = "#BFDBFE"

    TEXT = "#F1F5F9"
    TEXT_SECONDARY = "#CBD5E1"
    MUTED = "#94A3B8"
    DISABLED = "#64748B"

    BORDER = "#334155"
    SURFACE = "#1E293B"
    BACKGROUND = "#0F172A"
    HEADER_BG = "#273449"

    # Pastel pairs: (background, text)
    SUCCESS = ("#14532D", "#BBF7D0")
    DANGER = ("#7F1D1D", "#FECACA")
    WARNING = ("#78350F", "#FDE68A")
    ORANGE = ("#7C2D12", "#FED7AA")
    INFO = ("#1E3A8A", "#BFDBFE")
    PINK = ("#831843", "#FBCFE8")
    NEUTRAL = ("#334155", "#E2E8F0")

else:

    PRIMARY = "#2563EB"
    PRIMARY_DARK = "#1D4ED8"
    PRIMARY_SOFT = "#DBEAFE"
    PRIMARY_BORDER = "#BFDBFE"
    PRIMARY_TEXT = "#1E40AF"

    TEXT = "#0F172A"
    TEXT_SECONDARY = "#334155"
    MUTED = "#64748B"
    DISABLED = "#94A3B8"

    BORDER = "#E2E8F0"
    SURFACE = "#FFFFFF"
    BACKGROUND = "#F8FAFC"
    HEADER_BG = "#F1F5F9"

    SUCCESS = ("#DCFCE7", "#166534")
    DANGER = ("#FEE2E2", "#991B1B")
    WARNING = ("#FFF3CD", "#854D0E")
    ORANGE = ("#FFEDD5", "#9A3412")
    INFO = ("#DBEAFE", "#1E40AF")
    PINK = ("#FCE7F3", "#9D174D")
    NEUTRAL = ("#E5E7EB", "#374151")


# Status colours: (background, text)

STATUS_COLORS = {
    "Scheduled": INFO,
    "Completed": SUCCESS,
    "Cancelled": DANGER,
    "No Show": ORANGE,
    "Overdue": PINK,
}

STATUS_COLORS.update(
    {
        "Pending": WARNING,
        "Procedure Done": SUCCESS,
    }
)

PATIENT_TYPE_COLORS = {
    "New": NEUTRAL,
    "Consultation": INFO,
}

PAYMENT_COLORS = {
    "Paid": SUCCESS,
    "Partial": WARNING,
    "Unpaid": DANGER,
}

USER_STATUS_COLORS = {
    "Active": SUCCESS,
    "Inactive": NEUTRAL,
    "Locked": ORANGE,
}

STOCK_TYPE_COLORS = {
    "IN": SUCCESS,
    "OUT": DANGER,
}

LOW_STOCK = WARNING
EXPIRED = DANGER


def app_palette():

    """
    A palette for the chosen theme, so native widgets never turn black or
    show invisible text when Windows itself is in dark mode.
    """

    palette = QPalette()

    colors = {
        QPalette.ColorRole.Window: BACKGROUND,
        QPalette.ColorRole.WindowText: TEXT,
        QPalette.ColorRole.Base: SURFACE,
        QPalette.ColorRole.AlternateBase: BACKGROUND,
        QPalette.ColorRole.Text: TEXT,
        QPalette.ColorRole.Button: SURFACE,
        QPalette.ColorRole.ButtonText: TEXT,
        QPalette.ColorRole.Highlight: PRIMARY,
        QPalette.ColorRole.HighlightedText: "#FFFFFF",
        QPalette.ColorRole.ToolTipBase: SURFACE,
        QPalette.ColorRole.ToolTipText: TEXT,
        QPalette.ColorRole.PlaceholderText: DISABLED,
    }

    for role, color in colors.items():

        palette.setColor(role, QColor(color))

    for role in (
        QPalette.ColorRole.WindowText,
        QPalette.ColorRole.Text,
        QPalette.ColorRole.ButtonText
    ):

        palette.setColor(
            QPalette.ColorGroup.Disabled,
            role,
            QColor(DISABLED)
        )

    return palette



# Old name, kept so older imports keep working.
light_palette = app_palette


# ---------------------------------------------------------------
# Turning the light style sheet into a dark and/or right-to-left one
# ---------------------------------------------------------------

_DARK_TEXT = {
    "#0f172a": "#F1F5F9", "#1e293b": "#F1F5F9", "black": "#F1F5F9",
    "#334155": "#CBD5E1", "#64748b": "#94A3B8",
}

_DARK_FILL = {
    "#f8fafc": "#0F172A", "#ffffff": "#1E293B", "white": "#1E293B",
    "#f1f5f9": "#273449", "#e2e8f0": "#334155", "#cbd5e1": "#475569",
    "#94a3b8": "#64748B", "#dbeafe": "#1E3A8A", "#d8dee9": "#334155",
}

_DARK_LINE = {
    "#e2e8f0": "#334155", "#cbd5e1": "#475569", "#d8dee9": "#334155",
    "#94a3b8": "#64748B", "#f1f5f9": "#273449",
}

_KEEP_COLOURS = ("sidebar", "menu_button", "logout_button")

_COLOUR = re.compile(r"#[0-9A-Fa-f]{6}\b|\bwhite\b|\bblack\b")


def _map_colours(value, table):

    def swap(match):
        found = match.group(0)
        return table.get(found.lower(), found)

    return _COLOUR.sub(swap, value)


def _dark_declaration(prop, value):

    prop = prop.strip().lower()

    if prop == "color" or prop == "selection-color":
        return _map_colours(value, _DARK_TEXT)

    if prop in ("background", "background-color",
                "alternate-background-color",
                "selection-background-color"):
        return _map_colours(value, _DARK_FILL)

    if prop.startswith("border") or prop == "gridline-color":
        return _map_colours(value, _DARK_LINE)

    return value


_SWAP_SIDES = {
    "left": "right", "right": "left",
}


def _rtl_declaration(prop, value, selector=""):

    name = prop.strip().lower()

    for base in ("padding", "margin", "border"):

        if name == base + "-left":
            return base + "-right", value

        if name == base + "-right":
            return base + "-left", value

    # Qt already mirrors the position of sub-controls such as a group
    # box title in right-to-left mode, so those are left alone.
    if name in ("left", "right"):
        if "::" in selector:
            return prop, value
        return _SWAP_SIDES[name], value

    if name == "text-align":

        text = value.strip().lower()

        if text in _SWAP_SIDES:
            return prop, " " + _SWAP_SIDES[text]

    if name in ("padding", "margin"):

        parts = value.split()

        if len(parts) == 4:
            parts[1], parts[3] = parts[3], parts[1]
            return prop, " " + " ".join(parts)

    return prop, value


_RULE = re.compile(r"([^{}]+)\{([^{}]*)\}")


def transform_qss(text, dark=False, rtl=False):

    """
    Changes a style sheet written for the light, left-to-right look.
    Colours are mapped to the dark set (the sidebar is already dark and
    stays as it is) and left/right are mirrored for Arabic.
    """

    if not dark and not rtl:
        return text

    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)

    def rule(match):

        selector, body = match.group(1), match.group(2)

        keep = any(word in selector for word in _KEEP_COLOURS)

        out = []

        for declaration in body.split(";"):

            if ":" not in declaration:
                if declaration.strip():
                    out.append(declaration)
                continue

            prop, value = declaration.split(":", 1)

            if dark and not keep:
                value = _dark_declaration(prop, value)

            if rtl:
                prop, value = _rtl_declaration(prop, value, selector)

            out.append(prop + ":" + value)

        return selector + "{" + ";".join(out) + ";}"

    return _RULE.sub(rule, text)


def themed_qss(text):

    return transform_qss(text, DARK, RTL)


# Table look shared by both screens

TABLE_QSS = f"""
QTableWidget {{
    background: {SURFACE};
    alternate-background-color: {BACKGROUND};
    color: {TEXT};
    border: 1px solid {BORDER};
    border-radius: 10px;
    gridline-color: transparent;
    selection-background-color: {PRIMARY_SOFT};
    selection-color: {TEXT};
}}

QTableWidget::item {{
    padding: 6px 10px;
}}

QHeaderView::section {{
    background: {HEADER_BG};
    color: {TEXT_SECONDARY};
    font-weight: 600;
    border: none;
    border-bottom: 1px solid {BORDER};
    padding: 10px 8px;
}}

QTableCornerButton::section {{
    background: {HEADER_BG};
    border: none;
}}
"""
