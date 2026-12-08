"""Catalog of public audio datasets, their source terms, and class mappings."""

from __future__ import annotations

from dataclasses import dataclass


# Immutable upstream revisions used by the downloader and recorded in each
# generated dataset summary. Update these deliberately when refreshing corpora.
DATASET_REVISIONS: dict[str, str] = {
    "esc50": "33c8ce9eb2cf0b1c2f8bcf322eb349b6be34dbb6",
    "fsd50k": "ccf1acaff12f3f4a4c10052dddafbb6d22152c9b",
    "ravdess_speech_mirror": "7d9639f0854a3a5d20df2552851abbe9f6493797",
}

# Pinned archive SHA-256 values for immutable dataset revisions.
DATASET_ARCHIVE_SHA256: dict[str, str] = {
    "esc50": "661183a6f53ef04f12c9bd618fed0ddc1713280d6c94a5a5431e844ba6f6a21f",
    "ravdess_speech_mirror": "cb3f3c132c979d50cf13ac9d28e9451ff8066d16cbf6d47ab827e1616e8b7ee4",
}


@dataclass(frozen=True, slots=True)
class DatasetSource:
    name: str
    license: str
    url: str
    citation: str
    classes_covered: tuple[str, ...]
    notes: str


DATASET_SOURCES: tuple[DatasetSource, ...] = (
    DatasetSource(
        name="FSD50K (Freesound Dataset 50K)",
        license="Dataset curation: CC BY 4.0; clip-level: CC0, CC-BY, CC-BY-NC, or CC Sampling+ (see per-clip metadata)",
        url="https://huggingface.co/datasets/Fhrozen/FSD50k/tree/ccf1acaff12f3f4a4c10052dddafbb6d22152c9b (canonical DOI: 10.5281/zenodo.4060432)",
        citation="Fonseca et al., 'FSD50K: An Open Dataset of Human-Labeled Sound Events', IEEE/ACM TASLP 2022.",
        classes_covered=(
            "normal_speech",
            "whispering",
            "shouting",
            "screaming",
            "crying",
            "laughing",
            "sharp_impacts",
            "door_slamming",
            "glass_breaking",
            "vehicle_noise",
            "background_noise",
        ),
        notes=(
            "Uses AudioSet ontology labels; clips with confounding music/singing/animal/gunfire "
            "tags are excluded during curation. Official dev/eval split prevents recording leakage."
        ),
    ),
    DatasetSource(
        name="RAVDESS (Ryerson Audio-Visual Database of Emotional Speech)",
        license="CC BY-NC-SA 4.0; separate commercial license available from dataset authors",
        url="https://huggingface.co/datasets/viks66/ravdess_speech/tree/7d9639f0854a3a5d20df2552851abbe9f6493797 (canonical DOI: 10.5281/zenodo.1188976)",
        citation="Livingstone & Russo, 'The Ryerson Audio-Visual Database of Emotional Speech and Song', PLOS ONE 2018.",
        classes_covered=("normal_speech", "agitated_speech", "silence"),
        notes=(
            "24 North American English actors. Neutral/calm emotions map to normal_speech; "
            "angry/fearful emotions map to agitated_speech; verified low-RMS studio room-tone "
            "pre/post-utterance segments map to silence. Split strictly by actor ID."
        ),
    ),
    DatasetSource(
        name="ESC-50 (Dataset for Environmental Sound Classification)",
        license="CC BY-NC 3.0 for ESC-50; ESC-10 subset is CC BY (the pipeline uses the full ESC-50 set)",
        url="https://github.com/karoldvl/ESC-50/tree/33c8ce9eb2cf0b1c2f8bcf322eb349b6be34dbb6",
        citation="Piczak, 'ESC: Dataset for Environmental Sound Classification', ACM Multimedia 2015.",
        classes_covered=(
            "crying",
            "laughing",
            "glass_breaking",
            "vehicle_noise",
            "background_noise",
        ),
        notes=(
            "2,000 5-second 44.1kHz recordings across 50 environmental classes in 5 official folds. "
            "Folds 1-3 train, fold 4 val, fold 5 test."
        ),
    ),
)

# FSD50K positive/negative ontology filters per HushGuard target class
FSD50K_CONFOUNDERS: frozenset[str] = frozenset(
    {
        "Music",
        "Musical_instrument",
        "Singing",
        "Guitar",
        "Drum",
        "Applause",
        "Animal",
        "Dog",
        "Cat",
        "Gunshot_and_gunfire",
        "Explosion",
    }
)

