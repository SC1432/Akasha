"""File formats by how Claude can read them (shared by capture, extract and supersede)."""

# Read opens these directly.
READABLE = {".md", ".markdown", ".txt", ".html", ".htm", ".pdf", ".png", ".jpg", ".jpeg", ".gif", ".webp"}
# akashactl extract makes text from these with the standard library.
TEXT_FORMATS = {".pptx", ".docx", ".epub"}
# Only readable after conversion to PDF (LibreOffice), or exported by hand.
CONVERT_FORMATS = {".ppt", ".pps", ".pot", ".doc", ".rtf", ".xls", ".xlsx", ".odp", ".odt", ".key", ".pages"}
# Decks: also rendered to PDF (when an app can) so the reader sees the visuals.
SLIDE_FORMATS = {".pptx", ".ppt", ".pps", ".ppsx", ".odp", ".key"}
# A file in one of these can stand in for an unreadable original with the same name.
REPLACEMENTS = READABLE | TEXT_FORMATS
