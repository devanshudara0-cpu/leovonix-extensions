plugins {
    id("com.android.library")
    id("com.lagradost.cloudstream3.gradle")
}

version = 200

cloudstream {
    language = "hi"
    description = "High Quality Movies and TV Shows"
    authors = listOf("LEOVONIX", "Devanshu (@Dara_OG)")
    status = 1
    tvTypes = listOf("Movie", "TvSeries", "AsianDrama", "Anime")
    iconUrl = "https://raw.githubusercontent.com/devanshudara0-cpu/leovonix-extensions/main/icons/MoviesDrive.png"
}

dependencies {
}