FSD50K_CLASS_RULES: dict[str, dict[str, object]] = {
    "whispering": {
        "require_any": {"Whispering"},
        "require_all": set(),
        "exclude": FSD50K_CONFOUNDERS | {"Screaming", "Shout", "Yell", "Laughter"},
        "max_dev": 200,
        "max_eval": 100,
    },
    "screaming": {
        "require_any": {"Screaming"},
        "require_all": set(),
        "exclude": FSD50K_CONFOUNDERS | {"Laughter"},
        "max_dev": 300,
        "max_eval": 150,
    },
    "shouting": {
        "require_any": {"Shout", "Yell"},
        "require_all": set(),
        "exclude": FSD50K_CONFOUNDERS | {"Screaming", "Laughter"},
        "max_dev": 250,
        "max_eval": 120,
    },
    "crying": {
        "require_any": {"Crying_and_sobbing"},
        "require_all": set(),
        "exclude": FSD50K_CONFOUNDERS | {"Laughter", "Screaming"},
        "max_dev": 200,
        "max_eval": 100,
    },
    "laughing": {
        "require_any": {"Laughter"},
        "require_all": set(),
        "exclude": FSD50K_CONFOUNDERS | {"Screaming", "Crying_and_sobbing"},
        "max_dev": 300,
        "max_eval": 120,
    },
    "door_slamming": {
        "require_any": {"Slam"},
        "require_all": {"Slam", "Door"},
        "exclude": FSD50K_CONFOUNDERS,
        "max_dev": 350,
        "max_eval": 150,
    },
    "sharp_impacts": {
        "require_any": {"Thump_and_thud", "Knock"},
        "require_all": set(),
        "exclude": FSD50K_CONFOUNDERS | {"Slam", "Door"},
        "max_dev": 320,
        "max_eval": 140,
    },
    "glass_breaking": {
        "require_any": {"Shatter"},
        "require_all": set(),
        "exclude": FSD50K_CONFOUNDERS,
        "max_dev": 350,
        "max_eval": 120,
    },
    "normal_speech": {
        "require_any": {"Speech"},
        "require_all": set(),
        "exclude": FSD50K_CONFOUNDERS
        | {
            "Whispering",
            "Shout",
            "Yell",
            "Screaming",
            "Crying_and_sobbing",
            "Laughter",
            "Slam",
            "Shatter",
            "Vehicle",
        },
        "max_dev": 300,
        "max_eval": 120,
    },
    "vehicle_noise": {
        "require_any": {
            "Traffic_noise_and_roadway_noise",
            "Engine",
            "Car_passing_by",
            "Vehicle_horn_and_car_horn_and_honking",
        },
        "require_all": set(),
        "exclude": FSD50K_CONFOUNDERS | {"Speech", "Screaming", "Slam"},
        "max_dev": 300,
        "max_eval": 120,
    },
    "background_noise": {
        "require_any": {"Rain", "Wind", "Water", "Crowd", "Chatter"},
        "require_all": set(),
        "exclude": FSD50K_CONFOUNDERS
        | {
            "Speech",
            "Screaming",
            "Shout",
            "Yell",
            "Whispering",
            "Laughter",
            "Crying_and_sobbing",
            "Slam",
            "Shatter",
            "Vehicle",
        },
        "max_dev": 220,
        "max_eval": 100,
    },
}

ESC50_CLASS_MAP: dict[str, str] = {
    "crying_baby": "crying",
    "laughing": "laughing",
    "glass_breaking": "glass_breaking",
    "engine": "vehicle_noise",
    "car_horn": "vehicle_noise",
    "train": "vehicle_noise",
    "rain": "background_noise",
    "wind": "background_noise",
    "washing_machine": "background_noise",
    "vacuum_cleaner": "background_noise",
    "sea_waves": "background_noise",
    "crackling_fire": "background_noise",
    "clock_tick": "background_noise",
    "keyboard_typing": "background_noise",
    "crickets": "background_noise",
    "chirping_birds": "background_noise",
}

# RAVDESS filename format: MM-VC-EM-IN-ST-RP-AC.wav (EM: 01=neutral, 02=calm, 05=angry, 06=fearful)
RAVDESS_EMOTION_MAP: dict[str, str] = {
    "01": "normal_speech",
    "02": "normal_speech",
    "05": "agitated_speech",
    "06": "agitated_speech",
}
