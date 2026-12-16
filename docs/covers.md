# Playlist covers

**Cover sync is off by default**, including for groups saved before this option was added. In the group editor, select a playlist, tick **Sync cover** beside its name and click **Save groups**. Uncheck it and save to leave each account’s artwork alone. Removing the playlist from the group also clears its opt-in.

The setting applies to that playlist in that group starting on the next run. Tracks and summaries continue syncing regardless. Disabled playlists skip cover checks, conflict previews and uploads. Existing Plex artwork stays in place.

Cover sync works with regular audio playlists. It uses each account’s Plex session and the [PlexAPI poster methods](https://github.com/pkkid/python-plexapi/blob/master/plexapi/mixins/resources.py). The server must expose the selected upload as an upload:// poster with a readable image and allow the destination account to upload posters. Generated mosaics are ignored. If Plex returns no selected poster, the script sees no custom image. Unsupported poster types and API errors produce warnings.

SHA-256 fingerprints are saved under the covers subfolder of the sync data directory. The script compares each copy with its previous fingerprint. Different initial uploads, conflicting edits, or removing a previously synced cover leave the images alone. Choose an uploaded image in the panel to resolve the conflict. With more than two participants, uploads occur in sequence, so an error can leave a partial update.

## Review playlist covers

Expand **Review playlist covers** under the latest run. Compare the account labels and images, then click **Use this cover**. A checkmark shows the saved selection. Click the selected image again to undo it. Selections apply to that playlist in the displayed group only.

Preview mode saves choices without changing Plex. The next live sync applies them along with normal playlist edits. Use **Sync all groups** to start sooner. The worker checks the group and the original image fingerprints again before uploading. If the conflict changes, review the new images. Generated mosaics cannot be chosen as custom covers.

The shared data folder temporarily stores small WebP previews and pending selections in `cover-review`. The worker uploads original bytes from Plex, never the preview. Once a conflict is gone the worker removes unused previews and choices. Review again after failed runs, which may clear pending choices.

## Live verification

1. Select one disposable playlist shared by two test accounts. Upload a cover to the first account only.
2. Run sync and check the second account. Repeat with a different upload on the second account.
3. Run again without edits and check Plex logs for no new poster upload.
4. Upload different images to both accounts before the next sync. Confirm a warning, both covers preserved, and track and summary changes still synced.
