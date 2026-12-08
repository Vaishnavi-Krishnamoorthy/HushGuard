"""Legitimate audio dataset catalog, downloader, and leakage-free preparation."""

from hushguard_ai.datasets.catalog import DATASET_SOURCES, DatasetSource
from hushguard_ai.datasets.downloader import download_all_datasets
from hushguard_ai.datasets.prepare import prepare_window_manifest

__all__ = [
    "DATASET_SOURCES",
    "DatasetSource",
    "download_all_datasets",
    "prepare_window_manifest",
]
