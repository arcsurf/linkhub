"""Apps planificadas: se muestran en el panel como "Pronto" hasta que tengan su carpeta en app/integrations/.

Cuando implementes una, creá ``app/integrations/<id>/`` con el mismo id y desaparece de esta lista sola.
Los íconos de estas apps van en ``app/integrations/_icons/<id>.svg``.
"""

from app.sdk import PlannedApp

PLANNED = [
    # Google
    PlannedApp("google_maps", "Google Maps", "google", "#4285F4"),
    PlannedApp("google_ads", "Google Ads", "google", "#4285F4"),
    PlannedApp("google_photos", "Google Photos", "google", "#4285F4"),
    PlannedApp("google_classroom", "Google Classroom", "google", "#0F9D58"),
    PlannedApp("google_bigquery", "Google BigQuery", "google", "#669DF6"),
    # Microsoft
    PlannedApp("dynamics_365", "Dynamics 365", "microsoft", "#002050"),
    # Redes sociales
    PlannedApp("tiktok", "TikTok", "social", "#000000"),
    PlannedApp("threads", "Threads", "social", "#000000"),
    PlannedApp("bluesky", "Bluesky", "social", "#1185FE"),
    PlannedApp("mastodon", "Mastodon", "social", "#6364FF"),
    PlannedApp("giphy", "Giphy", "social", "#FF6666"),
    PlannedApp("youtube_transcript", "YouTube Transcript", "social", "#FF0000"),
    # Productividad
    PlannedApp("discord", "Discord", "productivity", "#5865F2"),
    PlannedApp("telegram", "Telegram", "productivity", "#26A5E4"),
    PlannedApp("trello", "Trello", "productivity", "#0052CC"),
    # Desarrollo
    PlannedApp("vercel", "Vercel", "developer", "#000000"),
]
