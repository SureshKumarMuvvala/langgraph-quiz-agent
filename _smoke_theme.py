from src import ui_theme, ui_helpers

css = ui_theme._css()
assert ".qz-card" in css and "#4F46E5" in css
ui_theme.score_gauge(0.55)
ui_theme.score_gauge(0.85)
rows = ui_helpers.per_topic_rows(
    {"a": 1.0, "b": 0.1},
    [{"id": "a", "name": "Topic A"},
     {"id": "b", "name": "A very long topic name to be truncated for sure"}],
    ["b"],
)
ui_theme.per_topic_bars(rows)
ui_theme.history_trend([0.5, 0.6, 0.85])
v = ui_theme.video_card(
    "T", "https://youtu.be/dQw4w9WgXcQ",
    ui_helpers.youtube_thumbnail("https://youtu.be/dQw4w9WgXcQ"),
    "Chan", "Topic B", "why",
)
assert "img.youtube.com/vi/dQw4w9WgXcQ" in v
a = ui_theme.article_card("A", "https://ex.com/x", ui_helpers.domain("https://ex.com/x"), "Topic B", "why")
assert "ex.com" in a
print("OK figures + cards build")
