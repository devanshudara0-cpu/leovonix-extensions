plugins {
    id("com.android.library")
    id("com.lagradost.cloudstream3.gradle")
}

version = 200

cloudstream {
    language = "en"
    description = "Includes TopMovies"
    authors = listOf("LEOVONIX", "Devanshu (@Dara_OG)")
    status = 1
    tvTypes = listOf("Movie", "TvSeries", "AsianDrama", "Anime")
    iconUrl = "https://raw.githubusercontent.com/devanshudara0-cpu/leovonix-extensions/main/icons/Moviesmod.png"
}

dependencies {
}