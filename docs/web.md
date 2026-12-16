# Managing sync groups

Open [Playlist sync](http://127.0.0.1:8080) on the Docker host. The panel has no login. For Dockge or other devices, see [LAN access](../README.md#lan-access).

1. Edit **Default group** or select **+ New group**. Give each group a unique name.
2. Check **Include admin** to sync the server owner's copy. Uncheck it to share only among selected users. Select at least two participants in total.
3. Select one or more playlist titles. **Refresh lists** reads the owner and shared account catalogs. You can enter exact names manually. Every selected title is shared with every participant in that group. Check **Sync cover** beside individual titles to include [cover art](covers.md). It defaults to off.
4. Choose **Save groups** to save all pending changes. **Sync all groups** queues a worker run. Changes made during a run take effect on the next run. Warnings and errors identify the affected group.
5. **Delete group** removes the group when you save. Plex playlists and existing history files stay on disk. Saving zero groups stops sync until you add another group.

For example, Alex and Bob can share Road Trip without the admin, while the admin and Charlie share Workout. Two groups may use the same title if their participants are disjoint. The editor rejects overlapping account and title pairs because both groups would write to the same playlist.

## Defaults and history

The admin token is still required to discover accounts and switch users. Excluding the admin leaves their playlists out of the group's sync. Any selected participant can originate a playlist in that mode, even when `SYNC_USER_CREATED_PLAYLIST=0`.

Existing settings appear as **Default group**. Until you save groups, `INCLUDE_ADMIN` controls admin participation and blank environment lists mean all. Before saving, explicitly choose accounts and titles for every group. Saved groups in `settings.json` override the environment lists. `INCLUDE_ADMIN` still sets the initial checkbox for new groups. To restore environment defaults, stop both services, move `settings.json` outside the data folder and restart.

Each group has independent track, summary and cover history. Renaming preserves history. Changing participants or toggling admin creates a fresh history, so the next run combines existing copies. New histories live under `groups/<id>/` in the data folder. An unchanged original admin group continues using the original cache.

To verify with Plex, use disposable playlists. Save one group with the admin and one without. Reload the page and check each selection. Run the sync, edit a track in each group and run again. Verify edits reach only the chosen accounts and the excluded admin's copy stays unchanged.

## Run settings

Expand **Run settings** under the latest result. These settings apply to all saved groups. Choose **Yes · Preview only** to prevent writes or **No · Write to Plex** to apply changes. Enter the time between runs in seconds. Zero repeats immediately. Click **Save run settings**. Switching from preview to live requires confirmation.

The worker recalculates the delay from the end of the last run within a second. Shortening the delay can start a run immediately. A run already in progress keeps its original mode. The status heading shows that run’s mode and the settings summary shows the next mode.

To restore either optional environment default, select **Environment** for the mode or clear the seconds field and save. Without environment values the defaults are preview and 300 seconds. Overrides persist in the shared data folder in `runtime.json`, independently of group selections.
