import logging
import re
import pandas as pd
import pyarrow.feather as feather
from datetime import datetime
import os

logging.basicConfig(level=logging.INFO)


def sanitize_filename(filename):
    """converts a filename to a savable name.

    Args:
        filename str: a string of text.

    Returns:
        str: a string of text as a savable text.
    """
    return re.sub(r'[<>:"/\\|?*]', '_', filename)

def extract_playlist_info(playlist):
    """searlizes information about each playlist object passed into the function.

    Args:
        playlist obj: playlist object from plexapi

    Returns:
        dict: a dictionary containing information about each playlist and a list of item dictionaries for the tracks in the playlist.
    """
    logging.info("getting playlist info...")
    playlist_info = {
        "title": playlist.title,
        "summary": playlist.summary,
        "playlistType": playlist.playlistType,
        "updatedAt": playlist.updatedAt.isoformat(),
        "items": [],
    }
    for item in playlist.items():
        item_info = {
            "title": item.title,
            "ratingKey": item.ratingKey,
            "type": item.type,
            "librarySectionID": item.librarySectionID,
            "artist": item.artist().title if item.type == "track" else None,
        }
        playlist_info["items"].append(item_info)
    return playlist_info


def save_playlist_to_cache(
    playlist_info,
    playlist,
    directory=None
):
    """takes playlist dictonaries and plex api playlist objects and saves the information as feather files for metadata and items/

    Args:
        playlist_info dict: dictionary containing information about a playlist and a list of item dictionaries for the tracks in the playlist
        playlist obj: playlist object from plexapi
    """
    playlist_name = playlist.title
    sanitized_playlist_name = sanitize_filename(playlist_name)
    playlist_cache_filename = os.path.join(
        directory or cache_directory, f"{sanitized_playlist_name}_cache.feather"
    )

    playlist_cache_filename_items = f"{playlist_cache_filename}_items"
    playlist_cache_filename_metadata = f"{playlist_cache_filename}_metadata"
    old_playlist_cache_filename_items = f"{playlist_cache_filename}_items_old"
    old_playlist_cache_filename_metadata = f"{playlist_cache_filename}_metadata_old"

    os.makedirs(directory or cache_directory, exist_ok=True)
    logging.info(f"saving cache for {playlist_name}...")

    items_df = pd.DataFrame(playlist_info["items"])
    metadata = {
        "title": playlist_info["title"],
        "summary": playlist_info["summary"],
        "playlistType": playlist_info["playlistType"],
        "updatedAt": playlist_info["updatedAt"],
    }
    metadata_df = pd.DataFrame([metadata])

    try:
        if os.path.exists(old_playlist_cache_filename_items):
            logging.info("Removing old item cache file")
            os.remove(old_playlist_cache_filename_items)

        if os.path.exists(old_playlist_cache_filename_metadata):
            logging.info("Removing old metadate cache file")
            os.remove(old_playlist_cache_filename_metadata)

    except Exception as e:
        logging.error(f"The old playlist cache failed to be deleted! Error: {e}")

    try:
        if os.path.exists(playlist_cache_filename_items):
            logging.info("Copying old item cache file")
            os.rename(playlist_cache_filename_items, old_playlist_cache_filename_items)

        if os.path.exists(playlist_cache_filename_metadata):
            logging.info("Copying old metadata cache file")
            os.rename(
                playlist_cache_filename_metadata, old_playlist_cache_filename_metadata
            )

    except Exception as e:
        logging.error(f"The old playlist cache failed to be saved! Error: {e}")

    try:

        if not os.path.exists(old_playlist_cache_filename_items):
            feather.write_feather(items_df, playlist_cache_filename_items)
            os.rename(playlist_cache_filename_items, old_playlist_cache_filename_items)
            feather.write_feather(items_df, playlist_cache_filename_items)
        else:
            feather.write_feather(items_df, playlist_cache_filename_items)

        if not os.path.exists(old_playlist_cache_filename_metadata):
            feather.write_feather(metadata_df, playlist_cache_filename_metadata)
            os.rename(
                playlist_cache_filename_metadata, old_playlist_cache_filename_metadata
            )
            feather.write_feather(metadata_df, playlist_cache_filename_metadata)
        else:
            feather.write_feather(metadata_df, playlist_cache_filename_metadata)

    except Exception as e:
        logging.error(f"The playlist {playlist_name} failed to be saved! Error: {e}")


def load_playlist_from_cache(
    playlist,
    load_old,
    is_test,
    directory=None
):
    """Takes seralized cached data from feather files and converts them into usable dictionaries

    Args:
        playlist obj: plex api playlist object
        load_old bool: option to load the old playlists or not
        is_test bool: bool indicating whether to run as test

    Returns:
        dict: combined dictionary of playlist information and playlist tracks
    """
    playlist_name = playlist.title
    sanitized_playlist_name = sanitize_filename(playlist_name)

    if not is_test:
        try:
            playlist_cache_filename = os.path.join(
                directory or cache_directory, f"{sanitized_playlist_name}_cache.feather"
            )
            if load_old:
                items_df = feather.read_feather(playlist_cache_filename + "_items_old")
                metadata_df = feather.read_feather(
                    playlist_cache_filename + "_metadata_old"
                )
            else:
                items_df = feather.read_feather(playlist_cache_filename + "_items")
                metadata_df = feather.read_feather(
                    playlist_cache_filename + "_metadata"
                )

            playlist_info = {
                "title": metadata_df.loc[0, "title"],
                "summary": metadata_df.loc[0, "summary"],
                "playlistType": metadata_df.loc[0, "playlistType"],
                "updatedAt": datetime.fromisoformat(metadata_df.loc[0, "updatedAt"]),
                "items": items_df.to_dict(orient="records"),
            }
            return playlist_info
        except FileNotFoundError:
            logging.error(f"The playlist {playlist_name} failed to be loaded!")
        except Exception as e:
            logging.error(
                f"An error occurred while loading the playlist {playlist_name} from cache! Error: {e}"
            )

def check_for_playlist_cache(playlist, directory=None):
    """ Checks if the playlist feather cache files exsit already for both metadata and items cache

    Args:
        playlist obj: plex api playlist object

    Returns:
       bool: returns True or False depending if all cahce files exist for the playlist
    """
    playlist_name = playlist.title
    sanitized_playlist_name = sanitize_filename(playlist_name)
    playlist_cache_filename = os.path.join(
        directory or cache_directory, f"{sanitized_playlist_name}_cache.feather"
    )

    playlist_cache_filename_items = f"{playlist_cache_filename}_items"
    playlist_cache_filename_metadata = f"{playlist_cache_filename}_metadata"
    old_playlist_cache_filename_items = f"{playlist_cache_filename}_items_old"
    old_playlist_cache_filename_metadata = f"{playlist_cache_filename}_metadata_old"
    cache_files_list, check_list = [
        playlist_cache_filename_items,
        playlist_cache_filename_metadata,
        old_playlist_cache_filename_items,
        old_playlist_cache_filename_metadata,
    ], []

    try:
        for cache_file_path in cache_files_list:
            check = os.path.exists(cache_file_path)
            check_list.append(check)

        check_results = all(check_list)

        return check_results

    except Exception as e:
        logging.error(
            f"An error occurred while loading the playlist {playlist_name} from cache! Error: {e}"
        )

cache_directory = os.environ.get("SYNC_DATA_DIR") or os.path.join(
    os.path.dirname(os.path.abspath(__file__)), ".cache"
)
os.makedirs(cache_directory, exist_ok=True)
