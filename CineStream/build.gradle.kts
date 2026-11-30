plugins {
    id("com.android.library")
    id("com.lagradost.cloudstream3.gradle")
}

version = 200

cloudstream {
    language = "en"
    description = "Multi-source metadata provider (Cinemeta, Kitsu, TMDB)"
    authors = listOf("LEOVONIX", "Devanshu (@Dara_OG)")
    status = 1
    tvTypes = listOf("Movie", "TvSeries", "AsianDrama", "Anime", "Torrent")
    iconUrl = "https://raw.githubusercontent.com/devanshudara0-cpu/leovonix-extensions/main/icons/CineStream.png"
}

dependencies {
}