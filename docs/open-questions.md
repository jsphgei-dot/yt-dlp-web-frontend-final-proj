# Open questions

Decisions deferred out of the design session. Each one records the question, why it matters, and the recommendation that was on the table when it was parked. Questions settled during the first build carry a **Decided** line.

## Probe depth

How much metadata does a Probe fetch up front? Flat extraction of a playlist is a single request returning roughly nineteen fields per entry, enough for a list but with no description, chapters, format list or upload date. Full extraction returns everything but costs one network request per video, so a forty video playlist takes over a minute and risks rate limiting.

The metadata preview is only as accurate as this choice, so it gates how honest the editor screen can be.

**On the table**: flat probe immediately to populate the list, then resolve full metadata lazily for whichever Item the user opens in the editor.

Likely earns an ADR once decided.

**Decided**: flat Probe only for now. The Preview resolves Field Rules from the flat title and channel and says that full page tags can differ. Lazy full extraction per Item is still open.

## Deleting a History Entry

Does deleting an entry delete the downloaded file, only the record, or offer both? If only the record, a user will delete twice and wonder why the disk is still full. If the file, one misclick destroys a download. Separately, does an entry ever expire on its own?

There is a related trap: if the download archive still lists a video whose History Entry was removed, re adding that video silently skips.

**On the table**: delete the record only, with a separately labelled option to delete the file, no automatic expiry, and removal of the archive line alongside the record.

Likely earns an ADR once decided.

**Decided**: removing an entry deletes the record only and a separate Delete file action removes the file after a confirmation. No expiry. There is no download archive yet so nothing needs removing there.

## Thumbnail storage

Do History thumbnails hotlink YouTube's URL or store a local copy? Hotlinking is free but the images vanish when a video is taken down, which is exactly when a user most wants to see what they archived. A local copy costs roughly 30KB per Item.

**On the table**: store a copy at Probe time.

**Still open**: History shows no thumbnails in the first build, so this stays open.

## Screen inventory

The submitted proposal promises three screens: link input, file format chooser and metadata manipulator, download progress. The design has since grown History and a settings surface. Adding screens is fine, dropping a promised one is what a grader would notice.

**On the table**: four screens, Input, Preview and Metadata, Queue and Progress, History, with destination and concurrency in a settings panel rather than a screen.

**Decided**: Input, Preview and Metadata, Queue, History, plus a Settings dialog for Destination, concurrency and the default Argument Vector.

## Container shape

One container with FastAPI serving the built frontend assets, or two containers behind compose. Download Root comes from the environment either way.

**On the table**: one container, so there is one port, one volume mount and no CORS setup.

**Decided**: one app container. FastAPI serves the built frontend, and `DOWNLOAD_ROOT` and `DATA_DIR` are volumes. A second container from compose runs the bgutil PO token provider, reached through `POT_PROVIDER_URL`, since its prebuilt image is the supported way to run it.

## Division of work

Kristian is on the same submission and his availability is unknown. The split has to degrade gracefully if he delivers nothing, and it has to be decided before the API contract is written, since the contract is the seam between the two halves.

**On the table**: give him the metadata editor screen against a mocked API contract defined in the first week, since it is the most self contained piece and does not block backend work.

**Decided**: built solo. No part of the work is handed off, so no mocked contract is needed.
